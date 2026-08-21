"""QueueProvider — abstract interface for task queue backends.

Concrete implementations:
  - InlineQueueProvider  (synchronous in-process, codeanalyzer.queue.inline_queue)
  - RedisQueueProvider   (Redis Streams,           codeanalyzer.queue.redis_queue)
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Task:
    """A unit of work to be executed by the worker."""

    id: str
    task_type: str
    payload: dict[str, Any] = field(default_factory=dict)
    priority: int = 0
    retry_count: int = 0
    max_retries: int = 3


@dataclass
class TaskResult:
    """The outcome of a completed (or failed) task."""

    task_id: str
    status: str  # "queued" | "running" | "complete" | "failed"
    result: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


class QueueProvider(ABC):
    """Abstract base class for all task queue backends.

    Implementations must provide at-least-once delivery semantics.
    """

    name: str = "base"

    @abstractmethod
    async def enqueue(self, task: Task) -> str:
        """Add *task* to the queue and return its id."""

    @abstractmethod
    async def dequeue(self, *, timeout_seconds: float = 5.0) -> Task | None:
        """Block up to *timeout_seconds* and return the next task, or None."""

    @abstractmethod
    async def ack(self, task_id: str, *, result: dict[str, Any] | None = None) -> None:
        """Acknowledge successful processing of *task_id*, recording *result*."""

    @abstractmethod
    async def nack(self, task_id: str, *, reason: str = "") -> None:
        """Return *task_id* to the queue for retry, recording *reason*."""

    @abstractmethod
    async def get_status(self, task_id: str) -> TaskResult | None:
        """Return the current status of a task, or None if unknown."""

    @abstractmethod
    async def is_available(self) -> bool:
        """Return True if the backing queue is reachable."""

    # ── Progress events (consumed by the /api/v1/jobs/{id}/events SSE route) ──

    @abstractmethod
    async def publish_progress(self, task_id: str, event: dict[str, Any]) -> None:
        """Publish a progress event for *task_id*.

        Implementations should treat ``event == {"type": "done", ...}`` as
        the terminal event: subscribers stop listening after receiving it.
        """

    @abstractmethod
    def subscribe_progress(self, task_id: str) -> AsyncIterator[dict[str, Any]]:
        """Yield progress events for *task_id* as they are published.

        The iterator ends after a ``{"type": "done", ...}`` event.
        """
