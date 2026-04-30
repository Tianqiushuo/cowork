import httpx
import json
import logging
import os
import tempfile
import time
from pathlib import Path
from typing import Any
from app.core.exceptions import CoPawSyncException

logger = logging.getLogger(__name__)


class CoPawApiClient:
    """CoPaw REST API 客户端 - 平台到 CoPaw 的唯一出口"""

    def __init__(self, base_url: str, service_secret: str = ""):
        self.base_url = base_url.rstrip("/")
        self.service_secret = service_secret
        _api_limits = httpx.Limits(
            max_connections=300,
            max_keepalive_connections=150,
            keepalive_expiry=600,
        )
        _stream_limits = httpx.Limits(
            max_connections=500,
            max_keepalive_connections=200,
        )
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=httpx.Timeout(500.0, connect=10.0),
            headers=self._build_default_headers(),
            limits=_api_limits,
        )
        # SSE 流式专用客户端：无读取超时，避免长对话超时
        self._stream_client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=httpx.Timeout(None, connect=10.0),
            headers=self._build_default_headers(),
            limits=_stream_limits,
        )

    def _build_default_headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.service_secret:
            headers["Authorization"] = f"Bearer {self.service_secret}"
        return headers

    async def _request(self, method: str, path: str, **kwargs) -> dict:
        """统一请求封装"""
        # 合并 headers：默认 headers + 传入的 headers（传入的优先级更高）
        if 'headers' in kwargs:
            merged_headers = {**self._build_default_headers(), **kwargs['headers']}
            kwargs['headers'] = merged_headers

        try:
            response = await self._client.request(method, path, **kwargs)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as e:
            logger.error(f"CoPaw API error: {e.response.status_code} {e.response.text}")
            raise CoPawSyncException(f"CoPaw 请求失败: {e.response.text}")
        except Exception as e:
            logger.error(f"CoPaw connection error: {str(e)}")
            raise CoPawSyncException(f"CoPaw 连接失败: {str(e)}")

    async def _stream_request(self, method: str, path: str, **kwargs) -> httpx.Response:
        """流式请求（SSE）— 使用 stream=True 实现真正的增量流式传输"""
        # 合并 headers
        if 'headers' in kwargs:
            merged_headers = {**self._build_default_headers(), **kwargs['headers']}
            kwargs['headers'] = merged_headers

        start = time.time()
        try:
            request = self._stream_client.build_request(method, path, **kwargs)
            response = await self._stream_client.send(request, stream=True)
            elapsed = time.time() - start
            logger.info(
                "[SSE-COPAW] connected path=%s status=%d connect_time=%.1fs",
                path, response.status_code, elapsed,
            )
            response.raise_for_status()
            return response
        except Exception as e:
            elapsed = time.time() - start
            logger.error(
                "[SSE-COPAW] connect_error path=%s elapsed=%.1fs error=%s: %s",
                path, elapsed, type(e).__name__, e,
            )
            raise CoPawSyncException(f"CoPaw 流式请求失败: {str(e)}")

    # === Agent 管理 ===
    async def create_agent(self, name: str, description: str = "", language: str = "zh", workspace_dir: str = None) -> dict:
        """POST /api/agents"""
        payload = {
            "name": name,
            "description": description,
            "language": language,
        }
        if workspace_dir:
            payload["workspace_dir"] = workspace_dir

        result = await self._request("POST", "/api/agents", json=payload)

        # 安全修复：修改 agent.json 中的 workspace_dir 为 /workspace
        # 防止 Agent 通过读取 agent.json 获知宿主机路径
        if workspace_dir and result.get("id"):
            try:
                agent_json_path = Path(workspace_dir) / "agent.json"
                if agent_json_path.exists():
                    with open(agent_json_path, 'r', encoding='utf-8') as f:
                        agent_config = json.load(f)
                    agent_config["workspace_dir"] = "/workspace"
                    # 原子写入，避免并发读取到截断文件
                    tmp = None
                    try:
                        with tempfile.NamedTemporaryFile(
                            mode="w", dir=agent_json_path.parent,
                            prefix=".agent_", suffix=".json",
                            delete=False, encoding="utf-8",
                        ) as tf:
                            json.dump(agent_config, tf, ensure_ascii=False, indent=2)
                            tf.flush()
                            os.fsync(tf.fileno())
                            tmp = Path(tf.name)
                        tmp.replace(agent_json_path)
                        tmp = None
                    finally:
                        if tmp is not None and tmp.exists():
                            tmp.unlink(missing_ok=True)
            except Exception as e:
                logger.warning(f"Failed to sanitize agent.json workspace_dir: {e}")

        return result

    async def get_agent(self, agent_id: str) -> dict:
        """GET /api/agents/{agent_id}"""
        return await self._request("GET", f"/api/agents/{agent_id}")

    async def update_agent(self, agent_id: str, config: dict) -> dict:
        """PUT /api/agents/{agent_id}"""
        return await self._request("PUT", f"/api/agents/{agent_id}", json=config)

    async def delete_agent(self, agent_id: str) -> dict:
        """DELETE /api/agents/{agent_id}"""
        return await self._request("DELETE", f"/api/agents/{agent_id}")

    # === Chat 管理 ===
    async def list_chats(self, agent_id: str, user_id: str = None, channel: str = None) -> list[dict]:
        """GET /api/agents/{agent_id}/chats"""
        params = {}
        if user_id:
            params["user_id"] = user_id
        if channel:
            params["channel"] = channel
        return await self._request("GET", f"/api/agents/{agent_id}/chats", params=params)

    async def create_chat(self, agent_id: str, session_id: str, user_id: str, channel: str = "console") -> dict:
        """POST /api/agents/{agent_id}/chats"""
        return await self._request("POST", f"/api/agents/{agent_id}/chats", json={
            "session_id": session_id,
            "user_id": user_id,
            "channel": channel,
        })

    async def get_chat_history(self, agent_id: str, chat_id: str) -> dict:
        """GET /api/agents/{agent_id}/chats/{chat_id}"""
        return await self._request("GET", f"/api/agents/{agent_id}/chats/{chat_id}")

    async def delete_chat(self, agent_id: str, chat_id: str) -> dict:
        """DELETE /api/agents/{agent_id}/chats/{chat_id}"""
        return await self._request("DELETE", f"/api/agents/{agent_id}/chats/{chat_id}")

    # === Console 对话（SSE 流式）===
    async def chat_stream(self, agent_id: str, request_body: dict) -> httpx.Response:
        """POST /api/agents/{agent_id}/console/chat -> SSE stream"""
        return await self._stream_request("POST", f"/api/agents/{agent_id}/console/chat", json=request_body)

    async def stop_chat(self, agent_id: str, chat_id: str) -> dict:
        """POST /api/agents/{agent_id}/console/chat/stop"""
        return await self._request("POST", f"/api/agents/{agent_id}/console/chat/stop", params={"chat_id": chat_id})

    # === 工作文件 ===
    async def list_agent_files(self, agent_id: str) -> list[dict]:
        """GET /api/agents/{agent_id}/agent/files"""
        return await self._request("GET", f"/api/agents/{agent_id}/agent/files")

    async def get_agent_file(self, agent_id: str, filename: str) -> dict:
        """GET /api/agents/{agent_id}/agent/files/{filename}"""
        return await self._request("GET", f"/api/agents/{agent_id}/agent/files/{filename}")

    async def put_agent_file(self, agent_id: str, filename: str, content: str) -> dict:
        """PUT /api/agents/{agent_id}/agent/files/{filename}"""
        return await self._request("PUT", f"/api/agents/{agent_id}/agent/files/{filename}", json={"content": content})

    async def get_system_prompt_files(self, agent_id: str) -> list[str]:
        """GET /api/agents/{agent_id}/agent/system-prompt-files"""
        return await self._request("GET", f"/api/agents/{agent_id}/agent/system-prompt-files")

    async def set_system_prompt_files(self, agent_id: str, files: list[str]) -> list[str]:
        """PUT /api/agents/{agent_id}/agent/system-prompt-files"""
        return await self._request("PUT", f"/api/agents/{agent_id}/agent/system-prompt-files", json=files)

    # === 记忆文件 ===
    async def list_memory_files(self, agent_id: str) -> list[dict]:
        """GET /api/agents/{agent_id}/agent/memory"""
        return await self._request("GET", f"/api/agents/{agent_id}/agent/memory")

    async def get_memory_file(self, agent_id: str, md_name: str) -> dict:
        """GET /api/agents/{agent_id}/agent/memory/{md_name}"""
        return await self._request("GET", f"/api/agents/{agent_id}/agent/memory/{md_name}")

    async def put_memory_file(self, agent_id: str, md_name: str, content: str) -> dict:
        """PUT /api/agents/{agent_id}/agent/memory/{md_name}"""
        return await self._request("PUT", f"/api/agents/{agent_id}/agent/memory/{md_name}", json={"content": content})

    # === Skill 管理 ===
    async def list_skills(self, agent_id: str) -> list[dict]:
        """GET /api/agents/{agent_id}/skills"""
        return await self._request("GET", f"/api/agents/{agent_id}/skills")

    async def upload_skill(self, agent_id: str, file_path: str, enable: bool = True) -> dict:
        """POST /api/agents/{agent_id}/skills/upload"""
        import os
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"Skill 文件不存在: {file_path}")

        # 创建临时客户端，不设置 Content-Type（让 httpx 自动处理 multipart）
        headers = {}
        if self.service_secret:
            headers["Authorization"] = f"Bearer {self.service_secret}"

        async with httpx.AsyncClient(base_url=self.base_url, timeout=httpx.Timeout(500.0), headers=headers) as client:
            with open(file_path, 'rb') as f:
                files = {'file': (os.path.basename(file_path), f, 'application/zip')}
                response = await client.post(
                    f"/api/agents/{agent_id}/skills/upload",
                    files=files,
                    params={"enable": enable, "overwrite": True}
                )
                response.raise_for_status()
                return response.json()

    async def enable_skill(self, agent_id: str, skill_name: str) -> dict:
        """POST /api/agents/{agent_id}/skills/{name}/enable"""
        return await self._request("POST", f"/api/agents/{agent_id}/skills/{skill_name}/enable")

    async def disable_skill(self, agent_id: str, skill_name: str) -> dict:
        """POST /api/agents/{agent_id}/skills/{name}/disable"""
        return await self._request("POST", f"/api/agents/{agent_id}/skills/{skill_name}/disable")

    async def delete_skill(self, agent_id: str, skill_name: str) -> dict:
        """DELETE /api/agents/{agent_id}/skills/{name}"""
        return await self._request("DELETE", f"/api/agents/{agent_id}/skills/{skill_name}")

    # === MCP 管理 ===
    async def list_mcp(self, agent_id: str) -> list[dict]:
        """GET /api/agents/{agent_id}/mcp"""
        return await self._request("GET", f"/api/agents/{agent_id}/mcp")

    async def create_mcp(self, agent_id: str, client_key: str, config: dict) -> dict:
        """POST /api/agents/{agent_id}/mcp"""
        return await self._request("POST", f"/api/agents/{agent_id}/mcp", json={"client_key": client_key, "client": config})

    async def update_mcp(self, agent_id: str, client_key: str, config: dict) -> dict:
        """PUT /api/agents/{agent_id}/mcp/{clientKey}"""
        return await self._request("PUT", f"/api/agents/{agent_id}/mcp/{client_key}", json=config)

    async def delete_mcp(self, agent_id: str, client_key: str) -> dict:
        """DELETE /api/agents/{agent_id}/mcp/{clientKey}"""
        return await self._request("DELETE", f"/api/agents/{agent_id}/mcp/{client_key}")

    # === LLM 模型 ===
    async def set_provider_config(self, provider_id: str, config: dict) -> dict:
        """PUT /api/models/{providerId}/config - 全局"""
        return await self._request("PUT", f"/api/models/{provider_id}/config", json=config)

    async def set_active_model(self, agent_id: str, provider_id: str, model: str) -> dict:
        """PUT /api/models/active - per-agent"""
        return await self._request("PUT", "/api/models/active", json={
            "provider_id": provider_id,
            "model": model,
            "scope": "agent",
            "agent_id": agent_id,
        })

    # === Agent 配置 ===
    async def get_agent_config(self, agent_id: str) -> dict:
        """GET /api/agents/{agent_id} - 获取 agent 配置"""
        return await self.get_agent(agent_id)

    async def update_agent_config(self, agent_id: str, config: dict) -> dict:
        """PUT /api/agents/{agent_id} - 更新 agent 配置"""
        return await self.update_agent(agent_id, config)

    # === Channel 管理 ===
    async def get_agent_channels(self, agent_id: str) -> dict:
        """GET /api/config/channels - 获取所有渠道配置"""
        return await self._request("GET", "/api/config/channels", headers={"X-Agent-Id": agent_id})

    async def get_agent_channel(self, agent_id: str, channel_name: str) -> dict:
        """GET /api/config/channels/{channel_name} - 获取单个渠道配置"""
        return await self._request("GET", f"/api/config/channels/{channel_name}", headers={"X-Agent-Id": agent_id})

    async def update_agent_channel(self, agent_id: str, channel_name: str, config: dict) -> dict:
        """PUT /api/config/channels/{channel_name} - 更新单个渠道配置"""
        return await self._request("PUT", f"/api/config/channels/{channel_name}", json=config, headers={"X-Agent-Id": agent_id})

    async def get_channel_types(self, agent_id: str) -> list:
        """GET /api/config/channels/types - 获取可用渠道类型"""
        return await self._request("GET", "/api/config/channels/types", headers={"X-Agent-Id": agent_id})

    async def get_weixin_qrcode(self, agent_id: str) -> dict:
        """GET /api/config/channels/weixin/qrcode - 获取微信登录二维码"""
        return await self._request("GET", "/api/config/channels/weixin/qrcode", headers={"X-Agent-Id": agent_id})

    async def get_weixin_qrcode_status(self, agent_id: str, qrcode: str) -> dict:
        """GET /api/config/channels/weixin/qrcode/status - 查询微信扫码状态"""
        return await self._request("GET", f"/api/config/channels/weixin/qrcode/status?qrcode={qrcode}", headers={"X-Agent-Id": agent_id})

    # === 预热 ===
    async def warmup_agent(self, agent_id: str) -> dict:
        """POST /api/agents/{agent_id}/workspace/warmup - 触发沙箱预热"""
        return await self._request("POST", f"/api/agents/{agent_id}/workspace/warmup")

    async def invalidate_agent_cache(self, agent_id: str) -> dict:
        """POST /api/agents/{agent_id}/agent/invalidate-cache - 清除缓存 agent"""
        try:
            return await self._request(
                "POST", f"/api/agents/{agent_id}/agent/invalidate-cache"
            )
        except Exception as e:
            logger.warning(
                f"Failed to invalidate CoPaw agent cache for {agent_id}: {e}"
            )
            return {"success": False, "error": str(e)}

    async def close(self):
        """关闭客户端"""
        await self._client.aclose()
        await self._stream_client.aclose()

