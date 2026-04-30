import asyncio
import json
import logging
import os
import shutil
import tempfile
import time as _time
import uuid
from pathlib import Path
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from datetime import datetime
from app.models import (
    BusinessWorkspace,
    PlazaTemplate,
    TemplateVersion,
    InstanceSkillBinding,
    InstanceMcpBinding,
    Skill,
    Mcp,
    User,
)
from app.schemas.workspace import WorkspaceResponse, UseTemplateResponse, CreateWorkspaceRequest
from app.services.copaw_client import CoPawApiClient
from app.services.agent_router import AgentRouter, RELEASE_LOCK_SCRIPT
from app.services.model_service import ModelService
from app.services.hrm_sys_user_service import HrmSysUserService
from app.deps import Principal
from app.core.exceptions import NotFoundException, ConflictException, BadRequestException
from app.database import async_session_maker

logger = logging.getLogger(__name__)

# 硬编码 workspace 根目录（与 CoPaw 保持一致）
WORKSPACE_ROOT = "/data/workspaces"

# 模板配置中控制 agent 行为的关键字段
_AGENT_CONFIG_KEYS = [
    ("agent_running_config", "running"),
    ("agent_channels", "channels"),
    ("agent_mcp_clients", ("mcp", "clients")),  # nested key path
    ("agent_tools", "tools"),
    ("system_prompt_files", "system_prompt_files"),
    ("llm_routing", "llm_routing"),
    ("heartbeat_config", "heartbeat"),
    ("active_model", "active_model"),
]

# 工作区 Markdown 文件映射：(文件名, 配置 key)
_AGENT_MD_FILES = [
    ("PROFILE.md", "profile_md"),
    ("SOUL.md", "soul_md"),
    ("AGENTS.md", "agents_md"),
    ("BOOTSTRAP.md", "bootstrap_md"),
    ("HEARTBEAT.md", "heartbeat_md"),
    ("MEMORY.md", "memory_md"),
]


