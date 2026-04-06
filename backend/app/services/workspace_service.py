from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from datetime import datetime
from app.models import (
    BusinessWorkspace,
    PlazaTemplate,
    TemplateVersion,
    ModelEntry,
    ModelProvider,
    InstanceSkillBinding,
    InstanceMcpBinding,
    Skill,
    Mcp,
    User,
)
from app.schemas.workspace import WorkspaceResponse, UseTemplateResponse, CreateWorkspaceRequest
from app.services.copaw_client import CoPawApiClient
from app.services.sync_service import CoPawSyncService
from app.services.model_service import ModelService
from app.services.hrm_sys_user_service import HrmSysUserService
from app.deps import Principal
from app.core.exceptions import NotFoundException, ConflictException, BadRequestException
import os

# 硬编码 workspace 根目录（与 CoPaw 保持一致）
WORKSPACE_ROOT = "/data/workspaces"


class WorkspaceService:
    def __init__(self, db: AsyncSession, copaw_client: CoPawApiClient):
        self.db = db
        self.copaw = copaw_client
        self.sync_service = CoPawSyncService(copaw_client)

    def _prepare_workspace_dir(self, org_id: int, workspace_id: int) -> str:
        """准备 workspace 目录并返回路径"""
        workspace_dir = os.path.join(WORKSPACE_ROOT, str(org_id), str(workspace_id))
        os.makedirs(workspace_dir, exist_ok=True)
        # 创建 docs 目录用于用户文档交互
        docs_dir = os.path.join(workspace_dir, "docs")
        os.makedirs(docs_dir, exist_ok=True)
        return workspace_dir

    async def use_template(self, user_id: int, org_id: int, template_id: int) -> UseTemplateResponse:
        """模板直用入口：查找或创建 Workspace"""
        # 1. 查询模板
        result = await self.db.execute(
            select(PlazaTemplate).where(
                PlazaTemplate.id == template_id,
                PlazaTemplate.org_id == org_id,
                PlazaTemplate.status == 'published'
            )
        )
        template = result.scalar_one_or_none()
        if not template:
            raise NotFoundException("模板不存在或已下线")

        # 2. 查找现有 Workspace（用 first() 兼容极端情况下的重复记录）
        ws_result = await self.db.execute(
            select(BusinessWorkspace).where(
                BusinessWorkspace.user_id == user_id,
                BusinessWorkspace.source_template_id == template_id,
                BusinessWorkspace.type == 'template_direct',
                BusinessWorkspace.status == 'active'
            )
        )
        existing_ws = ws_result.scalars().first()

        if existing_ws:
            return UseTemplateResponse(
                workspace_id=existing_ws.id,
                copaw_agent_id=existing_ws.copaw_agent_id,
                is_new=False
            )

        # 3. 创建新 Workspace
        # 3a. 准备 workspace 目录路径（先计算路径，workspace 创建后才有 ID）
        # 临时使用 timestamp 作为占位符，flush 后替换为真实 ID
        workspace = BusinessWorkspace(
            org_id=org_id,
            user_id=user_id,
            copaw_agent_id="",  # 临时占位
            type='template_direct',
            source_template_id=template_id,
            sync_status='syncing',
            status='active',
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        self.db.add(workspace)
        await self.db.flush()

        # 3b. 准备 workspace 目录
        workspace_dir = self._prepare_workspace_dir(org_id, workspace.id)

        # 3c. 创建 CoPaw Agent（传递 workspace_dir）
        agent_result = await self.copaw.create_agent(
            name=f"{template.name} - {user_id}",
            description=template.description or "",
            workspace_dir=workspace_dir
        )
        copaw_agent_id = agent_result['id']
        workspace.copaw_agent_id = copaw_agent_id

        # 3d. 同步配置
        version_result = await self.db.execute(
            select(TemplateVersion).where(
                TemplateVersion.template_id == template_id,
                TemplateVersion.version == template.current_version
            )
        )
        version = version_result.scalar_one()

        await self.sync_service.sync_workspace_from_template(workspace, version)

        # 3d.1 安装技能和 MCP
        await self._install_template_bindings(workspace, version.config_snapshot)

        # 3e. 设置默认模型
        await self._set_default_model(workspace, org_id)

        workspace.sync_status = 'synced'
        await self.db.commit()
        await self.db.refresh(workspace)

        return UseTemplateResponse(
            workspace_id=workspace.id,
            copaw_agent_id=workspace.copaw_agent_id,
            is_new=True
        )

    async def collect_template(self, user_id: int, org_id: int, template_id: int) -> UseTemplateResponse:
        """收藏模板 → 创建 personal_instance"""
        # 1. 查询模板
        result = await self.db.execute(
            select(PlazaTemplate).where(
                PlazaTemplate.id == template_id,
                PlazaTemplate.org_id == org_id,
                PlazaTemplate.status == 'published'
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
                BusinessWorkspace.type == 'personal_instance',
                BusinessWorkspace.status == 'active'
            )
        )
        if ws_result.scalar_one_or_none():
            raise ConflictException(message="已收藏该模板")

        # 3. 创建 workspace（同步写入展示配置到 instance_config）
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
            copaw_agent_id="",
            type='personal_instance',
            source_template_id=template_id,
            origin_template_id=template_id,
            origin_version=template.current_version,
            name=template.name,
            description=template.description,
            instance_config=instance_config,
            sync_status='syncing',
            status='active',
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        self.db.add(workspace)
        await self.db.flush()

        # 4. 准备目录 + 创建 CoPaw Agent
        workspace_dir = self._prepare_workspace_dir(org_id, workspace.id)
        agent_result = await self.copaw.create_agent(
            name=f"{template.name} - {user_id}",
            description=template.description or "",
            workspace_dir=workspace_dir
        )
        copaw_agent_id = agent_result['id']
        workspace.copaw_agent_id = copaw_agent_id

        # 5. 同步模板配置
        version_result = await self.db.execute(
            select(TemplateVersion).where(
                TemplateVersion.template_id == template_id,
                TemplateVersion.version == template.current_version
            )
        )
        version = version_result.scalar_one()
        await self.sync_service.sync_workspace_from_template(workspace, version)

        # 5.1 安装技能和 MCP
        await self._install_template_bindings(workspace, version.config_snapshot)

        # 6. 设置默认模型
        await self._set_default_model(workspace, org_id)

        workspace.sync_status = 'synced'
        await self.db.commit()
        await self.db.refresh(workspace)

        return UseTemplateResponse(
            workspace_id=workspace.id,
            copaw_agent_id=workspace.copaw_agent_id,
            is_new=True
        )

    async def create_custom_workspace(self, user_id: int, org_id: int, data: CreateWorkspaceRequest) -> UseTemplateResponse:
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
            copaw_agent_id="",
            type='personal_instance',
            source_template_id=None,
            name=data.name,
            description=data.description,
            instance_config=instance_config,
            sync_status='syncing',
            status='active',
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        self.db.add(workspace)
        await self.db.flush()

        workspace_dir = self._prepare_workspace_dir(org_id, workspace.id)
        agent_result = await self.copaw.create_agent(
            name=data.name,
            description=data.description or "",
            workspace_dir=workspace_dir
        )
        workspace.copaw_agent_id = agent_result['id']

        # 设置默认模型
        await self._set_default_model(workspace, org_id)

        workspace.sync_status = 'synced'
        await self.db.commit()
        await self.db.refresh(workspace)

        return UseTemplateResponse(
            workspace_id=workspace.id,
            copaw_agent_id=workspace.copaw_agent_id,
            is_new=True
        )

    async def _set_default_model(self, workspace, org_id: int):
        """为 workspace 设置默认模型（仅选对该用户可见的模型）。"""
        try:
            user_result = await self.db.execute(
                select(User).where(User.id == workspace.user_id)
            )
            user = user_result.scalar_one_or_none()
            if not user:
                return
            hrm_svc = HrmSysUserService(self.db)
            hrm_row = await hrm_svc.get_by_code(user.user_code or "")
            dept_hierarchy = hrm_svc.dept_hierarchy_from_row(hrm_row)
            dept_id = None
            dept_name = None
            if hrm_row:
                dept_id = (hrm_row.dept_id or "").strip() or None
                dept_name = (hrm_row.dept_name or "").strip() or None
            principal = Principal(
                user_id=user.id,
                org_id=org_id,
                role=user.role,
                dept_hierarchy=dept_hierarchy,
                dept_id=dept_id,
                dept_name=dept_name,
            )
            picked = await ModelService(self.db).pick_default_visible_entry(
                org_id, principal
            )
            if picked:
                entry, provider = picked
                await self.copaw.set_active_model(
                    workspace.copaw_agent_id, provider.provider_key, entry.model_key
                )
                workspace.default_model_id = entry.id
        except Exception:
            pass

    async def _install_template_bindings(self, workspace: BusinessWorkspace, config: dict):
        """从模板配置中安装技能和 MCP 绑定到新工作区"""
        # 安装 skills
        skills_config = config.get("skills", [])
        for skill_snap in skills_config:
            skill_id = skill_snap.get("skill_id")
            if not skill_id:
                continue

            # 查找当前 Skill 信息以获取包路径
            skill_result = await self.db.execute(
                select(Skill).where(Skill.id == skill_id, Skill.status == 'active')
            )
            skill = skill_result.scalar_one_or_none()
            if skill and skill.latest_package_path:
                try:
                    await self.copaw.upload_skill(workspace.copaw_agent_id, skill.latest_package_path)
                except Exception:
                    pass

            binding = InstanceSkillBinding(
                workspace_id=workspace.id,
                skill_id=skill_id,
                installed_version=skill_snap.get("version", 1),
                relation_type='template_bundled',
                status='active',
            )
            self.db.add(binding)

        # 安装 MCPs
        mcps_config = config.get("mcps", [])
        for mcp_snap in mcps_config:
            mcp_id = mcp_snap.get("mcp_id")
            if not mcp_id:
                continue

            # 查找当前 MCP 配置
            mcp_result = await self.db.execute(
                select(Mcp).where(Mcp.id == mcp_id, Mcp.status == 'active')
            )
            mcp = mcp_result.scalar_one_or_none()
            if mcp and mcp.config:
                try:
                    raw_config = mcp.config
                    if "mcpServers" in mcp.config:
                        servers = mcp.config["mcpServers"]
                        if servers:
                            raw_config = next(iter(servers.values()))
                    client_config = dict(raw_config)
                    if "url" in client_config and "transport" not in client_config:
                        client_config["transport"] = "streamable_http"
                    elif client_config.get("transport") == "http":
                        client_config["transport"] = "streamable_http"
                    if "name" not in client_config:
                        client_config["name"] = mcp.name
                    if "enabled" not in client_config:
                        client_config["enabled"] = True
                    await self.copaw.create_mcp(workspace.copaw_agent_id, mcp.name, client_config)
                except Exception:
                    pass

            binding = InstanceMcpBinding(
                workspace_id=workspace.id,
                mcp_id=mcp_id,
                relation_type='template_bundled',
                config_snapshot=mcp.config if mcp else None,
                source_mcp_id=mcp_id,
                status='active',
            )
            self.db.add(binding)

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
            agent_cfg = await self.copaw.get_agent(workspace.copaw_agent_id)
            if isinstance(agent_cfg, dict):
                agent_cfg["name"] = data.name
                agent_cfg["description"] = data.description or ""
                await self.copaw.update_agent(workspace.copaw_agent_id, agent_cfg)
        except Exception:
            pass

        await self.db.commit()
        await self.db.refresh(workspace)
        return await self.get_workspace(workspace_id, user_id)
