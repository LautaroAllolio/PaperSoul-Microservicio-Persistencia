"""Formato, redacción y correlación del logging."""

import logging

from app.core.logging import (
    LOG_FORMAT,
    RedactingFormatter,
    TraceIdFilter,
    configure_logging,
    is_safe_trace_id,
    new_trace_id,
    reset_trace_id,
    set_trace_id,
)


def _record(message: str) -> logging.LogRecord:
    return logging.LogRecord(
        name="test",
        level=logging.ERROR,
        pathname=__file__,
        lineno=1,
        msg=message,
        args=(),
        exc_info=None,
    )


def _formatted(message: str) -> str:
    record = _record(message)
    TraceIdFilter().filter(record)
    return RedactingFormatter(LOG_FORMAT).format(record)


def test_redacting_formatter_hides_mongodb_credentials() -> None:
    formatted = _formatted("fallo mongodb://user:secret@db.interna:27017/papersoul")

    assert "secret" not in formatted
    assert "user" not in formatted
    assert "mongodb://***:***@db.interna:27017/papersoul" in formatted


def test_redacting_formatter_handles_srv_uris() -> None:
    formatted = _formatted("fallo MongoDB+SRV://admin:clave@cluster.ejemplo.mongodb.net")

    assert "clave" not in formatted
    assert "***:***@cluster.ejemplo.mongodb.net" in formatted


def test_trace_id_filter_reads_the_context_var() -> None:
    token = set_trace_id("incidente-9")
    try:
        record = _record("mensaje")

        assert TraceIdFilter().filter(record) is True
        assert record.trace_id == "incidente-9"
    finally:
        reset_trace_id(token)


def test_trace_id_filter_does_not_overwrite_an_explicit_value() -> None:
    record = _record("mensaje")
    record.trace_id = "explicito"

    assert TraceIdFilter().filter(record) is True
    assert record.trace_id == "explicito"


def test_trace_id_helpers_generate_and_validate_identifiers() -> None:
    generated = new_trace_id()

    assert is_safe_trace_id(generated)
    assert is_safe_trace_id("incidente-42")
    assert not is_safe_trace_id("mal incidente")
    assert not is_safe_trace_id("x" * 65)


def test_configure_logging_installs_the_filter_and_the_redacting_formatter() -> None:
    configure_logging("INFO")

    handlers = logging.getLogger().handlers
    assert handlers
    assert isinstance(handlers[0].formatter, RedactingFormatter)
    assert any(isinstance(item, TraceIdFilter) for item in handlers[0].filters)
