import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Path, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import Optional

from app.database import get_db
from app.deps import get_current_user, Principal
from app.models.workspace import BusinessWorkspace

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/workspaces", tags=["workspace-channels"])

_NON_ADMIN_IM_CHANNELS = frozenset({"console", "wecom"})


class WecomChannelConfig(BaseModel):
    bot_id: Optional[str] = None
    secret: Optional[str] = None
    enabled: Optional[bool] = None
    filter_tool_messages: Optional[bool] = None
    filter_thinking: Optional[bool] = None


def _filter_channel_payload(data: dict, principal: Principal) -> dict:
    if principal.role == "admin" or not isinstance(data, dict):
        return data
    return {k: v for k, v in data.items() if k in _NON_ADMIN_IM_CHANNELS}


def _filter_channel_types(types: list, principal: Principal) -> list:
    if principal.role == "admin" or not isinstance(types, list):
        return types
    return [t for t in types if t in _NON_ADMIN_IM_CHANNELS]


def _require_channel_for_role(channel_name: str, principal: Principal) -> None:
    if principal.role == "admin":
        return
    if channel_name not in _NON_ADMIN_IM_CHANNELS:
        raise HTTPException(
            status_code=403,
            detail="仅管理员可配置该 IM 渠道",
        )


async def verify_workspace_owner(
    workspace_id: int,
    user_id: int,
    db: AsyncSession
) -> BusinessWorkspace:
    result = await db.execute(
        select(BusinessWorkspace).where(
            BusinessWorkspace.id == workspace_id,
            BusinessWorkspace.user_id == user_id,
            BusinessWorkspace.status == "active"
        )
    )
    workspace = result.scalar_one_or_none()
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace 不存在或无权访问")
    return workspace


def _build_wecom_response(workspace: BusinessWorkspace) -> dict:
    """从平台 DB 构建企微频道配置响应。"""
    return {
        "isBuiltin": True,
        "enabled": workspace.wecom_enabled,
        "bot_id": workspace.wecom_bot_id or "",
        "has_secret": bool(workspace.wecom_secret_encrypted),
        "filter_tool_messages": workspace.wecom_filter_tool_messages,
        "filter_thinking": workspace.wecom_filter_thinking,
    }


@router.get("/{workspace_id}/channels")
async def get_channels(
    workspace_id: int = Path(...),
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    """获取 workspace 的所有渠道配置。wecom 从平台 DB 读取，其他从 CoPaw 读取。"""
    workspace = await verify_workspace_owner(workspace_id, principal.user_id, db)
    if not workspace.copaw_agent_id:
        return {}
    router_svc = request.app.state.agent_router
    worker = await router_svc.route(
        workspace.copaw_agent_id, workspace.copaw_instance_url,
    )
    raw = await worker.client.get_agent_channels(workspace.copaw_agent_id)
    if not isinstance(raw, dict):
        raw = {}
    raw["wecom"] = _build_wecom_response(workspace)
    return _filter_channel_payload(raw, principal)


@router.get("/{workspace_id}/channels/types")
async def get_channel_types(
    workspace_id: int = Path(...),
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    workspace = await verify_workspace_owner(workspace_id, principal.user_id, db)
    if not workspace.copaw_agent_id:
        return []
    router_svc = request.app.state.agent_router
    worker = await router_svc.route(
        workspace.copaw_agent_id, workspace.copaw_instance_url,
    )
    raw = await worker.client.get_channel_types(workspace.copaw_agent_id)
    if isinstance(raw, list) and "wecom" not in raw:
        raw.append("wecom")
    return _filter_channel_types(raw, principal)


@router.get("/{workspace_id}/channels/{channel_name}")
async def get_channel(
    workspace_id: int = Path(...),
    channel_name: str = Path(...),
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    workspace = await verify_workspace_owner(workspace_id, principal.user_id, db)
    _require_channel_for_role(channel_name, principal)

    if channel_name == "wecom":
        return _build_wecom_response(workspace)

    router_svc = request.app.state.agent_router
    worker = await router_svc.route(
        workspace.copaw_agent_id, workspace.copaw_instance_url,
    )
    return await worker.client.get_agent_channel(
        workspace.copaw_agent_id, channel_name,
    )


@router.put("/{workspace_id}/channels/{channel_name}")
async def update_channel(
    workspace_id: int = Path(...),
    channel_name: str = Path(...),
    config: dict = None,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    workspace = await verify_workspace_owner(workspace_id, principal.user_id, db)
    _require_channel_for_role(channel_name, principal)

    if channel_name == "wecom":
        return await _update_wecom_channel(workspace, config or {}, db, request)

    router_svc = request.app.state.agent_router
    worker = await router_svc.route(
        workspace.copaw_agent_id, workspace.copaw_instance_url,
    )
    return await worker.client.update_agent_channel(
        workspace.copaw_agent_id, channel_name, config,
    )


async def _update_wecom_channel(
    workspace: BusinessWorkspace,
    config: dict,
    db: AsyncSession,
    request: Request,
) -> dict:
    """企微频道配置写入平台 DB + 通知 gateway reload。"""
    from app.core.security import encrypt_aes

    if "bot_id" in config:
        workspace.wecom_bot_id = (config["bot_id"] or "").strip() or None
    if "secret" in config:
        secret = (config["secret"] or "").strip()
        if secret:
            workspace.wecom_secret_encrypted = encrypt_aes(secret)
    if "enabled" in config:
        workspace.wecom_enabled = bool(config["enabled"])
    if "filter_tool_messages" in config:
        workspace.wecom_filter_tool_messages = bool(config["filter_tool_messages"])
    if "filter_thinking" in config:
        workspace.wecom_filter_thinking = bool(config["filter_thinking"])

    await db.commit()
    await db.refresh(workspace)

    # 通知 wecom_gateway reload（fire-and-forget）
    await _notify_gateway_reload(request)

    return _build_wecom_response(workspace)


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


@router.get("/{workspace_id}/channels/weixin/qrcode")
async def get_weixin_qrcode(
    workspace_id: int = Path(...),
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    workspace = await verify_workspace_owner(workspace_id, principal.user_id, db)
    _require_channel_for_role("weixin", principal)
    router_svc = request.app.state.agent_router
    worker = await router_svc.route(
        workspace.copaw_agent_id, workspace.copaw_instance_url,
    )
    return await worker.client.get_weixin_qrcode(workspace.copaw_agent_id)


@router.get("/{workspace_id}/channels/weixin/qrcode/status")
async def get_weixin_qrcode_status(
    workspace_id: int = Path(...),
    qrcode: str = Query(...),
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    workspace = await verify_workspace_owner(workspace_id, principal.user_id, db)
    _require_channel_for_role("weixin", principal)
    router_svc = request.app.state.agent_router
    worker = await router_svc.route(
        workspace.copaw_agent_id, workspace.copaw_instance_url,
    )
    return await worker.client.get_weixin_qrcode_status(
        workspace.copaw_agent_id, qrcode,
    )
