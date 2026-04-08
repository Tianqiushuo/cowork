"""数字同事平台 access JWT 解析（HS256），对齐 PHP decodeCoworkTokenBase 语义。

无第三方依赖：仅用标准库校验签名与 exp。默认密钥与 .env 示例一致。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from typing import Any

DEFAULT_JWT_SECRET_KEY = "change-me-to-random-32-hex"
DEFAULT_JWT_ALGORITHM = "HS256"


class _ExpiredTokenError(Exception):
    """JWT exp 已过期。"""


def _b64url_decode_segment(seg: str) -> bytes:
    pad = "=" * (-len(seg) % 4)
    return base64.urlsafe_b64decode(seg + pad)


def _decode_verify_hs256(token: str, secret: str) -> dict[str, Any]:
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("token 格式无效")
    header_raw, payload_raw, sig_b64 = parts
    header = json.loads(_b64url_decode_segment(header_raw).decode("utf-8"))
    if header.get("alg") != "HS256":
        raise ValueError("不支持的算法: {!r}".format(header.get("alg")))
    signing_input = "{}.{}".format(header_raw, payload_raw).encode("ascii")
    key = secret.encode("utf-8")
    expected_sig = hmac.new(key, signing_input, hashlib.sha256).digest()
    actual_sig = _b64url_decode_segment(sig_b64)
    if not hmac.compare_digest(expected_sig, actual_sig):
        raise ValueError("签名无效")
    payload = json.loads(_b64url_decode_segment(payload_raw).decode("utf-8"))
    exp = payload.get("exp")
    if exp is not None:
        try:
            exp_f = float(exp)
        except (TypeError, ValueError):
            pass
        else:
            if time.time() >= exp_f:
                raise _ExpiredTokenError("token 已过期")
    return payload


def _strip_bearer(value: str) -> str:
    s = (value or "").strip()
    low = s[:7].lower()
    if low == "bearer ":
        return s[7:].strip()
    return s


def decode_cowork_token_base(
    token: str,
    jwt_secret_key: str | None = None,
    jwt_algorithm: str | None = None,
) -> dict[str, Any]:
    """解析平台 access JWT，返回结构与 PHP decodeCoworkTokenBase 一致。

    :param token: 裸 JWT 或 ``Bearer <jwt>`` 整段
    :param jwt_secret_key: 默认 ``DEFAULT_JWT_SECRET_KEY``；可被环境变量
        ``COWORK_JWT_SECRET_KEY`` 或 ``JWT_SECRET_KEY`` 覆盖（传参优先）
    :param jwt_algorithm: 默认 HS256；可被 ``COWORK_JWT_ALGORITHM`` 覆盖
    """
    if jwt_secret_key is None:
        jwt_secret_key = (
            os.environ.get("COWORK_JWT_SECRET_KEY")
            or os.environ.get("JWT_SECRET_KEY")
            or DEFAULT_JWT_SECRET_KEY
        )
    if jwt_algorithm is None:
        jwt_algorithm = (
            os.environ.get("COWORK_JWT_ALGORITHM") or DEFAULT_JWT_ALGORITHM
        )

    if not isinstance(token, str) or not token.strip():
        return {"success": False, "error": "token 不能为空"}

    raw = _strip_bearer(token)
    if jwt_algorithm != "HS256":
        return {
            "success": False,
            "error": "仅支持 HS256，现为 {!r}".format(jwt_algorithm),
        }

    try:
        payload = _decode_verify_hs256(raw, jwt_secret_key)
    except _ExpiredTokenError:
        return {"success": False, "error": "token 已过期"}
    except Exception as e:
        return {"success": False, "error": "token 无效: {}".format(e)}

    if (payload.get("type") or "") != "access":
        return {"success": False, "error": "不是 access token"}

    return {
        "success": True,
        "user_id": payload.get("user_id"),
        "payload": payload
    }
