import logging
import asyncio
import httpx
from fastapi import APIRouter, Depends, Request, UploadFile, File, Form
from fastapi.responses import StreamingResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.database import get_db
from app.deps import get_current_user, Principal
from app.schemas.chat import ChatRequest, ChatStopRequest
from app.models import BusinessWorkspace, Session
from app.core.exceptions import NotFoundException, ForbiddenException
from app.services.dc_platform_auth_file import write_dc_platform_authorization_file

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat", tags=["user-chat"])


@router.post("")
async def send_message(
    body: ChatRequest,
    request: Request,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """发送消息（SSE 流式响应）"""
    router_svc = request.app.state.agent_router

    # 1. 校验 workspace 归属
    ws_result = await db.execute(
        select(BusinessWorkspace).where(
            BusinessWorkspace.id == body.workspace_id,
            BusinessWorkspace.user_id == principal.user_id
        )
    )
    workspace = ws_result.scalar_one_or_none()
    if not workspace:
        raise NotFoundException("工作区不存在")

    # 2. 校验 session 归属
    sess_result = await db.execute(
        select(Session).where(
            Session.id == body.session_id,
            Session.workspace_id == body.workspace_id,
            Session.status == 'active'
        )
    )
    session = sess_result.scalar_one_or_none()
    if not session:
        raise NotFoundException("会话不存在")

    # 3. 构建 CoPaw AgentRequest
    copaw_request = {
        "input": body.input,
        "session_id": session.copaw_session_id,
        "user_id": session.copaw_user_id,
        "channel": "console",
        "stream": True,
        "reconnect": False,
    }

    meta: dict = {}

    auth_header = (request.headers.get("Authorization") or "").strip()
    if auth_header:
        meta["dc_platform_authorization"] = auth_header
        write_dc_platform_authorization_file(
            workspace.org_id,
            workspace.id,
            auth_header,
        )

    if meta:
        copaw_request["meta"] = meta

    log_payload = {**copaw_request}
    if "meta" in log_payload and isinstance(log_payload["meta"], dict):
        log_meta = {**log_payload["meta"]}
        if "dc_platform_authorization" in log_meta:
            log_meta["dc_platform_authorization"] = "<redacted>"
        log_payload["meta"] = log_meta
    logger.info("Sending to CoPaw: %s", log_payload)

    # 3b. 设置会话标题（从首条用户消息提取，在正常请求流中执行，确保 commit 生效）
    if not session.title or session.title == "New Chat":
        try:
            first_input = body.input[0] if body.input else None
            if first_input:
                content = first_input.get("content", "")
                if isinstance(content, list):
                    text_parts = [
                        p.get("text", "")
                        for p in content
                        if p.get("type") == "text"
                    ]
                    text = " ".join(text_parts).strip()
                elif isinstance(content, str):
                    text = content.strip()
                else:
                    text = str(content).strip()
                if text:
                    session.title = text[:50]
                    await db.commit()
                    logger.info(
                        "[Chat] session title set: session_id=%s title=%r",
                        body.session_id, session.title,
                    )
        except Exception as e:
            logger.warning(
                "[Chat] failed to set session title: session_id=%s error=%s: %s",
                body.session_id, type(e).__name__, e,
            )
            await db.rollback()

    # 4. 构建流式生成器：先发心跳再连 CoPaw，让前端立即收到响应
    SSE_HEARTBEAT_INTERVAL = 15

    async def event_generator():
        copaw_response = None
        chunk_count = 0
        total_bytes = 0
        import time
        stream_start = time.time()
        read_task = None
        try:
            logger.info(
                "[SSE] stream_start session_id=%s workspace_id=%s agent_id=%s",
                body.session_id, body.workspace_id, workspace.copaw_agent_id,
            )
            yield b": heartbeat\n\n"

            worker, actual_agent_id = await router_svc.route_by_workspace(
                body.workspace_id, workspace.copaw_agent_id,
            )
            copaw_response = await worker.client.chat_stream(
                actual_agent_id, copaw_request,
            )
            aiter = copaw_response.aiter_bytes().__aiter__()
            while True:
                if read_task is None:
                    read_task = asyncio.ensure_future(
                        aiter.__anext__(),
                    )
                done, _ = await asyncio.wait(
                    {read_task}, timeout=SSE_HEARTBEAT_INTERVAL,
                )
                if done:
                    try:
                        chunk = read_task.result()
                    except StopAsyncIteration:
                        break
                    read_task = None
                    chunk_count += 1
                    total_bytes += len(chunk)
                    yield chunk
                else:
                    yield b": heartbeat\n\n"
        except asyncio.CancelledError:
            elapsed = time.time() - stream_start
            logger.warning(
                "[SSE] cancelled session_id=%s chunks=%d bytes=%d elapsed=%.1fs",
                body.session_id, chunk_count, total_bytes, elapsed,
            )
            raise
        except Exception as e:
            elapsed = time.time() - stream_start
            logger.error(
                "[SSE] stream_error session_id=%s chunks=%d bytes=%d elapsed=%.1fs error=%s: %s",
                body.session_id, chunk_count, total_bytes, elapsed,
                type(e).__name__, e,
            )
            yield f"data: {{\"error\": \"{str(e)}\"}}\n\n".encode()
        finally:
            if read_task is not None and not read_task.done():
                read_task.cancel()
            elapsed = time.time() - stream_start
            if copaw_response is not None:
                await copaw_response.aclose()
            logger.info(
                "[SSE] stream_end session_id=%s chunks=%d bytes=%d elapsed=%.1fs",
                body.session_id, chunk_count, total_bytes, elapsed,
            )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/reconnect")
async def reconnect_chat(
    body: ChatStopRequest,
    request: Request,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """重连正在运行的 SSE 流（断线重连）"""
    router_svc = request.app.state.agent_router

    # 校验 workspace 归属
    ws_result = await db.execute(
        select(BusinessWorkspace).where(
            BusinessWorkspace.id == body.workspace_id,
            BusinessWorkspace.user_id == principal.user_id
        )
    )
    workspace = ws_result.scalar_one_or_none()
    if not workspace:
        raise NotFoundException("工作区不存在")

    # 校验 session 归属
    sess_result = await db.execute(
        select(Session).where(
            Session.id == body.session_id,
            Session.workspace_id == body.workspace_id
        )
    )
    session = sess_result.scalar_one_or_none()
    if not session:
        raise NotFoundException("会话不存在")

    # 构建 CoPaw 重连请求
    copaw_request = {
        "input": [],
        "session_id": session.copaw_session_id,
        "user_id": session.copaw_user_id,
        "channel": "console",
        "stream": True,
        "reconnect": True,
    }

    logger.info(
        "[SSE] reconnect session_id=%s workspace_id=%s agent_id=%s",
        body.session_id, body.workspace_id, workspace.copaw_agent_id,
    )

    # 转发到 CoPaw
    worker, actual_agent_id = await router_svc.route_by_workspace(
        body.workspace_id, workspace.copaw_agent_id,
    )
    copaw_response = await worker.client.chat_stream(actual_agent_id, copaw_request)

    SSE_HEARTBEAT_INTERVAL = 15

    async def event_generator():
        read_task = None
        try:
            aiter = copaw_response.aiter_bytes().__aiter__()
            while True:
                if read_task is None:
                    read_task = asyncio.ensure_future(
                        aiter.__anext__(),
                    )
                done, _ = await asyncio.wait(
                    {read_task}, timeout=SSE_HEARTBEAT_INTERVAL,
                )
                if done:
                    try:
                        chunk = read_task.result()
                    except StopAsyncIteration:
                        break
                    read_task = None
                    yield chunk
                else:
                    yield b": heartbeat\n\n"
        except asyncio.CancelledError:
            raise
        except Exception as e:
            yield f"data: {{\"error\": \"{str(e)}\"}}\n\n".encode()
        finally:
            if read_task is not None and not read_task.done():
                read_task.cancel()
            await copaw_response.aclose()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/stop")
async def stop_chat(
    body: ChatStopRequest,
    request: Request,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """中断回复"""
    router_svc = request.app.state.agent_router

    # 校验 workspace 归属
    ws_result = await db.execute(
        select(BusinessWorkspace).where(
            BusinessWorkspace.id == body.workspace_id,
            BusinessWorkspace.user_id == principal.user_id
        )
    )
    workspace = ws_result.scalar_one_or_none()
    if not workspace:
        raise NotFoundException("工作区不存在")

    # 校验 session 归属
    sess_result = await db.execute(
        select(Session).where(
            Session.id == body.session_id,
            Session.workspace_id == body.workspace_id
        )
    )
    session = sess_result.scalar_one_or_none()
    if not session:
        raise NotFoundException("会话不存在")

    # 转发到 CoPaw
    worker, _ = await router_svc.route_by_workspace(
        body.workspace_id, workspace.copaw_agent_id,
    )
    result = await worker.client.stop_chat(workspace.copaw_agent_id, session.copaw_chat_id)
    return result


@router.post("/upload")
async def upload_file(
    workspace_id: int = Form(...),
    file: UploadFile = File(...),
    request: Request = None,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """上传附件文件，转发给 CoPaw 的 console/upload 接口"""
    router_svc = request.app.state.agent_router

    ws_result = await db.execute(
        select(BusinessWorkspace).where(
            BusinessWorkspace.id == workspace_id,
            BusinessWorkspace.user_id == principal.user_id
        )
    )
    workspace = ws_result.scalar_one_or_none()
    if not workspace:
        raise NotFoundException("工作区不存在")

    worker, _ = await router_svc.route_by_workspace(
        workspace_id, workspace.copaw_agent_id,
    )
    file_content = await file.read()
    headers = {}
    if worker.client.service_secret:
        headers["Authorization"] = f"Bearer {worker.client.service_secret}"

    async with httpx.AsyncClient(base_url=worker.client.base_url, timeout=30.0) as client:
        response = await client.post(
            f"/api/agents/{workspace.copaw_agent_id}/console/upload",
            files={"file": (file.filename, file_content, file.content_type)},
            headers=headers,
        )
        return response.json()


@router.get("/files/{workspace_id}/{filename:path}")
async def get_file(
    workspace_id: int,
    filename: str,
    request: Request,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """代理访问 CoPaw 存储的附件文件"""
    router_svc = request.app.state.agent_router

    ws_result = await db.execute(
        select(BusinessWorkspace).where(
            BusinessWorkspace.id == workspace_id,
            BusinessWorkspace.user_id == principal.user_id
        )
    )
    workspace = ws_result.scalar_one_or_none()
    if not workspace:
        raise NotFoundException("工作区不存在")

    worker, _ = await router_svc.route_by_workspace(
        workspace_id, workspace.copaw_agent_id,
    )
    headers = {}
    if worker.client.service_secret:
        headers["Authorization"] = f"Bearer {worker.client.service_secret}"

    async with httpx.AsyncClient(base_url=worker.client.base_url, timeout=30.0) as client:
        response = await client.get(
            f"/api/agents/{workspace.copaw_agent_id}/console/files/{filename}",
            headers=headers,
        )
        return Response(
            content=response.content,
            status_code=response.status_code,
            media_type=response.headers.get("content-type", "application/octet-stream"),
        )
