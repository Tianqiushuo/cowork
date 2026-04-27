from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.exceptions import AppException, app_exception_handler
from app.core.middleware import request_logging_middleware
from app.database import engine
from app.redis_client import get_redis, close_redis
import json
import logging
import os
import socket

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def _patch_anyio_deliver_cancellation() -> None:
    """Patch anyio's CancelScope._deliver_cancellation to fix infinite
    call_soon CPU spin when all tasks are already marked for cancellation.

    Same bug and fix as CoPaw: anyio 4.13.0 _deliver_cancellation sets
    should_retry=True for ANY task in self._tasks, even if
    task._must_cancel is already True. When all tasks are already
    cancelling, this triggers infinite call_soon retries.

    Fix: Only set should_retry=True when there are tasks that actually
    need cancellation delivered (i.e., _must_cancel is False).
    """
    try:
        from anyio._backends import _asyncio
    except ImportError:
        return

    func = getattr(_asyncio.CancelScope, "_deliver_cancellation", None)
    if func is None:
        return

    if not getattr(func, "_copaw_patched", False):
        import asyncio
        from anyio._backends._asyncio import _task_started

        _orig_deliver = func

        def _patched_deliver(self, origin) -> bool:
            should_retry = False
            current = asyncio.current_task()
            for task in self._tasks:
                if task._must_cancel:  # type: ignore[attr-defined]
                    continue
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

            for scope in self._child_scopes:
                if not scope._shield and not scope.cancel_called:
                    should_retry = (
                        _orig_deliver(scope, origin) or should_retry
                    )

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


# Apply anyio patch at import time, before event loop starts.
_patch_anyio_deliver_cancellation()


# Lua: atomically take over the startup lock if the recorded holder is gone.
# KEYS[1] = lock key, ARGV[1] = expected stale value, ARGV[2] = new value,
# ARGV[3] = TTL seconds.
# Returns 1 if we took over, 0 otherwise.
_TAKEOVER_STARTUP_LOCK_LUA = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    redis.call('SET', KEYS[1], ARGV[2], 'EX', ARGV[3])
    return 1
