from fastapi import APIRouter, Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from datetime import datetime
from app.database import get_db
from app.models import BusinessWorkspace, ScheduledTask, Session
from app.core.exceptions import NotFoundException, BadRequestException, UnauthorizedException
from app.schemas.scheduled_task import (
    InternalScheduledTaskCreate, ScheduledTaskResponse,
    ScheduledTaskListItem, SessionInfo
)
from app.services.cron_service import (
    generate_cron_expr, calculate_next_run,
    generate_trigger_token, sync_host_crontab
)
from app.config import settings
from app.core.security import encrypt_aes

router = APIRouter(prefix="/internal/scheduled-tasks", tags=["internal-scheduled-tasks"])


def _store_platform_auth_from_optional(authorization: str | None) -> str | None:
    """Return ciphertext for DB, or None to clear / leave empty."""
    if authorization is None:
        return None
    stripped = authorization.strip()
    if not stripped:
        return None
    return encrypt_aes(stripped)


async def get_service_workspace(
    x_service_secret: str = Header(...),
    x_agent_id: str = Header(...),
    db: AsyncSession = Depends(get_db)
) -> tuple[int, int]:
    """验证服务密钥并返回 (workspace_id, user_id)"""
    if not settings.COPAW_SERVICE_SECRET or x_service_secret != settings.COPAW_SERVICE_SECRET:
        raise UnauthorizedException("Invalid service secret")

    result = await db.execute(
        select(BusinessWorkspace).where(BusinessWorkspace.copaw_agent_id == x_agent_id)
    )
    workspace = result.scalar_one_or_none()
    if not workspace:
        raise NotFoundException("Workspace not found for agent")

    return workspace.id, workspace.user_id


@router.get("/")
async def list_tasks(
    workspace_info: tuple[int, int] = Depends(get_service_workspace),
    db: AsyncSession = Depends(get_db)
):
    """列出工作空间的定时任务"""
    workspace_id, _ = workspace_info
    result = await db.execute(
        select(ScheduledTask).where(
            ScheduledTask.workspace_id == workspace_id,
            ScheduledTask.status != 'deleted'
        )
    )
    tasks = result.scalars().all()
    return [ScheduledTaskListItem.model_validate(t) for t in tasks]


@router.get("/sessions")
async def list_sessions(
    workspace_info: tuple[int, int] = Depends(get_service_workspace),
    db: AsyncSession = Depends(get_db)
):
    """列出工作空间的可用会话"""
    workspace_id, _ = workspace_info
    result = await db.execute(
        select(Session).where(
            Session.workspace_id == workspace_id,
            Session.status == 'active'
        )
    )
    sessions = result.scalars().all()
    return [SessionInfo.model_validate(s) for s in sessions]


@router.post("/")
async def create_task(
    body: InternalScheduledTaskCreate,
    workspace_info: tuple[int, int] = Depends(get_service_workspace),
    db: AsyncSession = Depends(get_db)
):
    """创建定时任务"""
    workspace_id, user_id = workspace_info

    # 解析目标 session：优先使用 copaw_session_id（当前会话）
    target_session_id = body.target_session_id
    if not target_session_id and body.copaw_session_id:
        result = await db.execute(
            select(Session).where(
                Session.workspace_id == workspace_id,
                Session.copaw_session_id == body.copaw_session_id
            ).order_by(Session.id.desc()).limit(1)
        )
        session = result.scalar_one_or_none()
        if session:
            target_session_id = session.id

    if not target_session_id:
        raise BadRequestException("无法确定目标会话，请提供 copaw_session_id 或 target_session_id")

    # 生成 cron 表达式和下次执行时间
    cron_expr = generate_cron_expr(body.schedule_type, body.schedule_config)
    next_run = calculate_next_run(body.schedule_type, body.schedule_config)

    task = ScheduledTask(
        workspace_id=workspace_id,
        target_session_id=target_session_id,
        task_name=body.task_name,
        task_description=body.task_description,
        schedule_type=body.schedule_type,
        schedule_config=body.schedule_config,
        cron_expr=cron_expr,
        next_run_at=next_run,
        trigger_token=generate_trigger_token(),
        created_by=user_id,
        source='skill',
        status='active',
        platform_auth_encrypted=_store_platform_auth_from_optional(
            body.platform_authorization,
        ),
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)

    await sync_host_crontab(db)

    return ScheduledTaskResponse.model_validate(task)


