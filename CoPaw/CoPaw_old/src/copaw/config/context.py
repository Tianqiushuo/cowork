# -*- coding: utf-8 -*-
"""Context variables for agent workspace directory and sandbox.

This module provides context variables to pass the agent's workspace
directory and sandbox instance to tool functions.
"""
from contextvars import ContextVar
from pathlib import Path
from typing import Any

# Context variable to store the current agent's workspace directory
current_workspace_dir: ContextVar[Path | None] = ContextVar(
    "current_workspace_dir",
    default=None,
)

# Context variable to store the current agent's sandbox instance
current_sandbox: ContextVar[Any] = ContextVar(
    "current_sandbox",
    default=None,
)


def get_current_workspace_dir() -> Path | None:
    """Get the current agent's workspace directory from context.

    Returns:
        Path to the current agent's workspace directory, or None if not set.
    """
    return current_workspace_dir.get()


def set_current_workspace_dir(workspace_dir: Path | None) -> None:
    """Set the current agent's workspace directory in context.

    Args:
        workspace_dir: Path to the agent's workspace directory.
    """
    current_workspace_dir.set(workspace_dir)


def get_current_sandbox() -> Any:
    """Get the current agent's sandbox instance from context."""
    return current_sandbox.get()


def set_current_sandbox(sandbox: Any) -> None:
    """Set the current agent's sandbox instance in context."""
    current_sandbox.set(sandbox)
