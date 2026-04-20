from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.exceptions import AppException, app_exception_handler
from app.core.middleware import request_logging_middleware
from app.database import engine
from app.redis_client import get_redis, close_redis
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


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

    # SETNX startup lock: only one uvicorn worker starts the CoPaw cluster
    STARTUP_LOCK_KEY = "copaw:pool:startup_lock"
    STARTUP_LOCK_TTL = 600
    acquired = await redis_client.set(STARTUP_LOCK_KEY, "1", nx=True, ex=STARTUP_LOCK_TTL)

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
