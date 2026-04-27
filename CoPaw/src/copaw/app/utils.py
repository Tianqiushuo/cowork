# -*- coding: utf-8 -*-
"""Utility functions for app routers."""

import asyncio
import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi import Request
    from .multi_agent_manager import MultiAgentManager

logger = logging.getLogger(__name__)

# ── Debounce state for full reload ────────────────────────────────────
_reload_timers: dict[str, asyncio.TimerHandle] = {}


def schedule_agent_reload(
    request: "Request",
    agent_id: str,
    delay: float = 3.0,
) -> None:
    """Schedule a full agent reload in background with debounce.

    Multiple calls within *delay* seconds are merged into a single
    reload.  Only channel / workspace-level changes need this; for
    agent-only changes (skill, MCP, model, tool, prompt) prefer
    :func:`schedule_agent_invalidate`.

    Args:
        request: FastAPI request object (must have multi_agent_manager)
        agent_id: Agent ID to reload
        delay: Debounce window in seconds (default 3.0)
    """
    manager: "MultiAgentManager" = getattr(
        request.app.state,
        "multi_agent_manager",
        None,
    )

    if manager is None:
        logger.warning(
            f"Cannot schedule agent reload for '{agent_id}': "
            "MultiAgentManager not initialized in app state",
        )
        return

    # Cancel any pending debounced reload for this agent
    old = _reload_timers.pop(agent_id, None)
    if old is not None:
        old.cancel()
        logger.debug(
            "Debounced previous reload for '%s'", agent_id,
        )

    async def reload_in_background():
        _reload_timers.pop(agent_id, None)
        try:
            await manager.reload_agent(agent_id)
        except Exception as e:
            logger.warning(
                f"Background reload failed for agent '{agent_id}': {e}",
                exc_info=True,
            )

    loop = asyncio.get_running_loop()
    handle = loop.call_later(
        delay,
        lambda: asyncio.create_task(reload_in_background()),
    )
    _reload_timers[agent_id] = handle


def schedule_agent_invalidate(
    request: "Request",
    agent_id: str,
) -> None:
    """Invalidate the cached CoPawAgent without rebuilding the workspace.

    This is the lightweight alternative to :func:`schedule_agent_reload`.
    It only clears the cached agent instance so the next query rebuilds
    it with the latest config (skills, MCP, model, tools, prompt).
    Workspace services (channels, cron, memory, sandbox) are untouched.

    Args:
        request: FastAPI request object (must have multi_agent_manager)
        agent_id: Agent ID whose cached agent should be invalidated
    """
    manager: "MultiAgentManager" = getattr(
        request.app.state,
        "multi_agent_manager",
        None,
    )

    if manager is None:
        return

    async def invalidate_in_background():
        try:
            workspace = manager.agents.get(agent_id)
            if workspace and workspace.runner:
                await workspace.runner.invalidate_cached_agent()
                logger.info(
                    "Scheduled invalidate for agent '%s'",
                    agent_id,
                )
        except Exception as e:
            logger.warning(
                f"Background invalidate failed for '{agent_id}': {e}",
                exc_info=True,
            )

    asyncio.create_task(invalidate_in_background())
