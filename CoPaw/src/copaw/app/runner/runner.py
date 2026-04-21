# -*- coding: utf-8 -*-
# pylint: disable=unused-argument too-many-branches too-many-statements
from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from agentscope.message import Msg, TextBlock
from agentscope.pipeline import stream_printing_messages
from agentscope_runtime.engine.runner import Runner
from agentscope_runtime.engine.schemas.agent_schemas import AgentRequest
from agentscope_runtime.engine.schemas.exception import AgentException
from dotenv import load_dotenv

from .command_dispatch import (
    _get_last_user_text,
    _is_command,
    run_command_path,
)
from .query_error_dump import write_query_error_dump
from .session import SafeJSONSession
from .utils import build_env_context
from ..channels.schema import DEFAULT_CHANNEL
from ...agents.react_agent import CoPawAgent
from ...security.tool_guard.models import TOOL_GUARD_DENIED_MARK
from ...config.config import load_agent_config
from ...constant import (
    TOOL_GUARD_APPROVAL_TIMEOUT_SECONDS,
    WORKING_DIR,
)
from ...security.tool_guard.approval import ApprovalDecision

if TYPE_CHECKING:
    from ...agents.memory import BaseMemoryManager

logger = logging.getLogger(__name__)

_APPROVE_EXACT = frozenset(
    {
        "approve",
        "/approve",
        "/daemon approve",
    },
)


def _is_approval(text: str) -> bool:
    """Return True only when *text* is exactly ``approve``,
    ``/approve``, or ``/daemon approve`` (case-insensitive).

    Leading/trailing whitespace and blank lines are stripped before
    comparison.  Everything else is treated as denial.
    """
    normalized = " ".join(text.split()).lower()
    return normalized in _APPROVE_EXACT


# Global lock to serialize sandbox creation across ALL AgentRunner instances.
# Prevents Docker port allocation conflicts when multiple agents warm up
# sandboxes concurrently during CoPaw startup.
_global_sandbox_init_lock = threading.Lock()


