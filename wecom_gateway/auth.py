"""Backend im-auth / clear-im-auth 调用。"""

import logging
from typing import Optional, Dict, Any

import httpx

from . import config

logger = logging.getLogger(__name__)

_AUTH_TIMEOUT = 30.0


async def im_auth(
    bot_id: str,
    wecom_userid: str,
) -> Dict[str, Any]:
    """调用 Backend POST /internal/wecom/im-auth。

    Returns dict with keys: status, authorization, target_agent_id,
    session_id, workspace_id, user_message.
    Raises on network/HTTP error.
    """
    url = f"{config.BACKEND_BASE_URL}{config.BACKEND_API_PREFIX}/internal/wecom/im-auth"
    async with httpx.AsyncClient(timeout=_AUTH_TIMEOUT) as client:
        resp = await client.post(
            url,
            json={"wecom_userid": wecom_userid},
            headers={
                "X-Service-Secret": config.SERVICE_SECRET,
                "X-Bot-Id": bot_id,
            },
        )
        resp.raise_for_status()
        return resp.json()


async def clear_im_auth(workspace_id: int) -> None:
    """调用 Backend POST /internal/wecom/clear-im-auth。"""
    url = f"{config.BACKEND_BASE_URL}{config.BACKEND_API_PREFIX}/internal/wecom/clear-im-auth"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            await client.post(
                url,
                headers={
                    "X-Service-Secret": config.SERVICE_SECRET,
                    "X-Workspace-Id": str(workspace_id),
                },
            )
    except Exception:
        logger.warning("clear-im-auth failed (workspace_id=%s)", workspace_id, exc_info=True)
