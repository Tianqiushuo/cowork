# -*- coding: utf-8 -*-
# pylint: disable=redefined-outer-name,unused-argument
import mimetypes
import os
import time
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from agentscope_runtime.engine.app import AgentApp

from ..config import load_config  # pylint: disable=no-name-in-module
from ..config.utils import get_config_path
from ..constant import DOCS_ENABLED, LOG_LEVEL_ENV, CORS_ORIGINS, WORKING_DIR
from ..__version__ import __version__
from ..utils.logging import setup_logger, add_copaw_file_handler
from .auth import AuthMiddleware
from .routers import router as api_router, create_agent_scoped_router
from .routers.agent_scoped import AgentContextMiddleware
from .routers.voice import voice_router
from ..envs import load_envs_into_environ
from ..providers.provider_manager import ProviderManager
from ..local_models.manager import LocalModelManager
from .multi_agent_manager import MultiAgentManager
from .migration import (
    migrate_legacy_workspace_to_default_agent,
    migrate_legacy_skills_to_skill_pool,
    ensure_default_agent_exists,
    ensure_qa_agent_exists,
)
from .channels.registry import register_custom_channel_routes

# Apply log level on load so reload child process gets same level as CLI.
logger = setup_logger(os.environ.get(LOG_LEVEL_ENV, "info"))


# Ensure static assets are served with browser-compatible MIME types across
# platforms (notably Windows may miss .js/.mjs mappings).
mimetypes.init()
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("application/javascript", ".mjs")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("application/wasm", ".wasm")

# Load persisted env vars into os.environ at module import time
# so they are available before the lifespan starts.
load_envs_into_environ()


def _patch_reme_chromadb_close() -> None:
    """Patch reme's ChromaFileStore/ChromaVectorStore.close() to properly
    release the chromadb PersistentClient (and its Rust/tokio threads).

    Upstream bug (reme<=0.3.1.6):
    - reme/core/file_store/chroma_file_store.py:close() assigns
      self.client = None without calling self.client.close().
    - reme/core/vector_store/chroma_vector_store.py:close() is a pure
      logging no-op.

    chromadb 1.5.5 uses Rust bindings backed by a tokio runtime whose
    lifetime is tied to SharedSystemClient refcounts. Without
    client.close(), each PersistentClient leaks ~17 tokio-runtime-w
    threads that accumulate per evicted workspace, eventually saturating
    CPU.

    This patch wraps the upstream close() so it invokes client.close()
    first, then delegates to the original implementation (preserving
    metadata persistence and super().close() behavior).

    Safety:
    - Idempotent via the _copaw_patched flag.
    - Degrades to no-op when reme is not installed.
    - chromadb.Client.close() is a public API designed for resource
      release and does not discard persisted data.
    - Re-creating a PersistentClient for the same path after close()
      is safe: SharedSystemClient._release_system pops the identifier,
      so the next PersistentClient(path) builds a fresh System.
    """
    try:
        from reme.core.file_store.chroma_file_store import ChromaFileStore
    except ImportError:
        logger.debug(
            "reme ChromaFileStore not importable, skipping chromadb "
            "close() patch",
        )
        return

    if not getattr(ChromaFileStore.close, "_copaw_patched", False):
        _orig_fs_close = ChromaFileStore.close

        async def _patched_fs_close(self):
            client = getattr(self, "client", None)
            if client is not None:
                try:
                    client.close()
                except Exception as e:  # noqa: BLE001
                    logger.warning(
                        f"ChromaFileStore client.close() failed: {e}",
                    )
            return await _orig_fs_close(self)

        _patched_fs_close._copaw_patched = True  # type: ignore[attr-defined]
        ChromaFileStore.close = _patched_fs_close
        logger.info(
            "Patched reme ChromaFileStore.close() to release chromadb "
            "tokio threads",
        )

    try:
        from reme.core.vector_store.chroma_vector_store import (
            ChromaVectorStore,
        )
    except ImportError:
        return

    if not getattr(ChromaVectorStore.close, "_copaw_patched", False):
        _orig_vs_close = ChromaVectorStore.close

        async def _patched_vs_close(self):
            client = getattr(self, "client", None)
            if client is not None:
                try:
                    client.close()
                except Exception as e:  # noqa: BLE001
                    logger.warning(
                        f"ChromaVectorStore client.close() failed: {e}",
                    )
                self.client = None
            return await _orig_vs_close(self)

        _patched_vs_close._copaw_patched = True  # type: ignore[attr-defined]
        ChromaVectorStore.close = _patched_vs_close
        logger.info(
            "Patched reme ChromaVectorStore.close() to release chromadb "
            "tokio threads",
        )


