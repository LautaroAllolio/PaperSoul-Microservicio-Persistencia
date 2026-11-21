"""Arranque del logging y correlación de peticiones.

Una sola responsabilidad: dejar el logging en el nivel pedido, con un formato
accionable. El `trace_id` viaja en un `ContextVar` para que cualquier log emitido
durante una petición —incluidos los de `errors.py` y `health.py`— lleve el mismo
identificador sin pasar un parámetro por cada función intermedia.

El formateador redacta credenciales de URI de MongoDB: `logger.exception` recibe
el mensaje original y no debe filtrarlo en la bitácora.
"""

import logging
import re
from contextvars import ContextVar, Token
from uuid import uuid4

LOG_FORMAT = "%(asctime)s %(levelname)-8s %(name)s [trace_id=%(trace_id)s] | %(message)s"
TRACE_ID_HEADER = "X-Correlation-Id"
DEFAULT_TRACE_ID = "-"

trace_id_var: ContextVar[str] = ContextVar("trace_id", default=DEFAULT_TRACE_ID)

_CREDENTIALS_RE = re.compile(r"(?i)(mongodb(?:\+srv)?://)([^:/@\s]+):([^@/\s]+)@")
_SAFE_TRACE_ID_RE = re.compile(r"[A-Za-z0-9._:-]{1,64}")


def new_trace_id() -> str:
    """Identificador único de una ocurrencia concreta."""
    return str(uuid4())


def is_safe_trace_id(value: str) -> bool:
    """Acepta sólo caracteres que no puedan alterar una cabecera ni un log."""
    return bool(_SAFE_TRACE_ID_RE.fullmatch(value))


def set_trace_id(value: str) -> Token[str]:
    """Publica el `trace_id` en el contexto de esta petición."""
    return trace_id_var.set(value)


def reset_trace_id(token: Token[str]) -> None:
    """Restaura el contexto al salir de la petición."""
    trace_id_var.reset(token)


class TraceIdFilter(logging.Filter):
    """Añade el `trace_id` del contexto a todo registro que no lo traiga."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "trace_id"):
            record.trace_id = trace_id_var.get()
        return True


class RedactingFormatter(logging.Formatter):
    """Última barrera antes de escribir: sustituye usuario y contraseña de la URI."""

    def format(self, record: logging.LogRecord) -> str:
        return _CREDENTIALS_RE.sub(r"\1***:***@", super().format(record))


def configure_logging(level: str = "INFO") -> None:
    """Configura el logging raíz al nivel indicado.

    Args:
        level: Nombre de nivel de la biblioteca `logging` (p.ej. ``"DEBUG"``).

    Raises:
        ValueError: Si el nivel no existe. Un nivel mal escrito debe romper el
            arranque, no dejar el servicio usando el nivel por defecto en
            silencio, que es más difícil de diagnosticar que un fallo visible.
    """
    numeric_level = logging.getLevelNamesMapping().get(level.upper())
    if numeric_level is None:
        valid = ", ".join(name for name in logging.getLevelNamesMapping() if name.isupper())
        raise ValueError(f"Nivel de log inválido: {level!r}. Válidos: {valid}")

    logging.basicConfig(level=numeric_level, format=LOG_FORMAT, force=True)
    formatter = RedactingFormatter(LOG_FORMAT)
    for handler in logging.getLogger().handlers:
        handler.setFormatter(formatter)
        if not any(isinstance(item, TraceIdFilter) for item in handler.filters):
            handler.addFilter(TraceIdFilter())
