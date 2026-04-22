"""多连接管理：拉取配置、启停、热更新。"""

from __future__ import annotations

import logging
from typing import Dict, List, Optional

import httpx

from . import config
from .connection import BotConnection

logger = logging.getLogger(__name__)


class ConnectionManager:
    """管理所有 BotConnection 实例。"""

    def __init__(self) -> None:
        self._connections: Dict[str, BotConnection] = {}

    async def load_configs(self) -> List[dict]:
        """从 Backend GET /internal/wecom/agents 拉取配置。"""
        url = f"{config.BACKEND_BASE_URL}{config.BACKEND_API_PREFIX}/internal/wecom/agents"
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                url,
                headers={"X-Service-Secret": config.SERVICE_SECRET},
            )
            resp.raise_for_status()
            return resp.json()

    async def start_all(self) -> int:
        """拉取配置并启动所有连接，返回启动数量。"""
        try:
            agents = await self.load_configs()
        except Exception:
            logger.exception("load_configs failed")
            return 0

        count = 0
        for agent in agents:
            bot_id = agent.get("bot_id", "")
            if not bot_id or bot_id in self._connections:
                continue
            try:
                conn = BotConnection(
                    bot_id=bot_id,
                    secret=agent["secret"],
                    mode=agent.get("mode", "plaza"),
                    agent_id=agent.get("agent_id", ""),
                    template_id=agent.get("template_id"),
                    workspace_id=agent.get("workspace_id"),
                    filter_tool_messages=agent.get("filter_tool_messages", True),
                    filter_thinking=agent.get("filter_thinking", True),
                )
                await conn.start()
                self._connections[bot_id] = conn
                count += 1
            except Exception:
                logger.exception("start bot %s failed", bot_id[:12])
        logger.info("started %d connections (total %d)", count, len(self._connections))
        return count

    async def reload(self) -> dict:
        """热更新：拉取新配置，diff 对比，增删改连接。"""
        try:
            agents = await self.load_configs()
        except Exception:
            logger.exception("reload: load_configs failed")
            raise

        new_map: Dict[str, dict] = {}
        for a in agents:
            bid = a.get("bot_id", "")
            if bid:
                new_map[bid] = a

        old_ids = set(self._connections.keys())
        new_ids = set(new_map.keys())

        added = 0
        removed = 0
        updated = 0

        # 移除不再存在的
        for bid in old_ids - new_ids:
            conn = self._connections.pop(bid)
            await conn.stop()
            removed += 1

        # 新增
        for bid in new_ids - old_ids:
            agent = new_map[bid]
            try:
                conn = BotConnection(
                    bot_id=bid,
                    secret=agent["secret"],
                    mode=agent.get("mode", "plaza"),
                    agent_id=agent.get("agent_id", ""),
                    template_id=agent.get("template_id"),
                    workspace_id=agent.get("workspace_id"),
                    filter_tool_messages=agent.get("filter_tool_messages", True),
                    filter_thinking=agent.get("filter_thinking", True),
                )
                await conn.start()
                self._connections[bid] = conn
                added += 1
            except Exception:
                logger.exception("reload: start bot %s failed", bid[:12])

        # 已存在的：检查配置是否变化或连接已断开，需要则重建
        for bid in old_ids & new_ids:
            agent = new_map[bid]
            old_conn = self._connections[bid]
            need_restart = (
                old_conn.secret != agent["secret"]
                or not old_conn.is_connected
            )
            if need_restart:
                await old_conn.stop()
                try:
                    conn = BotConnection(
                        bot_id=bid,
                        secret=agent["secret"],
                        mode=agent.get("mode", "plaza"),
                        agent_id=agent.get("agent_id", ""),
                        template_id=agent.get("template_id"),
                        workspace_id=agent.get("workspace_id"),
                        filter_tool_messages=agent.get("filter_tool_messages", True),
                        filter_thinking=agent.get("filter_thinking", True),
                    )
                    await conn.start()
                    self._connections[bid] = conn
                    updated += 1
                except Exception:
                    logger.exception("reload: restart bot %s failed", bid[:12])
                    self._connections.pop(bid, None)

        result = {"added": added, "removed": removed, "updated": updated, "total": len(self._connections)}
        logger.info("reload complete: %s", result)
        return result

    async def stop_all(self) -> None:
        for bid, conn in list(self._connections.items()):
            try:
                await conn.stop()
            except Exception:
                logger.exception("stop bot %s failed", bid[:12])
        self._connections.clear()
        logger.info("all connections stopped")

    def get_connection(self, bot_id: str) -> Optional[BotConnection]:
        return self._connections.get(bot_id)

    def status(self) -> List[dict]:
        return [
            {
                "bot_id": bid,
                "mode": conn.mode,
                "connected": conn.is_connected,
                "template_id": conn.template_id,
                "workspace_id": conn.workspace_id,
            }
            for bid, conn in self._connections.items()
        ]
