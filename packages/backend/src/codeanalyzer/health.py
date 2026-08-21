"""Concrete RuntimeHealthProvider for Phase 0.

In Phase 0 there are no real provider implementations yet, so this health
checker probes each external service directly via a lightweight TCP / HTTP
check.  Later phases replace individual checks with provider.is_available()
calls once the concrete providers exist.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any, cast

import httpx

from codeanalyzer.config import get_settings
from codeanalyzer.providers.runtime_health import (
    HealthReport,
    RuntimeHealthProvider,
    ServiceHealth,
    ServiceStatus,
)


async def _http_probe(url: str, timeout: float = 3.0) -> tuple[ServiceStatus, float | None]:
    start = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(url)
        latency = (time.monotonic() - start) * 1000
        if resp.status_code < 500:
            return ServiceStatus.OK, round(latency, 1)
        return ServiceStatus.DEGRADED, round(latency, 1)
    except Exception:
        return ServiceStatus.UNAVAILABLE, None


class DefaultHealthProvider(RuntimeHealthProvider):
    """HTTP/TCP health probes for all platform services."""

    name = "default"

    async def check_service(self, service_name: str) -> ServiceHealth:
        settings = get_settings()
        probes: dict[str, str] = {
            "postgres": f"http://{settings.postgres_host}:{settings.postgres_port}",
            "neo4j": "http://neo4j:7474",
            "qdrant": f"http://{settings.qdrant_host}:{settings.qdrant_port}/healthz",
            "redis": "http://redis:6379",  # Redis doesn't speak HTTP; will fail gracefully
            "ollama": f"{settings.ollama_base_url}/api/tags",
        }
        url = probes.get(service_name)
        if url is None:
            return ServiceHealth(
                name=service_name, status=ServiceStatus.UNKNOWN, detail="No probe configured"
            )

        status, latency = await _http_probe(url)
        # Redis is not HTTP â€” a connection-refused response is expected but
        # the service may still be up.  We use a separate redis ping instead.
        if service_name == "redis":
            try:
                import redis.asyncio as aioredis

                redis_from_url = cast(Any, aioredis.from_url)
                r = redis_from_url(settings.redis_url, socket_connect_timeout=3)
                t0 = time.monotonic()
                await r.ping()
                await r.aclose()
                latency = round((time.monotonic() - t0) * 1000, 1)
                status = ServiceStatus.OK
            except Exception as exc:
                status = ServiceStatus.UNAVAILABLE
                latency = None
                return ServiceHealth(
                    name=service_name, status=status, latency_ms=latency, detail=str(exc)
                )

        return ServiceHealth(name=service_name, status=status, latency_ms=latency)

    async def check(self) -> HealthReport:
        settings = get_settings()
        service_names = ["postgres", "neo4j", "qdrant", "redis", "ollama"]
        results = await asyncio.gather(
            *[self.check_service(s) for s in service_names],
            return_exceptions=False,
        )
        services = list(results)

        # Determine overall status
        required = {"postgres", "qdrant", "redis"}
        statuses = {s.name: s.status for s in services}
        if any(statuses.get(r) == ServiceStatus.UNAVAILABLE for r in required):
            overall = ServiceStatus.UNAVAILABLE
        elif any(s.status != ServiceStatus.OK for s in services):
            overall = ServiceStatus.DEGRADED
        else:
            overall = ServiceStatus.OK

        from codeanalyzer import __version__

        return HealthReport(
            status=overall,
            mode=settings.runtime_mode.value,
            services=services,
            version=__version__,
        )
