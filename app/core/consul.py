"""Registro del servicio en Consul y etiquetas de enrutado de Traefik.

SRP: esta clase sólo negocia con el agente Consul. No decide cuándo arrancar ni
qué es MongoDB; eso vive en `main.py` y `database.py` respectivamente.
"""

from __future__ import annotations

import asyncio
import json
import socket
import uuid
from contextlib import suppress
from urllib.error import URLError
from urllib.request import Request, urlopen

from app.core.config import Settings

MAX_BACKOFF_EXPONENT = 10


def _detect_advertise_address() -> str:
    """Devuelve una IPv4 no loopback, o el hostname si no hay ninguna."""
    hostname = socket.gethostname()
    try:
        for info in socket.getaddrinfo(hostname, None, family=socket.AF_INET):
            address = str(info[4][0])
            if not address.startswith("127."):
                return address
    except OSError:
        pass
    return hostname


class ConsulRegistrar:
    """Registro en primer plano y reintento en segundo plano ante fallos.

    No hereda de `threading.Thread` ni lanza hilos propios: usa `asyncio` para
    integrarse con el `lifespan` de FastAPI y con el bucle de pruebas.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._base_url = settings.consul_http_addr.rstrip("/")
        self._service_id = settings.service_id or (
            f"{settings.service_name}-{uuid.uuid4().hex[:8]}"
        )
        self._advertise_address = settings.advertise_addr
        self._enabled = settings.consul_enabled
        self._task: asyncio.Task[None] | None = None

    async def __aenter__(self) -> ConsulRegistrar:
        await self.start()
        return self

    async def __aexit__(self, *_exc: object) -> None:
        await self.stop()

    async def start(self) -> None:
        """Lanza el bucle de registro; no bloquea el arranque de la aplicación."""
        if not self._enabled or self._task:
            return
        self._task = asyncio.create_task(self._register_until_available())

    async def stop(self) -> None:
        """Cancela el bucle y solicita el desregistro al agente."""
        if self._task:
            self._task.cancel()
            with suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        if self._enabled:
            await self.deregister()

    async def register(self) -> None:
        """Realiza el registro de forma síncrona; falla en alto si Consul no responde."""
        address = await self._get_advertise_address()
        await asyncio.to_thread(self._register_service, address)

    async def deregister(self) -> None:
        """Elimina el registro del agente; un fallo aquí no debe impedir el apagado."""
        url = f"{self._base_url}/v1/agent/service/deregister/{self._service_id}"
        with suppress(URLError):
            await asyncio.to_thread(self._put, url)

    def _register_service(self, address: str) -> None:
        settings = self._settings
        url = f"{self._base_url}/v1/agent/service/register"
        registration = {
            "ID": self._service_id,
            "Name": settings.service_name,
            "Address": address,
            "Port": settings.service_port,
            "Tags": self._tags(),
            "Check": {
                "HTTP": f"http://{address}:{settings.service_port}/ready",
                "Interval": settings.consul_check_interval,
                "Timeout": settings.consul_check_timeout,
                "DeregisterCriticalServiceAfter": settings.consul_deregister_critical_after,
            },
        }
        self._put(url, data=registration)

    def _tags(self) -> tuple[str, ...]:
        settings = self._settings
        router = settings.service_name
        middleware = f"{router}-retry"
        return (
            "traefik.enable=true",
            f"traefik.http.routers.{router}.rule=Host(`{settings.traefik_host}`) "
            f"&& Method(`{settings.traefik_method}`)",
            f"traefik.http.routers.{router}.entrypoints={settings.traefik_entrypoint}",
            f"traefik.http.routers.{router}.tls={str(settings.traefik_tls).lower()}",
            f"traefik.http.routers.{router}.middlewares={middleware}",
            f"traefik.http.middlewares.{middleware}.retry.attempts={settings.traefik_retry_attempts}",
            f"traefik.http.middlewares.{middleware}.retry.initialinterval={settings.traefik_retry_initial_interval}",
            f"traefik.http.services.{router}.loadbalancer.server.port={settings.service_port}",
        )

    def _put(self, url: str, *, data: dict[str, object] | None = None) -> None:
        body = json.dumps(data).encode() if data is not None else None
        request = Request(
            url,
            data=body,
            method="PUT",
            headers={"Content-Type": "application/json"} if body else {},
        )
        with urlopen(request, timeout=self._settings.consul_http_timeout):
            pass

    async def _get_advertise_address(self) -> str:
        if self._advertise_address is None:
            self._advertise_address = await asyncio.to_thread(_detect_advertise_address)
        return self._advertise_address

    async def _register_until_available(self) -> None:
        attempt = 0
        while True:
            try:
                await self.register()
                return
            except URLError:
                exponent = min(attempt, MAX_BACKOFF_EXPONENT)
                delay = min(
                    self._settings.consul_initial_retry_delay * 2**exponent,
                    self._settings.consul_max_retry_delay,
                )
                attempt += 1
                await asyncio.sleep(delay)