def _patch_anyio_deliver_cancellation() -> None:
    """Patch anyio's CancelScope._deliver_cancellation to fix infinite
    call_soon CPU spin when all tasks are already marked for cancellation.

    anyio 4.13.0 bug (anyio/_backends/_asyncio.py, _deliver_cancellation):
    - The loop sets should_retry=True for ANY task in self._tasks, even
      if task._must_cancel is already True.
    - When all tasks have _must_cancel=True, the loop skips them all via
      `continue`, but should_retry remains True.
    - This triggers call_soon(self._deliver_cancellation, origin), creating
      an infinite loop that runs on every event loop tick.

    Root cause trigger:
    - uvicorn sends ASGI spec_version=2.3 (< 2.4).
    - starlette StreamingResponse uses anyio.create_task_group for
      streaming (responses.py, spec_version < 2.4 path).
    - When SSE client disconnects, task_group.cancel_scope.cancel() is
      called, but tasks with anyio.to_thread.run_sync cannot be
      immediately cancelled, leaving _must_cancel=True indefinitely.

    Fix: Only set should_retry=True when there are tasks that actually
    need cancellation delivered (i.e., _must_cancel is False).

    Safety:
    - Idempotent via the _copaw_patched flag.
    - Degrades to no-op when anyio is not importable.
    - Does not change behavior when there ARE tasks to cancel; only
      eliminates useless retries when all tasks are already cancelling.
    """
    try:
        from anyio._backends import _asyncio
    except ImportError:
        logger.debug(
            "anyio _asyncio backend not importable, skipping "
            "_deliver_cancellation patch",
        )
        return

    func = getattr(_asyncio.CancelScope, "_deliver_cancellation", None)
    if func is None:
        return

    if not getattr(func, "_copaw_patched", False):
        import asyncio
        from anyio._backends._asyncio import _task_started

        _orig_deliver = func

        def _patched_deliver(self, origin) -> bool:
            """Patched _deliver_cancellation: only retry when there are
            tasks that actually need cancellation (not already _must_cancel).
            """
            should_retry = False
            current = asyncio.current_task()
            for task in self._tasks:
                if task._must_cancel:  # type: ignore[attr-defined]
                    continue
                # Only retry when there's a task that needs cancellation.
                should_retry = True

                if task is not current and (
                    task is self._host_task or _task_started(task)
                ):
                    waiter = task._fut_waiter  # type: ignore[attr-defined]
                    if not isinstance(
                        waiter, asyncio.Future
                    ) or not waiter.done():
                        task.cancel(origin._cancel_reason)
                        if (
                            task is origin._host_task
                            and origin._pending_uncancellations is not None
                        ):
                            origin._pending_uncancellations += 1

            # Deliver cancellation to child scopes.
            for scope in self._child_scopes:
                if not scope._shield and not scope.cancel_called:
                    should_retry = (
                        _orig_deliver(scope, origin) or should_retry
                    )

            # Schedule another callback if there are still tasks left.
            if origin is self:
                if should_retry:
                    self._cancel_handle = asyncio.get_running_loop().call_soon(
                        _orig_deliver, self, origin
                    )
                else:
                    self._cancel_handle = None

            return should_retry

        _patched_deliver._copaw_patched = True  # type: ignore[attr-defined]
        _asyncio.CancelScope._deliver_cancellation = _patched_deliver
        logger.info(
            "Patched anyio CancelScope._deliver_cancellation to fix "
            "infinite call_soon CPU spin",
        )


