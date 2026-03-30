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

    # Initialize CoPaw client
    from app.services.copaw_client import CoPawApiClient
    from app.config import settings
    app.state.copaw_client = CoPawApiClient(settings.COPAW_BASE_URL, settings.COPAW_SERVICE_SECRET)
    logger.info(f"CoPaw client initialized: {settings.COPAW_BASE_URL}")

    # Sync all providers and models to CoPaw
    try:
        from app.services.model_sync import sync_all_models_to_copaw
        from app.database import async_session_maker
        async with async_session_maker() as db:
            await sync_all_models_to_copaw(db, app.state.copaw_client)
        logger.info("Models synced to CoPaw")
    except Exception as e:
        logger.error(f"Failed to sync models to CoPaw: {e}")

    yield

    # Shutdown
    logger.info("Shutting down...")
    await app.state.copaw_client.close()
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
