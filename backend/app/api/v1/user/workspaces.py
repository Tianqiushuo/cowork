from fastapi import APIRouter, Depends, Request, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.deps import get_current_user, Principal
from app.schemas.workspace import WorkspaceResponse, UseTemplateResponse, CreateWorkspaceRequest
from app.schemas.chat import SessionResponse
from app.services.workspace_service import WorkspaceService
from app.services.chat_service import ChatService
from app.core.exceptions import NotFoundException

router = APIRouter(prefix="/workspaces", tags=["user-workspaces"])


@router.get("", response_model=list[WorkspaceResponse])
async def list_workspaces(
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    """我的 Workspace 列表"""
    router_svc = request.app.state.agent_router
    service = WorkspaceService(db, router_svc)
    return await service.list_user_workspaces(principal.user_id, principal.org_id)


@router.post("", response_model=UseTemplateResponse)
async def create_workspace(
    data: CreateWorkspaceRequest,
    background_tasks: BackgroundTasks,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    """自建 Agent → 创建空白 personal_instance"""
    router_svc = request.app.state.agent_router
    service = WorkspaceService(db, router_svc)
    return await service.create_custom_workspace(
        principal.user_id, principal.org_id, data, background_tasks.add_task
    )


@router.post("/use-template/{template_id}", response_model=UseTemplateResponse)
async def use_template(
    template_id: int,
    background_tasks: BackgroundTasks,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    """模板直用"""
    router_svc = request.app.state.agent_router
    service = WorkspaceService(db, router_svc)
    return await service.use_template(
        principal.user_id, principal.org_id, template_id, background_tasks.add_task
    )


@router.post("/collect/{template_id}", response_model=UseTemplateResponse)
async def collect_template(
    template_id: int,
    background_tasks: BackgroundTasks,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    """收藏模板 → 创建 personal_instance"""
    router_svc = request.app.state.agent_router
    service = WorkspaceService(db, router_svc)
    return await service.collect_template(
        principal.user_id, principal.org_id, template_id, background_tasks.add_task
    )


@router.get("/{workspace_id}", response_model=WorkspaceResponse)
async def get_workspace(
    workspace_id: int,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    """Workspace 详情"""
    router_svc = request.app.state.agent_router
    service = WorkspaceService(db, router_svc)
    return await service.get_workspace(workspace_id, principal.user_id)


@router.put("/{workspace_id}", response_model=WorkspaceResponse)
async def update_workspace(
    workspace_id: int,
    data: CreateWorkspaceRequest,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    """更新个人数字人基本信息（与创建 Agent 表单字段一致）"""
    router_svc = request.app.state.agent_router
    service = WorkspaceService(db, router_svc)
    return await service.update_workspace(
        workspace_id, principal.user_id, data
    )


@router.get("/{workspace_id}/sessions", response_model=list[SessionResponse])
async def list_sessions(
    workspace_id: int,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    """会话列表"""
    router_svc = request.app.state.agent_router
    service = ChatService(db, router_svc)
    return await service.list_sessions(workspace_id, principal.user_id)


@router.post("/{workspace_id}/sessions", response_model=SessionResponse)
async def create_session(
    workspace_id: int,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    """创建新会话"""
    router_svc = request.app.state.agent_router
    service = ChatService(db, router_svc)
    return await service.create_session(workspace_id, principal.user_id)


@router.delete("/{workspace_id}")
async def delete_workspace(
    workspace_id: int,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    """硬删除 Workspace：删除数据库记录 + CoPaw Agent + 宿主机目录"""
    from sqlalchemy import select, delete as sql_delete
    from app.models import BusinessWorkspace, InstanceSkillBinding, InstanceMcpBinding
    import shutil, os

    result = await db.execute(
        select(BusinessWorkspace).where(
            BusinessWorkspace.id == workspace_id,
            BusinessWorkspace.user_id == principal.user_id,
        )
    )
    workspace = result.scalar_one_or_none()
    if not workspace:
        raise NotFoundException("工作区不存在")

    # 1. 删除 CoPaw Agent + 释放 Redis slot
    if workspace.copaw_agent_id:
        router_svc = request.app.state.agent_router
        try:
            worker = await router_svc.route(workspace.copaw_agent_id, workspace.copaw_instance_url)
            await worker.client.delete_agent(workspace.copaw_agent_id)
        except Exception:
            pass
        try:
            await router_svc._deallocate_agent(workspace.copaw_agent_id)
        except Exception:
            pass

    # 2. 删除宿主机 workspace 目录
    workspace_dir = f"/data/workspaces/{workspace.org_id}/{workspace.id}"
    if os.path.exists(workspace_dir):
        shutil.rmtree(workspace_dir, ignore_errors=True)

    # 3. 删除关联的 skill/mcp 绑定
    await db.execute(sql_delete(InstanceSkillBinding).where(InstanceSkillBinding.workspace_id == workspace_id))
    await db.execute(sql_delete(InstanceMcpBinding).where(InstanceMcpBinding.workspace_id == workspace_id))

    # 4. 删除 workspace 记录
    await db.delete(workspace)
    await db.commit()

    return {"message": "已删除"}


@router.post("/{workspace_id}/warmup")
async def warmup_workspace(
    workspace_id: int,
    request: Request,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """触发工作区预热（沙箱 + agent），fire-and-forget，不阻塞响应"""
    from sqlalchemy import select
    from app.models import BusinessWorkspace

    ws = await db.scalar(
        select(BusinessWorkspace).where(
            BusinessWorkspace.id == workspace_id,
            BusinessWorkspace.user_id == principal.user_id,
        )
    )
    if not ws or not ws.copaw_agent_id:
        raise NotFoundException("工作区不存在")

    router_svc = request.app.state.agent_router
    try:
        worker, actual_agent_id = await router_svc.route_by_workspace(workspace_id)
        await worker.client.warmup_agent(actual_agent_id)
    except Exception:
        # 预热失败不影响正常使用，查询时仍会冷启动
        pass

    return {"status": "warmup_initiated"}
