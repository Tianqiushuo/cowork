"""广场模板企微网关：创建 CoPaw 网关 agent 并下发 wecom channel 配置。"""

from __future__ import annotations

import logging
import os

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.security import decrypt_aes, encrypt_aes
from app.models.template import PlazaTemplate
from app.services.copaw_client import CoPawApiClient
from app.services.workspace_service import WORKSPACE_ROOT

logger = logging.getLogger(__name__)


async def get_template_by_wecom_gateway_agent(
    db: AsyncSession,
    gateway_agent_id: str,
) -> PlazaTemplate | None:
    aid = (gateway_agent_id or "").strip()
    if not aid:
        return None
    r = await db.execute(
        select(PlazaTemplate).where(
            PlazaTemplate.wecom_gateway_copaw_agent_id == aid,
        ),
    )
    return r.scalar_one_or_none()


async def ensure_gateway_and_sync_wecom(
    db: AsyncSession,
    copaw: CoPawApiClient,
    template: PlazaTemplate,
    org_id: int,
    bot_id: str,
    secret_plain: str,
) -> str:
    """创建或复用网关 agent，更新 CoPaw wecom 渠道。返回 gateway copaw agent id。"""
    workspace_dir = os.path.join(
        WORKSPACE_ROOT,
        str(org_id),
        f"plaza_tpl_{template.id}_wecom_gateway",
    )
    docs = os.path.join(workspace_dir, "docs")
    os.makedirs(docs, exist_ok=True)

    if not template.wecom_gateway_copaw_agent_id:
        agent = await copaw.create_agent(
            name=f"{template.name} (广场企微)",
            description="Plaza WeCom IM gateway",
            workspace_dir=workspace_dir,
        )
        template.wecom_gateway_copaw_agent_id = agent["id"]
        await db.flush()

    aid = template.wecom_gateway_copaw_agent_id
    internal_base = settings.internal_wecom_api_base
    if not internal_base:
        logger.warning(
            "internal_wecom_api_base is empty; set PLATFORM_INTERNAL_WECOM_BASE "
            "so CoPaw can call im-auth (e.g. http://127.0.0.1:8001/api/v1/internal/wecom)",
        )
    channel_body = {
        "enabled": True,
        "bot_id": bot_id.strip(),
        "secret": secret_plain,
        "dm_policy": "open",
        "group_policy": "open",
        "filter_tool_messages": bool(
            getattr(template, "wecom_filter_tool_messages", True),
        ),
        "filter_thinking": bool(
            getattr(template, "wecom_filter_thinking", True),
        ),
        "dc_internal_wecom_base": internal_base,
        "dc_resolve_user_url": "",
        "dc_service_secret": (settings.COPAW_SERVICE_SECRET or "").strip(),
    }
    await copaw.update_agent_channel(aid, "wecom", channel_body)
    return aid


def encrypt_wecom_secret(plain: str) -> str:
    return encrypt_aes(plain)


def decrypt_wecom_secret(enc: str | None) -> str:
    if not enc:
        return ""
    try:
        return decrypt_aes(enc)
    except Exception:
        logger.warning("failed to decrypt plaza wecom secret", exc_info=True)
        return ""
