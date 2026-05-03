from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_, and_
from datetime import datetime
from pathlib import Path
from app.database import get_db
from app.deps import get_current_user, Principal
from app.models import (
    TemplateReview,
    BusinessWorkspace,
    UserCapability,
    InstanceSkillBinding,
    InstanceMcpBinding,
    SysDict,
    ai_app_layer_join_on,
    dict_display_name,
)
from app.schemas.review import SubmitReviewRequest, UserReviewResponse, UserReviewDetailResponse
from app.schemas.common import PaginatedData
from app.core.exceptions import NotFoundException, ForbiddenException
from app.services.display_tags_mapping import map_display_tags_name_by_id
from app.services.hrm_sys_dept_service import HrmSysDeptService
from sqlalchemy import func

router = APIRouter(prefix="/reviews", tags=["user-reviews"])


async def _resolve_suggested_scope_names(
    db: AsyncSession,
    suggested_scope_type: str | None,
    suggested_scope_ids,
) -> list[str]:
    if suggested_scope_type != "department" or not suggested_scope_ids:
        return []
    rows = await HrmSysDeptService(db).get_dept_infos_by_ids(list(suggested_scope_ids))
    return [str(r.get("name") or "").strip() for r in rows if str(r.get("name") or "").strip()]


async def _resolve_suggested_user_names(db: AsyncSession, user_ids) -> list[str]:
    if not user_ids:
        return []
    from app.models import User
    ids = [int(uid) for uid in user_ids if str(uid).strip().isdigit()]
    if not ids:
        return []
    result = await db.execute(select(User.name).where(User.id.in_(ids)))
    return [row[0] for row in result.all() if row[0]]


