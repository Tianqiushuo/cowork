from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from datetime import datetime
from app.database import get_db
from app.deps import get_current_user, Principal
from app.models import BusinessWorkspace, ScheduledTask, Session
from app.core.exceptions import NotFoundException, BadRequestException
from app.schemas.scheduled_task import ScheduledTaskCreate, ScheduledTaskUpdate, ScheduledTaskResponse, ScheduledTaskListItem
from app.services.cron_service import generate_cron_expr, calculate_next_run, generate_trigger_token, sync_host_crontab
from app.core.security import encrypt_aes

router = APIRouter(tags=["user-workspace-crons"])


async def _get_workspace(db, workspace_id, user_id):
    result = await db.execute(
        select(BusinessWorkspace).where(BusinessWorkspace.id == workspace_id, BusinessWorkspace.user_id == user_id)
    )
    ws = result.scalar_one_or_none()
    if not ws:
        raise NotFoundException("工作区不存在")
    return ws


@router.get("/workspaces/{workspace_id}/crons")
async def list_crons(workspace_id: int, principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """列出工作空间的定时任务"""
    await _get_workspace(db, workspace_id, principal.user_id)
    result = await db.execute(
        select(ScheduledTask).where(ScheduledTask.workspace_id == workspace_id, ScheduledTask.status != 'deleted')
    )
    tasks = result.scalars().all()
    return [ScheduledTaskListItem.model_validate(t) for t in tasks]


@router.post("/workspaces/{workspace_id}/crons")
async def create_cron(
    workspace_id: int,
    body: ScheduledTaskCreate,
    request: Request,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """创建定时任务"""
    ws = await _get_workspace(db, workspace_id, principal.user_id)

    # 验证 session 归属
    sess_result = await db.execute(select(Session).where(Session.id == body.target_session_id, Session.workspace_id == workspace_id))
    if not sess_result.scalar_one_or_none():
        raise BadRequestException("目标会话不存在")

    # 生成 cron 表达式和下次执行时间
    cron_expr = generate_cron_expr(body.schedule_type, body.schedule_config)
    next_run = calculate_next_run(body.schedule_type, body.schedule_config)

    auth_hdr = (request.headers.get("Authorization") or "").strip()
    task = ScheduledTask(
        workspace_id=workspace_id,
        target_session_id=body.target_session_id,
        task_name=body.task_name,
        task_description=body.task_description,
        schedule_type=body.schedule_type,
        schedule_config=body.schedule_config,
        cron_expr=cron_expr,
        next_run_at=next_run,
        trigger_token=generate_trigger_token(),
        created_by=principal.user_id,
        status='active',
        platform_auth_encrypted=encrypt_aes(auth_hdr) if auth_hdr else None,
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)

    # 同步到 crontab
    await sync_host_crontab(db)

    return ScheduledTaskResponse.model_validate(task)


@router.put("/workspaces/{workspace_id}/crons/{task_id}")
async def update_cron(
    workspace_id: int,
    task_id: int,
    body: ScheduledTaskUpdate,
    request: Request,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """更新定时任务"""
    await _get_workspace(db, workspace_id, principal.user_id)

    result = await db.execute(select(ScheduledTask).where(ScheduledTask.id == task_id, ScheduledTask.workspace_id == workspace_id))
    task = result.scalar_one_or_none()
    if not task:
        raise NotFoundException("任务不存在")

    # 更新字段
    if body.task_name is not None:
        task.task_name = body.task_name
    if body.task_description is not None:
        task.task_description = body.task_description
    if body.target_session_id is not None:
        task.target_session_id = body.target_session_id
    if body.schedule_type is not None and body.schedule_config is not None:
        task.schedule_type = body.schedule_type
        task.schedule_config = body.schedule_config
        task.cron_expr = generate_cron_expr(body.schedule_type, body.schedule_config)
        task.next_run_at = calculate_next_run(body.schedule_type, body.schedule_config)

    task.updated_at = datetime.utcnow()
    auth_hdr = (request.headers.get("Authorization") or "").strip()
    if auth_hdr:
        task.platform_auth_encrypted = encrypt_aes(auth_hdr)

    await db.commit()
    await db.refresh(task)

    # 同步到 crontab
    await sync_host_crontab(db)

    return ScheduledTaskResponse.model_validate(task)


@router.delete("/workspaces/{workspace_id}/crons/{task_id}")
async def delete_cron(workspace_id: int, task_id: int, principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """删除定时任务"""
    await _get_workspace(db, workspace_id, principal.user_id)

    result = await db.execute(select(ScheduledTask).where(ScheduledTask.id == task_id, ScheduledTask.workspace_id == workspace_id))
    task = result.scalar_one_or_none()
    if not task:
        raise NotFoundException("任务不存在")

    task.status = 'deleted'
    await db.commit()

    # 同步到 crontab
    await sync_host_crontab(db)

    return {"message": "ok"}


@router.post("/workspaces/{workspace_id}/crons/{task_id}/pause")
async def pause_cron(workspace_id: int, task_id: int, principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """暂停任务"""
    await _get_workspace(db, workspace_id, principal.user_id)
    result = await db.execute(select(ScheduledTask).where(ScheduledTask.id == task_id, ScheduledTask.workspace_id == workspace_id))
    task = result.scalar_one_or_none()
    if not task:
        raise NotFoundException("任务不存在")
    task.status = 'paused'
    await db.commit()
    await sync_host_crontab(db)
    return {"message": "ok"}


@router.post("/workspaces/{workspace_id}/crons/{task_id}/resume")
async def resume_cron(workspace_id: int, task_id: int, principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """恢复任务"""
    await _get_workspace(db, workspace_id, principal.user_id)
    result = await db.execute(select(ScheduledTask).where(ScheduledTask.id == task_id, ScheduledTask.workspace_id == workspace_id))
    task = result.scalar_one_or_none()
    if not task:
        raise NotFoundException("任务不存在")
    task.status = 'active'
    await db.commit()
    await sync_host_crontab(db)
    return {"message": "ok"}


@router.post("/workspaces/{workspace_id}/crons/{task_id}/trigger")
async def trigger_cron(workspace_id: int, task_id: int, request: Request, principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """立即执行任务（测试）"""
    from app.services.cron_service import trigger_task_execution
    ws = await _get_workspace(db, workspace_id, principal.user_id)
    result = await db.execute(select(ScheduledTask).where(ScheduledTask.id == task_id, ScheduledTask.workspace_id == workspace_id))
    task = result.scalar_one_or_none()
    if not task:
        raise NotFoundException("任务不存在")

    router_svc = request.app.state.agent_router
    worker, actual_agent_id = await router_svc.route_by_workspace(ws.id, ws.copaw_agent_id)
    await trigger_task_execution(task, db, worker.client, actual_agent_id, is_test=True)
    return {"message": "ok"}



