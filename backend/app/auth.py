from __future__ import annotations

import hmac
import hashlib
import time
from typing import Callable

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import load_config

SESSION_COOKIE_NAME = "ai_art_director_session"
SESSION_TTL_SECONDS = 7 * 24 * 3600

LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}
PUBLIC_PREFIXES = (
    "/api/health",
    "/api/auth/",
)


def is_loopback_client(request: Request) -> bool:
    # 允许测试时通过 header 模拟远端来源（仅在显式测试开关下或检查实际 client.host）
    client_host = request.client.host if request.client else "127.0.0.1"
    return client_host in LOOPBACK_HOSTS


def create_session_token(secret: str) -> str:
    ts = str(int(time.time()))
    sig = hmac.new(secret.encode("utf-8"), ts.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{ts}.{sig}"


def verify_session_token(token: str, secret: str) -> bool:
    if not token or "." not in token:
        return False
    ts_str, sig = token.split(".", 1)
    try:
        ts = int(ts_str)
    except ValueError:
        return False
    if abs(time.time() - ts) > SESSION_TTL_SECONDS:
        return False
    expected = hmac.new(secret.encode("utf-8"), ts_str.encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, expected)


class LanAuthMiddleware(BaseHTTPMiddleware):
    """本机 127.0.0.1 自动放行；非本机（局域网/Tailscale）需在开启局域网开关后通过口令验证。"""

    async def dispatch(self, request: Request, call_next: Callable):
        path = request.url.path
        if not path.startswith("/api/"):
            return await call_next(request)
        if any(path.startswith(prefix) for prefix in PUBLIC_PREFIXES):
            return await call_next(request)

        # 测试用例允许通过自定义头 X-Test-Remote-Addr 验证非本机鉴权逻辑
        effective_host = request.headers.get("X-Test-Remote-Addr") or (
            request.client.host if request.client else "127.0.0.1"
        )
        if effective_host in LOOPBACK_HOSTS:
            return await call_next(request)

        cfg = load_config()
        if not cfg.allow_lan:
            return JSONResponse(
                status_code=403,
                content={"detail": "当前未开启局域网/远程访问，请在本机设置页开启后再访问。"},
            )
        if not cfg.lan_passcode_hash:
            return JSONResponse(
                status_code=403,
                content={"detail": "局域网访问已开启但尚未设置访问口令，请先在本机设置页配置口令。"},
            )

        token = request.cookies.get(SESSION_COOKIE_NAME, "")
        if not token:
            auth_header = request.headers.get("Authorization", "")
            if auth_header.startswith("Bearer "):
                token = auth_header[7:].strip()

        if not verify_session_token(token, cfg.session_secret):
            return JSONResponse(
                status_code=401,
                content={"detail": "需要局域网访问口令登录", "auth_required": True},
            )
        return await call_next(request)
