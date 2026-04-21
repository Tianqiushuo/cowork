import logging

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestException, NotFoundException
from app.database import get_db
from app.deps import require_admin, Principal
from app.models.template import PlazaTemplate
from app.schemas.template import (
    PlazaTemplateWecomResponse,
    PlazaTemplateWecomUpdateRequest,
    TemplateCreateRequest,
    TemplateDetailResponse,
    TemplateResponse,
    TemplateUpdateRequest,
)
from app.schemas.common import PaginatedData
from app.services.plaza_wecom_service import (
    decrypt_wecom_secret,
    encrypt_wecom_secret,
)
from app.services.template_service import TemplateService

logger = logging.getLogger(__name__)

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


@router.get(
    "/{template_id}/wecom",
    response_model=PlazaTemplateWecomResponse,
)
async def get_template_wecom(
    template_id: int,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    r = await db.execute(
        select(PlazaTemplate).where(
            PlazaTemplate.id == template_id,
            PlazaTemplate.org_id == principal.org_id,
        ),
    )
    tpl = r.scalar_one_or_none()
    if not tpl:
        raise NotFoundException("模板不存在")
    return PlazaTemplateWecomResponse(
        bot_id=tpl.wecom_bot_id,
        secret_configured=bool(tpl.wecom_secret_encrypted),
        gateway_copaw_agent_id=tpl.wecom_gateway_copaw_agent_id,  # 兼容前端，Phase 6 移除
        filter_tool_messages=bool(getattr(tpl, "wecom_filter_tool_messages", True)),
        filter_thinking=bool(getattr(tpl, "wecom_filter_thinking", True)),
    )


@router.put(
    "/{template_id}/wecom",
    response_model=PlazaTemplateWecomResponse,
)
async def put_template_wecom(
    template_id: int,
    body: PlazaTemplateWecomUpdateRequest,
    request: Request,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    r = await db.execute(
        select(PlazaTemplate).where(
            PlazaTemplate.id == template_id,
            PlazaTemplate.org_id == principal.org_id,
        ),
    )
    tpl = r.scalar_one_or_none()
    if not tpl:
        raise NotFoundException("模板不存在")

    bot_id = (body.bot_id or "").strip()
    if not bot_id:
        raise BadRequestException("bot_id 不能为空")

    secret_in = (body.secret or "").strip()
    if secret_in:
        secret_plain = secret_in
    else:
        secret_plain = decrypt_wecom_secret(tpl.wecom_secret_encrypted)
    if not secret_plain:
        raise BadRequestException("请填写企微 Secret（首次配置必填）")

    tpl.wecom_bot_id = bot_id
    tpl.wecom_secret_encrypted = encrypt_wecom_secret(secret_plain)
    tpl.wecom_filter_tool_messages = body.filter_tool_messages
    tpl.wecom_filter_thinking = body.filter_thinking

    await db.commit()
    await db.refresh(tpl)

    # 通知 wecom_gateway reload（fire-and-forget）
    await _notify_gateway_reload(request)

    return PlazaTemplateWecomResponse(
        bot_id=tpl.wecom_bot_id,
        secret_configured=bool(tpl.wecom_secret_encrypted),
        gateway_copaw_agent_id=tpl.wecom_gateway_copaw_agent_id,  # 兼容前端，Phase 6 移除
        filter_tool_messages=bool(tpl.wecom_filter_tool_messages),
        filter_thinking=bool(tpl.wecom_filter_thinking),
    )


async def _notify_gateway_reload(request: Request) -> None:
    """异步通知 wecom_gateway 重载配置，失败不阻塞主流程。"""
    try:
        import httpx
        from app.config import settings
        gateway_url = settings.WECOM_GATEWAY_URL.rstrip("/")
        async with httpx.AsyncClient(timeout=5) as client:
            await client.post(f"{gateway_url}/connections/reload")
    except Exception:
        logger.warning("通知 wecom_gateway reload 失败，配置将在下次 reload 时生效")