end
return 0
"""


def _startup_lock_holder_payload() -> str:
    """Serialize current process identity for the startup lock value."""
    return json.dumps({
        "pid": os.getpid(),
        "hostname": socket.gethostname(),
    })


def _is_lock_holder_alive(raw_value) -> bool:
    """Return True if the recorded startup-lock holder still exists.

    Conservative:
    - If the lock value is the legacy "1" or unparseable, assume alive
      (fall back to TTL expiry to avoid disrupting running clusters).
    - If the holder is on a different hostname, assume alive (we cannot
      verify remote PIDs).
    - Only a missing PID on the same hostname is treated as stale.
    """
    if raw_value is None:
        return False
    if isinstance(raw_value, bytes):
        raw_value = raw_value.decode(errors="replace")
    try:
        info = json.loads(raw_value)
    except (ValueError, TypeError):
        return True  # legacy "1" or malformed -> conservative

    if not isinstance(info, dict):
        return True  # json.loads("1") → int, treat as legacy

    holder_host = info.get("hostname")
    holder_pid = info.get("pid")
    if not isinstance(holder_pid, int) or not holder_host:
        return True

    if holder_host != socket.gethostname():
        return True  # different host, cannot verify

    # Same host: check /proc (Linux) for the PID
    try:
        return os.path.isdir(f"/proc/{holder_pid}")
    except OSError:
        return True


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    logger.info("Starting up...")
    redis_client = await get_redis()
    await redis_client.ping()
    logger.info("Redis connected")

    # Initialize AgentRouter (pool mode, no fallback to single client)
    from app.config import settings
    from app.services.agent_router import AgentRouter
    from app.database import async_session_maker
    import asyncio

    router = AgentRouter(settings.COPAW_SERVICE_SECRET, redis_client)

    # SETNX startup lock: only one uvicorn worker starts the CoPaw cluster.
    # Lock value encodes {pid, hostname} so a later restart can detect a
    # stale lock (previous holder crashed mid-startup) and take over
    # atomically via CAS, instead of waiting out the full TTL.
    STARTUP_LOCK_KEY = "copaw:pool:startup_lock"
    STARTUP_LOCK_TTL = 600
    our_lock_value = _startup_lock_holder_payload()
    acquired = await redis_client.set(
        STARTUP_LOCK_KEY, our_lock_value, nx=True, ex=STARTUP_LOCK_TTL,
    )

    if not acquired:
        # Check if the existing holder is dead and take over atomically.
        existing = await redis_client.get(STARTUP_LOCK_KEY)
        ready_flag = await redis_client.get("copaw:pool:ready")
        if existing is not None and ready_flag is None and not _is_lock_holder_alive(existing):
            existing_str = (
                existing.decode() if isinstance(existing, bytes) else existing
            )
            logger.warning(
                "Detected stale CoPaw startup lock (holder=%s); attempting takeover",
                existing_str,
            )
            takeover = await redis_client.eval(
                _TAKEOVER_STARTUP_LOCK_LUA, 1,
                STARTUP_LOCK_KEY,
                existing_str, our_lock_value, str(STARTUP_LOCK_TTL),
            )
            if takeover == 1:
                logger.warning("Took over stale CoPaw startup lock")
                acquired = True

    if acquired:
        logger.info("Acquired startup lock, starting CoPaw cluster...")
        # Clear stale state
        await redis_client.delete("copaw:pool:ready")
        await redis_client.delete("copaw:pool:workers")
        await redis_client.delete("copaw:pool:fill_target")
        await redis_client.delete("copaw:pool:agent_map")

        async def _start_and_register(idx: int):
            port = router.base_port + idx
            worker = await router._start_worker(port, idx)
            router.workers[worker.url] = worker
            await router._register_worker_in_redis(worker)

        await asyncio.gather(
            *[_start_and_register(i) for i in range(router.pool_size)]
        )

        await redis_client.set("copaw:pool:ready", "1")
        await redis_client.delete(STARTUP_LOCK_KEY)
        logger.info(f"CoPaw cluster ready with {router.pool_size} workers")
    else:
        logger.info("Waiting for CoPaw cluster to be ready...")
        for _ in range(300):
            ready = await redis_client.get("copaw:pool:ready")
            if ready:
                break
            await asyncio.sleep(1)
        else:
            raise RuntimeError("CoPaw cluster startup timeout")

        worker_data = await redis_client.hgetall("copaw:pool:workers")
        for wurl, info_json in worker_data.items():
            wurl = wurl.decode() if isinstance(wurl, bytes) else wurl
            info = __import__("json").loads(info_json)
            from app.services.copaw_client import CoPawApiClient
            client = CoPawApiClient(wurl, router.service_secret)
            from app.services.agent_router import WorkerState
            w = WorkerState(
                url=wurl, client=client,
                index=info["index"], started_at=__import__("time").time(),
            )
            router.workers[wurl] = w

    # All workers: only leader handles pool management
    if acquired:
        await router._recalculate_fill_target()
        await router._ensure_pool_size()

    app.state.agent_router = router

    # Model sync: once only, by the startup lock holder
    if acquired:
        await router._sync_models_to_all_workers()

    # All workers start leader election loop
    asyncio.create_task(router._bg_leader_loop())

    yield

    # Shutdown
    logger.info("Shutting down...")
    for worker in router.workers.values():
        try:
            await worker.client.close()
        except Exception:
            pass
    await close_redis()


app = FastAPI(
    title="数字同事平台 API",
    version="1.0.0",
    lifespan=lifespan,
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Exception handler
app.add_exception_handler(AppException, app_exception_handler)

# Middleware
app.middleware("http")(request_logging_middleware)

# Health check
@app.get("/health")
async def health_check():
    return {"status": "ok"}

# API routes
from app.api.v1 import api_router
app.include_router(api_router)
