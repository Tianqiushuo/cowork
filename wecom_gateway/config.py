"""wecom_gateway 配置加载。"""

import os
from dotenv import load_dotenv

load_dotenv()

PORT = int(os.getenv("WECOM_GATEWAY_PORT", "9000"))
BACKEND_BASE_URL = os.getenv("BACKEND_BASE_URL", "http://127.0.0.1:8001").rstrip("/")
BACKEND_API_PREFIX = os.getenv("BACKEND_API_PREFIX", "/api/v1").rstrip("/")
SERVICE_SECRET = os.getenv("SERVICE_SECRET", "")
MESSAGE_AGGREGATE_MS = int(os.getenv("MESSAGE_AGGREGATE_MS", "500"))
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