# Apply patches at import time, before MultiAgentManager or any
# memory_manager instance is created.
_patch_reme_chromadb_close()
_patch_anyio_deliver_cancellation()


# Dynamic runner that selects the correct workspace runner based on request
class DynamicMultiAgentRunner:
    """Runner wrapper that dynamically routes to the correct workspace runner.

    This allows AgentApp to work with multiple agents by inspecting
    the X-Agent-Id header on each request.
    """

    def __init__(self):
        self.framework_type = "agentscope"
        self._multi_agent_manager = None

    def set_multi_agent_manager(self, manager):
        """Set the MultiAgentManager instance after initialization."""
        self._multi_agent_manager = manager

    async def _get_workspace_runner(self, request):
        """Get the correct workspace runner based on request."""
        from .agent_context import get_current_agent_id

        # Get agent_id from context (set by middleware or header)
        agent_id = get_current_agent_id()

        logger.debug(f"_get_workspace_runner: agent_id={agent_id}")

        # Get the correct workspace runner
        if not self._multi_agent_manager:
            raise RuntimeError("MultiAgentManager not initialized")

        try:
            workspace = await self._multi_agent_manager.get_agent(agent_id)
            logger.debug(
                "Got workspace: %s, runner: %s",
                workspace.agent_id,
                workspace.runner,
            )
            return workspace.runner
        except ValueError as e:
            logger.error(f"Agent not found: {e}")
            raise
        except Exception as e:
            logger.error(
                f"Error getting workspace runner: {e}",
                exc_info=True,
            )
            raise

    async def stream_query(self, request, *args, **kwargs):
        """Dynamically route to the correct workspace runner."""
        logger.debug("DynamicMultiAgentRunner.stream_query called")
        try:
            runner = await self._get_workspace_runner(request)
            logger.debug(f"Got runner: {runner}, type: {type(runner)}")
            # Delegate to the actual runner's stream_query generator
            count = 0
            async for item in runner.stream_query(request, *args, **kwargs):
                count += 1
                logger.debug(f"Yielding item #{count}: {type(item)}")
                yield item
            logger.debug(f"stream_query completed, yielded {count} items")
        except Exception as e:
            logger.error(
                f"Error in stream_query: {e}",
                exc_info=True,
            )
            # Yield error message to client
            yield {
                "error": str(e),
                "type": "error",
            }

    async def query_handler(self, request, *args, **kwargs):
        """Dynamically route to the correct workspace runner."""
        runner = await self._get_workspace_runner(request)
        # Delegate to the actual runner's query_handler generator
        async for item in runner.query_handler(request, *args, **kwargs):
            yield item

    # Async context manager support for AgentApp lifecycle
    async def __aenter__(self):
        """
        No-op context manager entry (workspaces manage their own runners).
        """
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """No-op context manager exit (workspaces manage their own runners)."""
        return None


# Use dynamic runner for AgentApp
runner = DynamicMultiAgentRunner()

agent_app = AgentApp(
    app_name="Friday",
    app_description="A helpful assistant with background task support",
    runner=runner,
    enable_stream_task=True,
    stream_task_queue="stream_query",
    stream_task_timeout=300,
)


