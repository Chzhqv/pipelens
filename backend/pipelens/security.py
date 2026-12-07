"""Local security (PLAN.md section 3.6).

pipelens can run code on this machine, so every HTTP request and WebSocket must:
1. use a local Host name (blocks DNS rebinding),
2. come from the pipelens UI if the browser sends an Origin header,
3. carry the secret token from `data/token`.

No CORS headers are sent.
"""

from __future__ import annotations

import hmac
import os
import re
import secrets
from pathlib import Path

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

TOKEN_HEADER = "X-Pipelens-Token"
LOCAL_HOST = re.compile(r"(127\.0\.0\.1|localhost):\d{1,5}")


def load_or_create_token(path: Path) -> str:
    """Return the token in `path`, writing a new one first if there is none.

    The file is only readable by the current user (mode 0600).
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        os.chmod(path, 0o600)
        token = path.read_text().strip()
        if token:
            return token
    token = secrets.token_urlsafe(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as file:
        file.write(token)
    return token


def check_request(headers: Headers, token: str, ui_origins: tuple[str, ...]) -> tuple[int, str] | None:
    """Return None if the request is allowed, else (HTTP status, reason)."""
    if not LOCAL_HOST.fullmatch(headers.get("host", "")):
        return 403, "Host not allowed."
    origin = headers.get("origin")
    if origin is not None and origin not in ui_origins:
        return 403, "Origin not allowed."
    given = headers.get(TOKEN_HEADER, "")
    if not hmac.compare_digest(given.encode(), token.encode()):
        return 401, f"Missing or wrong {TOKEN_HEADER} header."
    return None


class SecurityMiddleware:
    """Plain ASGI middleware, so it covers WebSockets as well as HTTP."""

    def __init__(self, app: ASGIApp, token: str, ui_origins: tuple[str, ...]) -> None:
        self.app = app
        self.token = token
        self.ui_origins = ui_origins

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        problem = check_request(Headers(scope=scope), self.token, self.ui_origins)
        if problem is None:
            await self.app(scope, receive, send)
            return
        await _refuse(problem, scope, receive, send)


async def _refuse(problem: tuple[int, str], scope: Scope, receive: Receive, send: Send) -> None:
    status, reason = problem
    can_answer = scope["type"] == "http" or "websocket.http.response" in scope.get("extensions", {})
    if can_answer:
        await JSONResponse({"detail": reason}, status_code=status)(scope, receive, send)
    else:  # a WebSocket server that can only close (1008 = policy violation)
        await send({"type": "websocket.close", "code": 1008, "reason": reason})
