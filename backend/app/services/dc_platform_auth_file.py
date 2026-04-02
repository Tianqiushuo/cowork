"""Ephemeral platform JWT file for CoPaw workspace skills (no CoPaw code changes).

Skills run with CWD = workspace root; they can read this file during the
current chat round-trip. The backend writes it before proxying to CoPaw and
removes it when the SSE stream ends.
"""
from __future__ import annotations

import logging
import os

from app.services.workspace_service import WORKSPACE_ROOT

logger = logging.getLogger(__name__)

# Single-line file: full Authorization header value, e.g. "Bearer <jwt>"
DC_PLATFORM_AUTH_BASENAME = ".dc_platform_authorization"


def dc_platform_auth_path(org_id: int, workspace_id: int) -> str:
    return os.path.join(
        WORKSPACE_ROOT,
        str(org_id),
        str(workspace_id),
        DC_PLATFORM_AUTH_BASENAME,
    )


def write_dc_platform_authorization_file(
    org_id: int,
    workspace_id: int,
    authorization_header: str,
) -> bool:
    """Write auth header to workspace root. Returns True if write succeeded."""
    path = dc_platform_auth_path(org_id, workspace_id)
    header = (authorization_header or "").strip()
    if not header:
        return False
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(header)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return True
    except OSError as e:
        logger.warning(
            "Failed to write %s: %s",
            DC_PLATFORM_AUTH_BASENAME,
            e,
        )
        return False


def remove_dc_platform_authorization_file(org_id: int, workspace_id: int) -> None:
    path = dc_platform_auth_path(org_id, workspace_id)
    try:
        if os.path.isfile(path):
            os.remove(path)
    except OSError as e:
        logger.warning(
            "Failed to remove %s: %s",
            DC_PLATFORM_AUTH_BASENAME,
            e,
        )
