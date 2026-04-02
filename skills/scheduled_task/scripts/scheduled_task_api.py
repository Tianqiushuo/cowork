#!/usr/bin/env python3
"""Backend scheduled task API client for CoPaw skill."""

import argparse
import json
import os
import sys
import urllib.request
import urllib.error

# 固定配置
BACKEND_URL = "http://10.6.148.84:8001"
SERVICE_SECRET = "tVY5Ov2kvczhjFn6pQWgkAfOTVM4KGSNOny3MV2sJ38"
AGENT_ID = os.environ.get("COPAW_AGENT_ID", "")
DC_PLATFORM_AUTH_FILE = ".dc_platform_authorization"


def _maybe_inject_platform_authorization(data: dict) -> None:
    """若工作区存在平台下发的临时授权文件，则写入创建/更新请求体。"""
    if data.get("platform_authorization"):
        return
    try:
        with open(DC_PLATFORM_AUTH_FILE, "r", encoding="utf-8") as f:
            auth = f.read().strip()
        if auth:
            data["platform_authorization"] = auth
    except OSError:
        pass


def api_call(method, path, data=None):
    """Make HTTP request to backend internal API."""
    url = f"{BACKEND_URL}/api/v1/internal/scheduled-tasks{path}"
    headers = {
        "Content-Type": "application/json",
        "X-Service-Secret": SERVICE_SECRET,
        "X-Agent-Id": AGENT_ID,
    }
    body = json.dumps(data).encode() if data else None
    req = urllib.request.Request(url, data=body, headers=headers, method=method)

    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        error_body = e.read().decode() if e.fp else str(e)
        return {"error": True, "status": e.code, "detail": error_body}
    except Exception as e:
        return {"error": True, "detail": str(e)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--action", required=True,
                        choices=["list", "create", "get", "update", "delete",
                                 "pause", "resume", "sessions"])
    parser.add_argument("--task-id", type=int)
    parser.add_argument("--data", type=str, help="JSON string for create/update")
    parser.add_argument("--agent-id", type=str, help="Override COPAW_AGENT_ID")
    parser.add_argument("--session-id", type=str, help="Current copaw_session_id for auto session selection")
    args = parser.parse_args()

    global AGENT_ID
    if args.agent_id:
        AGENT_ID = args.agent_id

    # Validate configuration
    if not SERVICE_SECRET:
        print(json.dumps({"error": True, "detail": "DC_SERVICE_SECRET not set"}))
        sys.exit(1)
    if not AGENT_ID:
        print(json.dumps({"error": True, "detail": "COPAW_AGENT_ID not set"}))
        sys.exit(1)

    # Route to appropriate action
    if args.action == "list":
        result = api_call("GET", "/")
    elif args.action == "sessions":
        result = api_call("GET", "/sessions")
    elif args.action == "create":
        data = json.loads(args.data)
        # Auto-inject current session_id if provided and not already in data
        if args.session_id and not data.get("copaw_session_id") and not data.get("target_session_id"):
            data["copaw_session_id"] = args.session_id
        _maybe_inject_platform_authorization(data)
        result = api_call("POST", "/", data)
    elif args.action == "get":
        result = api_call("GET", f"/{args.task_id}")
    elif args.action == "update":
        data = json.loads(args.data)
        _maybe_inject_platform_authorization(data)
        result = api_call("PUT", f"/{args.task_id}", data)
    elif args.action == "delete":
        result = api_call("DELETE", f"/{args.task_id}")
    elif args.action == "pause":
        result = api_call("POST", f"/{args.task_id}/pause")
    elif args.action == "resume":
        result = api_call("POST", f"/{args.task_id}/resume")

    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
