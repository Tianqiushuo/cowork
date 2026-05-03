from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from datetime import datetime
from app.database import get_db
from app.deps import require_admin, Principal
from app.models import (
    TemplateReview,
    PlazaTemplate,
    TemplateVersion,
    Permission,
    BusinessWorkspace,
    User,
    SysDict,
    ai_app_layer_join_on,
    dict_display_name,
)
from app.schemas.review import ReviewResponse, ReviewDetailResponse, ReviewApproveRequest, ReviewRejectRequest
from app.schemas.common import PaginatedData
from app.core.exceptions import NotFoundException
from app.services.display_tags_mapping import map_display_tags_name_by_id
from app.services.hrm_sys_dept_service import HrmSysDeptService
from sqlalchemy import func

router = APIRouter(prefix="/reviews", tags=["admin-reviews"])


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
    ids = [int(uid) for uid in user_ids if str(uid).strip().isdigit()]
    if not ids:
        return []
    result = await db.execute(select(User.name).where(User.id.in_(ids)))
    return [row[0] for row in result.all() if row[0]]


@router.get("", response_model=PaginatedData[ReviewResponse])
async def list_reviews(page: int = 1, page_size: int = 20, status: str = None,
                       principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    base_where = [TemplateReview.org_id == principal.org_id]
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
    if not rows:
        return PaginatedData(items=[], total=total or 0, page=page, page_size=page_size)

    workspace_ids = {r[0].source_workspace_id for r in rows}
    submitter_ids = {r[0].submitter_id for r in rows}
    ws_result = await db.execute(
        select(BusinessWorkspace.id, BusinessWorkspace.name).where(BusinessWorkspace.id.in_(workspace_ids))
    )
    workspace_names = {row[0]: row[1] for row in ws_result.all()}
    user_result = await db.execute(select(User.id, User.name).where(User.id.in_(submitter_ids)))
    submitter_names = {row[0]: row[1] for row in user_result.all()}

    revs = [r[0] for r in rows]
    tag_names_by_id = await map_display_tags_name_by_id(db, revs)

    items = [
        ReviewResponse.model_validate(rev).model_copy(
            update={
                "workspace_name": workspace_names.get(rev.source_workspace_id),
                "submitter_name": submitter_names.get(rev.submitter_id),
                "display_category_name": dict_display_name(dname),
                "display_tags_name": tag_names_by_id.get(int(rev.id), []),
            }
        )
        for rev, dname in rows
    ]
    return PaginatedData(items=items, total=total or 0, page=page, page_size=page_size)


@router.get("/{review_id}", response_model=ReviewDetailResponse)
async def get_review(review_id: int, principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(TemplateReview, SysDict.name)
        .outerjoin(
            SysDict,
            ai_app_layer_join_on(TemplateReview.display_category),
        )
        .where(TemplateReview.id == review_id)
    )
    row = result.one_or_none()
    if not row:
        raise NotFoundException("审核记录不存在")
    review, dname = row[0], row[1]

    # 获取提交者和工作区信息
    user_result = await db.execute(select(User).where(User.id == review.submitter_id))
    submitter = user_result.scalar_one_or_none()

    ws_result = await db.execute(select(BusinessWorkspace).where(BusinessWorkspace.id == review.source_workspace_id))
    workspace = ws_result.scalar_one_or_none()

    tag_names_by_id = await map_display_tags_name_by_id(db, [review])
    suggested_scope_names = await _resolve_suggested_scope_names(
        db, review.suggested_scope_type, review.suggested_scope_ids
    )
    suggested_user_names = await _resolve_suggested_user_names(db, review.suggested_user_ids)

    payload = ReviewResponse.model_validate(review).model_dump()
    payload.update({
        "submitter_name": submitter.name if submitter else None,
        "workspace_name": workspace.name if workspace else None,
        "name": review.name,
        "description": review.description,
        "display_category": review.display_category,
        "display_category_name": dict_display_name(dname),
        "display_tags": review.display_tags,
        "display_tags_name": tag_names_by_id.get(int(review.id), []),
        "display_icon_url": review.display_icon_url,
        "display_order": review.display_order,
        "display_link": review.display_link,
        "welcome_content": review.welcome_content,
        "example_questions": review.example_questions,
        "config_snapshot": review.config_snapshot,
        "skill_snapshots": review.skill_snapshots,
        "mcp_snapshots": review.mcp_snapshots,
        "suggested_scope_type": review.suggested_scope_type,
        "suggested_scope_ids": review.suggested_scope_ids,
        "suggested_user_ids": review.suggested_user_ids,
        "suggested_scope_names": suggested_scope_names,
        "suggested_user_names": suggested_user_names,
    })
    return ReviewDetailResponse(**payload)


@router.post("/{review_id}/approve")
async def approve_review(review_id: int, body: ReviewApproveRequest,
                         principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(TemplateReview).where(TemplateReview.id == review_id))
    review = result.scalar_one_or_none()
    if not review:
        raise NotFoundException("审核记录不存在")

    # 获取源工作区信息
    ws_result = await db.execute(select(BusinessWorkspace).where(BusinessWorkspace.id == review.source_workspace_id))
    workspace = ws_result.scalar_one_or_none()

    # 获取提交用户信息（用于显示"来自XX分享"）
    user_result = await db.execute(select(User).where(User.id == review.submitter_id))
    submitter = user_result.scalar_one_or_none()

    # 创建模板
    template_name = review.name or review.config_snapshot.get('workspace_name') or (workspace.name if workspace else f"模板 #{review.id}")
    template_desc = review.description or review.config_snapshot.get('workspace_description') or (workspace.description if workspace else "")

    # 在描述中添加来源信息
    if submitter:
        template_desc = f"来自 {submitter.name} 分享\n\n{template_desc}" if template_desc else f"来自 {submitter.name} 分享"

    template = PlazaTemplate(
        org_id=review.org_id,
        name=template_name,
        description=template_desc,
        display_category=review.display_category,
        display_tags=review.display_tags,
        display_icon_url=review.display_icon_url,
        display_order=review.display_order,
        display_link=review.display_link,
        welcome_content=review.welcome_content,
        example_questions=review.example_questions,
        creator_id=review.submitter_id,
        creator_type='user',
        status='published',
        usage_mode='both',
        current_version=1,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow()
    )
    db.add(template)
    await db.flush()

    # 创建版本
    version = TemplateVersion(
        template_id=template.id,
        version=1,
        config_snapshot=review.config_snapshot,
        published_at=datetime.utcnow(),
        publisher_id=principal.user_id
    )
    db.add(version)

    # 创建权限
    if review.suggested_scope_type == 'all':
        perm = Permission(
            org_id=review.org_id,
            asset_type='template',
            asset_id=template.id,
            grantee_type='all',
            grantee_id='__ALL__',
            created_at=datetime.utcnow()
        )
        db.add(perm)
    else:
        if review.suggested_scope_ids:
            for dept_id in review.suggested_scope_ids:
                perm = Permission(
                    org_id=review.org_id,
                    asset_type='template',
                    asset_id=template.id,
                    grantee_type='department',
                    grantee_id=str(dept_id),
                    created_at=datetime.utcnow()
                )
                db.add(perm)
        if review.suggested_user_ids:
            for user_id in review.suggested_user_ids:
                perm = Permission(
                    org_id=review.org_id,
                    asset_type='template',
                    asset_id=template.id,
                    grantee_type='user',
                    grantee_id=str(user_id),
                    created_at=datetime.utcnow()
                )
                db.add(perm)

    # 更新审核记录
    review.status = 'approved'
    review.reviewer_id = principal.user_id
    review.review_comment = body.comment
    review.reviewed_at = datetime.utcnow()
    review.result_template_id = template.id

    await db.commit()
    return {"message": "已通过", "template_id": template.id}


@router.post("/{review_id}/reject")
async def reject_review(review_id: int, body: ReviewRejectRequest,
                        principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(TemplateReview).where(TemplateReview.id == review_id))
    review = result.scalar_one_or_none()
    if not review:
        raise NotFoundException("审核记录不存在")
    review.status = 'rejected'
    review.reviewer_id = principal.user_id
    review.review_comment = body.comment
    review.reviewed_at = datetime.utcnow()
    await db.commit()
    return {"message": "已拒绝"}
