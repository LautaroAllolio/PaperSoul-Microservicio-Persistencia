"""Propagación de `X-Correlation-Id` de extremo a extremo."""

import re
from collections.abc import AsyncIterator

import httpx
import pytest
from httpx import ASGITransport

from app.core.logging import TRACE_ID_HEADER
from app.main import create_app
from app.tests.fakes import FakePdfRepository

UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(repository=FakePdfRepository())
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as async_client:
        yield async_client


async def test_response_gets_a_uuid_when_no_header_is_supplied(client: httpx.AsyncClient) -> None:
    response = await client.get("/health")

    assert response.status_code == 200
    assert UUID_RE.fullmatch(response.headers[TRACE_ID_HEADER])


async def test_supplied_header_is_reused_in_body_and_response(
    client: httpx.AsyncClient,
) -> None:
    response = await client.get(
        "/api/v1/documents/no-es-un-objectid",
        headers={TRACE_ID_HEADER: "incidente-42"},
    )

    assert response.status_code == 400
    assert response.headers[TRACE_ID_HEADER] == "incidente-42"
    assert response.json()["trace_id"] == "incidente-42"


async def test_unsafe_header_is_replaced_by_a_uuid(client: httpx.AsyncClient) -> None:
    response = await client.get("/health", headers={TRACE_ID_HEADER: "a" * 100})

    assert response.status_code == 200
    assert UUID_RE.fullmatch(response.headers[TRACE_ID_HEADER])