def _cleanup_orphan_sandbox_containers() -> None:
    """Clean up orphan sandbox containers from previous crashes/restarts.

    When the CoPaw process is killed (SIGKILL, OOM, etc.), __exit__ and
    stop() never run, leaving sandbox containers running. This function
    scans all Docker containers matching the sandbox naming pattern and
    removes those that don't belong to any currently configured agent.
    """
    import subprocess

    try:
        result = subprocess.run(
            ["docker", "ps", "-a", "--filter",
             "name=^runtime_sandbox_container_", "--format",
             "{{.ID}}\t{{.Status}}"],
            capture_output=True, text=True, timeout=10,
        )
        if result.returncode != 0:
            logger.warning(
                "Failed to list Docker containers: %s",
                result.stderr.strip(),
            )
            return

        config = load_config(get_config_path())
        agent_workspace_dirs = set()
        for profile in config.agents.profiles.values():
            if hasattr(profile, "workspace_dir"):
                agent_workspace_dirs.add(profile.workspace_dir)

        lines = result.stdout.strip().splitlines()
        for line in lines:
            if not line.strip():
                continue
            parts = line.split("\t", 1)
            container_id = parts[0].strip()
            status = parts[1].strip() if len(parts) > 1 else ""

            # Inspect the container to find its workspace mount.
            try:
                inspect_result = subprocess.run(
                    ["docker", "inspect", "--format",
                     "{{range .Mounts}}{{.Source}}:{{.Destination}};{{end}}",
                     container_id],
                    capture_output=True, text=True, timeout=5,
                )
                if inspect_result.returncode != 0:
                    continue

                mounts = inspect_result.stdout.strip()
                is_orphan = True
                for mount in mounts.split(";"):
                    if not mount:
                        continue
                    source = mount.split(":", 1)[0]
                    if source in agent_workspace_dirs:
                        is_orphan = False
                        break

                if is_orphan:
                    rm_result = subprocess.run(
                        ["docker", "rm", "-f", container_id],
                        capture_output=True, text=True, timeout=10,
                    )
                    if rm_result.returncode == 0:
                        logger.info(
                            "Cleaned up orphan sandbox container %s (%s)",
                            container_id, status,
                        )
                    else:
                        logger.warning(
                            "Failed to remove orphan container %s: %s",
                            container_id, rm_result.stderr.strip(),
                        )
                # else: container belongs to a configured agent, keep it
            except (subprocess.TimeoutExpired, OSError) as exc:
                logger.debug(
                    "Failed to inspect container %s: %s",
                    container_id, exc,
                )

    except (subprocess.TimeoutExpired, FileNotFoundError) as exc:
        logger.debug("Orphan container cleanup skipped: %s", exc)


