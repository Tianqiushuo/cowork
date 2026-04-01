from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.deps import get_current_user, Principal
from app.schemas.template import (
    TemplateResponse,
    TemplateDetailResponse,
    TemplateEnterClickResponse,
)
from app.schemas.common import PaginatedData
from app.services.template_service import TemplateService

router = APIRouter(prefix="/plaza", tags=["user-plaza"])


@router.get("/templates", response_model=PaginatedData[TemplateResponse])
async def list_plaza_templates(
    page: int = 1,
    page_size: int = 20,
    category: str = None,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """广场模板列表"""
    service = TemplateService(db)
    return await service.list_templates(principal.org_id, page, page_size, status='published', user_id=principal.user_id)


@router.get("/template-cards", response_model=list[TemplateResponse])
async def list_plaza_templates_all(
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """广场模板列表（不分页）"""
    service = TemplateService(db)
    return await service.list_templates_all(principal.org_id, status='published', user_id=principal.user_id)


@router.get("/templates/{template_id:int}", response_model=TemplateDetailResponse)
async def get_plaza_template(
    template_id: int,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """模板详情"""
    service = TemplateService(db)
    return await service.get_template(template_id, principal.org_id)


@router.post(
    "/templates/{template_id:int}/enter-click",
    response_model=TemplateEnterClickResponse,
)
async def record_plaza_template_enter_click(
    template_id: int,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """记录从广场卡片进入（打开外链或直用进聊天成功后由前端调用）。"""
    service = TemplateService(db)
    total, users = await service.record_plaza_template_enter(
        principal.org_id, template_id, principal.user_id
    )
    return TemplateEnterClickResponse(enter_click_count=total, users_count=users)
