from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from datetime import datetime
from app.database import get_db
from app.deps import get_current_user, Principal
from app.models import BusinessWorkspace, InstanceMcpBinding, Mcp
from app.core.exceptions import NotFoundException, ForbiddenException

router = APIRouter(tags=["user-workspace-mcps"])


async def _get_workspace(db, workspace_id, user_id):
    result = await db.execute(
        select(BusinessWorkspace).where(BusinessWorkspace.id == workspace_id, BusinessWorkspace.user_id == user_id)
    )
    ws = result.scalar_one_or_none()
    if not ws:
        raise NotFoundException("工作区不存在")
    return ws


@router.get("/workspaces/{workspace_id}/mcps")
async def list_installed_mcps(workspace_id: int, principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await _get_workspace(db, workspace_id, principal.user_id)
    result = await db.execute(
        select(InstanceMcpBinding, Mcp).join(Mcp, InstanceMcpBinding.mcp_id == Mcp.id)
        .where(InstanceMcpBinding.workspace_id == workspace_id, InstanceMcpBinding.status == 'active')
    )
    return [{
        "id": binding.id, "mcp_id": binding.mcp_id,
        "mcp_name": mcp.name, "mcp_description": mcp.description,
        "relation_type": binding.relation_type, "status": binding.status,
    } for binding, mcp in result.all()]


@router.get("/workspaces/{workspace_id}/mcps/available")
async def list_available_mcps(workspace_id: int, principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await _get_workspace(db, workspace_id, principal.user_id)

    # 获取所有全局 MCP
    global_mcps = await db.execute(
        select(Mcp).where(Mcp.owner_type == 'global', Mcp.org_id == principal.org_id, Mcp.status == 'active')
    )

    # 获取已安装的 MCP ID
    installed = await db.execute(
        select(InstanceMcpBinding.mcp_id).where(
            InstanceMcpBinding.workspace_id == workspace_id,
            InstanceMcpBinding.status == 'active'
        )
    )
    installed_ids = {row[0] for row in installed.all()}

    # 过滤掉已安装的
    return [{"id": m.id, "name": m.name, "description": m.description}
            for m in global_mcps.scalars().all() if m.id not in installed_ids]


@router.post("/workspaces/{workspace_id}/mcps/install")
async def install_mcp(workspace_id: int, body: dict, request: Request,
                      principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    ws = await _get_workspace(db, workspace_id, principal.user_id)
    mcp_id = body.get("mcp_id")
    mcp_result = await db.execute(select(Mcp).where(Mcp.id == mcp_id))
    mcp = mcp_result.scalar_one_or_none()
    if not mcp:
        raise NotFoundException("MCP 不存在")
    router_svc = request.app.state.agent_router
    worker = await router_svc.route(ws.copaw_agent_id, ws.copaw_instance_url)
    if mcp.config:
        # 提取正确的 MCP 配置格式
        raw_config = mcp.config
        if "mcpServers" in mcp.config:
            servers = mcp.config["mcpServers"]
            if servers:
                raw_config = next(iter(servers.values()))

        # 创建新配置字典，确保不修改原始数据
        client_config = dict(raw_config)

        # 确保 transport 字段正确
        if "url" in client_config and "transport" not in client_config:
            client_config["transport"] = "streamable_http"
        elif client_config.get("transport") == "http":
            client_config["transport"] = "streamable_http"

        # 确保包含必需字段
        if "name" not in client_config:
            client_config["name"] = mcp.name
        if "enabled" not in client_config:
            client_config["enabled"] = True

        await worker.client.create_mcp(ws.copaw_agent_id, mcp.name, client_config)

    # 防重：已安装则幂等返回
    existing = await db.execute(
        select(InstanceMcpBinding).where(
            InstanceMcpBinding.workspace_id == workspace_id,
            InstanceMcpBinding.mcp_id == mcp_id,
            InstanceMcpBinding.status == 'active',
        )
    )
    if existing.scalar_one_or_none():
        return {"message": "安装成功"}

    binding = InstanceMcpBinding(
        workspace_id=workspace_id, mcp_id=mcp_id,
        relation_type='user_installed', config_snapshot=mcp.config,
        source_mcp_id=mcp_id, status='active',
        created_at=datetime.utcnow(), updated_at=datetime.utcnow()
    )
    db.add(binding)
    await db.commit()

    # 并发防重：保留最早的 binding，删除后创建的
    dup_result = await db.execute(
        select(InstanceMcpBinding).where(
            InstanceMcpBinding.workspace_id == workspace_id,
            InstanceMcpBinding.mcp_id == mcp_id,
            InstanceMcpBinding.status == 'active',
        ).order_by(InstanceMcpBinding.id)
    )
    duplicates = list(dup_result.scalars().all())
    if len(duplicates) > 1:
        for dup in duplicates[1:]:
            dup.status = 'deleted'
        await db.commit()

    # 清除缓存 agent，确保下次查询使用新 MCP
    await worker.client.invalidate_agent_cache(ws.copaw_agent_id)
    return {"message": "安装成功"}


@router.delete("/workspaces/{workspace_id}/mcps/{binding_id}")
async def uninstall_mcp(workspace_id: int, binding_id: int, request: Request,
                        principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    ws = await _get_workspace(db, workspace_id, principal.user_id)
    binding_result = await db.execute(select(InstanceMcpBinding).where(InstanceMcpBinding.id == binding_id))
    binding = binding_result.scalar_one_or_none()
    if not binding:
        raise NotFoundException("绑定不存在")

    mcp_result = await db.execute(select(Mcp).where(Mcp.id == binding.mcp_id))
    mcp = mcp_result.scalar_one_or_none()

    router_svc = request.app.state.agent_router
    worker = await router_svc.route(ws.copaw_agent_id, ws.copaw_instance_url)
    if mcp:
        try:
            await worker.client.delete_mcp(ws.copaw_agent_id, mcp.name)
        except Exception:
            pass

    binding.status = 'deleted'
    binding.updated_at = datetime.utcnow()
    await db.commit()
    # 清除缓存 agent，确保下次查询不使用已删除 MCP
    await worker.client.invalidate_agent_cache(ws.copaw_agent_id)
    return {"message": "卸载成功"}