@asynccontextmanager
async def lifespan(
    app: FastAPI,
):  # pylint: disable=too-many-statements,too-many-branches
    startup_start_time = time.time()

    # 日志路径：优先使用环境变量 COPAW_LOG_FILE，否则回退到 WORKING_DIR
    log_file = os.environ.get("COPAW_LOG_FILE")
    if log_file:
        add_copaw_file_handler(Path(log_file))
    else:
        add_copaw_file_handler(WORKING_DIR / "copaw.log")

    # Auto-register admin from env vars (for automated deployments)
    from .auth import auto_register_from_env

    auto_register_from_env()

    # Clean up orphan sandbox containers from previous crashes/restarts
    _cleanup_orphan_sandbox_containers()

    try:
        from ..utils.telemetry import (
            collect_and_upload_telemetry,
            has_telemetry_been_collected,
            is_telemetry_opted_out,
        )

        if not is_telemetry_opted_out(
            WORKING_DIR,
        ) and not has_telemetry_been_collected(WORKING_DIR):
            collect_and_upload_telemetry(WORKING_DIR)
    except Exception:
        logger.debug(
            "Telemetry collection skipped due to error",
            exc_info=True,
        )

    # --- Multi-agent migration and initialization ---
    logger.info("Checking for legacy config migration...")
    migrate_legacy_workspace_to_default_agent()
    ensure_default_agent_exists()
    migrate_legacy_skills_to_skill_pool()
    ensure_qa_agent_exists()

    # --- Multi-agent manager initialization ---
    logger.info("Initializing MultiAgentManager...")
    multi_agent_manager = MultiAgentManager()

    # Start all configured agents (handled by manager)
    await multi_agent_manager.start_all_configured_agents()

    # --- Model provider manager (non-reloadable, in-memory) ---
    provider_manager = ProviderManager.get_instance()
    # Load active_model.json on startup (bugfix: __init__ never called load_active_model)
    provider_manager.active_model = provider_manager.load_active_model()
    if provider_manager.active_model:
        logger.info("Loaded active model: %s/%s", provider_manager.active_model.provider_id, provider_manager.active_model.model)

    # --- Local model manager initialization ---
    local_model_manager = LocalModelManager.get_instance()

    # Expose to endpoints - multi-agent manager
    app.state.multi_agent_manager = multi_agent_manager

    # Connect DynamicMultiAgentRunner to MultiAgentManager
    if isinstance(runner, DynamicMultiAgentRunner):
        runner.set_multi_agent_manager(multi_agent_manager)

    # Helper function to get agent instance by ID (async)
    async def _get_agent_by_id(agent_id: str = None):
        """Get agent instance by ID, or active agent if not specified."""
        if agent_id is None:
            config = load_config(get_config_path())
            agent_id = config.agents.active_agent or "default"
        return await multi_agent_manager.get_agent(agent_id)

    app.state.get_agent_by_id = _get_agent_by_id

    # Global managers (shared across all agents)
    app.state.provider_manager = provider_manager
    app.state.local_model_manager = local_model_manager

    provider_manager.start_local_model_resume(local_model_manager)

    # Setup approval service with default agent's channel_manager
    default_agent = await multi_agent_manager.get_agent("default")
    if default_agent.channel_manager:
        from .approvals import get_approval_service

        get_approval_service().set_channel_manager(
            default_agent.channel_manager,
        )

    startup_elapsed = time.time() - startup_start_time
    logger.debug(
        f"Application startup completed in {startup_elapsed:.3f} seconds",
    )

    try:
        yield
    finally:
        local_model_mgr = getattr(app.state, "local_model_manager", None)
        if local_model_mgr is not None:
            logger.info("Stopping local model server...")
            try:
                await local_model_mgr.shutdown_server()
            except Exception as exc:
                logger.error(
                    "Error shutting down local model server gracefully: %s",
                    exc,
                )
                with suppress(OSError, RuntimeError, ValueError):
                    local_model_mgr.force_shutdown_server()

        # Stop multi-agent manager (stops all agents and their components)
        multi_agent_mgr = getattr(app.state, "multi_agent_manager", None)
        if multi_agent_mgr is not None:
            logger.info("Stopping MultiAgentManager...")
            try:
                await multi_agent_mgr.stop_all()
            except Exception as e:
                logger.error(f"Error stopping MultiAgentManager: {e}")

        logger.info("Application shutdown complete")


app = FastAPI(
    lifespan=lifespan,
    docs_url="/docs" if DOCS_ENABLED else None,
    redoc_url="/redoc" if DOCS_ENABLED else None,
    openapi_url="/openapi.json" if DOCS_ENABLED else None,
)

# Add agent context middleware for agent-scoped routes
app.add_middleware(AgentContextMiddleware)

app.add_middleware(AuthMiddleware)

# Apply CORS middleware if CORS_ORIGINS is set
if CORS_ORIGINS:
    origins = [o.strip() for o in CORS_ORIGINS.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition"],
    )


# Console static dir: env, or copaw package data (console), or cwd.
_CONSOLE_STATIC_ENV = "COPAW_CONSOLE_STATIC_DIR"


def _resolve_console_static_dir() -> str:
    if os.environ.get(_CONSOLE_STATIC_ENV):
        return os.environ[_CONSOLE_STATIC_ENV]
    # Shipped dist lives in copaw package as static data
    pkg_dir = Path(__file__).resolve().parent.parent
    candidate = pkg_dir / "console"
    if candidate.is_dir() and (candidate / "index.html").exists():
        return str(candidate)

    # Fallback to repo data
    repo_dir = pkg_dir.parent.parent
    candidate = repo_dir / "console" / "dist"
    if candidate.is_dir() and (candidate / "index.html").exists():
        return str(candidate)

    # Fallback to cwd data
    cwd = Path(os.getcwd())
    for subdir in ("console/dist", "console_dist"):
        candidate = cwd / subdir
        if candidate.is_dir() and (candidate / "index.html").exists():
            return str(candidate)

    fallback = cwd / "console" / "dist"
    logger.warning(
        f"Console static directory not found. Falling back to '{fallback}'.",
    )
    return str(fallback)


