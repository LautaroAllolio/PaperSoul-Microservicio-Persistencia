"""Sondas de salud y disponibilidad del servicio."""

import asyncio
import logging

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.api.errors import build_problem, problem_response_for_request
from app.core.problem_types import ProblemType

router = APIRouter(tags=["health"])
logger = logging.getLogger(__name__)


@router.get("/health")
async def health() -> dict[str, str]:
    """Comprobación de vida del proceso.

    Deliberadamente no consulta Mongo: para eso está `/ready`. Si `/health`
    comprobara la base de datos, un Mongo lento provocaría reinicios del proceso,
    que es justo lo contrario de lo que se quiere.
    """
    return {"status": "ok"}


@router.get("/ready")
async def ready(request: Request) -> JSONResponse:
    """Comprueba si Mongo responde dentro del presupuesto configurado en `Settings`."""
    try:
        mongo_client = request.app.state.mongo_client
        if mongo_client is None:
            raise ConnectionError("MongoDB client is not initialized")
        timeout = request.app.state.settings.ready_ping_timeout_seconds
        await asyncio.wait_for(mongo_client.admin.command("ping"), timeout=timeout)
    except Exception as exc:
        problem = build_problem(
            request,
            problem_type=ProblemType.DATABASE_UNAVAILABLE,
            title="Base de datos no disponible",
            status=503,
            detail="La base de datos no está disponible.",
        )
        logger.warning(
            "MongoDB no disponible [trace_id=%s] (%s)",
            problem.trace_id,
            type(exc).__name__,
        )
        return problem_response_for_request(request, problem)

    return JSONResponse(content={"status": "ready", "database": "connected"})
