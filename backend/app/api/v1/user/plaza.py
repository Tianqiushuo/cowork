from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.deps import get_current_user, Principal
from app.schemas.template import TemplateResponse, TemplateDetailResponse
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
    return await service.list_templates(principal.org_id, page, page_size, status='published')


@router.get("/templates/{template_id}", response_model=TemplateDetailResponse)
async def get_plaza_template(
    template_id: int,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """模板详情"""
    service = TemplateService(db)
    return await service.get_template(template_id, principal.org_id)
