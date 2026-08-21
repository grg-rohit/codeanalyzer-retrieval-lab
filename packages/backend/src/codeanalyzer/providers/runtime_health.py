"""RuntimeHealthProvider — abstract interface for service health reporting.

The concrete implementation probes each provider and aggregates results into
a single health report consumed by the /health endpoint and the CLI.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum


class ServiceStatus(str, Enum):
    OK = "ok"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"
    UNKNOWN = "unknown"


@dataclass
class ServiceHealth:
    """Health state of a single backend service."""

    name: str
    status: ServiceStatus
    latency_ms: float | None = None
    detail: str = ""


@dataclass
class HealthReport:
    """Aggregated health report for the whole platform."""

    status: ServiceStatus
    mode: str  # auto | local | cloud | hybrid
    services: list[ServiceHealth] = field(default_factory=list)
    version: str = ""

    @property
    def is_healthy(self) -> bool:
        return self.status == ServiceStatus.OK

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status.value,
            "mode": self.mode,
            "version": self.version,
            "services": [
                {
                    "name": s.name,
                    "status": s.status.value,
                    "latency_ms": s.latency_ms,
                    "detail": s.detail,
                }
                for s in self.services
            ],
        }


class RuntimeHealthProvider(ABC):
    """Abstract base class for runtime health checking.

    The implementation probes each registered provider and aggregates the
    results.  The overall status is:
      - OK        — all required services healthy
      - DEGRADED  — some optional services down but required ones up
      - UNAVAILABLE — at least one required service is down
    """

    name: str = "base"

    @abstractmethod
    async def check(self) -> HealthReport:
        """Run all health probes and return an aggregated report."""

    @abstractmethod
    async def check_service(self, service_name: str) -> ServiceHealth:
        """Run the health probe for a single named service."""
