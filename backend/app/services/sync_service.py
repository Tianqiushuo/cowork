import asyncio
from pathlib import Path
from app.services.copaw_client import CoPawApiClient
from app.models import BusinessWorkspace, TemplateVersion


class CoPawSyncService:
    """将平台侧配置同步到 CoPaw Agent"""

    def __init__(self, copaw_client: CoPawApiClient):
        self.copaw = copaw_client
        self._locks: dict[int, asyncio.Lock] = {}

    async def sync_workspace_from_template(self, workspace: BusinessWorkspace, template_version: TemplateVersion):
        """首次创建或模板更新时，将模板配置同步到 CoPaw Agent"""
        agent_id = workspace.copaw_agent_id
        config = template_version.config_snapshot

        # 1. 写入工作文件到本地 workspace 目录
        workspace_dir = Path(f"/data/workspaces/{workspace.org_id}/{workspace.id}")
        workspace_dir.mkdir(parents=True, exist_ok=True)

        for filename, key in [
            ("PROFILE.md", "profile_md"),
            ("SOUL.md", "soul_md"),
            ("AGENTS.md", "agents_md"),
            ("BOOTSTRAP.md", "bootstrap_md"),
            ("HEARTBEAT.md", "heartbeat_md"),
            ("MEMORY.md", "memory_md"),
        ]:
            content = config.get(key, "")
            if content:
                # 写入本地文件
                (workspace_dir / filename).write_text(content, encoding="utf-8")
                # 同时同步到 CoPaw
                await self.copaw.put_agent_file(agent_id, filename, content)

        # 2. 同步完整 Agent 配置
        agent_update = {}

        if "agent_running_config" in config:
            agent_update["running"] = config["agent_running_config"]
        if "agent_channels" in config:
            agent_update["channels"] = config["agent_channels"]
        if "agent_mcp_clients" in config:
            agent_update.setdefault("mcp", {})["clients"] = config["agent_mcp_clients"]
        if "agent_tools" in config:
            agent_update["tools"] = config["agent_tools"]
        if "system_prompt_files" in config:
            agent_update["system_prompt_files"] = config["system_prompt_files"]
        if "llm_routing" in config:
            agent_update["llm_routing"] = config["llm_routing"]
        if "heartbeat_config" in config:
            agent_update["heartbeat"] = config["heartbeat_config"]
        if "active_model" in config:
            agent_update["active_model"] = config["active_model"]

        if agent_update:
            existing = await self.copaw.get_agent(agent_id)
            existing.update(agent_update)
            await self.copaw.update_agent(agent_id, existing)
