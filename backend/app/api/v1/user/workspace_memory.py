from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.database import get_db
from app.deps import get_current_user, Principal
from app.models import BusinessWorkspace
from app.core.exceptions import NotFoundException, ForbiddenException

router = APIRouter(prefix="/workspaces/{workspace_id}/memory", tags=["user-workspace-memory"])


@router.get("/{md_name}")
async def read_memory(workspace_id: int, md_name: str, request: Request,
                      principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    router_svc = request.app.state.agent_router
    ws_result = await db.execute(select(BusinessWorkspace).where(BusinessWorkspace.id == workspace_id, BusinessWorkspace.user_id == principal.user_id))
    ws = ws_result.scalar_one_or_none()
    if not ws:
        raise NotFoundException("工作区不存在")
    if ws.type == 'template_direct':
        raise ForbiddenException(message="模板直用不允许编辑记忆")
    worker = await router_svc.route(ws.copaw_agent_id, ws.copaw_instance_url)
    return await worker.client.get_memory_file(ws.copaw_agent_id, md_name)


@router.put("/{md_name}")
async def write_memory(workspace_id: int, md_name: str, body: dict, request: Request,
                       principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    router_svc = request.app.state.agent_router
    ws_result = await db.execute(select(BusinessWorkspace).where(BusinessWorkspace.id == workspace_id, BusinessWorkspace.user_id == principal.user_id))
    ws = ws_result.scalar_one_or_none()
    if not ws:
        raise NotFoundException("工作区不存在")
    if ws.type == 'template_direct':
        raise ForbiddenException(message="模板直用不允许编辑记忆")
    worker = await router_svc.route(ws.copaw_agent_id, ws.copaw_instance_url)
    return await worker.client.put_memory_file(ws.copaw_agent_id, md_name, body.get("content", ""))
