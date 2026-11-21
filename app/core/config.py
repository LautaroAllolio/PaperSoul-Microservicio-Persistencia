"""Configuración del servicio, leída del entorno.

Una sola responsabilidad: exponer los ajustes de ejecución. No abre conexiones ni
llega a registrar nada; eso es trabajo de `database.py` y `logging.py`
respectivamente (SRP).
"""

from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Ajustes de ejecución del microservicio.

    Todos los campos tienen valor por defecto para que el servicio arranque sin
    configuración explícita en desarrollo. En producción los sobreescribe el
    entorno (SPEC.md §7: Ask first → tocar configuración).
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        populate_by_name=True,
    )

    mongodb_uri: str = "mongodb://localhost:27017"
    mongodb_database: str = "papersoul"
    consul_http_addr: str = "http://consul:8500"
    service_name: str = "persistencia"
    # `PORT` es el alias que inyectan algunas plataformas PaaS. Con
    # `populate_by_name` los tests siguen pudiendo pasar `service_port=` directamente.
    service_port: int = Field(
        default=8000,
        validation_alias=AliasChoices("SERVICE_PORT", "PORT"),
    )
    service_id: str | None = None
    advertise_addr: str | None = None
    consul_enabled: bool = True

    # Cliente HTTP y backoff de registro de Consul.
    consul_http_timeout: float = 2.0
    consul_initial_retry_delay: float = 1.0
    consul_max_retry_delay: float = 30.0

    # Check HTTP anunciado al agente (duraciones en formato de Consul).
    consul_check_interval: str = "3s"
    consul_check_timeout: str = "1s"
    consul_deregister_critical_after: str = "1m"

    # Presupuesto del `ping` en /ready; acota el tiempo de respuesta del endpoint.
    ready_ping_timeout_seconds: float = 0.5

    # Etiquetas de Traefik. Los nombres de router/service/middleware derivan de
    # `service_name`, para que dos réplicas no compitan por el mismo router.
    traefik_host: str = "persistencia.universidad.localhost"
    traefik_method: str = "GET"
    traefik_entrypoint: str = "https"
    traefik_tls: bool = True
    traefik_retry_attempts: int = 2
    traefik_retry_initial_interval: str = "500ms"

    log_level: str = "INFO"
    problem_type_base: str = "urn:problem:papersoul"

    # Metadata de OpenAPI. Vive en la configuración y no como literal en `main.py`
    # porque el `title` lo consume la cátedra y el orquestador al generar cliente;
    # tener que editar `main.py` para renombrar el servicio sería un acoplamiento
    # innecesario entre la identidad del servicio y el punto de arranque.
    app_title: str = "PaperSoul - Microservicio de Persistencia"
    app_version: str = "0.1.0"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Devuelve la configuración cacheada.

    El caché evita releer el entorno y el `.env` en cada resolución de
    dependencias, que ocurre una vez por request.
    """
    return Settings()
