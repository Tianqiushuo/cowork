from fastapi import APIRouter, Depends, HTTPException, Request, Path, Query
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.deps import get_current_user, Principal
from app.models.workspace import BusinessWorkspace
from sqlalchemy import select

router = APIRouter(prefix="/workspaces", tags=["workspace-channels"])

# 非管理员在 IM 配置中仅可查看/修改这些渠道（与前端一致）
_NON_ADMIN_IM_CHANNELS = frozenset({"console", "wecom"})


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
    """验证用户是 workspace 所有者"""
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


@router.get("/{workspace_id}/channels")
async def get_channels(
    workspace_id: int = Path(...),
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    """获取 workspace 的所有渠道配置"""
    workspace = await verify_workspace_owner(workspace_id, principal.user_id, db)
    if not workspace.copaw_agent_id:
        return {}
    router_svc = request.app.state.agent_router
    worker = await router_svc.route(workspace.copaw_agent_id, workspace.copaw_instance_url)
    raw = await worker.client.get_agent_channels(workspace.copaw_agent_id)
    return _filter_channel_payload(raw, principal)


@router.get("/{workspace_id}/channels/types")
async def get_channel_types(
    workspace_id: int = Path(...),
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    """获取可用渠道类型列表"""
    workspace = await verify_workspace_owner(workspace_id, principal.user_id, db)
    if not workspace.copaw_agent_id:
        return []
    router_svc = request.app.state.agent_router
    worker = await router_svc.route(workspace.copaw_agent_id, workspace.copaw_instance_url)
    raw = await worker.client.get_channel_types(workspace.copaw_agent_id)
    return _filter_channel_types(raw, principal)


@router.get("/{workspace_id}/channels/{channel_name}")
async def get_channel(
    workspace_id: int = Path(...),
    channel_name: str = Path(...),
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    """获取单个渠道配置"""
    workspace = await verify_workspace_owner(workspace_id, principal.user_id, db)
    _require_channel_for_role(channel_name, principal)
    router_svc = request.app.state.agent_router
    worker = await router_svc.route(workspace.copaw_agent_id, workspace.copaw_instance_url)
    return await worker.client.get_agent_channel(workspace.copaw_agent_id, channel_name)


@router.put("/{workspace_id}/channels/{channel_name}")
async def update_channel(
    workspace_id: int = Path(...),
    channel_name: str = Path(...),
    config: dict = None,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    """更新单个渠道配置"""
    workspace = await verify_workspace_owner(workspace_id, principal.user_id, db)
    _require_channel_for_role(channel_name, principal)
    router_svc = request.app.state.agent_router
    worker = await router_svc.route(workspace.copaw_agent_id, workspace.copaw_instance_url)
    return await worker.client.update_agent_channel(
        workspace.copaw_agent_id, channel_name, config
    )


@router.get("/{workspace_id}/channels/weixin/qrcode")
async def get_weixin_qrcode(
    workspace_id: int = Path(...),
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    """获取微信登录二维码"""
    workspace = await verify_workspace_owner(workspace_id, principal.user_id, db)
    _require_channel_for_role("weixin", principal)
    router_svc = request.app.state.agent_router
    worker = await router_svc.route(workspace.copaw_agent_id, workspace.copaw_instance_url)
    return await worker.client.get_weixin_qrcode(workspace.copaw_agent_id)


@router.get("/{workspace_id}/channels/weixin/qrcode/status")
async def get_weixin_qrcode_status(
    workspace_id: int = Path(...),
    qrcode: str = Query(...),
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    """查询微信扫码状态"""
    workspace = await verify_workspace_owner(workspace_id, principal.user_id, db)
    _require_channel_for_role("weixin", principal)
    router_svc = request.app.state.agent_router
    worker = await router_svc.route(workspace.copaw_agent_id, workspace.copaw_instance_url)
    return await worker.client.get_weixin_qrcode_status(workspace.copaw_agent_id, qrcode)


