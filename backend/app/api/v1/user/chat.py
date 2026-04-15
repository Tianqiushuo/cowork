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
    copaw_client = request.app.state.copaw_client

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
    if session.session_source_type != "web":
        chatid = session.copaw_session_id.replace("wecom:group:", "").replace("wecom:", "")
        meta["wecom_chatid"] = chatid
        logger.info(
            "IM session detected: source_type=%s, copaw_session_id=%s, chatid=%s",
            session.session_source_type,
            session.copaw_session_id,
            chatid,
        )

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

    # 4. 构建流式生成器：先发心跳再连 CoPaw，让前端立即收到响应
    async def event_generator():
        copaw_response = None
        chunk_count = 0
        total_bytes = 0
        import time
        stream_start = time.time()
        try:
            # 立即发送 SSE 心跳注释，让前端马上收到响应头
            # SSE 规范中以 ":" 开头的行是注释，客户端会忽略内容
            logger.info(
                "[SSE] stream_start session_id=%s workspace_id=%s agent_id=%s",
                body.session_id, body.workspace_id, workspace.copaw_agent_id,
            )
            yield b": heartbeat\n\n"

            # 此时前端已收到 HTTP 200 + 首字节，用户可看到"思考中"
            copaw_response = await copaw_client.chat_stream(
                workspace.copaw_agent_id, copaw_request,
            )
            async for chunk in copaw_response.aiter_bytes():
                chunk_count += 1
                total_bytes += len(chunk)
                yield chunk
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
            elapsed = time.time() - stream_start
            if copaw_response is not None:
                await copaw_response.aclose()
            logger.info(
                "[SSE] stream_end session_id=%s chunks=%d bytes=%d elapsed=%.1fs",
                body.session_id, chunk_count, total_bytes, elapsed,
            )
            # 流结束后异步更新标题（不阻塞首次响应）
            if not session.title:
                try:
                    first_input = body.input[0] if body.input else None
                    if first_input:
                        content = first_input.get("content", "")
                        if isinstance(content, list):
                            text_parts = [p.get("text", "") for p in content if p.get("type") == "text"]
                            text = " ".join(text_parts)
                        else:
                            text = str(content)
                        if text:
                            session.title = text[:50]
                            await db.commit()
                except Exception:
                    pass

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
    copaw_client = request.app.state.copaw_client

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
    result = await copaw_client.stop_chat(workspace.copaw_agent_id, session.copaw_chat_id)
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
    copaw_client = request.app.state.copaw_client

    ws_result = await db.execute(
        select(BusinessWorkspace).where(
            BusinessWorkspace.id == workspace_id,
            BusinessWorkspace.user_id == principal.user_id
        )
    )
    workspace = ws_result.scalar_one_or_none()
    if not workspace:
        raise NotFoundException("工作区不存在")

    file_content = await file.read()
    headers = {}
    if copaw_client.service_secret:
        headers["Authorization"] = f"Bearer {copaw_client.service_secret}"

    async with httpx.AsyncClient(base_url=copaw_client.base_url, timeout=30.0) as client:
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
    copaw_client = request.app.state.copaw_client

    ws_result = await db.execute(
        select(BusinessWorkspace).where(
            BusinessWorkspace.id == workspace_id,
            BusinessWorkspace.user_id == principal.user_id
        )
    )
    workspace = ws_result.scalar_one_or_none()
    if not workspace:
        raise NotFoundException("工作区不存在")

    headers = {}
    if copaw_client.service_secret:
        headers["Authorization"] = f"Bearer {copaw_client.service_secret}"

    async with httpx.AsyncClient(base_url=copaw_client.base_url, timeout=30.0) as client:
        response = await client.get(
            f"/api/agents/{workspace.copaw_agent_id}/console/files/{filename}",
            headers=headers,
        )
        return Response(
            content=response.content,
            status_code=response.status_code,
            media_type=response.headers.get("content-type", "application/octet-stream"),
        )
