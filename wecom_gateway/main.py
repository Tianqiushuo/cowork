"""wecom_gateway 服务入口：HTTP 管理接口 + 连接管理。"""

from __future__ import annotations

import asyncio
import logging
import signal

from aiohttp import web

from . import config
from .manager import ConnectionManager

logger = logging.getLogger(__name__)

manager = ConnectionManager()


async def health(_request: web.Request) -> web.Response:
    return web.json_response({"status": "ok"})


async def list_connections(_request: web.Request) -> web.Response:
    return web.json_response(manager.status())


async def reload_connections(_request: web.Request) -> web.Response:
    try:
        result = await manager.reload()
        return web.json_response(result)
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)


async def send_message(request: web.Request) -> web.Response:
    """POST /messages/send — 主动发送消息到企微。

    Body: {"bot_id": "...", "chatid": "...", "content": "...", "msg_type": "markdown"}
    """
    body = await request.json()
    bot_id = body.get("bot_id", "")
    chatid = body.get("chatid", "") or body.get("target_chatid", "")
    content = body.get("content", "")
    msg_type = body.get("msg_type", "markdown")

    if not bot_id or not chatid or not content:
        return web.json_response({"error": "bot_id, chatid, content required"}, status=400)

    conn = manager.get_connection(bot_id)
    if not conn:
        return web.json_response({"error": f"bot {bot_id[:12]} not connected"}, status=404)

    ok = await conn.send_message(chatid, content, msg_type)
    if ok:
        return web.json_response({"status": "sent"})
    return web.json_response({"error": "send failed"}, status=500)


async def on_startup(app: web.Application) -> None:
    count = await manager.start_all()
    logger.info("startup: %d connections established", count)


async def on_shutdown(app: web.Application) -> None:
    await manager.stop_all()


def create_app() -> web.Application:
    app = web.Application()
    app.router.add_get("/health", health)
    app.router.add_get("/connections", list_connections)
    app.router.add_post("/connections/reload", reload_connections)
    app.router.add_post("/messages/send", send_message)
    app.on_startup.append(on_startup)
    app.on_shutdown.append(on_shutdown)
    return app


def main() -> None:
    logging.basicConfig(
        level=getattr(logging, config.LOG_LEVEL, logging.INFO),
        format="%(asctime)s %(levelname)-7s [%(name)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    app = create_app()
    logger.info("wecom_gateway starting on port %d", config.PORT)
    web.run_app(app, host="0.0.0.0", port=config.PORT, print=None)


if __name__ == "__main__":
    main()
