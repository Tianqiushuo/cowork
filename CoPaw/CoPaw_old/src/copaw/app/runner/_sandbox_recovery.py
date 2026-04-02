# -*- coding: utf-8 -*-
"""Sandbox recovery: destroy dead sandbox and create a new one."""
import asyncio
import logging
from typing import Any

logger = logging.getLogger(__name__)


async def recover_sandbox() -> Any:
    """Destroy the current runner's sandbox and recreate it.

    Returns the new Sandbox instance, or None on failure.
    """
    from ..agent_context import get_current_agent_id

    agent_id = get_current_agent_id()
    if not agent_id:
        logger.error("recover_sandbox: no current agent_id in context")
        return None

    try:
        from .._app import app

        mgr = getattr(app.state, "multi_agent_manager", None)
        if mgr is None:
            logger.error("recover_sandbox: MultiAgentManager not available")
            return None

        workspace = await mgr.get_agent(agent_id)
        runner = workspace.runner

        logger.info("Recovering sandbox for agent %s...", agent_id)
        runner._destroy_sandbox()

        await asyncio.to_thread(runner._init_sandbox)
        return runner._sandbox

    except Exception as exc:
        logger.error("recover_sandbox failed for agent %s: %s", agent_id, exc)
        return None