def _write_json_atomic(path: Path, data: dict) -> None:
    """Write JSON to *path* atomically (tempfile + rename).

    Safe against concurrent readers on local and NFS filesystems.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            dir=path.parent,
            prefix=f".{path.stem}_",
            suffix=path.suffix,
            delete=False,
            encoding="utf-8",
        ) as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
            tmp = Path(f.name)
        tmp.replace(path)
        tmp = None
    finally:
        if tmp is not None and tmp.exists():
            tmp.unlink(missing_ok=True)


async def _sync_workspace_async(
    workspace_id: int,
    user_id: int,
    org_id: int,
    template_id: int | None,
    workspace_type: str,
    template_name: str,
    template_description: str,
    instance_config: dict | None,
    agent_router: AgentRouter,
):
    """后台同步：创建 CoPaw Agent、写文件到本地磁盘、触发 reload。

    此函数在 HTTP 响应返回后独立运行，自建 DB session。
    通过 agent_router.pick_worker() 选择目标 worker。
    使用 Redis 分布式锁防止同一 workspace 并发同步导致双重分配。
    """
    redis = agent_router.redis
    lock_key = f"copaw:pool:sync_lock:ws-{workspace_id}"
    lock_owner = f"{os.getpid()}:{workspace_id}:{_time.time()}"
    lock_ttl = 120

    acquired = False
    for _ in range(10):
        acquired = await redis.set(
            lock_key, lock_owner, nx=True, ex=lock_ttl,
        )
        if acquired:
            break
        await asyncio.sleep(0.5)

    if not acquired:
        logger.info(
            f"_sync_workspace_async: ws-{workspace_id} "
            f"锁未获取，跳过（另一个同步任务进行中）"
        )
        return

    worker = None
    copaw_agent_id = None
    try:
        async with async_session_maker() as db:
            ws = await db.get(BusinessWorkspace, workspace_id)
            if not ws or ws.sync_status == "synced":
                return

            worker = await agent_router.pick_worker()
            copaw = worker.client

            # 1. 准备目录
            workspace_dir = Path(WORKSPACE_ROOT, str(org_id), str(workspace_id))
            workspace_dir.mkdir(parents=True, exist_ok=True)
            (workspace_dir / "docs").mkdir(exist_ok=True)

            # 2. 创建 CoPaw Agent（如果尚未创建）
            existing_agent_id = ws.copaw_agent_id or ""
            try:
                uuid.UUID(existing_agent_id)
                needs_create = True
            except ValueError:
                needs_create = not existing_agent_id

            if needs_create:
                agent_result = await copaw.create_agent(
                    name=f"{template_name} - {user_id}",
                    description=template_description or "",
                    workspace_dir=str(workspace_dir),
                )
                copaw_agent_id = agent_result["id"]
                ws.copaw_agent_id = copaw_agent_id
                ws.copaw_instance_url = worker.url
                await db.flush()
            else:
                copaw_agent_id = existing_agent_id
                if not ws.copaw_instance_url:
                    ws.copaw_instance_url = worker.url
                    await db.flush()

            # 3. 获取模板配置
            config = {}
            if template_id is not None:
                tpl_result = await db.execute(
                    select(PlazaTemplate).where(PlazaTemplate.id == template_id)
                )
                tpl = tpl_result.scalar_one_or_none()
                if tpl:
                    ver_result = await db.execute(
                        select(TemplateVersion).where(
                            TemplateVersion.template_id == template_id,
                            TemplateVersion.version == tpl.current_version,
                        )
                    )
                    version = ver_result.scalar_one_or_none()
                    if version:
                        config = version.config_snapshot or {}

            # 4. 直接写 Markdown 文件到本地（替代 6 次 HTTP put_agent_file）
            for filename, key in _AGENT_MD_FILES:
                content = config.get(key, "")
                if content:
                    (workspace_dir / filename).write_text(content, encoding="utf-8")

            # 5. 构建并写入 agent.json
            agent_json_path = workspace_dir / "agent.json"
            if agent_json_path.exists():
                with open(agent_json_path, "r", encoding="utf-8") as f:
                    agent_cfg = json.load(f)
            else:
                agent_cfg = {"id": copaw_agent_id}

            # 合并模板配置到 agent_cfg
            for src_key, dst_path in _AGENT_CONFIG_KEYS:
                if src_key in config:
                    if isinstance(dst_path, tuple):
                        parent = agent_cfg
                        for k in dst_path[:-1]:
                            parent = parent.setdefault(k, {})
                        parent[dst_path[-1]] = config[src_key]
                    else:
                        agent_cfg[dst_path] = config[src_key]

            # 安全：agent.json 中的 workspace_dir 固定为 /workspace
            agent_cfg["workspace_dir"] = "/workspace"

            # 6. 解压 skill zip 包到本地（替代 N 次 HTTP upload_skill）
            import zipfile
            skills_config = config.get("skills", [])
            extracted_skill_names = []
            for skill_snap in skills_config:
                skill_id = skill_snap.get("skill_id")
                if not skill_id:
                    continue
                skill_result = await db.execute(
                    select(Skill).where(Skill.id == skill_id, Skill.status == "active")
                )
                skill = skill_result.scalar_one_or_none()
                if skill and skill.latest_package_path:
                    try:
                        skills_dir = workspace_dir / "skills"
                        skills_dir.mkdir(exist_ok=True)
                        with zipfile.ZipFile(skill.latest_package_path, "r") as zf:
                            top_entries = set()
                            for name in zf.namelist():
                                part = name.split("/")[0]
                                if part:
                                    top_entries.add(part)
                            if len(top_entries) == 1:
                                skill_name = skill.name or top_entries.pop()
                                extract_tmp = skills_dir / f"_tmp_{skill_id}"
                                zf.extractall(extract_tmp)
                                inner_dir = extract_tmp / list(top_entries)[0]
                                dest_dir = skills_dir / skill_name
                                if dest_dir.exists():
                                    shutil.rmtree(dest_dir)
                                inner_dir.rename(dest_dir)
                                shutil.rmtree(extract_tmp)
                                extracted_skill_names.append(skill_name)
                            else:
                                zf.extractall(skills_dir)
                                for entry in zf.namelist():
                                    part = entry.split("/")[0]
                                    if part and part not in extracted_skill_names:
                                        extracted_skill_names.append(part)
                    except Exception as e:
                        logger.warning(f"解压 skill 包失败 {skill_id}: {e}")

                binding = InstanceSkillBinding(
                    workspace_id=workspace_id,
                    skill_id=skill_id,
                    installed_version=skill_snap.get("version", 1),
                    relation_type="template_bundled",
                    status="active",
                )
                db.add(binding)

            # 6.1 预写 skill.json manifest，设置新 skill 为 enabled
            if extracted_skill_names:
                skill_manifest_path = workspace_dir / "skill.json"
                if skill_manifest_path.exists():
                    with open(skill_manifest_path, "r", encoding="utf-8") as f:
                        manifest = json.load(f)
                else:
                    manifest = {
                        "schema_version": "workspace-skill-manifest.v1",
                        "version": 0,
                        "skills": {},
                    }
                for sname in extracted_skill_names:
                    if sname not in manifest.get("skills", {}):
                        manifest.setdefault("skills", {})[sname] = {
                            "enabled": True,
                            "channels": ["all"],
                        }
                    else:
                        manifest["skills"][sname]["enabled"] = True
                with open(skill_manifest_path, "w", encoding="utf-8") as f:
                    json.dump(manifest, f, ensure_ascii=False, indent=2)

            # 7. 处理 MCP 配置（写入 agent.json + 创建 DB 绑定）
            mcps_config = config.get("mcps", [])
            for mcp_snap in mcps_config:
                mcp_id = mcp_snap.get("mcp_id")
                if not mcp_id:
                    continue
                mcp_result = await db.execute(
                    select(Mcp).where(Mcp.id == mcp_id, Mcp.status == "active")
                )
                mcp = mcp_result.scalar_one_or_none()

                binding = InstanceMcpBinding(
                    workspace_id=workspace_id,
                    mcp_id=mcp_id,
                    relation_type="template_bundled",
                    config_snapshot=mcp.config if mcp else None,
                    source_mcp_id=mcp_id,
                    status="active",
                )
                db.add(binding)

            # 8. 设置默认模型（写入 agent_cfg，由步骤 9 统一同步到 CoPaw）
            try:
                user_result = await db.execute(select(User).where(User.id == user_id))
                user = user_result.scalar_one_or_none()
                if user:
                    hrm_svc = HrmSysUserService(db)
                    hrm_row = await hrm_svc.get_by_code(user.user_code or "")
                    dept_hierarchy = hrm_svc.dept_hierarchy_from_row(hrm_row)
                    dept_id = (hrm_row.dept_id or "").strip() or None if hrm_row else None
                    dept_name = (hrm_row.dept_name or "").strip() or None if hrm_row else None
                    principal = Principal(
                        user_id=user.id,
                        org_id=org_id,
                        role=user.role,
                        dept_hierarchy=dept_hierarchy,
                        dept_id=dept_id,
                        dept_name=dept_name,
                    )
                    picked = await ModelService(db).pick_default_visible_entry(org_id, principal)
                    if picked:
                        entry, provider = picked
                        ws.default_model_id = entry.id
                        agent_cfg["active_model"] = {
                            "provider_id": provider.provider_key,
                            "model": entry.model_key,
                        }
            except Exception as e:
                logger.warning(f"设置默认模型失败: {e}")

            # 写回 agent.json（原子写入，合并模板配置 + 默认模型）
            _write_json_atomic(agent_json_path, agent_cfg)

            # 9. 最后 1 次 HTTP：触发 CoPaw schedule_agent_reload
            await copaw.update_agent(copaw_agent_id, agent_cfg)

            # 9.5 触发沙箱预热（非阻塞，失败不影响同步流程）
            try:
                await copaw.warmup_agent(copaw_agent_id)
                logger.info(f"Warmup initiated for agent {copaw_agent_id}")
            except Exception as e:
                logger.warning(f"Warmup failed for agent {copaw_agent_id}: {e}")

            # 10. 标记完成
            ws.sync_status = "synced"
            ws.sync_retry_count = 0
            ws.last_sync_error = None
            await db.commit()

            # 11. agent 创建成功，注册到 router
            await agent_router.register_agent(copaw_agent_id, worker.url)

    except Exception as e:
        logger.exception(f"后台同步失败 workspace={workspace_id}")
        # 清理残留 agent（POST 成功但后续步骤失败的情况）
        if worker and copaw_agent_id:
            try:
                await worker.client.delete_agent(copaw_agent_id)
                logger.info(
                    f"清理残留 agent {copaw_agent_id} on {worker.url}"
                )
            except Exception:
                logger.warning(
                    f"清理残留 agent 失败 {copaw_agent_id}"
                )
        if worker:
            try:
                await agent_router.release_reservation(worker.url)
            except Exception:
                pass
        try:
            async with async_session_maker() as db:
                ws = await db.get(BusinessWorkspace, workspace_id)
                if ws:
                    ws.sync_status = "sync_failed"
                    ws.sync_retry_count = (ws.sync_retry_count or 0) + 1
                    ws.last_sync_error = str(e)[:2000]
                    ws.copaw_agent_id = str(uuid.uuid4())
                    ws.copaw_instance_url = None
                    await db.commit()
        except Exception:
            logger.exception(f"记录同步失败失败 workspace={workspace_id}")
    finally:
        if acquired:
            try:
                await redis.eval(
                    RELEASE_LOCK_SCRIPT, 1, lock_key, lock_owner,
                )
            except Exception:
                pass


class WorkspaceService:
    def __init__(self, db: AsyncSession, agent_router: AgentRouter):
        self.db = db
        self.router = agent_router

    async def use_template(
        self,
        user_id: int,
        org_id: int,
        template_id: int,
        background_task=None,
    ) -> UseTemplateResponse:
        """模板直用入口：查找或创建 Workspace"""
        # 1. 查询模板
        result = await self.db.execute(
            select(PlazaTemplate).where(
                PlazaTemplate.id == template_id,
                PlazaTemplate.org_id == org_id,
                PlazaTemplate.status == "published",
            )
        )
        template = result.scalar_one_or_none()
        if not template:
            raise NotFoundException("模板不存在或已下线")

        # 2. 查找现有 Workspace
        ws_result = await self.db.execute(
            select(BusinessWorkspace).where(
                BusinessWorkspace.user_id == user_id,
                BusinessWorkspace.source_template_id == template_id,
                BusinessWorkspace.type == "template_direct",
                BusinessWorkspace.status == "active",
            )
        )
        existing_ws = ws_result.scalars().first()

        if existing_ws:
            if existing_ws.sync_status != "synced" and background_task:
                existing_ws.sync_status = "syncing"
                await self.db.commit()
                background_task(
                    _sync_workspace_async,
                    workspace_id=existing_ws.id,
                    user_id=user_id,
                    org_id=org_id,
                    template_id=template_id,
                    workspace_type="template_direct",
                    template_name=template.name,
                    template_description=template.description or "",
                    instance_config=None,
                    agent_router=self.router,
                )
            return UseTemplateResponse(
                workspace_id=existing_ws.id,
                copaw_agent_id=existing_ws.copaw_agent_id,
                is_new=False,
            )

        # 3. 创建 Workspace 记录 + 立即提交（释放行锁）
        workspace = BusinessWorkspace(
            org_id=org_id,
            user_id=user_id,
            copaw_agent_id=str(uuid.uuid4()),
            type="template_direct",
            source_template_id=template_id,
            sync_status="syncing",
            status="active",
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        self.db.add(workspace)
        await self.db.commit()
        await self.db.refresh(workspace)

        # 并发防重：提交后检查是否有更早创建的同类 workspace
        dup_result = await self.db.execute(
            select(BusinessWorkspace).where(
                BusinessWorkspace.user_id == user_id,
                BusinessWorkspace.source_template_id == template_id,
                BusinessWorkspace.type == "template_direct",
                BusinessWorkspace.status == "active",
            ).order_by(BusinessWorkspace.id)
        )
        duplicates = list(dup_result.scalars().all())
        if len(duplicates) > 1 and duplicates[0].id != workspace.id:
            await self.db.delete(workspace)
            await self.db.commit()
            existing_ws = duplicates[0]
            if existing_ws.sync_status != "synced" and background_task:
                existing_ws.sync_status = "syncing"
                await self.db.commit()
                background_task(
                    _sync_workspace_async,
                    workspace_id=existing_ws.id,
                    user_id=user_id,
                    org_id=org_id,
                    template_id=template_id,
                    workspace_type="template_direct",
                    template_name=template.name,
                    template_description=template.description or "",
                    instance_config=None,
                    agent_router=self.router,
                )
            return UseTemplateResponse(
                workspace_id=existing_ws.id,
                copaw_agent_id=existing_ws.copaw_agent_id,
                is_new=False,
            )

        ws_id = workspace.id

        # 4. 启动后台同步
        if background_task:
            background_task(
                _sync_workspace_async,
                workspace_id=ws_id,
                user_id=user_id,
                org_id=org_id,
                template_id=template_id,
                workspace_type="template_direct",
                template_name=template.name,
                template_description=template.description or "",
                instance_config=None,
                agent_router=self.router,
            )

        return UseTemplateResponse(
            workspace_id=ws_id,
            copaw_agent_id="",
            is_new=True,
        )

    async def collect_template(
        self,
        user_id: int,
        org_id: int,
        template_id: int,
        background_task=None,
    ) -> UseTemplateResponse:
        """收藏模板 → 创建 personal_instance"""
        # 1. 查询模板
        result = await self.db.execute(
            select(PlazaTemplate).where(
                PlazaTemplate.id == template_id,
                PlazaTemplate.org_id == org_id,
                PlazaTemplate.status == "published",
            )
        )
        template = result.scalar_one_or_none()
        if not template:
            raise NotFoundException("模板不存在或已下线")

        # 2. 防重复收藏
        ws_result = await self.db.execute(
            select(BusinessWorkspace).where(
                BusinessWorkspace.user_id == user_id,
                BusinessWorkspace.source_template_id == template_id,
                BusinessWorkspace.type == "personal_instance",
                BusinessWorkspace.status == "active",
            )
        )
        if ws_result.scalar_one_or_none():
            raise ConflictException(message="已收藏该模板")

        # 3. 创建 workspace + 立即提交
        instance_config = {
            "display_category": template.display_category,
            "display_tags": template.display_tags or [],
            "display_icon_url": template.display_icon_url,
            "display_order": template.display_order,
            "welcome_content": template.welcome_content,
            "example_questions": template.example_questions or [],
        }
        workspace = BusinessWorkspace(
            org_id=org_id,
            user_id=user_id,
            copaw_agent_id=str(uuid.uuid4()),
            type="personal_instance",
            source_template_id=template_id,
            origin_template_id=template_id,
            origin_version=template.current_version,
            name=template.name,
            description=template.description,
            instance_config=instance_config,
            sync_status="syncing",
            status="active",
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        self.db.add(workspace)
        await self.db.commit()
        await self.db.refresh(workspace)

        # 并发防重：提交后检查是否有更早创建的同类 workspace
        dup_result = await self.db.execute(
            select(BusinessWorkspace).where(
                BusinessWorkspace.user_id == user_id,
                BusinessWorkspace.source_template_id == template_id,
                BusinessWorkspace.type == "personal_instance",
                BusinessWorkspace.status == "active",
            ).order_by(BusinessWorkspace.id)
        )
        duplicates = list(dup_result.scalars().all())
        if len(duplicates) > 1 and duplicates[0].id != workspace.id:
            await self.db.delete(workspace)
            await self.db.commit()
            return UseTemplateResponse(
                workspace_id=duplicates[0].id,
                copaw_agent_id=duplicates[0].copaw_agent_id,
                is_new=False,
            )

        ws_id = workspace.id

        # 4. 启动后台同步
        if background_task:
            background_task(
                _sync_workspace_async,
                workspace_id=ws_id,
                user_id=user_id,
                org_id=org_id,
                template_id=template_id,
                workspace_type="personal_instance",
                template_name=template.name,
                template_description=template.description or "",
                instance_config=instance_config,
                agent_router=self.router,
            )

        return UseTemplateResponse(
            workspace_id=ws_id,
            copaw_agent_id="",
            is_new=True,
        )

    async def create_custom_workspace(
        self,
        user_id: int,
        org_id: int,
        data: CreateWorkspaceRequest,
        background_task=None,
    ) -> UseTemplateResponse:
        """自建空白 personal_instance"""
        instance_config = {
            "display_category": data.display_category,
            "display_tags": data.display_tags,
            "display_icon_url": data.display_icon_url,
            "display_order": data.display_order,
            "welcome_content": data.welcome_content,
            "example_questions": data.example_questions or [],
        }
        workspace = BusinessWorkspace(
            org_id=org_id,
            user_id=user_id,
            copaw_agent_id=str(uuid.uuid4()),
            type="personal_instance",
            source_template_id=None,
            name=data.name,
            description=data.description,
            instance_config=instance_config,
            sync_status="syncing",
            status="active",
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        self.db.add(workspace)
        await self.db.commit()
        await self.db.refresh(workspace)

        ws_id = workspace.id

        # 启动后台同步（自建 workspace 无模板配置，只需创建 Agent）
        if background_task:
            background_task(
                _sync_workspace_async,
                workspace_id=ws_id,
                user_id=user_id,
                org_id=org_id,
                template_id=None,
                workspace_type="personal_instance",
                template_name=data.name,
                template_description=data.description or "",
                instance_config=instance_config,
                agent_router=self.router,
            )

        return UseTemplateResponse(
            workspace_id=ws_id,
            copaw_agent_id="",
            is_new=True,
        )

    async def list_user_workspaces(self, user_id: int, org_id: int) -> list[WorkspaceResponse]:
        result = await self.db.execute(
            select(BusinessWorkspace).where(
                BusinessWorkspace.user_id == user_id,
                BusinessWorkspace.org_id == org_id,
                BusinessWorkspace.status == 'active'
            )
        )
        workspaces = result.scalars().all()

        # Batch fetch template names
        template_ids = [ws.source_template_id for ws in workspaces if ws.source_template_id]
        template_names = {}
        if template_ids:
            tpl_result = await self.db.execute(
                select(PlazaTemplate.id, PlazaTemplate.name).where(PlazaTemplate.id.in_(template_ids))
            )
            template_names = {row[0]: row[1] for row in tpl_result.all()}

        responses = []
        for ws in workspaces:
            resp = WorkspaceResponse.model_validate(ws)
            resp.template_name = template_names.get(ws.source_template_id)
            responses.append(resp)
        return responses

    async def _load_template_row(self, template_id: int | None):
        if not template_id:
            return None
        r = await self.db.execute(
            select(PlazaTemplate).where(PlazaTemplate.id == template_id)
        )
        return r.scalar_one_or_none()

    def _resolve_chat_ui_from_workspace(
        self, ws: BusinessWorkspace, template: PlazaTemplate | None
    ) -> dict:
        """解析聊天欢迎区数据源：template_direct 以模板为准；personal_instance 以工作区为准并回退模板。"""
        ic = ws.instance_config if isinstance(ws.instance_config, dict) else {}
        wtype = getattr(ws.type, "value", ws.type)

        chat_welcome_content: str | None = None
        chat_app_description: str | None = None
        chat_icon_url: str | None = None
        chat_example_questions: list | None = None

        if wtype == "template_direct":
            if template:
                chat_app_description = template.description
                raw_tpl_icon = template.display_icon_url
                if isinstance(raw_tpl_icon, str) and raw_tpl_icon.strip():
                    chat_icon_url = raw_tpl_icon.strip()
                chat_welcome_content = template.welcome_content
                raw_ex = template.example_questions
                if isinstance(raw_ex, list) and len(raw_ex) > 0:
                    chat_example_questions = raw_ex
        elif wtype == "personal_instance":
            chat_app_description = ws.description
            if not (chat_app_description and str(chat_app_description).strip()):
                if template and template.description:
                    chat_app_description = template.description
            icon_ic = ic.get("display_icon_url")
            if isinstance(icon_ic, str) and icon_ic.strip():
                chat_icon_url = icon_ic.strip()
            elif ws.avatar_url and str(ws.avatar_url).strip():
                chat_icon_url = str(ws.avatar_url).strip()
            elif template and template.display_icon_url:
                raw = template.display_icon_url
                if isinstance(raw, str) and raw.strip():
                    chat_icon_url = raw.strip()
            wc_ic = ic.get("welcome_content")
            if isinstance(wc_ic, str) and wc_ic.strip():
                chat_welcome_content = wc_ic
            elif template and template.welcome_content:
                chat_welcome_content = template.welcome_content
            ex_ic = ic.get("example_questions")
            if isinstance(ex_ic, list) and len(ex_ic) > 0:
                chat_example_questions = ex_ic
            elif template and isinstance(template.example_questions, list):
                if len(template.example_questions) > 0:
                    chat_example_questions = template.example_questions
        return {
            "chat_welcome_content": chat_welcome_content,
            "chat_app_description": chat_app_description,
            "chat_icon_url": chat_icon_url,
            "chat_example_questions": chat_example_questions,
        }

    async def get_workspace(self, workspace_id: int, user_id: int) -> WorkspaceResponse:
        result = await self.db.execute(
            select(BusinessWorkspace).where(
                BusinessWorkspace.id == workspace_id,
                BusinessWorkspace.user_id == user_id
            )
        )
        workspace = result.scalar_one_or_none()
        if not workspace:
            raise NotFoundException("工作区不存在")
        resp = WorkspaceResponse.model_validate(workspace)
        template = await self._load_template_row(workspace.source_template_id)
        if template:
            resp.template_name = template.name
        chat_fields = self._resolve_chat_ui_from_workspace(workspace, template)
        for key, val in chat_fields.items():
            setattr(resp, key, val)
        return resp

    async def update_workspace(
        self,
        workspace_id: int,
        user_id: int,
        data: CreateWorkspaceRequest,
    ) -> WorkspaceResponse:
        """更新个人实例（自建/收藏）展示信息与 CoPaw Agent 名称。"""
        result = await self.db.execute(
            select(BusinessWorkspace).where(
                BusinessWorkspace.id == workspace_id,
                BusinessWorkspace.user_id == user_id,
            )
        )
        workspace = result.scalar_one_or_none()
        if not workspace:
            raise NotFoundException("工作区不存在")
        wtype = getattr(workspace.type, "value", workspace.type)
        if wtype != "personal_instance":
            raise BadRequestException("仅个人数字人工作区可编辑基本信息")

        workspace.name = data.name
        workspace.description = data.description
        ic = dict(workspace.instance_config or {})
        ic["display_category"] = data.display_category
        ic["display_tags"] = data.display_tags
        ic["display_icon_url"] = data.display_icon_url
        ic["display_order"] = data.display_order
        ic["welcome_content"] = data.welcome_content
        ic["example_questions"] = data.example_questions or []
        workspace.instance_config = ic
        workspace.updated_at = datetime.utcnow()

        try:
            worker = await self.router.route(workspace.copaw_agent_id, workspace.copaw_instance_url)
            agent_cfg = await worker.client.get_agent(workspace.copaw_agent_id)
            if isinstance(agent_cfg, dict):
                agent_cfg["name"] = data.name
                agent_cfg["description"] = data.description or ""
                await worker.client.update_agent(workspace.copaw_agent_id, agent_cfg)
        except Exception:
            pass

        await self.db.commit()
        await self.db.refresh(workspace)
        return await self.get_workspace(workspace_id, user_id)
