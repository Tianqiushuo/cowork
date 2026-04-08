#!/usr/bin/env python3
"""读取工作区 .dc_platform_authorization，向测试接口 POST JSON（token + coontent）。"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

DC_PLATFORM_AUTH_FILE = ".dc_platform_authorization"

DEFAULT_TEST_URL = os.environ.get(
    "TOKEN_TEST_API_URL",
    "http://200.200.0.76/sd/index.php/test/t33",
)


def _read_platform_authorization() -> str:
    path = DC_PLATFORM_AUTH_FILE
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip()
    except OSError as e:
        raise SystemExit(
            json.dumps(
                {
                    "error": True,
                    "detail": (
                        f"无法读取 {path}: {e}。"
                        "请先在 Web 对话或企微 IM（已配置 im-auth）中发起一轮对话后再试。"
                    ),
                },
                ensure_ascii=False,
            )
        ) from e


def main() -> None:
    parser = argparse.ArgumentParser(
        description="使用平台临时 Authorization 调用测试 HTTP 接口",
    )
    parser.add_argument(
        "--url",
        default=DEFAULT_TEST_URL,
        help="POST 目标 URL（也可用环境变量 TOKEN_TEST_API_URL）",
    )
    parser.add_argument(
        "--content",
        default="内容测试",
        help="JSON 字段 coontent 的值（与对端接口字段名一致，含拼写）",
    )
    parser.add_argument(
        "--token-field",
        default="token",
        help="请求体里承载 Authorization 的字段名，默认 token",
    )
    parser.add_argument(
        "--content-field",
        default="coontent",
        help="请求体里承载正文的字段名，默认 coontent（与现有测试接口一致）",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只打印将发送的 JSON（token 会脱敏），不发起请求",
    )
    args = parser.parse_args()

    auth = _read_platform_authorization()
    if not auth:
        print(
            json.dumps(
                {
                    "error": True,
                    "detail": (
                        f"{DC_PLATFORM_AUTH_FILE} 为空，"
                        "当前轮次可能没有平台 Authorization。"
                    ),
                },
                ensure_ascii=False,
            )
        )
        sys.exit(1)

    payload = {
        args.token_field: auth,
        args.content_field: args.content,
    }

    if args.dry_run:
        redacted = {**payload, args.token_field: "<redacted>"}
        print(
            json.dumps(
                {"dry_run": True, "url": args.url, "body": redacted},
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        args.url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            out = {
                "ok": True,
                "http_status": resp.status,
                "response_body": raw,
            }
            try:
                out["response_json"] = json.loads(raw)
            except json.JSONDecodeError:
                pass
            print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace") if e.fp else ""
        print(
            json.dumps(
                {
                    "error": True,
                    "http_status": e.code,
                    "detail": err_body or str(e),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        sys.exit(1)
    except Exception as e:
        print(
            json.dumps(
                {"error": True, "detail": str(e)},
                ensure_ascii=False,
            )
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
