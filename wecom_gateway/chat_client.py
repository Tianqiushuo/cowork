"""Backend Chat API SSE 流式消费 + 文件上传/下载。"""

import json
import logging
from typing import AsyncIterator, Dict, Any, List

import httpx

from . import config

logger = logging.getLogger(__name__)


async def chat_stream(
    auth_header: str,
    workspace_id: int,
    session_id: int,
    content_parts: List[Dict[str, Any]],
) -> AsyncIterator[Dict[str, Any]]:
    """调用 Backend POST /api/v1/user/chat，yield 解析后的 SSE 事件。"""
    url = f"{config.BACKEND_BASE_URL}{config.BACKEND_API_PREFIX}/user/chat"
    body = {
        "workspace_id": workspace_id,
        "session_id": session_id,
        "input": [{"role": "user", "content": content_parts}],
    }
    timeout = httpx.Timeout(None, connect=10.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        async with client.stream(
            "POST",
            url,
            json=body,
            headers={"Authorization": auth_header},
        ) as resp:
            if resp.status_code != 200:
                raw = (await resp.aread())[:500]
                logger.error(
                    "chat API error: HTTP %s body=%s",
                    resp.status_code,
                    raw.decode("utf-8", errors="replace"),
                )
                return

            buf = ""
            async for chunk in resp.aiter_text():
                buf += chunk
                while "\n" in buf:
                    line, buf = buf.split("\n", 1)
                    line = line.strip()
                    if not line or line.startswith(":"):
                        continue
                    if not line.startswith("data:"):
                        continue
                    raw_json = line[5:].strip()
                    if not raw_json or raw_json == "[DONE]":
                        continue
                    try:
                        yield json.loads(raw_json)
                    except json.JSONDecodeError:
                        continue


async def upload_file(
    auth_header: str,
    workspace_id: int,
    file_bytes: bytes,
    filename: str,
    content_type: str = "application/octet-stream",
) -> str:
    """调用 Backend POST /chat/upload，返回存储名。"""
    url = f"{config.BACKEND_BASE_URL}{config.BACKEND_API_PREFIX}/user/chat/upload"
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            url,
            data={"workspace_id": str(workspace_id)},
            files={"file": (filename, file_bytes, content_type)},
            headers={"Authorization": auth_header},
        )
        if resp.status_code != 200:
            logger.error("upload failed: HTTP %s", resp.status_code)
            return ""
        result = resp.json()
        return result.get("url") or result.get("file_name") or ""


async def download_chat_file(
    auth_header: str,
    workspace_id: int,
    filename: str,
) -> bytes:
    """调用 Backend GET /chat/files/{workspace_id}/{filename}，返回文件内容。"""
    url = (
        f"{config.BACKEND_BASE_URL}{config.BACKEND_API_PREFIX}"
        f"/user/chat/files/{workspace_id}/{filename}"
    )
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.get(url, headers={"Authorization": auth_header})
        if resp.status_code != 200:
            logger.error("download file failed: HTTP %s %s", resp.status_code, filename)
            return b""
        return resp.content
