from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.deps import require_admin, Principal
from app.schemas.template import TemplateCreateRequest, TemplateUpdateRequest, TemplateResponse, TemplateDetailResponse
from app.schemas.common import PaginatedData
from app.services.template_service import TemplateService

router = APIRouter(prefix="/templates", tags=["admin-templates"])


@router.post("", response_model=TemplateResponse)
async def create_template(
    request: TemplateCreateRequest,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    service = TemplateService(db)
    return await service.create_template(principal.org_id, principal.user_id, request)


@router.get("", response_model=PaginatedData[TemplateResponse])
async def list_templates(
    page: int = 1,
    page_size: int = 20,
    status: str = None,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    service = TemplateService(db)
    return await service.list_templates(principal.org_id, page, page_size, status)


@router.get("/{template_id}", response_model=TemplateDetailResponse)
async def get_template(
    template_id: int,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    service = TemplateService(db)
    return await service.get_template(template_id, principal.org_id)


@router.put("/{template_id}", response_model=TemplateResponse)
async def update_template(
    template_id: int,
    request: TemplateUpdateRequest,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    service = TemplateService(db)
    return await service.update_template(
        template_id, principal.org_id, request
    )


@router.delete("/{template_id}")
async def delete_template(
    template_id: int,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    service = TemplateService(db)
    await service.delete_template(template_id)
    return {"message": "ok"}


@router.post("/{template_id}/offline")
async def offline_template(
    template_id: int,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    service = TemplateService(db)
    await service.offline_template(template_id)
    return {"message": "ok"}
