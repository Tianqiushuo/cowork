# -*- coding: utf-8 -*-
"""Hardened sandbox type with network isolation and capability dropping."""
import logging
import os

from agentscope_runtime.sandbox.box.sandbox import Sandbox
from agentscope_runtime.sandbox.enums import SandboxType
from agentscope_runtime.sandbox.registry import SandboxRegistry
from agentscope_runtime.sandbox.utils import build_image_uri
from agentscope_runtime.sandbox.constant import TIMEOUT

logger = logging.getLogger(__name__)

SANDBOX_TYPE = "copaw_hardened"
NETWORK_NAME = "copaw-sandbox-net"
BRIDGE_NAME = "copaw-sbx-br0"


def _ensure_network() -> None:
    """Create the isolated Docker network if it doesn't exist (fallback)."""
    try:
        import docker as _docker
        client = _docker.from_env()
        try:
            client.networks.get(NETWORK_NAME)
        except _docker.errors.NotFound:
            logger.warning(
                "Docker network '%s' not found, creating...",
                NETWORK_NAME,
            )
            client.networks.create(
                NETWORK_NAME,
                driver="bridge",
                options={
                    "com.docker.network.bridge.enable_icc": "false",
                    "com.docker.network.bridge.name": BRIDGE_NAME,
                },
            )
            logger.info("Created Docker network '%s'", NETWORK_NAME)
    except Exception as exc:
        logger.warning("Failed to ensure sandbox network: %s", exc)


_ensure_network()


@SandboxRegistry.register(
    build_image_uri("runtime-sandbox-base"),
    sandbox_type=SANDBOX_TYPE,
    security_level="high",
    timeout=TIMEOUT,
    description="Hardened sandbox with network isolation",
    environment={
        "TAVILY_API_KEY": os.getenv("TAVILY_API_KEY", ""),
        "AMAP_MAPS_API_KEY": os.getenv("AMAP_MAPS_API_KEY", ""),
    },
    runtime_config={
        "network": NETWORK_NAME,
        "cap_drop": ["ALL"],
        "cap_add": [
            "CHOWN",
            "DAC_OVERRIDE",
            "FOWNER",
            "SETUID",
            "SETGID",
            "NET_BIND_SERVICE",
        ],
        "security_opt": ["no-new-privileges:true"],
    },
)
class HardenedSandbox(Sandbox):
    def __init__(
        self,
        sandbox_id=None,
        base_url=None,
        bearer_token=None,
        workspace_dir=None,
    ):
        super().__init__(
            sandbox_id,
            base_url,
            bearer_token,
            SandboxType(SANDBOX_TYPE),
            workspace_dir,
        )