_CONSOLE_STATIC_DIR = _resolve_console_static_dir()
_CONSOLE_INDEX = (
    Path(_CONSOLE_STATIC_DIR) / "index.html" if _CONSOLE_STATIC_DIR else None
)
logger.info(f"STATIC_DIR: {_CONSOLE_STATIC_DIR}")


@app.get("/")
def read_root():
    if _CONSOLE_INDEX and _CONSOLE_INDEX.exists():
        return FileResponse(_CONSOLE_INDEX)
    return {
        "message": (
            "CoPaw Web Console is not available. "
            "If you installed CoPaw from source code, please run "
            "`npm ci && npm run build` in CoPaw's `console/` "
            "directory, and restart CoPaw to enable the "
            "web console."
        ),
    }


@app.get("/api/version")
def get_version():
    """Return the current CoPaw version."""
    return {"version": __version__}


app.include_router(api_router, prefix="/api")

# Agent-scoped router: /api/agents/{agentId}/chats, etc.
agent_scoped_router = create_agent_scoped_router()
app.include_router(agent_scoped_router, prefix="/api")


app.include_router(
    agent_app.router,
    prefix="/api/agent",
    tags=["agent"],
)

# Voice channel: Twilio-facing endpoints at root level (not under /api/).
# POST /voice/incoming, WS /voice/ws, POST /voice/status-callback
app.include_router(voice_router, tags=["voice"])

# Custom channel routes (before SPA catch-all to ensure route priority)
register_custom_channel_routes(app)

# Console static files and SPA fallback
# Register these AFTER API routes to ensure proper routing priority
if os.path.isdir(_CONSOLE_STATIC_DIR):
    _console_path = Path(_CONSOLE_STATIC_DIR)

    def _serve_console_index():
        if _CONSOLE_INDEX and _CONSOLE_INDEX.exists():
            return FileResponse(_CONSOLE_INDEX)

        raise HTTPException(status_code=404, detail="Not Found")

    @app.get("/logo.png")
    def _console_logo():
        f = _console_path / "logo.png"
        if f.is_file():
            return FileResponse(f, media_type="image/png")
        raise HTTPException(status_code=404, detail="Not Found")

    @app.get("/dark-logo.png")
    def _console_dark_logo():
        f = _console_path / "dark-logo.png"
        if f.is_file():
            return FileResponse(f, media_type="image/png")
        raise HTTPException(status_code=404, detail="Not Found")

    @app.get("/copaw-symbol.svg")
    def _console_icon():
        f = _console_path / "copaw-symbol.svg"
        if f.is_file():
            return FileResponse(f, media_type="image/svg+xml")
        raise HTTPException(status_code=404, detail="Not Found")

    @app.get("/copaw-dark.png")
    def _console_dark_icon():
        f = _console_path / "copaw-dark.png"
        if f.is_file():
            return FileResponse(f, media_type="image/png")
        raise HTTPException(status_code=404, detail="Not Found")

    _assets_dir = _console_path / "assets"
    if _assets_dir.is_dir():
        app.mount(
            "/assets",
            StaticFiles(directory=str(_assets_dir)),
            name="assets",
        )

    @app.get("/console")
    @app.get("/console/")
    @app.get("/console/{full_path:path}")
    def _console_spa_alias(full_path: str = ""):
        _ = full_path
        return _serve_console_index()

    # SPA fallback: catch-all route for frontend routing
    # Must be registered AFTER all API routes to avoid conflicts
    @app.get("/{full_path:path}")
    def _console_spa(full_path: str):
        # Prevent catching common system/special paths
        if full_path in ("docs", "redoc", "openapi.json"):
            raise HTTPException(status_code=404, detail="Not Found")
        # Skip API routes (should already be matched due to registration order)
        if full_path.startswith("api/") or full_path == "api":
            raise HTTPException(status_code=404, detail="Not Found")
        return _serve_console_index()
