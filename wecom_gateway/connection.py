"""单个 bot 的 WSClient 封装 + 消息处理 + 流式回复 + 媒体处理。"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from aibot import WSClient, WSClientOptions, generate_req_id

from . import config
from .auth import im_auth, clear_im_auth
from .chat_client import chat_stream, upload_file, download_chat_file
from .media import format_markdown_tables, compress_image_for_wecom

logger = logging.getLogger(__name__)

_PROCESSED_IDS_MAX = 2000
_THINKING_PLACEHOLDER = "🤔 Thinking..."
_GROUP_NOT_SUPPORTED = "当前机器人仅支持单聊，请在私聊中使用。"
_SERVICE_UNAVAILABLE = "服务暂时不可用，请稍后再试。"
_MEDIA_UNSUPPORTED = "[不支持的消息类型]"

# 三步分片上传常量
_UPLOAD_CHUNK_SIZE = 512 * 1024  # 512 KB
_UPLOAD_CMD_INIT = "aibot_upload_media_init"
_UPLOAD_CMD_CHUNK = "aibot_upload_media_chunk"
_UPLOAD_CMD_FINISH = "aibot_upload_media_finish"
_UPLOAD_CMDS = (_UPLOAD_CMD_INIT, _UPLOAD_CMD_CHUNK, _UPLOAD_CMD_FINISH)
_UPLOAD_ACK_TIMEOUT = 30.0

_USER_NOT_SYNCED = "找不到（首次使用请前往 信锐-数字人广场》创建用户信息后，在进行使用）"
_USER_AMBIGUOUS = "检测到您当前存在多个账号信息，请及时联系管理员处理"
_ORG_MISMATCH = "您的账号与当前数字工作区不属于同一组织，无法使用。"
_USER_INACTIVE = "账号已停用，请联系管理员。"
_TEMPLATE_UNAVAILABLE = "当前应用暂不可用，请稍后再试或联系管理员。"
_PROVISION_FAILED = "系统繁忙，请稍后再试或联系管理员。"

_STATUS_MESSAGES = {
    "not_found": _USER_NOT_SYNCED,
    "ambiguous": _USER_AMBIGUOUS,
    "org_mismatch": _ORG_MISMATCH,
    "user_inactive": _USER_INACTIVE,
    "workspace_not_found": _SERVICE_UNAVAILABLE,
    "template_unavailable": _TEMPLATE_UNAVAILABLE,
    "provision_failed": _PROVISION_FAILED,
}


class BotConnection:
    """管理单个 bot_id 的 WebSocket 连接和消息处理。"""

    def __init__(
        self,
        bot_id: str,
        secret: str,
        mode: str,
        agent_id: str = "",
        template_id: Optional[int] = None,
        workspace_id: Optional[int] = None,
        filter_tool_messages: bool = True,
        filter_thinking: bool = True,
    ):
        self.bot_id = bot_id
        self.secret = secret
        self.mode = mode
        self.agent_id = agent_id
        self.template_id = template_id
        self.workspace_id = workspace_id
        self.filter_tool_messages = filter_tool_messages
        self.filter_thinking = filter_thinking

        self._client: Optional[WSClient] = None
        self._ws_loop: Optional[asyncio.AbstractEventLoop] = None
        self._ws_thread: Optional[threading.Thread] = None
        self._main_loop: Optional[asyncio.AbstractEventLoop] = None

        self._processed_ids: OrderedDict[str, None] = OrderedDict()
        self._processed_ids_lock = threading.Lock()

        # 用户串行队列：wecom_userid → asyncio.Queue
        self._user_queues: Dict[str, asyncio.Queue] = {}
        self._user_tasks: Dict[str, asyncio.Task] = {}

        # 消息聚合缓冲：wecom_userid → (timer_handle, content_parts, frame)
        self._aggregate_buffers: Dict[str, Any] = {}

        # 三步分片上传
        self._upload_ack_futures: Dict[str, asyncio.Future] = {}
        self._upload_lock: Optional[asyncio.Lock] = None

        self._running = False

    async def start(self) -> None:
        self._main_loop = asyncio.get_running_loop()
        self._running = True
        self._upload_lock = asyncio.Lock()

        options = WSClientOptions(
            bot_id=self.bot_id,
            secret=self.secret,
            max_reconnect_attempts=-1,
            heartbeat_interval=30000,
        )
        self._client = WSClient(options)
        self._patch_heartbeat()
        self._patch_upload_ack()

        self._client.on("message", self._on_message)
        self._client.on(
            "authenticated",
            lambda: logger.info("bot %s authenticated", self.bot_id[:12]),
        )
        self._client.on(
            "disconnected",
            lambda r: logger.warning("bot %s disconnected: %s", self.bot_id[:12], r),
        )
        self._client.on(
            "reconnecting",
            lambda a: logger.info("bot %s reconnecting attempt %d", self.bot_id[:12], a),
        )
        self._client.on(
            "error",
            lambda e: logger.error("bot %s error: %s", self.bot_id[:12], e),
        )

        self._ws_thread = threading.Thread(
            target=self._run_ws_forever,
            daemon=True,
            name=f"wecom-ws-{self.bot_id[:8]}",
        )
        self._ws_thread.start()
        logger.info("bot %s connection started (mode=%s)", self.bot_id[:12], self.mode)

    def _run_ws_forever(self) -> None:
        loop = asyncio.new_event_loop()
        self._ws_loop = loop
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._client.connect())
            loop.run_forever()
        except Exception:
            logger.exception("bot %s ws loop error", self.bot_id[:12])
        finally:
            loop.close()

    def _patch_heartbeat(self) -> None:
        """修复 SDK missed_pong 不触发重连的 bug。"""
        ws_mgr = self._client._ws_manager
        original = ws_mgr._send_heartbeat

        async def _patched() -> None:
            if ws_mgr._missed_pong_count >= ws_mgr._max_missed_pong:
                ws_mgr._stop_heartbeat()
                if ws_mgr._ws:
                    try:
                        await ws_mgr._ws.close()
                    except Exception:
                        pass
                await ws_mgr._schedule_reconnect()
                return
            ws_mgr._missed_pong_count += 1
            try:
                await ws_mgr.send({
                    "cmd": "heartbeat",
                    "headers": {"req_id": generate_req_id("heartbeat")},
                })
            except Exception as e:
                logger.error("bot %s heartbeat send failed: %s", self.bot_id[:12], e)

        ws_mgr._send_heartbeat = _patched

    def _patch_upload_ack(self) -> None:
        """拦截 SDK on_message，将 upload ack 帧路由到等待中的 Future。"""
        ws_mgr = self._client._ws_manager
        _orig_on_message = ws_mgr.on_message

        def _ws_raw_handler(frame: Any) -> None:
            req_id = (frame.get("headers") or {}).get("req_id", "")
            if req_id and any(req_id.startswith(cmd) for cmd in _UPLOAD_CMDS):
                fut = self._upload_ack_futures.get(req_id)
                if fut and not fut.done() and self._main_loop:
                    self._main_loop.call_soon_threadsafe(fut.set_result, frame)
                return
            if _orig_on_message:
                _orig_on_message(frame)

        ws_mgr.on_message = _ws_raw_handler

    async def stop(self) -> None:
        self._running = False
        for task in self._user_tasks.values():
            task.cancel()
        self._user_tasks.clear()
        self._user_queues.clear()
        if self._client:
            try:
                self._client.disconnect()
            except Exception:
                pass
        if self._ws_loop:
            try:
                self._ws_loop.call_soon_threadsafe(self._ws_loop.stop)
            except Exception:
                pass
        if self._ws_thread:
            self._ws_thread.join(timeout=5)
        self._client = None
        logger.info("bot %s connection stopped", self.bot_id[:12])

    @property
    def is_connected(self) -> bool:
        return self._client is not None and self._client.is_connected

    def _on_message(self, frame: Dict[str, Any]) -> None:
        """SDK 消息回调（在 ws_thread 中执行）。"""
        if self._main_loop is None:
            return
        asyncio.run_coroutine_threadsafe(
            self._handle_message(frame), self._main_loop
        )

    async def _handle_message(self, frame: Dict[str, Any]) -> None:
        body = frame.get("body", {})
        msg_id = body.get("msg_id", "")

        # 去重
        if msg_id:
            with self._processed_ids_lock:
                if msg_id in self._processed_ids:
                    return
                self._processed_ids[msg_id] = None
                while len(self._processed_ids) > _PROCESSED_IDS_MAX:
                    self._processed_ids.popitem(last=False)

        # 群聊拒绝
        from_info = body.get("from", {})
        chat_type = from_info.get("chat_type", "")
        if chat_type == "group":
            await self._reply_text(frame, _GROUP_NOT_SUPPORTED)
            return

        sender_id = from_info.get("userid", "")
        if not sender_id:
            return

        # 解析消息内容为 content_parts
        msg_type = body.get("msgtype", "")
        content_parts: List[Dict[str, Any]] = []

        if msg_type == "text":
            text = body.get("text", {}).get("content", "").strip()
            if text:
                content_parts.append({"type": "text", "text": text})

        elif msg_type == "image":
            part = await self._parse_image_message(body.get("image") or {})
            if part:
                content_parts.append(part)

        elif msg_type == "file":
            part = await self._parse_file_message(body.get("file") or {})
            if part:
                content_parts.append(part)

        elif msg_type == "video":
            part = await self._parse_video_message(body.get("video") or {})
            if part:
                content_parts.append(part)

        elif msg_type == "voice":
            text = body.get("voice", {}).get("text", "").strip()
            if not text:
                text = body.get("voice", {}).get("content", "").strip()
            if text:
                content_parts.append({"type": "text", "text": text})

        elif msg_type == "mixed":
            items = body.get("mixed", {}).get("msg_item", [])
            if not items:
                items = body.get("mixed", {}).get("items", [])
            for item in items:
                itype = item.get("msgtype") or item.get("type", "")
                if itype == "text":
                    t = (item.get("text", {}).get("content", "")
                         or item.get("content", "")).strip()
                    if t:
                        content_parts.append({"type": "text", "text": t})
                elif itype == "image":
                    part = await self._parse_image_message(item.get("image") or {})
                    if part:
                        content_parts.append(part)

        if not content_parts:
            return

        # 消息聚合
        await self._aggregate_message(sender_id, content_parts, frame)

    async def _parse_image_message(self, img_info: Dict) -> Optional[Dict[str, Any]]:
        url = img_info.get("url") or ""
        aes_key = img_info.get("aeskey") or ""
        if not url:
            return {"type": "text", "text": "[image: no url]"}
        data = await self._download_wecom_media(url, aes_key)
        if not data:
            return {"type": "text", "text": "[image: download failed]"}
        return {"type": "image", "_media_bytes": data, "_filename": "image.jpg",
                "_content_type": "image/jpeg"}

    async def _parse_file_message(self, file_info: Dict) -> Optional[Dict[str, Any]]:
        url = file_info.get("url") or ""
        aes_key = file_info.get("aeskey") or ""
        filename = file_info.get("filename") or "file.bin"
        if not url:
            return {"type": "text", "text": "[file: no url]"}
        data = await self._download_wecom_media(url, aes_key)
        if not data:
            return {"type": "text", "text": "[file: download failed]"}
        return {"type": "file", "_media_bytes": data, "_filename": filename,
                "_content_type": "application/octet-stream"}

    async def _parse_video_message(self, video_info: Dict) -> Optional[Dict[str, Any]]:
        url = video_info.get("url") or ""
        aes_key = video_info.get("aeskey") or ""
        if not url:
            return {"type": "text", "text": "[video: no url]"}
        data = await self._download_wecom_media(url, aes_key)
        if not data:
            return {"type": "text", "text": "[video: download failed]"}
        return {"type": "file", "_media_bytes": data, "_filename": "video.mp4",
                "_content_type": "video/mp4"}

    async def _download_wecom_media(self, url: str, aes_key: str) -> Optional[bytes]:
        """通过 SDK download_file 下载并解密企微媒体。"""
        if not self._client or not self._ws_loop:
            return None
        try:
            fut = asyncio.run_coroutine_threadsafe(
                self._client.download_file(url, aes_key or None),
                self._ws_loop,
            )
            data, _ = fut.result(timeout=30)
            return data
        except Exception:
            logger.exception("download_wecom_media failed url=%s", url[:60])
            return None

    async def _aggregate_message(
        self, sender_id: str, content_parts: List[Dict[str, Any]], frame: Dict[str, Any]
    ) -> None:
        """500ms 聚合窗口，合并同一用户的碎片消息。"""
        key = sender_id
        if key in self._aggregate_buffers:
            handle, parts_list, _ = self._aggregate_buffers[key]
            handle.cancel()
            parts_list.extend(content_parts)
            self._aggregate_buffers[key] = (
                self._main_loop.call_later(
                    config.MESSAGE_AGGREGATE_MS / 1000.0,
                    lambda k=key: asyncio.ensure_future(self._flush_aggregate(k)),
                ),
                parts_list,
                frame,
            )
        else:
            self._aggregate_buffers[key] = (
                self._main_loop.call_later(
                    config.MESSAGE_AGGREGATE_MS / 1000.0,
                    lambda k=key: asyncio.ensure_future(self._flush_aggregate(k)),
                ),
                list(content_parts),
                frame,
            )

    async def _flush_aggregate(self, sender_id: str) -> None:
        if sender_id not in self._aggregate_buffers:
            return
        _, content_parts, frame = self._aggregate_buffers.pop(sender_id)
        await self._enqueue(sender_id, content_parts, frame)

    async def _enqueue(
        self, sender_id: str, content_parts: List[Dict[str, Any]], frame: Dict[str, Any]
    ) -> None:
        """将消息放入用户串行队列。"""
        if sender_id not in self._user_queues:
            self._user_queues[sender_id] = asyncio.Queue()
            self._user_tasks[sender_id] = asyncio.create_task(
                self._user_worker(sender_id)
            )
        await self._user_queues[sender_id].put((content_parts, frame))

    async def _user_worker(self, sender_id: str) -> None:
        """每个用户的串行消息处理器。"""
        queue = self._user_queues[sender_id]
        while self._running:
            try:
                content_parts, frame = await asyncio.wait_for(queue.get(), timeout=300)
            except asyncio.TimeoutError:
                break
            except asyncio.CancelledError:
                break
            try:
                await self._process_message(sender_id, content_parts, frame)
            except Exception:
                logger.exception(
                    "bot %s process message failed for user %s",
                    self.bot_id[:12], sender_id,
                )
        self._user_queues.pop(sender_id, None)
        self._user_tasks.pop(sender_id, None)

    async def _process_message(
        self, sender_id: str, content_parts: List[Dict[str, Any]], frame: Dict[str, Any]
    ) -> None:
        """核心消息处理流程。"""
        stream_id = generate_req_id("stream")

        # 1. 发送 thinking 占位
        await self._reply_stream(frame, stream_id, _THINKING_PLACEHOLDER)

        # 2. im-auth
        try:
            auth_result = await im_auth(self.bot_id, sender_id)
        except Exception:
            logger.exception("bot %s im-auth failed for %s", self.bot_id[:12], sender_id)
            await self._reply_stream(frame, stream_id, _SERVICE_UNAVAILABLE, finish=True)
            return

        status = auth_result.get("status", "")
        if status != "ok":
            msg = auth_result.get("user_message") or _STATUS_MESSAGES.get(status, _SERVICE_UNAVAILABLE)
            await self._reply_stream(frame, stream_id, msg, finish=True)
            return

        authorization = auth_result["authorization"]
        ws_id = auth_result.get("workspace_id")
        sess_id = auth_result.get("session_id")

        if not ws_id or not sess_id:
            await self._reply_stream(frame, stream_id, _SERVICE_UNAVAILABLE, finish=True)
            return

        # 2.5 上传媒体到 Backend，构建最终 content_parts
        api_parts = await self._prepare_content_parts(authorization, ws_id, content_parts)
        if not api_parts:
            await self._reply_stream(frame, stream_id, _SERVICE_UNAVAILABLE, finish=True)
            return

        # 3. 调用 Chat API（SSE 流式）
        chatid = sender_id
        try:
            accumulated_text = ""
            media_parts: List[Dict[str, Any]] = []

            async for event in chat_stream(authorization, ws_id, sess_id, api_parts):
                evt_type = event.get("type", "")
                obj = event.get("object", "")

                # 过滤
                if self.filter_tool_messages and evt_type in ("tool_call", "tool_output"):
                    continue
                if self.filter_thinking and evt_type == "reasoning":
                    continue

                # 增量文本
                if obj == "message_delta":
                    delta_content = event.get("content", [])
                    for part in delta_content:
                        if part.get("type") == "text":
                            accumulated_text += part.get("text", "")
                    if accumulated_text:
                        display = format_markdown_tables(accumulated_text)
                        await self._reply_stream(frame, stream_id, display)

                # 完成消息
                elif obj == "message" and event.get("status") == "completed":
                    for part in event.get("content", []):
                        ptype = part.get("type", "")
                        if ptype == "text":
                            t = part.get("text", "")
                            if t:
                                accumulated_text = t
                        elif ptype in ("image_url", "image"):
                            media_parts.append(part)
                        elif ptype in ("file_url", "file"):
                            media_parts.append(part)

            # 4. 结束流式回复
            if accumulated_text:
                display = format_markdown_tables(accumulated_text)
                await self._reply_stream(frame, stream_id, display, finish=True)
            else:
                await self._reply_stream(frame, stream_id, "（无回复内容）", finish=True)

            # 5. 出方向媒体：下载 → 压缩 → 上传企微
            for mp in media_parts:
                try:
                    await self._send_outgoing_media(authorization, ws_id, chatid, mp)
                except Exception:
                    logger.exception("bot %s send outgoing media failed", self.bot_id[:12])

        except Exception:
            logger.exception("bot %s chat stream failed for %s", self.bot_id[:12], sender_id)
            error_msg = accumulated_text + "\n\n⚠️ 回复中断" if accumulated_text else _SERVICE_UNAVAILABLE
            await self._reply_stream(frame, stream_id, error_msg, finish=True)
        finally:
            # 6. clear-im-auth
            if ws_id:
                await clear_im_auth(ws_id)

    async def _prepare_content_parts(
        self, authorization: str, workspace_id: int,
        raw_parts: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """将含 _media_bytes 的原始 parts 上传到 Backend，返回 API 格式的 content_parts。"""
        api_parts: List[Dict[str, Any]] = []
        for part in raw_parts:
            ptype = part.get("type", "")
            if ptype == "text":
                api_parts.append({"type": "text", "text": part["text"]})
            elif ptype == "image" and "_media_bytes" in part:
                stored_name = await upload_file(
                    authorization, workspace_id,
                    part["_media_bytes"], part["_filename"], part["_content_type"],
                )
                if stored_name:
                    api_parts.append({"type": "image", "image_url": stored_name})
                else:
                    api_parts.append({"type": "text", "text": "[image: upload failed]"})
            elif ptype == "file" and "_media_bytes" in part:
                stored_name = await upload_file(
                    authorization, workspace_id,
                    part["_media_bytes"], part["_filename"], part["_content_type"],
                )
                if stored_name:
                    api_parts.append({"type": "file", "file_url": stored_name})
                else:
                    api_parts.append({"type": "text", "text": "[file: upload failed]"})
            else:
                api_parts.append(part)
        return api_parts

    # ------------------------------------------------------------------
    # 出方向媒体：从 Backend 下载 → 压缩 → 三步上传企微
    # ------------------------------------------------------------------

    async def _send_outgoing_media(
        self, authorization: str, workspace_id: int, chatid: str,
        media_part: Dict[str, Any],
    ) -> None:
        """处理 SSE completed 中的媒体 part，下载后上传到企微。"""
        ptype = media_part.get("type", "")

        if ptype in ("image_url", "image"):
            url_info = media_part.get("image_url", {})
            if isinstance(url_info, str):
                file_url = url_info
            else:
                file_url = url_info.get("url", "")
            media_type = "image"
        elif ptype in ("file_url", "file"):
            url_info = media_part.get("file_url", {})
            if isinstance(url_info, str):
                file_url = url_info
            else:
                file_url = url_info.get("url", "")
            media_type = "file"
        else:
            return

        if not file_url:
            return

        # 提取文件名（URL 可能是 /path/to/filename 或纯 filename）
        filename = Path(file_url).name

        # 从 Backend 下载
        file_data = await download_chat_file(authorization, workspace_id, filename)
        if not file_data:
            logger.warning("outgoing media download failed: %s", filename)
            return

        # 图片压缩
        if media_type == "image":
            import tempfile
            with tempfile.NamedTemporaryFile(suffix=Path(filename).suffix or ".jpg", delete=False) as tmp:
                tmp.write(file_data)
                tmp_path = tmp.name
            try:
                file_data, filename = compress_image_for_wecom(tmp_path)
            finally:
                Path(tmp_path).unlink(missing_ok=True)

        # 三步上传到企微
        media_id = await self._upload_media_to_wecom(file_data, filename, media_type)
        if not media_id:
            logger.warning("outgoing media upload to wecom failed: %s", filename)
            return

        # 发送媒体消息
        await self._send_media_message(chatid, media_id, media_type)

    # ------------------------------------------------------------------
    # 三步分片上传到企微
    # ------------------------------------------------------------------

    async def _send_ws_cmd(self, cmd: str, body: Dict[str, Any]) -> Dict[str, Any]:
        """发送 WS 命令帧并等待 ack，返回 ack body。"""
        if not self._client or not self._ws_loop:
            raise RuntimeError("ws not connected")

        req_id = generate_req_id(cmd)
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self._upload_ack_futures[req_id] = fut
        try:
            send_fut = asyncio.run_coroutine_threadsafe(
                self._client._ws_manager.send(
                    {"cmd": cmd, "headers": {"req_id": req_id}, "body": body}
                ),
                self._ws_loop,
            )
            send_fut.result(timeout=10)
            ack = await asyncio.wait_for(fut, timeout=_UPLOAD_ACK_TIMEOUT)
        finally:
            self._upload_ack_futures.pop(req_id, None)

        errcode = ack.get("errcode", -1)
        if errcode != 0:
            raise RuntimeError(
                f"ws cmd={cmd} failed: errcode={errcode} errmsg={ack.get('errmsg')}"
            )
        return ack.get("body") or {}

    async def _upload_media_to_wecom(
        self, data: bytes, filename: str, media_type: str,
    ) -> Optional[str]:
        """三步分片上传，返回 media_id。"""
        if not self._upload_lock:
            return None

        total_size = len(data)
        md5 = hashlib.md5(data).hexdigest()
        chunks = [
            data[i: i + _UPLOAD_CHUNK_SIZE]
            for i in range(0, total_size, _UPLOAD_CHUNK_SIZE)
        ]
        total_chunks = len(chunks)

        async with self._upload_lock:
            try:
                # Step 1: init
                init_body = await self._send_ws_cmd(
                    _UPLOAD_CMD_INIT,
                    {
                        "type": media_type,
                        "filename": filename,
                        "total_size": total_size,
                        "total_chunks": total_chunks,
                        "md5": md5,
                    },
                )
                upload_id = init_body.get("upload_id", "")
                if not upload_id:
                    raise RuntimeError("empty upload_id")

                # Step 2: chunks
                for idx, chunk in enumerate(chunks):
                    await self._send_ws_cmd(
                        _UPLOAD_CMD_CHUNK,
                        {
                            "upload_id": upload_id,
                            "chunk_index": idx,
                            "base64_data": base64.b64encode(chunk).decode(),
                        },
                    )

                # Step 3: finish
                finish_body = await self._send_ws_cmd(
                    _UPLOAD_CMD_FINISH,
                    {"upload_id": upload_id},
                )
                media_id = finish_body.get("media_id", "")
                if not media_id:
                    raise RuntimeError("empty media_id")
                logger.info(
                    "wecom upload done: media_id=%s type=%s",
                    media_id[:20], media_type,
                )
                return media_id
            except Exception:
                logger.exception("upload_media_to_wecom failed: %s", filename[:60])
                return None

    async def _send_media_message(
        self, chatid: str, media_id: str, media_type: str,
    ) -> bool:
        """发送媒体消息到企微。"""
        if not self._client or not self._ws_loop:
            return False
        msgtype = media_type  # image/voice/video/file
        body = {"msgtype": msgtype, msgtype: {"media_id": media_id}}
        try:
            fut = asyncio.run_coroutine_threadsafe(
                self._client.send_message(chatid, body),
                self._ws_loop,
            )
            fut.result(timeout=10)
            return True
        except Exception:
            logger.exception("send_media_message failed chatid=%s", chatid[:20])
            return False

    async def _reply_stream(
        self,
        frame: Dict[str, Any],
        stream_id: str,
        content: str,
        finish: bool = False,
    ) -> None:
        """通过 WSClient reply_stream 发送流式回复。"""
        if not self._client or not self._ws_loop:
            return
        try:
            fut = asyncio.run_coroutine_threadsafe(
                self._client.reply_stream(frame, stream_id, content, finish=finish),
                self._ws_loop,
            )
            fut.result(timeout=10)
        except Exception:
            logger.warning(
                "bot %s reply_stream failed (finish=%s)",
                self.bot_id[:12], finish,
                exc_info=True,
            )

    async def _reply_text(self, frame: Dict[str, Any], text: str) -> None:
        """发送一次性文本回复（非流式）。"""
        stream_id = generate_req_id("stream")
        await self._reply_stream(frame, stream_id, text, finish=True)

    async def send_message(self, chatid: str, content: str, msg_type: str = "markdown") -> bool:
        """主动发送消息到企微（供 /messages/send 接口调用）。"""
        if not self._client or not self._ws_loop:
            return False
        try:
            body = {"msgtype": msg_type, msg_type: {"content": content}}
            fut = asyncio.run_coroutine_threadsafe(
                self._client.send_message(chatid, body),
                self._ws_loop,
            )
            fut.result(timeout=10)
            return True
        except Exception:
            logger.exception("bot %s send_message failed to %s", self.bot_id[:12], chatid)
            return False