class AgentRunner(Runner):
    def __init__(
        self,
        agent_id: str = "default",
        workspace_dir: Path | None = None,
        task_tracker: Any | None = None,
    ) -> None:
        super().__init__()
        self.framework_type = "agentscope"
        self.agent_id = agent_id  # Store agent_id for config loading
        self.workspace_dir = (
            workspace_dir  # Store workspace_dir for prompt building
        )
        self._chat_manager = None  # Store chat_manager reference
        self._mcp_manager = None  # MCP client manager for hot-reload
        self._workspace: Any = None  # Workspace instance for control commands
        self.memory_manager: BaseMemoryManager | None = None
        self._task_tracker = task_tracker  # Task tracker for background tasks
        self._sandbox = None  # Per-workspace sandbox (lazy, on first query)
        self._sandbox_last_activity = 0.0  # Last query timestamp
        self._sandbox_in_use = False  # True while query_handler is running
        self._cached_agent = None  # Reusable CoPawAgent instance
        self._cached_agent_lock = asyncio.Lock()  # asyncio.Lock for cached agent
        self._last_mcp_version: int = 0  # MCP config version at last registration

    def set_chat_manager(self, chat_manager):
        """Set chat manager for auto-registration.

        Args:
            chat_manager: ChatManager instance
        """
        self._chat_manager = chat_manager

    def set_mcp_manager(self, mcp_manager):
        """Set MCP client manager for hot-reload support.

        Args:
            mcp_manager: MCPClientManager instance
        """
        self._mcp_manager = mcp_manager

    def set_workspace(self, workspace):
        """Set workspace for control command handlers.

        Args:
            workspace: Workspace instance
        """
        self._workspace = workspace

    _APPROVAL_TIMEOUT_SECONDS = TOOL_GUARD_APPROVAL_TIMEOUT_SECONDS

    # ---- Sandbox lifecycle ------------------------------------------------

    def _init_sandbox(self) -> None:
        """Create and start a per-workspace sandbox container.

        Thread-safe: called from both warmup_sandbox (background thread)
        and _ensure_sandbox (async via to_thread).

        Uses a global lock to serialize sandbox creation across ALL
        AgentRunner instances, preventing Docker port allocation conflicts
        during concurrent warmup at startup.
        """
        # Serialize sandbox creation globally to avoid port conflicts
        with _global_sandbox_init_lock:
            # Double-check after acquiring lock
            if self._sandbox is not None:
                return

            try:
                from agentscope_runtime.sandbox.box.sandbox import Sandbox

                sandbox = Sandbox(
                    workspace_dir=str(
                        self.workspace_dir if self.workspace_dir else WORKING_DIR
                    ),
                )
                sandbox.__enter__()
                self._sandbox = sandbox
                self._sandbox_last_activity = time.time()
                logger.info(
                    "Sandbox ready for agent %s (container: %s)",
                    self.agent_id,
                    sandbox.sandbox_id,
                )
                # Start background TTL monitor
                threading.Thread(
                    target=self._sandbox_ttl_monitor,
                    daemon=True,
                    name=f"sandbox-ttl-{self.agent_id}",
                ).start()
            except Exception as exc:  # pylint: disable=broad-except
                logger.error(
                    "Failed to start sandbox for agent %s: %s",
                    self.agent_id,
                    exc,
                )

    def _sandbox_ttl_monitor(self) -> None:
        """Background thread: destroy sandbox when idle > TTL.

        Also removes the agent from MultiAgentManager + config.json
        after sandbox destruction, so the worker slot is freed.
        After deletion, notifies the backend to clean up Redis state.
        """
        import os as _os

        ttl = int(_os.getenv("COPAW_SANDBOX_TTL", "3000"))
        check_interval = max(ttl // 4, 15)

        while self._sandbox is not None:
            time.sleep(check_interval)

            # Renew while a query is running (TTL/2 cadence is guaranteed
            # because check_interval <= TTL/4).
            if self._sandbox_in_use:
                self._sandbox_last_activity = time.time()
                continue

            # Detect externally killed container (OOM, docker kill, manual).
            # Trigger cleanup immediately regardless of idle time.
            if not self._is_container_alive():
                logger.warning(
                    "Sandbox container dead for agent %s, "
                    "triggering TTL cleanup (externally killed).",
                    self.agent_id,
                )
                self._destroy_sandbox()
                self._cleanup_agent_on_ttl_expire()
                break

            idle = time.time() - self._sandbox_last_activity
            if idle >= ttl:
                logger.info(
                    "Sandbox TTL expired for agent %s (idle %.0fs), "
                    "destroying container.",
                    self.agent_id,
                    idle,
                )
                self._destroy_sandbox()
                self._cleanup_agent_on_ttl_expire()
                break

    def _cleanup_agent_on_ttl_expire(self) -> None:
        """Remove agent from MultiAgentManager + config.json after sandbox TTL.

        Called from a threading.Thread (sync context), so we use urllib
        to call the local CoPaw DELETE /agents/{agent_id} endpoint,
        then notify the backend to clean up Redis state.
        """
        import os as _os
        import urllib.request as _ur

        agent_id = self.agent_id
        if agent_id == "default":
            logger.info("Skipping TTL cleanup for default agent")
            return

        # Step 1: Delete agent from CoPaw worker (MultiAgentManager + config.json)
        port = _os.getenv("COPAW_PORT", "8088")
        url = f"http://127.0.0.1:{port}/api/agents/{agent_id}"
        try:
            req = _ur.Request(url, method="DELETE")
            resp = _ur.urlopen(req, timeout=30)
            resp.read()
            logger.info(
                "Agent %s removed from worker via TTL cleanup",
                agent_id,
            )
        except Exception as exc:
            logger.warning(
                "Failed to delete agent %s via local API (TTL cleanup): %s",
                agent_id,
                exc,
            )
            # CoPaw may have crashed; still clean up Redis mapping

        # Step 2: Always notify backend to clean up Redis (best-effort).
        # Even if CoPaw DELETE failed, Redis slot must be released.
        backend_port = _os.getenv("BACKEND_PORT", "8001")
        notify_url = f"http://127.0.0.1:{backend_port}/api/v1/internal/copaw-agent-ttl-cleanup/{agent_id}"
        try:
            req = _ur.Request(notify_url, method="POST")
            resp = _ur.urlopen(req, timeout=10)
            resp.read()
            logger.info(
                "Backend notified for agent %s TTL cleanup",
                agent_id,
            )
        except Exception as exc:
            logger.warning(
                "Failed to notify backend for agent %s TTL cleanup: %s",
                agent_id,
                exc,
            )

    def _destroy_sandbox(self) -> None:
        """Stop and release the sandbox container."""
        if self._sandbox is not None:
            # Record container_id before __exit__ clears internal state.
            container_id = None
            try:
                info = self._sandbox.get_info()
                container_id = info.get("container_id") if info else None
            except Exception:
                pass

            try:
                self._sandbox.__exit__(None, None, None)
            except Exception as exc:  # pylint: disable=broad-except
                logger.warning(
                    "Error stopping sandbox for agent %s: %s",
                    self.agent_id,
                    exc,
                )

            # Verify: if container is still alive after __exit__, force-remove.
            # agentscope_runtime may silently fail to stop/remove the container.
            if container_id:
                try:
                    status = self._sandbox.manager_api.client.get_status(
                        container_id
                    )
                    if status == "running":
                        logger.warning(
                            "Container %s still running after __exit__ for "
                            "agent %s, force-removing.",
                            container_id,
                            self.agent_id,
                        )
                        import subprocess
                        result = subprocess.run(
                            ["docker", "rm", "-f", container_id],
                            capture_output=True, text=True, timeout=10,
                        )
                        if result.returncode == 0:
                            logger.info(
                                "Force-removed container %s for agent %s",
                                container_id, self.agent_id,
                            )
                        else:
                            logger.error(
                                "docker rm -f %s failed: %s",
                                container_id, result.stderr.strip(),
                            )
                except FileNotFoundError:
                    logger.error("docker command not found")
                except Exception as exc:
                    logger.error(
                        "Failed to force-remove container %s for agent %s: %s",
                        container_id, self.agent_id, exc,
                    )

            self._sandbox = None

    def warmup_sandbox(self) -> None:
        """Pre-warm sandbox container in background (non-blocking).

        Called after workspace.start() to eliminate Docker startup latency
        on first query. Safely skips if sandbox is disabled or already running.

        Thread-safe: multiple concurrent warmup calls are serialized by the
        lock inside _init_sandbox, so only one container is ever created.
        """
        import os as _os

        sandbox_enabled = _os.getenv(
            "COPAW_SANDBOX_ENABLED", "",
        ).lower() in ("1", "true")
        if not sandbox_enabled:
            logger.debug(
                "Sandbox disabled, skipping warmup for agent %s",
                self.agent_id,
            )
            return

        def _warmup_thread():
            try:
                logger.info(
                    "Warming up sandbox for agent %s...",
                    self.agent_id,
                )
                # _init_sandbox is thread-safe: it uses _global_sandbox_init_lock
                # with double-check, so concurrent calls are serialized.
                self._init_sandbox()
                logger.info(
                    "Sandbox warmup completed for agent %s",
                    self.agent_id,
                )
            except Exception as e:
                logger.warning(
                    "Sandbox warmup failed for agent %s "
                    "(will retry on first query): %s",
                    self.agent_id,
                    e,
                )

        threading.Thread(
            target=_warmup_thread,
            daemon=True,
            name=f"sandbox-warmup-{self.agent_id}",
        ).start()

    async def warmup(self) -> None:
        """Pre-warm sandbox and CoPawAgent to eliminate first-query latency.

        Called from the warmup endpoint or after reload_agent().
        Fire-and-forget: failure is logged but does not affect normal
        query handling.
        """
        import types
        import os as _os

        async def _warmup_agent():
            # Ensure sandbox is ready (creates container if needed).
            # _ensure_sandbox → _init_sandbox uses _global_sandbox_init_lock,
            # so concurrent calls are safely serialized.
            await self._ensure_sandbox()

            if self._sandbox is None:
                logger.debug(
                    "Sandbox not available for %s, skipping agent warmup",
                    self.agent_id,
                )
                return

            # Early return if agent already cached
            if self._cached_agent is not None:
                logger.debug(
                    "Agent already cached for %s, skipping warmup",
                    self.agent_id,
                )
                return

            # Set sandbox in context (required by CoPawAgent._create_toolkit)
            from ...config.context import (
                set_current_sandbox,
                set_current_workspace_dir,
            )
            set_current_sandbox(self._sandbox)
            set_current_workspace_dir(self.workspace_dir)

            # Load agent config
            agent_config = load_agent_config(self.agent_id)

            # Get MCP clients
            mcp_clients = []
            if self._mcp_manager is not None:
                try:
                    mcp_clients = await self._mcp_manager.get_clients()
                    self._last_mcp_version = (
                        self._mcp_manager.get_version()
                    )
                except Exception as e:
                    logger.warning(
                        "MCP warmup skipped for %s: %s",
                        self.agent_id,
                        e,
                    )

            # Build a minimal request object
            warmup_request = types.SimpleNamespace(
                session_id=f"_warmup_{self.agent_id}",
                user_id="_warmup",
                channel="console",
            )

            # Build env_context with real static info (OS, working dir,
            # date, hints).  session_id/user_id use placeholders — they
            # are only informational in the system prompt; actual request
            # context is reset via reset_per_request_state on each real
            # query.
            sandbox_enabled = _os.getenv(
                "COPAW_SANDBOX_ENABLED", "",
            ).lower() in ("1", "true")
            display_working_dir = (
                "/workspace"
                if sandbox_enabled
                else (
                    str(self.workspace_dir)
                    if self.workspace_dir
                    else str(WORKING_DIR)
                )
            )
            env_context = build_env_context(
                session_id=warmup_request.session_id,
                user_id=warmup_request.user_id,
                channel=warmup_request.channel,
                working_dir=display_working_dir,
            )

            # Create and cache the CoPawAgent instance
            try:
                await self._get_or_create_agent(
                    request=warmup_request,
                    env_context=env_context,
                    mcp_clients=mcp_clients,
                    agent_config=agent_config,
                    approved_tool_call=None,
                )
                logger.info(
                    "[PERF] Agent pre-warmed for %s "
                    "(sandbox + cached agent ready)",
                    self.agent_id,
                )
            except Exception as e:
                logger.warning(
                    "Agent warmup failed for %s: %s "
                    "(first query will fall back to cold start)",
                    self.agent_id,
                    e,
                )

        # Fire-and-forget background task
        task = asyncio.create_task(_warmup_agent())
        task.add_done_callback(
            lambda t: (
                logger.warning(
                    "Agent warmup background task failed for "
                    "%s: %s",
                    self.agent_id,
                    t.exception(),
                )
                if t.exception()
                else None
            )
        )

    async def _ensure_sandbox(self) -> None:
        """Lazily init sandbox on first query, or recreate after TTL/kill."""
        import os
        if os.getenv("COPAW_SANDBOX_ENABLED", "").lower() not in ("1", "true"):
            return

        # Fast check: if sandbox exists, verify container is still alive.
        if self._sandbox is not None:
            alive = await asyncio.to_thread(self._is_container_alive)
            if alive:
                return
            logger.warning(
                "Sandbox container dead for agent %s, recreating...",
                self.agent_id,
            )
            self._destroy_sandbox()

        logger.info("Starting sandbox for agent %s...", self.agent_id)
        await asyncio.to_thread(self._init_sandbox)

    def _is_container_alive(self) -> bool:
        """Check if the sandbox container is still running (fast Docker API)."""
        try:
            info = self._sandbox.get_info()
            if not info:
                return False
            # get_info returns a dict with container details
            container_id = info.get("container_id")
            if not container_id:
                return False
            status = self._sandbox.manager_api.client.get_status(container_id)
            return status == "running"
        except Exception:
            return False

    def stop_sandbox(self) -> None:
        """Stop the sandbox container if running."""
        if self._sandbox is not None:
            try:
                self._sandbox.__exit__(None, None, None)
                logger.info("Sandbox stopped for agent %s", self.agent_id)
            except Exception as exc:  # pylint: disable=broad-except
                logger.warning(
                    "Error stopping sandbox for agent %s: %s",
                    self.agent_id,
                    exc,
                )
            self._sandbox = None

    async def _resolve_pending_approval(
        self,
        session_id: str,
        query: str | None,
    ) -> tuple[Msg | None, bool, dict[str, Any] | None]:
        """Check for a pending tool-guard approval for *session_id*.

        Returns ``(response_msg, was_consumed, approved_tool_call)``:

        - ``(None, False, None)`` — no pending approval, continue normally.
        - ``(Msg, True, None)``   — denied; yield the Msg and stop.
        - ``(None, True, dict)``  — approved with stored tool call.

        Approvals are resolved FIFO per session (oldest pending first).
        """
        if not session_id:
            return None, False, None

        from ..approvals import get_approval_service

        svc = get_approval_service()
        pending = await svc.get_pending_by_session(session_id)
        if pending is None:
            return None, False, None

        elapsed = time.time() - pending.created_at
        if elapsed > self._APPROVAL_TIMEOUT_SECONDS:
            await svc.resolve_request(
                pending.request_id,
                ApprovalDecision.TIMEOUT,
            )
            return (
                Msg(
                    name="Friday",
                    role="assistant",
                    content=[
                        TextBlock(
                            type="text",
                            text=(
                                f"⏰ Tool `{pending.tool_name}` approval "
                                f"timed out ({int(elapsed)}s) — denied.\n"
                                f"工具 `{pending.tool_name}` 审批超时"
                                f"（{int(elapsed)}s），已拒绝执行。"
                            ),
                        ),
                    ],
                ),
                True,
                None,
            )

        normalized = (query or "").strip().lower()
        if _is_approval(normalized):
            resolved = await svc.resolve_request(
                pending.request_id,
                ApprovalDecision.APPROVED,
            )
            approved_tool_call: dict[str, Any] | None = None
            record = resolved or pending
            if isinstance(record.extra, dict):
                candidate = record.extra.get("tool_call")
                if isinstance(candidate, dict):
                    approved_tool_call = dict(candidate)
                    siblings = record.extra.get("sibling_tool_calls")
                    if isinstance(siblings, list):
                        approved_tool_call["_sibling_tool_calls"] = siblings
                    remaining = record.extra.get("remaining_queue")
                    if isinstance(remaining, list):
                        approved_tool_call["_remaining_queue"] = remaining
            return None, True, approved_tool_call

        await svc.resolve_request(
            pending.request_id,
            ApprovalDecision.DENIED,
        )
        return (
            Msg(
                name="Friday",
                role="assistant",
                content=[
                    TextBlock(
                        type="text",
                        text=(
                            f"❌ Tool `{pending.tool_name}` denied.\n"
                            f"工具 `{pending.tool_name}` 已拒绝执行。"
                        ),
                    ),
                ],
            ),
            True,
            None,
        )

    async def _get_or_create_agent(
        self,
        request,
        env_context: str,
        mcp_clients: list,
        agent_config: dict,
        approved_tool_call: dict | None,
    ):
        """Get cached CoPawAgent or create new one, resetting per-request state."""
        session_id = request.session_id
        user_id = request.user_id
        channel = getattr(request, "channel", DEFAULT_CHANNEL)

        request_ctx = {
            "session_id": session_id,
            "user_id": user_id,
            "channel": channel,
            "agent_id": self.agent_id,
            **(
                {
                    "forced_tool_call_json": json.dumps(
                        approved_tool_call,
                        ensure_ascii=False,
                    ),
                }
                if approved_tool_call
                else {}
            ),
        }

        async with self._cached_agent_lock:
            if self._cached_agent is not None:
                # Reuse cached agent: reset per-request mutable state
                _t_cached = time.monotonic()
                agent = self._cached_agent
                agent.reset_per_request_state(request_ctx, mcp_clients)
                agent._env_context = env_context

                # Optimization: skip MCP re-registration if config unchanged
                if self._mcp_manager is not None:
                    current_version = self._mcp_manager.get_version()
                    if current_version != self._last_mcp_version:
                        _t_mcp = time.monotonic()
                        await agent.register_mcp_clients()
                        _t_mcp_ms = (time.monotonic() - _t_mcp) * 1000
                        self._last_mcp_version = current_version
                        logger.debug(
                            "MCP version changed to %d, re-registered in %.1fms",
                            current_version, _t_mcp_ms,
                        )
                    else:
                        logger.debug(
                            "MCP version unchanged (%d), skipping re-registration",
                            current_version,
                        )
                        _t_mcp_ms = 0.0
                else:
                    _t_mcp_ms = 0.0

                agent.set_console_output_enabled(enabled=False)
                _total_ms = (time.monotonic() - _t_cached) * 1000
                logger.info(
                    "[PERF] CACHED agent reused for %s: "
                    "mcp=%.1fms total=%.1fms",
                    self.agent_id, _t_mcp_ms, _total_ms,
                )
                return agent

            # First use: create and cache
            _t_create = time.monotonic()
            agent = CoPawAgent(
                agent_config=agent_config,
                env_context=env_context,
                mcp_clients=mcp_clients,
                memory_manager=self.memory_manager,
                request_context=request_ctx,
                workspace_dir=self.workspace_dir,
                task_tracker=self._task_tracker,
            )
            _t_construct_ms = (time.monotonic() - _t_create) * 1000

            _t_mcp = time.monotonic()
            await agent.register_mcp_clients()
            _t_mcp_ms = (time.monotonic() - _t_mcp) * 1000
            # Record MCP version for future cache-hit comparisons
            if self._mcp_manager is not None:
                self._last_mcp_version = self._mcp_manager.get_version()

            agent.set_console_output_enabled(enabled=False)
            self._cached_agent = agent
            _total_ms = (time.monotonic() - _t_create) * 1000
            logger.info(
                "[PERF] NEW CoPawAgent created for %s: "
                "construct=%.1fms mcp=%.1fms total=%.1fms (cached for reuse)",
                self.agent_id, _t_construct_ms, _t_mcp_ms, _total_ms,
            )
            return agent

    async def invalidate_cached_agent(self) -> None:
        """Invalidate the cached CoPawAgent instance.

        Called when agent configuration changes (model, skills, MCPs, etc.)
        require a fresh agent instance on the next query.
        """
        async with self._cached_agent_lock:
            old = self._cached_agent
            self._cached_agent = None
            self._last_mcp_version = 0
            if old is not None:
                logger.info(
                    "Cached agent invalidated for %s",
                    self.agent_id,
                )

    async def query_handler(
        self,
        msgs,
        request: AgentRequest = None,
        **kwargs,
    ):
        """
        Handle agent query.
        """
        _t0 = time.monotonic()
        _timings: dict[str, float] = {}
        def _mark(label: str):
            _timings[label] = (time.monotonic() - _t0) * 1000

        # Lazy sandbox init: create container on first query, or recreate
        # after TTL expiry.
        _t = time.monotonic()
        await self._ensure_sandbox()
        _mark("sandbox")
        self._sandbox_in_use = True
        self._sandbox_last_activity = time.time()

        # Set sandbox in context so shell tools can use it.
        from ...config.context import set_current_sandbox, set_current_workspace_dir
        set_current_sandbox(self._sandbox)
        set_current_workspace_dir(self.workspace_dir)

        logger.debug(
            f"AgentRunner.query_handler called: agent_id={self.agent_id}, "
            f"msgs={msgs}, request={request}",
        )
        query = _get_last_user_text(msgs)
        session_id = getattr(request, "session_id", "") or ""

        _t = time.monotonic()
        (
            approval_response,
            approval_consumed,
            approved_tool_call,
        ) = await self._resolve_pending_approval(session_id, query)
        _mark("approval")
        if approval_response is not None:
            yield approval_response, True
            user_id = getattr(request, "user_id", "") or ""
            await self._cleanup_denied_session_memory(
                session_id,
                user_id,
                denial_response=approval_response,
            )
            return

        if not approval_consumed and query and _is_command(query):
            logger.info("Command path: %s", query.strip()[:50])
            async for msg, last in run_command_path(request, msgs, self):
                yield msg, last
            return

        logger.debug(
            f"AgentRunner.stream_query: request={request}, "
            f"agent_id={self.agent_id}",
        )

        # Set agent context for model creation
        from ..agent_context import set_current_agent_id

        set_current_agent_id(self.agent_id)

        agent = None
        chat = None
        session_state_loaded = False
        try:
            session_id = request.session_id
            user_id = request.user_id
            channel = getattr(request, "channel", DEFAULT_CHANNEL)

            logger.info(
                "Handle agent query:\n%s",
                json.dumps(
                    {
                        "session_id": session_id,
                        "user_id": user_id,
                        "channel": channel,
                        "msgs_len": len(msgs) if msgs else 0,
                        "msgs_str": str(msgs)[:300] + "...",
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
            )

            # 安全修复：Sandbox 启用时，向 Agent 显示 /workspace 而不是宿主机路径
            import os
            sandbox_enabled = os.getenv("COPAW_SANDBOX_ENABLED", "").lower() in ("1", "true")
            display_working_dir = (
                "/workspace" if sandbox_enabled
                else (str(self.workspace_dir) if self.workspace_dir else str(WORKING_DIR))
            )

            _t = time.monotonic()
            env_context = build_env_context(
                session_id=session_id,
                user_id=user_id,
                channel=channel,
                working_dir=display_working_dir,
            )
            _mark("env_context")

            # Get MCP clients from manager (hot-reloadable)
            _t = time.monotonic()
            mcp_clients = []
            if self._mcp_manager is not None:
                mcp_clients = await self._mcp_manager.get_clients()
            _mark("mcp_get_clients")

            # Load agent-specific configuration
            _t = time.monotonic()
            agent_config = load_agent_config(self.agent_id)
            _mark("load_agent_config")

            # Use cached agent if available, or create and cache a new one
            _t = time.monotonic()
            agent = await self._get_or_create_agent(
                request=request,
                env_context=env_context,
                mcp_clients=mcp_clients,
                agent_config=agent_config,
                approved_tool_call=approved_tool_call,
            )
            _mark("get_or_create_agent")

            logger.debug(
                f"Agent Query msgs {msgs}",
            )

            name = "New Chat"
            if len(msgs) > 0:
                content = msgs[0].get_text_content()
                if content:
                    name = msgs[0].get_text_content()[:10]
                else:
                    name = "Media Message"

            logger.debug(
                f"DEBUG chat_manager status: "
                f"_chat_manager={self._chat_manager}, "
                f"is_none={self._chat_manager is None}, "
                f"agent_id={self.agent_id}",
            )

            _t = time.monotonic()
            if self._chat_manager is not None:
                logger.debug(
                    f"Runner: Calling get_or_create_chat for "
                    f"session_id={session_id}, user_id={user_id}, "
                    f"channel={channel}, name={name}",
                )
                chat = await self._chat_manager.get_or_create_chat(
                    session_id,
                    user_id,
                    channel,
                    name=name,
                )
                logger.debug(f"Runner: Got chat: {chat.id}")
            else:
                logger.warning(
                    f"ChatManager is None! Cannot auto-register chat for "
                    f"session_id={session_id}",
                )
            _mark("get_or_create_chat")

            # 检查 session 文件是否存在，判断是否会真正恢复旧状态
            session_save_path = self.session._get_save_path(
                session_id, user_id,
            )
            session_file_exists = os.path.exists(session_save_path)

            _t = time.monotonic()
            try:
                await self.session.load_session_state(
                    session_id=session_id,
                    user_id=user_id,
                    agent=agent,
                )
            except KeyError as e:
                logger.warning(
                    "load_session_state skipped (state schema mismatch): %s; "
                    "will save fresh state on completion to recover file",
                    e,
                )
            session_state_loaded = True
            _mark("load_session_state")

            # 仅当 session 文件存在（旧状态被恢复）时才 rebuild，
            # 因为 load_state_dict 会用保存的旧 sys_prompt 覆盖 memory，
            # 需要从最新的 AGENTS.md / SOUL.md / PROFILE.md 刷新。
            # 新会话（无文件）的 agent 构造函数已构建了最新 prompt，无需重复。
            _t = time.monotonic()
            if session_file_exists:
                await asyncio.to_thread(agent.rebuild_sys_prompt)
            _mark("rebuild_sys_prompt")

            # --- 汇总计时信息 ---
            _mark("TOTAL_before_stream")
            _parts = ", ".join(
                f"{k}={v:.1f}" for k, v in _timings.items()
            )
            logger.info(
                "[PERF] query_handler pre-stream: %s",
                _parts,
            )

            _t_first_token_recorded = False
            async for msg, last in stream_printing_messages(
                agents=[agent],
                coroutine_task=agent(msgs),
            ):
                # 记录首 token 到达时间（仅一次）
                if not _t_first_token_recorded:
                    _t_first_token_recorded = True
                    _first_token_ms = (time.monotonic() - _t0) * 1000
                    _timings["first_token"] = _first_token_ms
                    _parts2 = ", ".join(
                        f"{k}={v:.1f}" for k, v in _timings.items()
                    )
                    logger.info(
                        "[PERF] First token emitted: %s",
                        _parts2,
                    )
                yield msg, last

        except asyncio.CancelledError as exc:
            logger.info(f"query_handler: {session_id} cancelled!")
            if agent is not None:
                await agent.interrupt()
            raise AgentException("Task has been cancelled!") from exc
        except Exception as e:
            debug_dump_path = write_query_error_dump(
                request=request,
                exc=e,
                locals_=locals(),
            )
            path_hint = (
                f"\n(Details:  {debug_dump_path})" if debug_dump_path else ""
            )
            logger.exception(f"Error in query handler: {e}{path_hint}")
            if debug_dump_path:
                setattr(e, "debug_dump_path", debug_dump_path)
                if hasattr(e, "add_note"):
                    e.add_note(
                        f"(Details:  {debug_dump_path})",
                    )
                suffix = f"\n(Details:  {debug_dump_path})"
                e.args = (
                    (f"{e.args[0]}{suffix}" if e.args else suffix.strip()),
                ) + e.args[1:]
            raise
        finally:
            # Release sandbox in-use flag and refresh TTL.
            self._sandbox_in_use = False
            self._sandbox_last_activity = time.time()

            if agent is not None and session_state_loaded:
                await self.session.save_session_state(
                    session_id=session_id,
                    user_id=user_id,
                    agent=agent,
                )

            if self._chat_manager is not None and chat is not None:
                await self._chat_manager.update_chat(chat)

    async def _cleanup_denied_session_memory(
        self,
        session_id: str,
        user_id: str,
        denial_response: "Msg | None" = None,
    ) -> None:
        """Clean up session memory after a tool-guard denial.

        In the deny path (no agent is created), this method:

        1. Removes the LLM denial explanation (the assistant message
           immediately following the last marked entry).
        2. Strips ``TOOL_GUARD_DENIED_MARK`` from all marks lists so
           the kept tool-call info becomes normal memory entries.
        3. Appends *denial_response* (e.g. "❌ Tool denied") to the
           persisted session memory.
        """
        if not hasattr(self, "session") or self.session is None:
            return

        path = self.session._get_save_path(  # pylint: disable=protected-access
            session_id,
            user_id,
        )
        if not Path(path).exists():
            return

        try:
            def _sync_cleanup():
                with open(
                    path,
                    "r",
                    encoding="utf-8",
                    errors="surrogatepass",
                ) as f:
                    states = json.load(f)

                agent_state = states.get("agent", {})
                memory_state = agent_state.get("memory", {})
                content = memory_state.get("content", [])

                if not content:
                    return False

                def _is_marked(entry):
                    return (
                        isinstance(entry, list)
                        and len(entry) >= 2
                        and isinstance(entry[1], list)
                        and TOOL_GUARD_DENIED_MARK in entry[1]
                    )

                last_marked_idx = -1
                for i, entry in enumerate(content):
                    if _is_marked(entry):
                        last_marked_idx = i

                modified = False

                if last_marked_idx >= 0 and last_marked_idx + 1 < len(content):
                    next_entry = content[last_marked_idx + 1]
                    if (
                        isinstance(next_entry, list)
                        and len(next_entry) >= 1
                        and isinstance(next_entry[0], dict)
                        and next_entry[0].get("role") == "assistant"
                    ):
                        del content[last_marked_idx + 1]
                        modified = True

                for entry in content:
                    if _is_marked(entry):
                        entry[1].remove(TOOL_GUARD_DENIED_MARK)
                        modified = True

                if denial_response is not None:
                    ts = getattr(denial_response, "timestamp", None)
                    msg_dict = {
                        "id": getattr(denial_response, "id", ""),
                        "name": getattr(
                            denial_response, "name", "Friday",
                        ),
                        "role": getattr(
                            denial_response, "role", "assistant",
                        ),
                        "content": denial_response.content,
                        "metadata": getattr(
                            denial_response,
                            "metadata",
                            None,
                        ),
                        "timestamp": (
                            str(ts) if ts is not None else ""
                        ),
                    }
                    content.append([msg_dict, []])
                    modified = True

                if modified:
                    with open(
                        path,
                        "w",
                        encoding="utf-8",
                        errors="surrogatepass",
                    ) as f:
                        json.dump(states, f, ensure_ascii=False)
                return modified

            cleaned = await asyncio.to_thread(_sync_cleanup)
            if cleaned:
                logger.info(
                    "Tool guard: cleaned up denied session memory in %s",
                    path,
                )
        except Exception:  # pylint: disable=broad-except
            logger.warning(
                "Failed to clean up denied messages from session %s",
                session_id,
                exc_info=True,
            )

    async def init_handler(self, *args, **kwargs):
        """
        Init handler.
        """
        # Load environment variables from .env file
        # env_path = Path(__file__).resolve().parents[4] / ".env"
        env_path = Path("./") / ".env"
        if env_path.exists():
            load_dotenv(env_path)
            logger.debug(f"Loaded environment variables from {env_path}")
        else:
            logger.debug(
                f".env file not found at {env_path}, "
                "using existing environment variables",
            )

        session_dir = str(
            (self.workspace_dir if self.workspace_dir else WORKING_DIR)
            / "sessions",
        )
        self.session = SafeJSONSession(save_dir=session_dir)

    async def shutdown_handler(self, *args, **kwargs):
        """
        Shutdown handler.
        """
