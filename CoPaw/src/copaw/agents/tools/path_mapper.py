# -*- coding: utf-8 -*-
"""Path mapping utilities for container-to-host path conversion."""
import os
from pathlib import Path
from typing import Optional

from ...config.context import get_current_workspace_dir
from ...constant import WORKING_DIR


def map_container_to_host_path(container_path: str) -> str:
    """Convert container path to host path.

    Handles:
    - Container paths starting with /workspace/ → workspace_dir
    - Relative paths → resolved from workspace_dir or WORKING_DIR
    - Absolute paths → returned as-is

    Args:
        container_path: Path from container (may start with /workspace/)

    Returns:
        Host machine path

    Raises:
        ValueError: If path traversal is detected
    """
    path = Path(container_path).expanduser()

    # If absolute path and not /workspace, return as-is
    if path.is_absolute() and not str(path).startswith("/workspace"):
        return str(path)

    # Get workspace directory
    workspace_dir = get_current_workspace_dir() or WORKING_DIR
    workspace_dir_abs = Path(workspace_dir).resolve()

    # Handle /workspace/ prefix (container path)
    if str(path).startswith("/workspace"):
        relative = str(path).removeprefix("/workspace").lstrip("/")
        host_path = (workspace_dir_abs / relative).resolve()
    else:
        # Relative path
        host_path = (workspace_dir_abs / path).resolve()

    # Prevent path traversal
    try:
        host_path.relative_to(workspace_dir_abs)
    except ValueError:
        raise ValueError(
            f"Path traversal detected: {container_path} resolves outside workspace"
        )

    return str(host_path)


def map_host_to_container_path(host_path: str) -> str:
    """Convert host path to container path format.

    Args:
        host_path: Path on host machine

    Returns:
        Container path (with /workspace/ prefix)
    """
    workspace_dir = get_current_workspace_dir() or WORKING_DIR
    workspace_dir_abs = Path(workspace_dir).resolve()
    host_path_abs = Path(host_path).resolve()

    try:
        relative = host_path_abs.relative_to(workspace_dir_abs)
        return f"/workspace/{relative}"
    except ValueError:
        # Path is outside workspace, return as-is
        return str(host_path_abs)