@router.get("/{task_id}")
async def get_task(
    task_id: int,
    workspace_info: tuple[int, int] = Depends(get_service_workspace),
    db: AsyncSession = Depends(get_db)
):
    """获取单个任务详情"""
    workspace_id, _ = workspace_info
    result = await db.execute(
        select(ScheduledTask).where(
            ScheduledTask.id == task_id,
            ScheduledTask.workspace_id == workspace_id
        )
    )
    task = result.scalar_one_or_none()
    if not task:
        raise NotFoundException("任务不存在")
    return ScheduledTaskResponse.model_validate(task)


@router.put("/{task_id}")
async def update_task(
    task_id: int,
    body: InternalScheduledTaskCreate,
    workspace_info: tuple[int, int] = Depends(get_service_workspace),
    db: AsyncSession = Depends(get_db)
):
    """更新定时任务"""
    workspace_id, _ = workspace_info
    result = await db.execute(
        select(ScheduledTask).where(
            ScheduledTask.id == task_id,
            ScheduledTask.workspace_id == workspace_id
        )
    )
    task = result.scalar_one_or_none()
    if not task:
        raise NotFoundException("任务不存在")

    task.task_name = body.task_name
    task.task_description = body.task_description
    task.schedule_type = body.schedule_type
    task.schedule_config = body.schedule_config
    task.cron_expr = generate_cron_expr(body.schedule_type, body.schedule_config)
    task.next_run_at = calculate_next_run(body.schedule_type, body.schedule_config)
    task.updated_at = datetime.utcnow()
    if body.platform_authorization is not None:
        task.platform_auth_encrypted = _store_platform_auth_from_optional(
            body.platform_authorization,
        )

    await db.commit()
    await db.refresh(task)
    await sync_host_crontab(db)

    return ScheduledTaskResponse.model_validate(task)


@router.delete("/{task_id}")
async def delete_task(
    task_id: int,
    workspace_info: tuple[int, int] = Depends(get_service_workspace),
    db: AsyncSession = Depends(get_db)
):
    """删除定时任务"""
    workspace_id, _ = workspace_info
    result = await db.execute(
        select(ScheduledTask).where(
            ScheduledTask.id == task_id,
            ScheduledTask.workspace_id == workspace_id
        )
    )
    task = result.scalar_one_or_none()
    if not task:
        raise NotFoundException("任务不存在")

    task.status = 'deleted'
    await db.commit()
    await sync_host_crontab(db)

    return {"message": "ok"}


@router.post("/{task_id}/pause")
async def pause_task(
    task_id: int,
    workspace_info: tuple[int, int] = Depends(get_service_workspace),
    db: AsyncSession = Depends(get_db)
):
    """暂停任务"""
    workspace_id, _ = workspace_info
    result = await db.execute(
        select(ScheduledTask).where(
            ScheduledTask.id == task_id,
            ScheduledTask.workspace_id == workspace_id
        )
    )
    task = result.scalar_one_or_none()
    if not task:
        raise NotFoundException("任务不存在")

    task.status = 'paused'
    await db.commit()
    await sync_host_crontab(db)

    return {"message": "ok"}


@router.post("/{task_id}/resume")
async def resume_task(
    task_id: int,
    workspace_info: tuple[int, int] = Depends(get_service_workspace),
    db: AsyncSession = Depends(get_db)
):
    """恢复任务"""
    workspace_id, _ = workspace_info
    result = await db.execute(
        select(ScheduledTask).where(
            ScheduledTask.id == task_id,
            ScheduledTask.workspace_id == workspace_id
        )
    )
    task = result.scalar_one_or_none()
    if not task:
        raise NotFoundException("任务不存在")

    task.status = 'active'
    await db.commit()
    await sync_host_crontab(db)

    return {"message": "ok"}

