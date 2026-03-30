from fastapi import APIRouter, Depends, Request, Header
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.database import get_db
from app.models import ScheduledTask
from app.core.exceptions import UnauthorizedException, NotFoundException
from app.services.cron_service import trigger_task_execution

router = APIRouter(prefix="/internal", tags=["internal"])


@router.post("/cron/trigger/{task_id}")
async def trigger_task(
    task_id: int,
    request: Request,
    x_trigger_token: str = Header(...),
    db: AsyncSession = Depends(get_db)
):
    """内部触发接口：由宿主机 cron 调用"""
    # 查询任务
    result = await db.execute(select(ScheduledTask).where(ScheduledTask.id == task_id))
    task = result.scalar_one_or_none()
    if not task:
        raise NotFoundException("任务不存在")

    # 验证 token
    if task.trigger_token != x_trigger_token:
        raise UnauthorizedException("Token 无效")

    # 执行任务
    copaw_client = request.app.state.copaw_client
    await trigger_task_execution(task, db, copaw_client)

    return {"message": "ok", "task_id": task_id}
