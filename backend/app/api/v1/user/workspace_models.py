from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.database import get_db
from app.deps import get_current_user, Principal
from app.models import BusinessWorkspace, ModelEntry, ModelProvider
from app.schemas.model import ModelEntryResponse, ActiveModelRequest
from app.services.model_service import ModelService
from app.core.exceptions import NotFoundException, ForbiddenException

router = APIRouter(prefix="/workspaces/{workspace_id}/models", tags=["user-workspace-models"])


@router.get("", response_model=list[ModelEntryResponse])
async def list_available_models(workspace_id: int, principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """该 Workspace 可用的模型列表"""
    return await ModelService(db).list_all_active_entries(principal.org_id, principal)


@router.put("/active")
async def switch_active_model(workspace_id: int, data: ActiveModelRequest, request: Request,
                              principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """切换当前使用的模型"""
    router_svc = request.app.state.agent_router
    # 验证 workspace 归属
    ws_result = await db.execute(select(BusinessWorkspace).where(BusinessWorkspace.id == workspace_id, BusinessWorkspace.user_id == principal.user_id))
    ws = ws_result.scalar_one_or_none()
    if not ws:
        raise NotFoundException("工作区不存在")
    # 查找模型
    entry_result = await db.execute(select(ModelEntry).where(ModelEntry.id == data.model_entry_id))
    entry = entry_result.scalar_one_or_none()
    if not entry:
        raise NotFoundException("模型不存在")
    provider_result = await db.execute(select(ModelProvider).where(ModelProvider.id == entry.provider_id))
    provider = provider_result.scalar_one_or_none()
    if not provider or provider.org_id != principal.org_id:
        raise NotFoundException("模型不存在")
    if not await ModelService(db).can_activate_entry(principal.org_id, principal, entry.id):
        raise ForbiddenException(message="无权使用该模型", code=40304)
    # 更新平台
    ws.default_model_id = data.model_entry_id
    await db.commit()
    # 同步 CoPaw
    worker = await router_svc.route(ws.copaw_agent_id, ws.copaw_instance_url)
    await worker.client.set_active_model(ws.copaw_agent_id, provider.provider_key, entry.model_key)
    # 清除缓存 agent，确保下次查询使用新模型
    await worker.client.invalidate_agent_cache(ws.copaw_agent_id)
    return {"message": "ok", "model": entry.display_name}
