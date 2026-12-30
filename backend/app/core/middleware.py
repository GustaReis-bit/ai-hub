"""Proteções aplicadas a toda requisição: origem, tamanho, cabeçalhos e registro."""

from __future__ import annotations

import logging
import time
import uuid

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import error_response
from app.core.logging import request_id

logger = logging.getLogger("app.access")
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


class RequestGuard:
    def __init__(self, app: ASGIApp, allowed_origins: list[str], max_body_bytes: int) -> None:
        self.app = app
        self.allowed_origins = frozenset(allowed_origins)
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        current = uuid.uuid4().hex[:12]
        token = request_id.set(current)
        started = time.perf_counter()
        status = 500

        async def send_guarded(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = current
                headers["X-Content-Type-Options"] = "nosniff"
                headers["X-Frame-Options"] = "DENY"
                headers["Cache-Control"] = "no-store"
            await send(message)

        try:
            rejection = self._reject(scope["method"], Headers(scope=scope))
            await (rejection or self.app)(scope, receive, send_guarded)
        finally:
            if scope["path"] != "/api/health":
                logger.info(
                    "requisição",
                    extra={
                        "method": scope["method"],
                        "path": scope["path"],
                        "status": status,
                        "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                    },
                )
            request_id.reset(token)

    def _reject(self, method: str, headers: Headers) -> ASGIApp | None:
        if method in SAFE_METHODS:
            return None
        # SameSite não separa portas de localhost; a checagem de origem cobre esse caso.
        origin = headers.get("origin")
        if origin is not None and origin not in self.allowed_origins:
            return error_response(403, "origin_denied", "Origem não autorizada. Veja ALLOWED_ORIGINS.")
        if "transfer-encoding" in headers:
            return error_response(411, "length_required", "Informe o tamanho do conteúdo.")
        length = headers.get("content-length", "0")
        if not length.isdigit() or int(length) > self.max_body_bytes:
            return error_response(413, "too_large", "O conteúdo enviado passa do limite permitido.")
        return None
