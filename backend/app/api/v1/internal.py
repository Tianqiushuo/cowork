from fastapi import APIRouter, Depends, Request, Header, Path
from fastapi.responses import StreamingResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
import httpx
import logging

from app.database import get_db
from app.models import ScheduledTask, BusinessWorkspace
from app.core.exceptions import UnauthorizedException, NotFoundException
from app.services.cron_service import trigger_task_execution

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/internal", tags=["internal"])


@router.post("/cron/trigger/{task_id}")
async def trigger_task(
    task_id: int,
    request: Request,
    x_trigger_token: str = Header(...),
    db: AsyncSession = Depends(get_db)
):
    """内部触发接口：由宿主机 cron 调用"""
    result = await db.execute(select(ScheduledTask).where(ScheduledTask.id == task_id))
    task = result.scalar_one_or_none()
    if not task:
        raise NotFoundException("任务不存在")

    if task.trigger_token != x_trigger_token:
        raise UnauthorizedException("Token 无效")

    router_svc = request.app.state.agent_router
    workspace = await db.get(BusinessWorkspace, task.workspace_id)
    if not workspace:
        raise NotFoundException("Workspace 不存在")
    worker, actual_agent_id = await router_svc.route_by_workspace(
        workspace.id, workspace.copaw_agent_id
    )
    await trigger_task_execution(task, db, worker.client, actual_agent_id)

    return {"message": "ok", "task_id": task_id}


@router.api_route(
    "/copaw-route/agents/{agent_id}/{path:path}",
    methods=["GET", "POST", "PUT", "DELETE"],
)
async def copaw_route_proxy(
    agent_id: str,
    path: str,
    request: Request,
):
    """内部代理：将 CoPaw-to-CoPaw 请求路由到正确的 worker。

    用于企微广场网关 agent 转发消息到用户个人 agent。
    仅监听 127.0.0.1，无需 JWT 认证。
    """
    from app.config import settings

    router_svc = request.app.state.agent_router
    ws = await db.scalar(
        select(BusinessWorkspace).where(
            BusinessWorkspace.copaw_agent_id == agent_id,
        )
    ) if (db := None) else None  # noqa - we need a db session

    async with async_session_maker() as db_session:
        ws = await db_session.scalar(
            select(BusinessWorkspace).where(
                BusinessWorkspace.copaw_agent_id == agent_id,
            )
        )
    if not ws:
        raise NotFoundException(f"Agent {agent_id} not found")

    worker = await router_svc.route(agent_id, ws.copaw_instance_url)

    # 代理请求到正确的 CoPaw worker
    target_url = f"{worker.client.base_url}/api/agents/{agent_id}/{path}"
    headers = {}
    if worker.client.service_secret:
        headers["Authorization"] = f"Bearer {worker.client.service_secret}"

    # 转发请求体
    body = await request.body()

    async with httpx.AsyncClient(timeout=httpx.Timeout(connect=5.0, read=None, write=30.0, pool=5.0)) as client:
        if request.method == "GET":
            resp = await client.get(target_url, headers=headers)
        elif request.method == "POST":
            resp = await client.post(target_url, headers=headers, content=body)
        elif request.method == "PUT":
            resp = await client.put(target_url, headers=headers, content=body)
        elif request.method == "DELETE":
            resp = await client.delete(target_url, headers=headers, content=body)

    # SSE 流式响应特殊处理
    content_type = resp.headers.get("content-type", "")
    if "text/event-stream" in content_type:
        async def event_generator():
            async for chunk in resp.aiter_bytes():
                yield chunk
        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
        )

    return Response(
        content=resp.content,
        status_code=resp.status_code,
        media_type=content_type,
    )


@router.post("/copaw-agent-ttl-cleanup/{agent_id}")
async def copaw_agent_ttl_cleanup(
    agent_id: str,
    request: Request,
):
    """CoPaw worker 通知后端：某 agent 因 sandbox TTL 过期已被从 config.json 移除。

    清理 Redis agent_map 并递减 worker agent_count。
    """
    agent_router = request.app.state.agent_router

    # 原子释放 agent（从 agent_map 移除 + agent_count -1）
    old_url = await agent_router._deallocate_agent(agent_id)
    if old_url:
        logger.info(
            f"TTL cleanup: agent {agent_id} deallocated from {old_url}"
        )
    else:
        logger.warning(
            f"TTL cleanup: agent {agent_id} not found in Redis agent_map"
        )

    return {"status": "ok", "agent_id": agent_id, "deallocated_from": old_url}
