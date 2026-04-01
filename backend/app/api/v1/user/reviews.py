from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_, and_
from datetime import datetime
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
from sqlalchemy import func

router = APIRouter(prefix="/reviews", tags=["user-reviews"])


@router.post("/submit")
async def submit_review(
    data: SubmitReviewRequest,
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

    # 3. 构建 config_snapshot（简化版，后续可扩展）
    config_snapshot = {
        "workspace_name": workspace.name,
        "workspace_description": workspace.description,
        "copaw_agent_id": workspace.copaw_agent_id
    }

    # 4. 构建 skill_snapshots
    skill_result = await db.execute(
        select(InstanceSkillBinding).where(InstanceSkillBinding.workspace_id == data.workspace_id)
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
        select(InstanceMcpBinding).where(InstanceMcpBinding.workspace_id == data.workspace_id)
    )
    mcp_snapshots = [
        {
            "mcp_id": b.mcp_id,
            "relation_type": b.relation_type
        }
        for b in mcp_result.scalars().all()
    ]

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

    items = [
        UserReviewResponse.model_validate(rev).model_copy(
            update={
                "workspace_name": workspace_names.get(rev.source_workspace_id),
                "display_category_name": dict_display_name(dname),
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

    return UserReviewDetailResponse.model_validate(review).model_copy(
        update={
            "workspace_name": workspace_name,
            "display_category_name": dict_display_name(dname),
        }
    )
