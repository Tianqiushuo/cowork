# -*- coding: utf-8 -*-
# pylint: disable=too-many-statements,too-many-branches
# pylint: disable=too-many-return-statements,too-many-instance-attributes
# pylint: disable=too-many-nested-blocks
# pylint: disable=protected-access  # bypass SDK MessageHandler filter
# pylint: disable=broad-exception-caught
"""WeCom (Enterprise WeChat) Channel.

Uses the aibot WebSocket SDK to receive messages from WeCom AI Bot.
Sends replies via the same WebSocket channel using stream mode
(reply_stream). Supports text, image, voice, file, and mixed messages.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import sys
import threading
from collections import OrderedDict
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

from agentscope_runtime.engine.schemas.agent_schemas import (
    AgentRequest,
    FileContent,
    ImageContent,
    RunStatus,
    TextContent,
    VideoContent,
)
import httpx
from aibot import WSClient, WSClientOptions, generate_req_id

from ....constant import DEFAULT_MEDIA_DIR
from ..base import (
    BaseChannel,
    ContentType,
    OnReplySent,
    OutgoingContentPart,
    ProcessHandler,
)
from .utils import compress_image_for_wecom, format_markdown_tables
from ..utils import split_text

logger = logging.getLogger(__name__)

# 企微 userid → 平台 user.user_code 校验失败时的固定回复（与数字同事后端 internal 一致）
_WECOM_DC_MSG_NOT_FOUND = (
    "找不到（首次使用请前往 信锐-数字人广场》创建用户信息后，在进行使用）"
)
_WECOM_DC_MSG_AMBIGUOUS = (
    "检测到您当前存在多个账号信息，请及时联系管理员处理"
)
_WECOM_DC_MSG_RESOLVE_UNAVAILABLE = "暂时无法连接平台服务，请稍后再试。"
_WECOM_DC_MSG_ORG_MISMATCH = (
    "您的账号与当前数字工作区不属于同一组织，无法使用。"
)
_WECOM_DC_MSG_WORKSPACE_NOT_FOUND = (
    "当前智能体未绑定数字工作区，请联系管理员。"
)
_WECOM_DC_MSG_USER_INACTIVE = "账号已停用，请联系管理员。"
_WECOM_GROUP_NOT_SUPPORTED = "当前机器人仅支持单聊，请在私聊中使用。"
_WECOM_DC_MSG_TEMPLATE_UNAVAILABLE = "当前应用暂不可用，请稍后再试或联系管理员。"
_WECOM_DC_MSG_PROVISION_FAILED = "系统繁忙，请稍后再试或联系管理员。"


def _json_to_ns(obj: Any) -> Any:
    """Recursively convert JSON dict/list to SimpleNamespace for renderer."""
    if isinstance(obj, dict):
        return SimpleNamespace(
            **{k: _json_to_ns(v) for k, v in obj.items()},
        )
    if isinstance(obj, list):
        return [_json_to_ns(x) for x in obj]
    return obj


def _wecom_dc_internal_base_url(
    internal_base: str,
    legacy_resolve_url: str,
) -> str:
    """WECOM_DC_INTERNAL_BASE 或与旧版 .../resolve-user 兼容。"""
    b = (internal_base or "").strip().rstrip("/")
    if b:
        return b
    leg = (legacy_resolve_url or "").strip()
    suf = "/resolve-user"
    if leg.endswith(suf):
        return leg[: -len(suf)].rstrip("/")
    return ""


# Max number of processed message_ids to keep for dedup.
_WECOM_PROCESSED_IDS_MAX = 2000

# Media upload via WebSocket long-connection.
_UPLOAD_CHUNK_SIZE = 512 * 1024  # 512 KB of raw data per chunk
_UPLOAD_CMD_INIT = "aibot_upload_media_init"
_UPLOAD_CMD_CHUNK = "aibot_upload_media_chunk"
_UPLOAD_CMD_FINISH = "aibot_upload_media_finish"
_UPLOAD_CMDS = (_UPLOAD_CMD_INIT, _UPLOAD_CMD_CHUNK, _UPLOAD_CMD_FINISH)
_UPLOAD_ACK_TIMEOUT = 30.0  # seconds to wait for each upload ack

# Map ContentType → wecom msgtype used in send_message.
_MEDIA_MSGTYPE: Dict[str, str] = {
    "image": "image",
    "voice": "voice",
    "video": "video",
    "file": "file",
}


class WecomChannel(BaseChannel):
    """WeCom AI Bot channel: WebSocket receive and send.

    Session: for single-chat session_id = wecom:<userid>, for group-chat
    wecom:group:<chatid>. The frame from the SDK is stored in meta so
    we can call reply_stream back through the same connection.
    """

    channel = "wecom"

    def __init__(
        self,
        process: ProcessHandler,
        enabled: bool,
        bot_id: str,
        secret: str,
        bot_prefix: str = "",
        media_dir: str = "",
        welcome_text: str = "",
        on_reply_sent: OnReplySent = None,
        show_tool_details: bool = False,
        filter_tool_messages: bool = True,
        filter_thinking: bool = True,
        dm_policy: str = "open",
        group_policy: str = "open",
        allow_from: Optional[List[str]] = None,
        deny_message: str = "",
        max_reconnect_attempts: int = -1,
        dc_internal_wecom_base: str = "",
        dc_resolve_user_url: str = "",
        dc_service_secret: str = "",
    ):
        super().__init__(
            process,
            on_reply_sent=on_reply_sent,
            show_tool_details=show_tool_details,
            filter_tool_messages=filter_tool_messages,
            filter_thinking=filter_thinking,
            dm_policy=dm_policy,
            group_policy=group_policy,
            allow_from=allow_from,
            deny_message=deny_message,
        )
        self.enabled = enabled
        self.bot_id = bot_id
        self.secret = secret
        self.bot_prefix = bot_prefix
        self.welcome_text = welcome_text
        self._media_dir = (
            Path(media_dir).expanduser() if media_dir else DEFAULT_MEDIA_DIR
        )
        self._max_reconnect_attempts = max_reconnect_attempts
        self._dc_internal_wecom_base = _wecom_dc_internal_base_url(
            dc_internal_wecom_base,
            dc_resolve_user_url,
        )
        self._dc_service_secret = dc_service_secret or ""

        self._client: Any = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._ws_loop: Optional[asyncio.AbstractEventLoop] = None
        self._ws_thread: Optional[threading.Thread] = None

        # message_id dedup (ordered dict, trimmed when over limit)
        self._processed_message_ids: OrderedDict[str, None] = OrderedDict()
        self._processed_ids_lock = threading.Lock()

        # pending upload-ack futures: req_id -> Future[WsFrame]
        self._upload_ack_futures: Dict[str, "asyncio.Future[Any]"] = {}
        self._upload_lock: Optional[asyncio.Lock] = None  # init in start()

        # Main-loop task: periodic WS check so idle sessions still receive pushes
        # after AiBotSDK stops the heartbeat timer (see _wecom_ws_periodic_keepalive).
        self._ws_keepalive_task: Optional[asyncio.Task[None]] = None
        self._ws_keepalive_interval = max(
            15.0,
            float(os.getenv("WECOM_WS_KEEPALIVE_INTERVAL", "40")),
        )

    @classmethod
    def from_env(
        cls,
        process: ProcessHandler,
        on_reply_sent: OnReplySent = None,
    ) -> "WecomChannel":
        allow_from_env = os.getenv("WECOM_ALLOW_FROM", "")
        allow_from = (
            [s.strip() for s in allow_from_env.split(",") if s.strip()]
            if allow_from_env
            else []
        )
        return cls(
            process=process,
            enabled=os.getenv("WECOM_CHANNEL_ENABLED", "0") == "1",
            bot_id=os.getenv("WECOM_BOT_ID", ""),
            secret=os.getenv("WECOM_SECRET", ""),
            bot_prefix=os.getenv("WECOM_BOT_PREFIX", ""),
            media_dir=os.getenv("WECOM_MEDIA_DIR", ""),
            on_reply_sent=on_reply_sent,
            dm_policy=os.getenv("WECOM_DM_POLICY", "open"),
            group_policy=os.getenv("WECOM_GROUP_POLICY", "open"),
            allow_from=allow_from,
            deny_message=os.getenv("WECOM_DENY_MESSAGE", ""),
            max_reconnect_attempts=int(
                os.getenv("WECOM_MAX_RECONNECT_ATTEMPTS", "-1"),
            ),
            dc_internal_wecom_base=os.getenv("WECOM_DC_INTERNAL_BASE", ""),
            dc_resolve_user_url=os.getenv("WECOM_DC_RESOLVE_USER_URL", ""),
            dc_service_secret=os.getenv("WECOM_DC_SERVICE_SECRET", ""),
            show_tool_details=os.getenv("WECOM_SHOW_TOOL_DETAILS", "0") == "1",
            filter_tool_messages=os.getenv("WECOM_FILTER_TOOL_MESSAGES", "1")
            != "0",
            filter_thinking=os.getenv("WECOM_FILTER_THINKING", "1") != "0",
        )

    @classmethod
    def from_config(
        cls,
        process: ProcessHandler,
        config: Any,
        on_reply_sent: OnReplySent = None,
        show_tool_details: bool = False,
        filter_tool_messages: bool = True,
        filter_thinking: bool = True,
    ) -> "WecomChannel":
        # Workspace YAML 常不写 dc_*；与 from_env 对齐，空则回退到进程环境变量
        # （否则 im-auth 被静默跳过，.dc_platform_authorization 不会出现）
        cfg_dc_base = (getattr(config, "dc_internal_wecom_base", None) or "").strip()
        cfg_dc_resolve = (getattr(config, "dc_resolve_user_url", None) or "").strip()
        cfg_dc_secret = (getattr(config, "dc_service_secret", None) or "").strip()
        return cls(
            process=process,
            enabled=getattr(config, "enabled", False),
            bot_id=getattr(config, "bot_id", "") or "",
            secret=getattr(config, "secret", "") or "",
            bot_prefix=getattr(config, "bot_prefix", "") or "",
            media_dir=getattr(config, "media_dir", None) or "",
            welcome_text=getattr(config, "welcome_text", "") or "",
            on_reply_sent=on_reply_sent,
            show_tool_details=show_tool_details,
            filter_tool_messages=filter_tool_messages,
            filter_thinking=filter_thinking,
            dm_policy=getattr(config, "dm_policy", "open") or "open",
            group_policy=getattr(config, "group_policy", "open") or "open",
            allow_from=getattr(config, "allow_from", []) or [],
            deny_message=getattr(config, "deny_message", "") or "",
            max_reconnect_attempts=int(
                (
                    -1
                    if getattr(config, "max_reconnect_attempts", None) is None
                    else getattr(config, "max_reconnect_attempts")
                ),
            ),
            dc_internal_wecom_base=cfg_dc_base
            or os.getenv("WECOM_DC_INTERNAL_BASE", "").strip(),
            dc_resolve_user_url=cfg_dc_resolve
            or os.getenv("WECOM_DC_RESOLVE_USER_URL", "").strip(),
            dc_service_secret=cfg_dc_secret
            or os.getenv("WECOM_DC_SERVICE_SECRET", "").strip(),
        )

    # ------------------------------------------------------------------
    # Session / handle helpers
    # ------------------------------------------------------------------

    async def _dc_platform_wecom_prepare_meta(
        self,
        sender_id: str,
        meta: Dict[str, Any],
    ) -> Optional[str]:
        """调用数字同事 ``/im-auth``：校验 user_code、签发 JWT、写 .dc_platform_authorization。

        在 ``meta`` 中写入 ``dc_platform_authorization``，并标记回合结束后 ``clear-im-auth``。
        未配置 ``WECOM_DC_INTERNAL_BASE``（或兼容的旧 resolve URL）与 secret 时跳过。
        返回需回复给用户的中文文案；``None`` 表示可继续处理。
        """
        base = (self._dc_internal_wecom_base or "").strip().rstrip("/")
        secret = (self._dc_service_secret or "").strip()
        if not base or not secret:
            logger.debug(
                "wecom dc im-auth skipped: set WECOM_DC_INTERNAL_BASE "
                "(or WECOM_DC_RESOLVE_USER_URL) and WECOM_DC_SERVICE_SECRET "
                "in env or workspace channel config",
            )
            return None

        agent_id = (
            getattr(self._workspace, "agent_id", None) if self._workspace else None
        )
        if not agent_id:
            logger.warning("wecom dc im-auth: no workspace.agent_id")
            return _WECOM_DC_MSG_WORKSPACE_NOT_FOUND

        im_auth_url = f"{base}/im-auth"
        try:
            async with httpx.AsyncClient(
                timeout=10.0,
                follow_redirects=True,
            ) as client:
                resp = await client.post(
                    im_auth_url,
                    json={"wecom_userid": sender_id},
                    headers={
                        "X-Service-Secret": secret,
                        "X-Agent-Id": agent_id,
                    },
                )
        except Exception:
            logger.warning("wecom dc im-auth: request failed", exc_info=True)
            return _WECOM_DC_MSG_RESOLVE_UNAVAILABLE

        if resp.status_code != 200:
            logger.warning(
                "wecom dc im-auth: HTTP %s url=%s body=%s "
                "(数字同事 FastAPI 应为 POST /api/v1/internal/wecom/im-auth；"
                "若经网关，需放行该路径)",
                resp.status_code,
                im_auth_url,
                (resp.text or "")[:200],
            )
            return _WECOM_DC_MSG_RESOLVE_UNAVAILABLE

        content_type = (resp.headers.get("content-type") or "").split(";")[0].strip()
        raw = (resp.text or "").strip()
        if raw.startswith("\ufeff"):
            raw = raw.lstrip("\ufeff").lstrip()
        data: Optional[Dict[str, Any]] = None
        if not raw:
            logger.warning(
                "wecom dc im-auth: empty body (HTTP 200) url=%s "
                "content-type=%s — 请确认 dc_internal_wecom_base 指向正在监听"
                " 的数字同事 FastAPI（端口与路径须一致，例如 "
                "http://127.0.0.1:8001/api/v1/internal/wecom）",
                im_auth_url,
                content_type or "(none)",
            )
            return _WECOM_DC_MSG_RESOLVE_UNAVAILABLE
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            preview = raw[:500].replace("\n", " ")
            logger.warning(
                "wecom dc im-auth: invalid JSON url=%s content-type=%s "
                "body_len=%s preview=%r "
                "(多为连错端口/反代返回了 HTML；应用 curl -sS -X POST %s "
                "-H 'Content-Type: application/json' -d '{}' 核对返回是否为 JSON)",
                im_auth_url,
                content_type or "(none)",
                len(raw),
                preview,
                im_auth_url,
            )
            return _WECOM_DC_MSG_RESOLVE_UNAVAILABLE
        if not isinstance(parsed, dict):
            logger.warning(
                "wecom dc im-auth: JSON root must be object, got %s url=%s",
                type(parsed).__name__,
                im_auth_url,
            )
            return _WECOM_DC_MSG_RESOLVE_UNAVAILABLE
        data = parsed

        status = data.get("status")
        if status == "ok":
            auth = (data.get("authorization") or "").strip()
            if not auth:
                logger.warning("wecom dc im-auth: ok but empty authorization")
                return _WECOM_DC_MSG_RESOLVE_UNAVAILABLE
            meta["dc_platform_authorization"] = auth
            meta["_dc_im_auth_cleanup"] = True
            tgt = (data.get("target_agent_id") or "").strip()
            if tgt:
                meta["dc_target_agent_id"] = tgt
                meta["dc_clear_target_agent_id"] = tgt
            return None
        user_msg = (data.get("user_message") or "").strip()
        if user_msg:
            return user_msg
        if status == "not_found":
            return _WECOM_DC_MSG_NOT_FOUND
        if status == "ambiguous":
            return _WECOM_DC_MSG_AMBIGUOUS
        if status == "org_mismatch":
            return _WECOM_DC_MSG_ORG_MISMATCH
        if status == "workspace_not_found":
            return _WECOM_DC_MSG_WORKSPACE_NOT_FOUND
        if status == "user_inactive":
            return _WECOM_DC_MSG_USER_INACTIVE
        if status == "template_unavailable":
            return _WECOM_DC_MSG_TEMPLATE_UNAVAILABLE
        if status == "provision_failed":
            return _WECOM_DC_MSG_PROVISION_FAILED
        logger.warning("wecom dc im-auth: unexpected payload %s", data)
        return _WECOM_DC_MSG_RESOLVE_UNAVAILABLE

    async def _after_agent_round_for_payload_meta(
        self,
        send_meta: Optional[Dict[str, Any]],
    ) -> None:
        await super()._after_agent_round_for_payload_meta(send_meta)
        if not send_meta or not send_meta.get("_dc_im_auth_cleanup"):
            return
        base = (self._dc_internal_wecom_base or "").strip().rstrip("/")
        secret = (self._dc_service_secret or "").strip()
        wid = (
            getattr(self._workspace, "agent_id", None) if self._workspace else None
        )
        if not base or not secret or not wid:
            return
        clear_url = f"{base}/clear-im-auth"
        clear_tgt = (
            (send_meta.get("dc_clear_target_agent_id") or "").strip()
            if send_meta
            else ""
        )
        headers = {
            "X-Service-Secret": secret,
            "X-Agent-Id": wid,
        }
        if clear_tgt:
            headers["X-Target-Agent-Id"] = clear_tgt
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                await client.post(clear_url, headers=headers)
        except Exception:
            logger.warning("wecom dc clear-im-auth failed", exc_info=True)

    def resolve_session_id(
        self,
        sender_id: str,
        channel_meta: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Build session_id from meta or sender_id."""
        meta = channel_meta or {}
        chatid = (meta.get("wecom_chatid") or "").strip()
        chat_type = (meta.get("wecom_chat_type") or "single").strip()
        if chat_type == "group" and chatid:
            return f"wecom:group:{chatid}"
        if sender_id:
            return f"wecom:{sender_id}"
        return f"wecom:{chatid or 'unknown'}"

    @staticmethod
    def _parse_chatid_from_handle(to_handle: str) -> str:
        """Extract chatid/userid from a to_handle string.

        - ``wecom:group:<chatid>`` → ``<chatid>``
        - ``wecom:<userid>``       → ``<userid>``
        """
        h = (to_handle or "").strip()
        if h.startswith("wecom:group:"):
            return h.removeprefix("wecom:group:")
        if h.startswith("wecom:"):
            return h.removeprefix("wecom:")
        return h

    def _effective_wecom_recipient(
        self,
        meta: Optional[Dict[str, Any]],
        to_handle: str,
    ) -> str:
        """Target for send_message: chatid, else single-chat sender userid, else handle."""
        m = meta or {}
        cid = (m.get("wecom_chatid") or "").strip()
        if cid:
            return cid
        if not m.get("is_group"):
            sid = (m.get("wecom_sender_id") or "").strip()
            if sid:
                return sid
        return (self._parse_chatid_from_handle(to_handle) or "").strip()

    def to_handle_from_target(self, *, user_id: str, session_id: str) -> str:
        """Return send handle; session_id takes priority."""
        return session_id or f"wecom:{user_id}"

    def get_to_handle_from_request(self, request: Any) -> str:
        session_id = getattr(request, "session_id", "") or ""
        user_id = getattr(request, "user_id", "") or ""
        return session_id or f"wecom:{user_id}"

    def get_on_reply_sent_args(
        self,
        request: Any,
        to_handle: str,
    ) -> tuple:
        return (
            getattr(request, "user_id", "") or "",
            getattr(request, "session_id", "") or "",
        )

    def build_agent_request_from_native(
        self,
        native_payload: Any,
    ) -> "AgentRequest":
        """Build AgentRequest from a wecom native dict."""
        payload = native_payload if isinstance(native_payload, dict) else {}
        channel_id = payload.get("channel_id") or self.channel
        sender_id = payload.get("sender_id") or ""
        content_parts = payload.get("content_parts") or []
        meta = payload.get("meta") or {}
        session_id = payload.get("session_id") or self.resolve_session_id(
            sender_id,
            meta,
        )
        user_id = payload["user_id"] if "user_id" in payload else sender_id
        request = self.build_agent_request_from_user_content(
            channel_id=channel_id,
            sender_id=user_id,
            session_id=session_id,
            content_parts=content_parts,
            channel_meta=meta,
        )
        setattr(request, "channel_meta", meta)
        return request

    def merge_native_items(self, items: List[Any]) -> Any:
        """Merge same-session native payloads: concat content_parts."""
        if not items:
            return None
        first = items[0] if isinstance(items[0], dict) else {}
        merged_parts: List[Any] = []
        for it in items:
            p = it if isinstance(it, dict) else {}
            merged_parts.extend(p.get("content_parts") or [])
        last = items[-1] if isinstance(items[-1], dict) else {}
        return {
            "channel_id": first.get("channel_id") or self.channel,
            "sender_id": last.get(
                "sender_id",
                first.get("sender_id", ""),
            ),
            "user_id": last.get("user_id", first.get("user_id", "")),
            "session_id": last.get(
                "session_id",
                first.get("session_id", ""),
            ),
            "content_parts": merged_parts,
            "meta": dict(last.get("meta") or {}),
        }

    def _copaw_loopback_api_base(self) -> str:
        return (
            os.getenv("COPAW_LOOPBACK_API_BASE", "http://127.0.0.1:8088")
            .strip()
            .rstrip("/")
        )

    async def _consume_one_request(self, payload: Any) -> None:
        if isinstance(payload, dict):
            meta = payload.get("meta") or {}
            tid = (meta.get("dc_target_agent_id") or "").strip()
            if tid:
                await self._consume_via_remote_copaw_agent(payload, tid)
                return
        await super()._consume_one_request(payload)

    async def _consume_via_remote_copaw_agent(
        self,
        payload: dict,
        target_agent_id: str,
    ) -> None:
        """广场企微网关：将对话转发到用户专属 CoPaw agent 的 console/chat SSE。"""
        request = self._payload_to_request(payload)
        if isinstance(payload, dict):
            send_meta = dict(payload.get("meta") or {})
            if payload.get("session_webhook"):
                send_meta["session_webhook"] = payload["session_webhook"]
        else:
            send_meta = getattr(request, "channel_meta", None) or {}

        bot_prefix = getattr(self, "bot_prefix", "") or ""
        if bot_prefix and "bot_prefix" not in send_meta:
            send_meta = {**send_meta, "bot_prefix": bot_prefix}

        to_handle = self.get_to_handle_from_request(request)
        await self._before_consume_process(request)

        # 远程推理耗时期间 SDK 可能停心跳/断链；先发制人拉活 WS，降低「Heartbeat
        # timer stopped」后收不到下一条推送的概率（发送侧仍有 _send_message_resilient）。
        if not await self._ensure_wecom_ws_alive():
            logger.warning(
                "wecom plaza: WebSocket not ready before remote chat "
                "(user may get no reply if push channel stays dead)",
            )

        base = self._copaw_loopback_api_base()
        url = f"{base}/api/agents/{target_agent_id}/console/chat"

        try:
            body = request.model_dump(mode="json", exclude_none=True)
        except Exception:
            logger.exception("wecom plaza proxy: model_dump failed")
            await self._on_consume_error(request, to_handle, "Internal error")
            await self._after_agent_round_for_payload_meta(send_meta)
            return

        remote_meta = dict(send_meta)
        remote_meta.pop("wecom_frame", None)
        remote_meta.pop("wecom_processing_stream_id", None)
        body["meta"] = remote_meta
        body["stream"] = True
        body["reconnect"] = False

        last_response: Any = None
        try:
            timeout = httpx.Timeout(600.0, connect=30.0)
            async with httpx.AsyncClient(timeout=timeout) as client:
                async with client.stream("POST", url, json=body) as resp:
                    if resp.status_code != 200:
                        raw = (await resp.aread())[:800]
                        logger.warning(
                            "wecom plaza proxy: HTTP %s body=%s",
                            resp.status_code,
                            raw.decode("utf-8", errors="replace"),
                        )
                        await self._on_consume_error(
                            request,
                            to_handle,
                            "Agent request failed",
                        )
                        return

                    buf = ""
                    async for chunk in resp.aiter_text():
                        buf += chunk
                        while "\n\n" in buf:
                            block, buf = buf.split("\n\n", 1)
                            for line in block.split("\n"):
                                line_st = line.strip()
                                if not line_st.startswith("data:"):
                                    continue
                                raw_json = line_st[5:].strip()
                                if not raw_json or raw_json == "[DONE]":
                                    continue
                                try:
                                    ev_dict = json.loads(raw_json)
                                except json.JSONDecodeError:
                                    continue
                                event = _json_to_ns(ev_dict)
                                obj = getattr(event, "object", None)
                                status = getattr(event, "status", None)
                                done = status in (
                                    RunStatus.Completed,
                                    "completed",
                                )
                                if obj == "message" and done:
                                    await self.on_event_message_completed(
                                        request,
                                        to_handle,
                                        event,
                                        send_meta,
                                    )
                                elif obj == "response":
                                    last_response = event
                                    await self.on_event_response(
                                        request,
                                        event,
                                    )

            err_msg = self._get_response_error_message(last_response)
            if err_msg:
                await self._on_consume_error(
                    request,
                    to_handle,
                    f"Error: {err_msg}",
                )
            if self._on_reply_sent:
                args = self.get_on_reply_sent_args(request, to_handle)
                self._on_reply_sent(self.channel, *args)
        except Exception:
            logger.exception("wecom plaza proxy failed")
            await self._on_consume_error(
                request,
                to_handle,
                "Internal error",
            )
        finally:
            await self._after_agent_round_for_payload_meta(send_meta)
            # Long console/chat SSE 结束后 SDK 常已停心跳；不拉活则企微侧可能不再推送，
            # 用户发消息网关收不到 → 无回复。
            try:
                if not await self._ensure_wecom_ws_alive():
                    logger.warning(
                        "wecom plaza: post-round WebSocket recovery failed "
                        "(idle messages may not be delivered until reconnect)",
                    )
            except Exception:
                logger.debug(
                    "wecom plaza: post-round ensure ws failed",
                    exc_info=True,
                )

    # ------------------------------------------------------------------
    # Message dedup helper
    # ------------------------------------------------------------------

    def _is_duplicate(self, msg_id: str) -> bool:
        """Return True if msg_id was already seen; record it."""
        with self._processed_ids_lock:
            if msg_id in self._processed_message_ids:
                return True
            self._processed_message_ids[msg_id] = None
            while len(self._processed_message_ids) > _WECOM_PROCESSED_IDS_MAX:
                self._processed_message_ids.popitem(last=False)
        return False

    # ------------------------------------------------------------------
    # Incoming message handlers (called from WS thread, dispatch to loop)
    # ------------------------------------------------------------------

    def _on_message_sync(self, frame: Any) -> None:
        """Sync handler called from SDK event; dispatches to async loop."""
        if not self._loop or not self._loop.is_running():
            logger.warning("wecom: main loop not set/running, drop message")
            return
        asyncio.run_coroutine_threadsafe(
            self._on_message(frame),
            self._loop,
        )

    async def _on_message(self, frame: Any) -> None:
        """Parse and enqueue one incoming message."""
        try:
            body = frame.get("body") or {}
            msgtype = body.get("msgtype") or ""
            sender_id = (body.get("from") or {}).get("userid", "")
            chatid = body.get("chatid", "")
            chat_type = body.get("chattype", "single")

            # Build unique message id for dedup
            msg_id = (
                body.get("msgid") or ""
            ) or f"{sender_id}_{body.get('send_time', '')}"
            if msg_id and self._is_duplicate(msg_id):
                return

            content_parts: List[Any] = []
            text_parts: List[str] = []

            if msgtype == "text":
                text = (body.get("text") or {}).get("content", "").strip()
                if text:
                    text_parts.append(text)

            elif msgtype == "image":
                img_info = body.get("image") or {}
                url = img_info.get("url") or ""
                aes_key = img_info.get("aeskey") or ""
                if url:
                    path = await self._download_media(
                        url,
                        aes_key=aes_key,
                        filename_hint="image.jpg",
                    )
                    if path:
                        content_parts.append(
                            ImageContent(
                                type=ContentType.IMAGE,
                                image_url=path,
                            ),
                        )
                    else:
                        text_parts.append("[image: download failed]")
                else:
                    text_parts.append("[image: no url]")

            elif msgtype == "voice":
                voice_info = body.get("voice") or {}
                # Use ASR text from WeCom; no need to download audio
                asr_text = voice_info.get("content", "").strip()
                if asr_text:
                    text_parts.append(asr_text)
                else:
                    text_parts.append("[voice: no text]")

            elif msgtype == "file":
                file_info = body.get("file") or {}
                url = file_info.get("url") or ""
                aes_key = file_info.get("aeskey") or ""
                filename = file_info.get("filename") or "file.bin"
                if url:
                    path = await self._download_media(
                        url,
                        aes_key=aes_key,
                        filename_hint=filename,
                    )
                    if path:
                        content_parts.append(
                            FileContent(
                                type=ContentType.FILE,
                                file_url=path,
                            ),
                        )
                    else:
                        text_parts.append("[file: download failed]")
                else:
                    text_parts.append("[file: no url]")

            elif msgtype == "video":
                video_info = body.get("video") or {}
                url = video_info.get("url") or ""
                aes_key = video_info.get("aeskey") or ""
                if url:
                    path = await self._download_media(
                        url,
                        aes_key=aes_key,
                        filename_hint="video.mp4",
                    )
                    if path:
                        content_parts.append(
                            VideoContent(
                                type=ContentType.VIDEO,
                                video_url=path,
                            ),
                        )
                    else:
                        text_parts.append("[video: download failed]")
                else:
                    text_parts.append("[video: no url]")

            elif msgtype == "mixed":
                # Mixed: list of items, each has msgtype, text or image
                mixed_items = body.get("mixed", {}).get("msg_item", [])
                for item in mixed_items:
                    itype = item.get("msgtype") or ""
                    if itype == "text":
                        t = item.get("text", {}).get("content", "").strip()
                        if t:
                            text_parts.append(t)
                    elif itype == "image":
                        img = item.get("image") or {}
                        url = img.get("url") or ""
                        aes_key = img.get("aeskey") or ""
                        if url:
                            path = await self._download_media(
                                url,
                                aes_key=aes_key,
                                filename_hint="image.jpg",
                            )
                            if path:
                                content_parts.append(
                                    ImageContent(
                                        type=ContentType.IMAGE,
                                        image_url=path,
                                    ),
                                )
                            else:
                                text_parts.append("[image: download failed]")
            else:
                text_parts.append(f"[{msgtype}]")

            text = "\n".join(text_parts).strip()
            if text:
                content_parts.insert(
                    0,
                    TextContent(type=ContentType.TEXT, text=text),
                )
            if not content_parts:
                return

            is_group = chat_type == "group"
            meta: Dict[str, Any] = {
                "wecom_sender_id": sender_id,
                "wecom_chatid": chatid,
                "wecom_chat_type": chat_type,
                "wecom_frame": frame,
                "is_group": is_group,
            }

            if is_group:
                logger.info(
                    "wecom: group chat not supported chatid=%s",
                    (chatid or "")[:20],
                )
                await self._send_text_via_frame(
                    frame,
                    _WECOM_GROUP_NOT_SUPPORTED,
                    fallback_chatid=chatid,
                )
                return

            allowed, error_msg = self._check_allowlist(sender_id, is_group)
            if not allowed:
                logger.info(
                    "wecom allowlist blocked: sender=%s is_group=%s",
                    sender_id,
                    is_group,
                )
                await self._send_text_via_frame(
                    frame,
                    error_msg or "Access denied.",
                    fallback_chatid=chatid,
                )
                return

            block_msg = await self._dc_platform_wecom_prepare_meta(sender_id, meta)
            if block_msg:
                await self._send_text_via_frame(
                    frame,
                    block_msg,
                    fallback_chatid=chatid,
                )
                return

            # Send "processing" indicator only if message has text content
            processing_stream_id = ""
            if text_parts and self._client:
                processing_stream_id = generate_req_id("stream")
                try:
                    await self._client.reply_stream(
                        frame,
                        stream_id=processing_stream_id,
                        content="🤔 Thinking...",
                        finish=False,
                    )
                except Exception:
                    logger.debug("wecom failed to send processing indicator")

            session_id = self.resolve_session_id(sender_id, meta)
            if processing_stream_id:
                meta["wecom_processing_stream_id"] = processing_stream_id
            native = {
                "channel_id": self.channel,
                "sender_id": sender_id,
                # Group chats share one session; omit user_id so the
                # session file is keyed by session_id only.
                "user_id": "" if is_group else sender_id,
                "session_id": session_id,
                "content_parts": content_parts,
                "meta": meta,
            }
            logger.info(
                "wecom recv: sender=%s chatid=%s msgtype=%s text_len=%s",
                sender_id[:20],
                (chatid or "")[:20],
                msgtype,
                len(text),
            )
            if self._enqueue is not None:
                self._enqueue(native)
        except Exception:
            logger.exception("wecom _on_message failed")

    def _on_enter_chat_sync(self, frame: Any) -> None:
        """Sync handler called from SDK event; dispatches to async loop."""
        if not self._loop or not self._loop.is_running():
            logger.warning("wecom: main loop not set/running, drop enter_chat")
            return
        asyncio.run_coroutine_threadsafe(
            self._on_enter_chat(frame),
            self._loop,
        )

    async def _on_enter_chat(self, frame: Any) -> None:
        """Handle enter_chat event; send welcome reply if configured."""
        logger.info("wecom enter_chat event")
        if not self.welcome_text or not self._client:
            return
        await self._client.reply_welcome(
            frame,
            {"msgtype": "text", "text": {"content": self.welcome_text}},
        )

    # ------------------------------------------------------------------
    # File download helper
    # ------------------------------------------------------------------

    async def _download_media(
        self,
        url: str,
        aes_key: str = "",
        filename_hint: str = "file.bin",
    ) -> Optional[str]:
        """Download (and optionally decrypt) media; return local path."""
        if not self._client:
            return None
        try:
            data, filename = await self._client.download_file(
                url,
                aes_key or None,
            )
            fn = filename or filename_hint
            # Determine extension from hint if file has none
            hint_ext = Path(filename_hint).suffix
            if hint_ext and Path(fn).suffix in ("", ".bin", ".file"):
                fn = (Path(fn).stem or "file") + hint_ext
            self._media_dir.mkdir(parents=True, exist_ok=True)
            safe_name = (
                "".join(c for c in fn if c.isalnum() or c in "-_.") or "media"
            )
            url_hash = hashlib.md5(url.encode()).hexdigest()[:8]
            path = self._media_dir / f"wecom_{url_hash}_{safe_name}"
            path.write_bytes(data)
            return str(path)
        except Exception:
            logger.exception("wecom _download_media failed url=%s", url[:60])
            return None

    # ------------------------------------------------------------------
    # Send helpers
    # ------------------------------------------------------------------

    async def _send_ws_cmd(
        self,
        cmd: str,
        body: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Send a raw WebSocket command frame and await the ack.

        Returns the ack frame body dict, or raises on timeout / error.
        """
        req_id = generate_req_id(cmd)
        loop = asyncio.get_event_loop()
        fut: asyncio.Future[Any] = loop.create_future()
        self._upload_ack_futures[req_id] = fut
        try:
            await self._client._ws_manager.send(
                {"cmd": cmd, "headers": {"req_id": req_id}, "body": body},
            )
            ack = await asyncio.wait_for(
                asyncio.shield(fut),
                timeout=_UPLOAD_ACK_TIMEOUT,
            )
        finally:
            self._upload_ack_futures.pop(req_id, None)
        errcode = ack.get("errcode", -1)
        if errcode != 0:
            raise RuntimeError(
                f"wecom upload cmd={cmd} failed: "
                f"errcode={errcode} errmsg={ack.get('errmsg')}",
            )
        return ack.get("body") or {}

    async def _upload_media(  # pylint: disable=too-many-locals
        self,
        path: str,
        media_type: str,
    ) -> Optional[str]:
        """Upload a local file via WebSocket chunks; return media_id.

        Args:
            path: Local file path (may have file:// prefix).
            media_type: One of image / voice / video / file.
        Returns:
            media_id string, or None on failure.
        """
        if not self._client or not self._upload_lock:
            return None
        # Strip file:// prefix
        local = path.removeprefix("file://")
        p = Path(local)
        if not p.is_file():
            logger.warning("wecom upload: file not found: %s", local[:80])
            return None

        # Compress image if needed (WeCom has 2MB limit)
        if media_type == "image":
            data, filename = compress_image_for_wecom(local)
        else:
            data = p.read_bytes()
            filename = p.name

        total_size = len(data)
        md5 = hashlib.md5(data).hexdigest()

        # Split into chunks
        chunks: List[bytes] = [
            data[i : i + _UPLOAD_CHUNK_SIZE]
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
                    raise RuntimeError("wecom upload: empty upload_id")
                logger.debug(
                    "wecom upload init: upload_id=%s chunks=%d",
                    upload_id[:20],
                    total_chunks,
                )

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
                    raise RuntimeError("wecom upload: empty media_id")
                logger.info(
                    "wecom upload done: media_id=%s type=%s",
                    media_id[:20],
                    media_type,
                )
                return media_id
            except Exception:
                logger.exception(
                    "wecom _upload_media failed path=%s",
                    local[:60],
                )
                return None

    async def _send_media_part(
        self,
        chatid: str,
        part: OutgoingContentPart,
        frame: Any,
    ) -> None:
        """Upload a media part and send it via send_message."""
        pt = getattr(part, "type", None)
        if pt == ContentType.IMAGE:
            raw_path = getattr(part, "image_url", "") or ""
            media_type = "image"
        elif pt == ContentType.AUDIO:
            # AudioContent stores path/URL in .data (not .file_url)
            raw_path = (
                getattr(part, "data", "")
                or getattr(part, "file_url", "")
                or ""
            )
            # WeCom voice only supports AMR; send other formats as file.
            _local = raw_path.removeprefix("file://")
            media_type = (
                "voice" if Path(_local).suffix.lower() == ".amr" else "file"
            )
        elif pt == ContentType.VIDEO:
            raw_path = getattr(part, "video_url", "") or ""
            media_type = "video"
        elif pt == ContentType.FILE:
            raw_path = getattr(part, "file_url", "") or ""
            media_type = "file"
        else:
            return

        if not raw_path:
            return

        media_id = await self._upload_media(raw_path, media_type)
        if not media_id:
            logger.warning("wecom: upload failed, skipping media part")
            return

        msgtype = _MEDIA_MSGTYPE.get(media_type, "file")
        msg_body: Dict[str, Any] = {
            "msgtype": msgtype,
            msgtype: {"media_id": media_id},
        }

        if frame:
            try:
                await self._client.reply(
                    frame,
                    {"msgtype": msgtype, msgtype: {"media_id": media_id}},
                )
            except Exception:
                logger.exception("wecom send media via reply failed")
        elif chatid and self._client:
            try:
                await self._send_message_resilient(chatid, msg_body)
            except Exception:
                logger.exception(
                    "wecom send media via send_message failed chatid=%s",
                    chatid[:20],
                )

    def _is_wecom_ws_send_dead_error(self, exc: BaseException) -> bool:
        """True when SDK refuses send because the long connection is gone."""
        msg = str(exc).lower()
        return "websocket not connected" in msg or (
            "not connected" in msg and "unable to send" in msg
        )

    @staticmethod
    def _sdk_ws_is_open(ws: Any) -> bool:
        """Best-effort check for aibot / websockets client socket."""
        if ws is None:
            return False
        if getattr(ws, "closed", False):
            return False
        open_prop = getattr(ws, "open", None)
        if open_prop is not None:
            return bool(open_prop)
        return True

    @staticmethod
    def _try_restart_sdk_heartbeat(ws_mgr: Any) -> None:
        """Restart AiBotSDK heartbeat timer if the socket is up but timer stopped."""
        start = getattr(ws_mgr, "_start_heartbeat", None)
        if not callable(start):
            return
        try:
            start()
        except Exception:
            logger.debug("wecom: SDK _start_heartbeat failed", exc_info=True)

    async def _wecom_ws_periodic_keepalive(self) -> None:
        """While channel runs, periodically ensure WS + heartbeat (idle push path)."""
        try:
            while True:
                await asyncio.sleep(self._ws_keepalive_interval)
                try:
                    if not await self._ensure_wecom_ws_alive():
                        logger.info(
                            "wecom periodic keepalive: socket not ready "
                            "(will retry in %ss)",
                            self._ws_keepalive_interval,
                        )
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.debug(
                        "wecom periodic keepalive failed",
                        exc_info=True,
                    )
        except asyncio.CancelledError:
            pass

    async def _ensure_wecom_ws_alive(self, timeout: float = 25.0) -> bool:
        """Run reconnect on the SDK thread and wait until the socket is open.

        Console→企微转发跑在主 asyncio loop，而 WS 在独立线程；长时间推理后链路
        常已断开，Web 端会走新 HTTP 请求故无感，纯企微需在此显式拉活连接。
        """
        if not self._client or not self._ws_loop or not self._ws_loop.is_running():
            return False

        async def _on_ws_loop() -> bool:
            ws_mgr = self._client._ws_manager
            if self._sdk_ws_is_open(getattr(ws_mgr, "_ws", None)):
                self._try_restart_sdk_heartbeat(ws_mgr)
                return True
            sched = getattr(ws_mgr, "_schedule_reconnect", None)
            if callable(sched):
                try:
                    await sched()
                except Exception:
                    logger.debug("wecom _schedule_reconnect raised", exc_info=True)
            interval = 0.2
            steps = max(1, int(timeout / interval))
            for _ in range(steps):
                if self._sdk_ws_is_open(getattr(ws_mgr, "_ws", None)):
                    self._try_restart_sdk_heartbeat(ws_mgr)
                    return True
                await asyncio.sleep(interval)
            return False

        try:
            fut = asyncio.run_coroutine_threadsafe(
                _on_ws_loop(),
                self._ws_loop,
            )
            return bool(
                await asyncio.wait_for(
                    asyncio.wrap_future(fut),
                    timeout=timeout + 5.0,
                ),
            )
        except (asyncio.TimeoutError, asyncio.CancelledError):
            logger.warning("wecom: ensure ws alive timed out")
            return False
        except Exception:
            logger.warning("wecom: ensure ws alive failed", exc_info=True)
            return False

    async def _send_message_resilient(
        self,
        chatid: str,
        msg_body: Dict[str, Any],
    ) -> None:
        """send_message with reconnect+retry when the long connection is dead."""
        if not self._client:
            raise RuntimeError("wecom client not initialized")
        cid = (chatid or "").strip()
        if not cid:
            raise RuntimeError("wecom send_message: empty chatid")
        try:
            await self._client.send_message(cid, msg_body)
            return
        except Exception as e:
            if not self._is_wecom_ws_send_dead_error(e):
                raise
        logger.warning(
            "wecom: send_message ws dead, reconnecting chatid=%s",
            cid[:24],
        )
        if not await self._ensure_wecom_ws_alive():
            raise RuntimeError(
                "wecom WebSocket not connected and reconnect failed",
            ) from None
        await self._client.send_message(cid, msg_body)

    async def _send_text_via_frame(
        self,
        frame: Any,
        text: str,
        stream_id: str = "",
        *,
        fallback_chatid: str = "",
    ) -> None:
        """Send a text reply using the SDK reply method (stream finish).

        If the WebSocket drops while the agent is thinking (common), fall back
        to ``send_message(chatid)`` so the user still gets a reply.

        Args:
            frame: WebSocket frame from the incoming message.
            text: Content to send.
            stream_id: Optional stream ID to overwrite existing message.
                       If empty, a new UUID is generated.
            fallback_chatid: Single/group chat id for REST-style send when WS
                is dead (same as ``wecom_chatid`` in meta).
        """
        if not self._client or not text:
            return
        try:
            sid = stream_id or generate_req_id("stream")
            await self._client.reply_stream(
                frame,
                stream_id=sid,
                content=text,
                finish=True,
            )
        except Exception as e:
            if (
                self._is_wecom_ws_send_dead_error(e)
                and (fallback_chatid or "").strip()
            ):
                try:
                    logger.warning(
                        "wecom: WebSocket disconnected before reply; "
                        "using send_message fallback chatid=%s",
                        (fallback_chatid or "")[:24],
                    )
                    await self._send_message_resilient(
                        fallback_chatid.strip(),
                        {
                            "msgtype": "markdown",
                            "markdown": {"content": text},
                        },
                    )
                except Exception:
                    logger.exception("wecom send_message fallback failed")
                return
            logger.exception("wecom _send_text_via_frame failed")

    async def send_content_parts(  # pylint: disable=too-many-locals
        self,
        to_handle: str,
        parts: List[OutgoingContentPart],
        meta: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Send text (stream) and media parts back to WeCom."""
        if not self.enabled:
            return
        m = meta or {}
        frame = m.get("wecom_frame")
        chatid = self._effective_wecom_recipient(m, to_handle)
        plaza_proxy = bool((m.get("dc_target_agent_id") or "").strip())
        # 广场 HTTP 转发耗时数十秒，原消息的 reply_stream 上下文常已失效；单聊改走
        # send_message，避免长回复卡在 SDK/WebSocket 上不到达企微。
        plaza_send_message = (
            plaza_proxy
            and bool(chatid)
            and not m.get("is_group")
            and self._client is not None
        )

        prefix = m.get("bot_prefix", "") or self.bot_prefix or ""
        text_parts: List[str] = []
        media_parts: List[OutgoingContentPart] = []

        for p in parts:
            t = getattr(p, "type", None) or (
                p.get("type") if isinstance(p, dict) else None
            )
            text_val = getattr(p, "text", None) or (
                p.get("text") if isinstance(p, dict) else None
            )
            refusal_val = getattr(p, "refusal", None) or (
                p.get("refusal") if isinstance(p, dict) else None
            )
            if t == ContentType.TEXT and text_val:
                text_parts.append(text_val)
            elif t == ContentType.REFUSAL and refusal_val:
                text_parts.append(refusal_val)
            elif t in (
                ContentType.IMAGE,
                ContentType.FILE,
                ContentType.VIDEO,
                ContentType.AUDIO,
            ):
                media_parts.append(p)

        body = "\n".join(text_parts).strip()
        if prefix and body:
            body = prefix + "  " + body

        # Format markdown tables for WeCom compatibility
        body = format_markdown_tables(body)

        # Use processing stream_id to overwrite "thinking..." indicator
        # Only first reply uses it; subsequent replies get new stream_id
        processing_sid = m.pop("wecom_processing_stream_id", "")

        if plaza_send_message:
            text_chunks = list(split_text(body)) if body else []
            # Replace the "Thinking..." stream with real text on the same
            # stream_id (same as non-plaza path). A lone space here becomes an
            # extra empty-looking bubble before send_message chunks.
            skip_first_send_message = False
            if frame and processing_sid and self._client:
                if text_chunks:
                    try:
                        await self._client.reply_stream(
                            frame,
                            stream_id=processing_sid,
                            content=text_chunks[0],
                            finish=True,
                        )
                        skip_first_send_message = True
                    except Exception:
                        logger.debug(
                            "wecom plaza: first chunk via reply_stream failed, "
                            "using send_message for all chunks",
                            exc_info=True,
                        )
                else:
                    try:
                        await self._client.reply_stream(
                            frame,
                            stream_id=processing_sid,
                            content="\u200b",
                            finish=True,
                        )
                    except Exception:
                        logger.debug(
                            "wecom plaza: dismiss processing via frame failed",
                            exc_info=True,
                        )
            chunks_to_send = (
                text_chunks[1:] if skip_first_send_message else text_chunks
            )
            for chunk in chunks_to_send:
                try:
                    await self._send_message_resilient(
                        chatid,
                        {
                            "msgtype": "markdown",
                            "markdown": {"content": chunk},
                        },
                    )
                except Exception:
                    logger.exception(
                        "wecom plaza send_message chunk failed chatid=%s",
                        chatid[:24],
                    )
                    raise
            logger.debug(
                "wecom plaza: send_message path chunks=%s (stream_first=%s) "
                "chatid=%s",
                len(chunks_to_send),
                skip_first_send_message,
                chatid[:24],
            )
            for part in media_parts:
                await self._send_media_part(chatid, part, None)
            return

        first_chunk = True
        for chunk in split_text(body) if body else []:
            sid = processing_sid if first_chunk else ""
            first_chunk = False
            if frame:
                await self._send_text_via_frame(
                    frame,
                    chunk,
                    sid,
                    fallback_chatid=chatid,
                )
            elif chatid:
                try:
                    await self._send_message_resilient(
                        chatid,
                        {
                            "msgtype": "markdown",
                            "markdown": {"content": chunk},
                        },
                    )
                except Exception:
                    logger.exception(
                        "wecom send_content_parts proactive failed",
                    )
                    raise

        # If processing indicator was not consumed by text (media-only reply),
        # clear it with an empty finish before sending media.
        if processing_sid and first_chunk and frame:
            try:
                await self._client.reply_stream(
                    frame,
                    stream_id=processing_sid,
                    content="✅ Done",
                    finish=True,
                )
            except Exception:
                logger.debug("wecom: failed to clear processing indicator")

        for part in media_parts:
            await self._send_media_part(chatid, part, frame)

    async def send(
        self,
        to_handle: str,
        text: str,
        meta: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Proactive send: use send_message with markdown body."""
        if not self.enabled:
            return
        m = meta or {}
        chatid = self._effective_wecom_recipient(m, to_handle)
        frame = m.get("wecom_frame")
        prefix = m.get("bot_prefix", "") or self.bot_prefix or ""
        body = (prefix + text) if text else prefix

        if not body:
            return

        for chunk in split_text(body):
            if frame:
                await self._send_text_via_frame(
                    frame,
                    chunk,
                    fallback_chatid=chatid,
                )
            elif chatid and self._client:
                try:
                    await self._send_message_resilient(
                        chatid,
                        {
                            "msgtype": "markdown",
                            "markdown": {"content": chunk},
                        },
                    )
                except Exception:
                    logger.exception(
                        "wecom send proactive failed chatid=%s",
                        chatid,
                    )
            else:
                logger.warning(
                    "wecom send: no frame/chatid for to_handle=%s",
                    (to_handle or "")[:40],
                )
                break

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def _run_ws_forever(self) -> None:
        """Background thread: run SDK event loop forever."""
        # macOS/Python 3.12+ fix: use SelectorEventLoop explicitly
        if sys.platform == "darwin":
            ws_loop = asyncio.SelectorEventLoop()
        else:
            ws_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(ws_loop)
        self._ws_loop = ws_loop

        # Set thread name for debugging
        threading.current_thread().name = "wecom-ws"

        try:
            # Run connection in the new loop
            ws_loop.run_until_complete(self._client.connect())
            ws_loop.run_forever()
        except Exception:
            logger.exception("wecom WebSocket thread failed")
        finally:
            try:
                # Cancel all pending tasks
                pending = asyncio.all_tasks(ws_loop)
                for task in pending:
                    task.cancel()
                if pending:
                    ws_loop.run_until_complete(
                        asyncio.gather(*pending, return_exceptions=True),
                    )
                ws_loop.run_until_complete(ws_loop.shutdown_asyncgens())
                ws_loop.close()
            except Exception:
                pass
            self._ws_loop = None

    async def start(self) -> None:
        if not self.enabled:
            logger.debug("wecom channel disabled")
            return

        if not self.bot_id or not self.secret:
            raise RuntimeError(
                "WECOM_BOT_ID and WECOM_SECRET are required when "
                "the wecom channel is enabled.",
            )

        self._loop = asyncio.get_running_loop()
        self._upload_lock = asyncio.Lock()
        options = WSClientOptions(
            bot_id=self.bot_id,
            secret=self.secret,
            max_reconnect_attempts=self._max_reconnect_attempts,
        )
        self._client = WSClient(options)

        # Intercept raw WS frames before MessageHandler so upload acks
        # (which have no msgtype) are routed to the waiting futures.
        _orig_on_message = self._client._ws_manager.on_message

        def _ws_raw_handler(frame: Any) -> None:
            req_id = (frame.get("headers") or {}).get("req_id", "")
            if req_id and req_id.startswith(_UPLOAD_CMDS):
                fut = self._upload_ack_futures.get(req_id)
                if fut and not fut.done() and self._loop:
                    self._loop.call_soon_threadsafe(fut.set_result, frame)
                return
            if _orig_on_message:
                _orig_on_message(frame)

        self._client._ws_manager.on_message = _ws_raw_handler

        # Register event handlers
        self._client.on("message", self._on_message_sync)
        self._client.on("event.enter_chat", self._on_enter_chat_sync)

        # Patch SDK heartbeat to trigger reconnect on connection death
        # SDK bug: _send_heartbeat returns without calling _schedule_reconnect
        # when missed_pong_count exceeds max, causing permanent disconnection.
        async def _patched_send_heartbeat() -> None:
            """Patched heartbeat: trigger reconnect when connection is dead."""
            ws_mgr = self._client._ws_manager
            if ws_mgr._missed_pong_count >= ws_mgr._max_missed_pong:
                ws_mgr._stop_heartbeat()
                if ws_mgr._ws:
                    try:
                        await ws_mgr._ws.close()
                    except Exception as e:
                        ws_mgr._logger.warning(
                            "Failed to close ws on heartbeat failure: %s",
                            e,
                        )
                # Fix: trigger reconnect instead of silent return
                await ws_mgr._schedule_reconnect()
                return

            ws_mgr._missed_pong_count += 1
            try:
                await ws_mgr.send(
                    {
                        "cmd": "heartbeat",
                        "headers": {"req_id": generate_req_id("heartbeat")},
                    },
                )
            except Exception as e:
                ws_mgr._logger.error("Failed to send heartbeat: %s", e)

        self._client._ws_manager._send_heartbeat = _patched_send_heartbeat

        # Log reconnect events for observability
        self._client.on(
            "disconnected",
            lambda reason: logger.info("wecom disconnected: %s", reason),
        )
        self._client.on(
            "reconnecting",
            lambda attempt: logger.info(
                "wecom reconnecting: attempt %d",
                attempt,
            ),
        )
        self._client.on(
            "error",
            lambda error: logger.error("wecom error: %s", error),
        )

        self._ws_thread = threading.Thread(
            target=self._run_ws_forever,
            daemon=True,
            name="wecom-ws",
        )
        self._ws_thread.start()
        self._ws_keepalive_task = asyncio.create_task(
            self._wecom_ws_periodic_keepalive(),
        )
        logger.info(
            "wecom channel started (bot_id=%s)",
            (self.bot_id or "")[:12],
        )

    async def stop(self) -> None:
        if not self.enabled:
            return
        if self._ws_keepalive_task:
            self._ws_keepalive_task.cancel()
            try:
                await self._ws_keepalive_task
            except asyncio.CancelledError:
                pass
            self._ws_keepalive_task = None
        if self._client:
            try:
                self._client.disconnect()
            except Exception:
                pass
        if self._ws_loop is not None:
            try:
                self._ws_loop.call_soon_threadsafe(self._ws_loop.stop)
            except Exception:
                pass
        if self._ws_thread:
            self._ws_thread.join(timeout=5)
        self._client = None
        logger.info("wecom channel stopped")