@router.post("/submit")
async def submit_review(
    data: SubmitReviewRequest,
    request: Request,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """用户提交工作区审核"""
    # 1. 检查能力（如果存在明确禁用记录才拒绝，否则默认允许）
    capability_result = await db.execute(
        select(UserCapability).where(
            UserCapability.org_id == principal.org_id,
            UserCapability.capability == 'submit_for_review',
            UserCapability.enabled == False,
            or_(
                and_(UserCapability.target_type == 'role', UserCapability.target_id == principal.role),
                and_(UserCapability.target_type == 'user', UserCapability.target_id == str(principal.user_id))
            )
        )
    )
    if capability_result.scalar_one_or_none():
        raise ForbiddenException(message="您没有提交审核的权限")

    # 2. 验证 workspace
    ws_result = await db.execute(
        select(BusinessWorkspace).where(
            BusinessWorkspace.id == data.workspace_id,
            BusinessWorkspace.user_id == principal.user_id,
            BusinessWorkspace.org_id == principal.org_id
        )
    )
    workspace = ws_result.scalar_one_or_none()
    if not workspace:
        raise NotFoundException("工作区不存在")

    if workspace.type != 'personal_instance':
        raise ForbiddenException(message="只能分享个人实例类型的工作区")

    # 3. 构建 config_snapshot（完整快照）
    workspace_dir = Path(f"/data/workspaces/{workspace.org_id}/{workspace.id}")

    config_snapshot = {
        "workspace_name": workspace.name,
        "workspace_description": workspace.description,
        "copaw_agent_id": workspace.copaw_agent_id
    }

    # 3.1 读取 6 个 MD 文件
    for filename, key in [
        ("PROFILE.md", "profile_md"),
        ("SOUL.md", "soul_md"),
        ("AGENTS.md", "agents_md"),
        ("BOOTSTRAP.md", "bootstrap_md"),
        ("HEARTBEAT.md", "heartbeat_md"),
        ("MEMORY.md", "memory_md"),
    ]:
        file_path = workspace_dir / filename
        if file_path.exists():
            config_snapshot[key] = file_path.read_text(encoding="utf-8")

    # 3.2 读取 Agent 完整配置
    router_svc = request.app.state.agent_router
    worker = await router_svc.route(workspace.copaw_agent_id, workspace.copaw_instance_url)
    agent_config = await worker.client.get_agent(workspace.copaw_agent_id)

    config_snapshot["agent_running_config"] = agent_config.get("running", {})
    config_snapshot["agent_channels"] = agent_config.get("channels", {})
    config_snapshot["agent_mcp_clients"] = agent_config.get("mcp", {}).get("clients", {})
    config_snapshot["agent_tools"] = agent_config.get("tools", {})
    config_snapshot["system_prompt_files"] = agent_config.get("system_prompt_files", [])
    config_snapshot["llm_routing"] = agent_config.get("llm_routing", {})
    config_snapshot["heartbeat_config"] = agent_config.get("heartbeat", {})
    config_snapshot["active_model"] = agent_config.get("active_model", "")

    # 4. 构建 skill_snapshots
    skill_result = await db.execute(
        select(InstanceSkillBinding).where(
            InstanceSkillBinding.workspace_id == data.workspace_id,
            InstanceSkillBinding.status == "active",
        )
    )
    skill_snapshots = [
        {
            "skill_id": b.skill_id,
            "version": b.installed_version,
            "relation_type": b.relation_type
        }
        for b in skill_result.scalars().all()
    ]

    # 5. 构建 mcp_snapshots
    mcp_result = await db.execute(
        select(InstanceMcpBinding).where(
            InstanceMcpBinding.workspace_id == data.workspace_id,
            InstanceMcpBinding.status == "active",
        )
    )
    mcp_snapshots = [
        {
            "mcp_id": b.mcp_id,
            "relation_type": b.relation_type
        }
        for b in mcp_result.scalars().all()
    ]

    # 5.5 将 skills/mcps 嵌入 config_snapshot（TemplateVersion 可直接复用）
    config_snapshot["skills"] = skill_snapshots
    config_snapshot["mcps"] = mcp_snapshots

    # 6. 创建审核记录
    review = TemplateReview(
        org_id=principal.org_id,
        submitter_id=principal.user_id,
        source_workspace_id=data.workspace_id,
        config_snapshot=config_snapshot,
        skill_snapshots=skill_snapshots,
        mcp_snapshots=mcp_snapshots,
        suggested_scope_type=data.suggested_scope_type,
        suggested_scope_ids=data.suggested_scope_ids,
        suggested_user_ids=data.suggested_user_ids,
        name=data.name,
        description=data.description,
        display_category=data.display_category,
        display_tags=data.display_tags,
        display_icon_url=data.display_icon_url,
        display_order=data.display_order,
        display_link=data.display_link,
        welcome_content=data.welcome_content,
        example_questions=data.example_questions,
        status='pending',
        created_at=datetime.utcnow()
    )
    db.add(review)
    await db.commit()

    return {"message": "提交成功，等待管理员审核"}


@router.get("", response_model=PaginatedData[UserReviewResponse])
async def list_my_reviews(
    page: int = 1,
    page_size: int = 20,
    status: str = None,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """查询当前用户的审核记录"""
    base_where = [
        TemplateReview.org_id == principal.org_id,
        TemplateReview.submitter_id == principal.user_id,
    ]
    if status:
        base_where.append(TemplateReview.status == status)

    total = await db.scalar(
        select(func.count()).select_from(TemplateReview).where(*base_where)
    )

    list_q = (
        select(TemplateReview, SysDict.name)
        .outerjoin(
            SysDict,
            ai_app_layer_join_on(TemplateReview.display_category),
        )
        .where(*base_where)
        .order_by(TemplateReview.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.execute(list_q)).all()

    if rows:
        workspace_ids = [r[0].source_workspace_id for r in rows]
        ws_result = await db.execute(
            select(BusinessWorkspace.id, BusinessWorkspace.name).where(
                BusinessWorkspace.id.in_(workspace_ids)
            )
        )
        workspace_names = {row[0]: row[1] for row in ws_result.all()}
    else:
        workspace_names = {}

    revs = [r[0] for r in rows]
    tag_names_by_id = await map_display_tags_name_by_id(db, revs)

    items = [
        UserReviewResponse.model_validate(rev).model_copy(
            update={
                "workspace_name": workspace_names.get(rev.source_workspace_id),
                "display_category_name": dict_display_name(dname),
                "display_tags_name": tag_names_by_id.get(int(rev.id), []),
            }
        )
        for rev, dname in rows
    ]

    return PaginatedData(items=items, total=total or 0, page=page, page_size=page_size)


@router.get("/{review_id}", response_model=UserReviewDetailResponse)
async def get_my_review_detail(
    review_id: int,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """当前用户单条审核详情（含提交时的完整快照）"""
    result = await db.execute(
        select(TemplateReview, SysDict.name)
        .outerjoin(
            SysDict,
            ai_app_layer_join_on(TemplateReview.display_category),
        )
        .where(
            TemplateReview.id == review_id,
            TemplateReview.org_id == principal.org_id,
            TemplateReview.submitter_id == principal.user_id,
        )
    )
    row = result.one_or_none()
    if not row:
        raise NotFoundException("审核记录不存在")
    review, dname = row[0], row[1]

    ws_result = await db.execute(
        select(BusinessWorkspace.name).where(BusinessWorkspace.id == review.source_workspace_id)
    )
    workspace_name = ws_result.scalar_one_or_none()

    tag_names_by_id = await map_display_tags_name_by_id(db, [review])
    suggested_scope_names = await _resolve_suggested_scope_names(
        db, review.suggested_scope_type, review.suggested_scope_ids
    )
    suggested_user_names = await _resolve_suggested_user_names(db, review.suggested_user_ids)

    return UserReviewDetailResponse.model_validate(review).model_copy(
        update={
            "workspace_name": workspace_name,
            "display_category_name": dict_display_name(dname),
            "display_tags_name": tag_names_by_id.get(int(review.id), []),
            "suggested_scope_names": suggested_scope_names,
            "suggested_user_names": suggested_user_names,
        }
    )
