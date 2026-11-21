"""Middleware de correlación de peticiones.

Lee `X-Correlation-Id`, lo publica en `request.state` y en el `ContextVar` de
logging, y lo devuelve en la respuesta. Es un middleware ASGI puro: Starlette no
necesita un `BaseHTTPMiddleware` para una tarea tan pequena, y asi se evita el
costo y las particularidades de sus tareas hijas.
"""

from __future__ import annotations

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging import (
    TRACE_ID_HEADER,
    is_safe_trace_id,
    new_trace_id,
    reset_trace_id,
    set_trace_id,
)


class CorrelationIdMiddleware:
    """Propaga un identificador de correlacion de extremo a extremo."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        supplied = Headers(scope=scope).get(TRACE_ID_HEADER)
        trace_id = supplied if supplied and is_safe_trace_id(supplied) else new_trace_id()
        token = set_trace_id(trace_id)
        scope.setdefault("state", {})["trace_id"] = trace_id

        async def send_with_header(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(raw=message["headers"])[TRACE_ID_HEADER] = trace_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_header)
        finally:
            reset_trace_id(token)
