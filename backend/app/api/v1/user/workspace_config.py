from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.database import get_db
from app.deps import get_current_user, Principal
from app.models import BusinessWorkspace
from app.core.exceptions import NotFoundException, ForbiddenException

router = APIRouter(prefix="/workspaces/{workspace_id}/config", tags=["user-workspace-config"])


def _deep_merge(base: dict, override: dict) -> dict:
    """Recursively merge override into base dict, modifying base in-place."""
    for key, value in override.items():
        if key in base and isinstance(base[key], dict) and isinstance(value, dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value
    return base


async def _get_workspace(workspace_id: int, principal: Principal, db: AsyncSession) -> BusinessWorkspace:
    """获取并验证工作区权限"""
    ws_result = await db.execute(
        select(BusinessWorkspace).where(
            BusinessWorkspace.id == workspace_id,
            BusinessWorkspace.user_id == principal.user_id
        )
    )
    ws = ws_result.scalar_one_or_none()
    if not ws:
        raise NotFoundException("工作区不存在")
    return ws


@router.get("")
async def get_config(
    workspace_id: int,
    request: Request,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """获取工作区配置"""
    ws = await _get_workspace(workspace_id, principal, db)
    if not ws.copaw_agent_id:
        return {}
    router_svc = request.app.state.agent_router
    worker = await router_svc.route(ws.copaw_agent_id, ws.copaw_instance_url)
    agent_config = await worker.client.get_agent_config(ws.copaw_agent_id)
    return agent_config.get("running", {})


@router.put("")
async def update_config(
    workspace_id: int,
    config: dict,
    request: Request,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """更新工作区配置"""
    ws = await _get_workspace(workspace_id, principal, db)
    if ws.type == 'template_direct':
        raise ForbiddenException(message="模板直用不允许编辑配置")
    router_svc = request.app.state.agent_router
    worker = await router_svc.route(ws.copaw_agent_id, ws.copaw_instance_url)
    # 先获取完整配置
    agent_config = await worker.client.get_agent_config(ws.copaw_agent_id)
    # 深度合并前端数据到现有 running config，避免丢失未暴露的字段
    existing_running = agent_config.get("running", {})
    _deep_merge(existing_running, config)
    agent_config["running"] = existing_running
    # 发送完整配置
    return await worker.client.update_agent_config(ws.copaw_agent_id, agent_config)
