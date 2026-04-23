from fastapi import APIRouter, Depends, Request, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from datetime import datetime
from app.database import get_db
from app.deps import get_current_user, Principal
from app.models import BusinessWorkspace, InstanceSkillBinding, Skill, SkillVersion
from app.core.exceptions import NotFoundException, ForbiddenException, CoPawSyncException

router = APIRouter(tags=["user-workspace-skills"])


async def _get_workspace(db, workspace_id, user_id):
    result = await db.execute(
        select(BusinessWorkspace).where(BusinessWorkspace.id == workspace_id, BusinessWorkspace.user_id == user_id)
    )
    ws = result.scalar_one_or_none()
    if not ws:
        raise NotFoundException("工作区不存在")
    return ws


@router.get("/workspaces/{workspace_id}/skills")
async def list_installed_skills(workspace_id: int, principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await _get_workspace(db, workspace_id, principal.user_id)
    result = await db.execute(
        select(InstanceSkillBinding, Skill).join(Skill, InstanceSkillBinding.skill_id == Skill.id)
        .where(InstanceSkillBinding.workspace_id == workspace_id, InstanceSkillBinding.status == 'active')
    )
    items = []
    for binding, skill in result.all():
        # Check for updates
        has_update = skill.current_version > binding.installed_version
        items.append({
            "id": binding.id, "skill_id": binding.skill_id,
            "skill_name": skill.name, "skill_description": skill.description,
            "installed_version": binding.installed_version,
            "latest_version": skill.current_version,
            "has_update": has_update,
            "relation_type": binding.relation_type,
            "status": binding.status,
        })
    return items


@router.get("/workspaces/{workspace_id}/skills/market")
async def skill_market(workspace_id: int, principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await _get_workspace(db, workspace_id, principal.user_id)
    skills_result = await db.execute(
        select(Skill).where(Skill.owner_type == 'global', Skill.status == 'active')
    )
    skills = skills_result.scalars().all()
    installed_result = await db.execute(
        select(InstanceSkillBinding).where(InstanceSkillBinding.workspace_id == workspace_id, InstanceSkillBinding.status == 'active')
    )
    bindings = {b.skill_id: b for b in installed_result.scalars().all()}

    items = []
    for s in skills:
        binding = bindings.get(s.id)
        ver_result = await db.execute(
            select(SkillVersion).where(SkillVersion.skill_id == s.id).order_by(SkillVersion.version.desc()).limit(3)
        )
        recent_versions = ver_result.scalars().all()
        changelogs = [{"version": v.version, "changelog": v.changelog, "published_at": v.published_at.isoformat()} for v in recent_versions]

        items.append({
            "skill_id": s.id, "name": s.name, "description": s.description,
            "latest_version": s.current_version,
            "installed": s.id in bindings,
            "installed_version": binding.installed_version if binding else None,
            "has_update": binding.installed_version < s.current_version if binding else False,
            "update_changelogs": changelogs,
        })
    return items


@router.post("/workspaces/{workspace_id}/skills/install")
async def install_skill(workspace_id: int, body: dict, request: Request,
                        principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    ws = await _get_workspace(db, workspace_id, principal.user_id)
    skill_id = body.get("skill_id")
    skill_result = await db.execute(select(Skill).where(Skill.id == skill_id))
    skill = skill_result.scalar_one_or_none()
    if not skill:
        raise NotFoundException("Skill 不存在")

    # 防重：已安装则幂等返回
    existing_binding = await db.execute(
        select(InstanceSkillBinding).where(
            InstanceSkillBinding.workspace_id == workspace_id,
            InstanceSkillBinding.skill_id == skill_id,
            InstanceSkillBinding.status == 'active',
        )
    )
    if existing_binding.scalar_one_or_none():
        return {"message": "安装成功"}

    # Upload to CoPaw
    router_svc = request.app.state.agent_router
    worker = await router_svc.route(ws.copaw_agent_id, ws.copaw_instance_url)
    if skill.latest_package_path:
        try:
            await worker.client.upload_skill(ws.copaw_agent_id, skill.latest_package_path)
        except Exception as e:
            raise CoPawSyncException(f"上传 Skill 到 CoPaw 失败: {str(e)}")

    # Create binding
    binding = InstanceSkillBinding(
        workspace_id=workspace_id, skill_id=skill_id,
        relation_type='user_installed', installed_version=skill.current_version,
        status='active', created_at=datetime.utcnow(), updated_at=datetime.utcnow()
    )
    db.add(binding)
    await db.commit()

    # 并发防重：保留最早的 binding，删除后创建的
    dup_result = await db.execute(
        select(InstanceSkillBinding).where(
            InstanceSkillBinding.workspace_id == workspace_id,
            InstanceSkillBinding.skill_id == skill_id,
            InstanceSkillBinding.status == 'active',
        ).order_by(InstanceSkillBinding.id)
    )
    duplicates = list(dup_result.scalars().all())
    if len(duplicates) > 1:
        for dup in duplicates[1:]:
            dup.status = 'deleted'
        await db.commit()

    # 清除缓存 agent，确保下次查询使用新 skill
    await worker.client.invalidate_agent_cache(ws.copaw_agent_id)
    return {"message": "安装成功"}


@router.post("/workspaces/{workspace_id}/skills/upgrade/{binding_id}")
async def upgrade_skill(workspace_id: int, binding_id: int, request: Request,
                        principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    ws = await _get_workspace(db, workspace_id, principal.user_id)
    binding_result = await db.execute(select(InstanceSkillBinding).where(InstanceSkillBinding.id == binding_id))
    binding = binding_result.scalar_one_or_none()
    if not binding:
        raise NotFoundException("绑定不存在")

    skill_result = await db.execute(select(Skill).where(Skill.id == binding.skill_id))
    skill = skill_result.scalar_one_or_none()
    if not skill:
        raise NotFoundException("Skill 不存在")

    if skill.creator_id != principal.user_id and principal.role != "admin":
        raise ForbiddenException("无权升级此 Skill")

    router_svc = request.app.state.agent_router
    worker = await router_svc.route(ws.copaw_agent_id, ws.copaw_instance_url)
    agent_id = ws.copaw_agent_id

    # 完整 CoPaw 协议: disable → delete → upload → enable
    try:
        await worker.client.disable_skill(agent_id, skill.name)
    except Exception:
        pass  # Skill 可能不存在
    try:
        await worker.client.delete_skill(agent_id, skill.name)
    except Exception:
        pass

    if skill.latest_package_path:
        await worker.client.upload_skill(agent_id, skill.latest_package_path)
        await worker.client.enable_skill(agent_id, skill.name)

    binding.installed_version = skill.current_version
    binding.updated_at = datetime.utcnow()
    await db.commit()
    # 清除缓存 agent，确保下次查询使用新 skill
    await worker.client.invalidate_agent_cache(agent_id)
    return {"message": "升级成功"}


@router.delete("/workspaces/{workspace_id}/skills/{binding_id}")
async def uninstall_skill(workspace_id: int, binding_id: int, request: Request,
                          principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    ws = await _get_workspace(db, workspace_id, principal.user_id)
    binding_result = await db.execute(select(InstanceSkillBinding).where(InstanceSkillBinding.id == binding_id))
    binding = binding_result.scalar_one_or_none()
    if not binding:
        raise NotFoundException("绑定不存在")

    skill_result = await db.execute(select(Skill).where(Skill.id == binding.skill_id))
    skill = skill_result.scalar_one_or_none()

    router_svc = request.app.state.agent_router
    worker = await router_svc.route(ws.copaw_agent_id, ws.copaw_instance_url)
    if skill:
        try:
            await worker.client.disable_skill(ws.copaw_agent_id, skill.name)
            await worker.client.delete_skill(ws.copaw_agent_id, skill.name)
        except Exception:
            pass

    binding.status = 'deleted'
    binding.updated_at = datetime.utcnow()
    await db.commit()
    # 清除缓存 agent，确保下次查询不使用已删除 skill
    await worker.client.invalidate_agent_cache(ws.copaw_agent_id)
    return {"message": "卸载成功"}


@router.get("/workspaces/{workspace_id}/skills/{binding_id}/changelog")
async def skill_changelog(workspace_id: int, binding_id: int,
                          principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await _get_workspace(db, workspace_id, principal.user_id)
    binding_result = await db.execute(select(InstanceSkillBinding).where(InstanceSkillBinding.id == binding_id))
    binding = binding_result.scalar_one_or_none()
    if not binding:
        raise NotFoundException("绑定不存在")

    result = await db.execute(
        select(SkillVersion)
        .where(SkillVersion.skill_id == binding.skill_id, SkillVersion.version > binding.installed_version)
        .order_by(SkillVersion.version.desc())
    )
    versions = result.scalars().all()
    return [{"version": v.version, "changelog": v.changelog, "published_at": v.published_at.isoformat()} for v in versions]


@router.post("/workspaces/{workspace_id}/skills/upload")
async def upload_skill_to_workspace(
    workspace_id: int,
    file: UploadFile,
    request: Request,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """上传 ZIP 创建用户 Skill 并安装到工作区"""
    from app.services.skill_service import SkillService

    ws = await _get_workspace(db, workspace_id, principal.user_id)

    # 创建用户 Skill
    skill_svc = SkillService(db)
    skill = await skill_svc.create_from_zip(principal.org_id, principal.user_id, 'user', file)

    # 上传到 CoPaw
    router_svc = request.app.state.agent_router
    worker = await router_svc.route(ws.copaw_agent_id, ws.copaw_instance_url)
    if skill.latest_package_path:
        await worker.client.upload_skill(ws.copaw_agent_id, skill.latest_package_path)
        await worker.client.enable_skill(ws.copaw_agent_id, skill.name)

    # 创建绑定
    binding = InstanceSkillBinding(
        workspace_id=workspace_id, skill_id=skill.id,
        relation_type='user_created', installed_version=skill.current_version,
        status='active', created_at=datetime.utcnow(), updated_at=datetime.utcnow()
    )
    db.add(binding)
    await db.commit()
    # 清除缓存 agent，确保下次查询使用新 skill
    await worker.client.invalidate_agent_cache(ws.copaw_agent_id)

    return {"message": "上传成功", "skill": skill}
