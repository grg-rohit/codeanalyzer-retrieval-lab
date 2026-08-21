"""InlineQueueProvider — synchronous in-process task queue.

Used in RUNTIME_MODE=local and for testing.  Tasks are stored in a
Python asyncio.Queue and processed in the same process.

This implementation provides exactly-once delivery when the same event
loop processes enqueued tasks immediately.  It does NOT persist tasks
across restarts — that is intentional for local-only use.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from typing import Any

from codeanalyzer.providers.queue import QueueProvider, Task, TaskResult


class InlineQueueProvider(QueueProvider):
    """In-process async queue backed by asyncio.Queue."""

    name = "inline"

    def __init__(self) -> None:
        self._queue: asyncio.Queue[Task] = asyncio.Queue()
        self._statuses: dict[str, TaskResult] = {}
        self._pending: dict[str, Task] = {}
        self._progress_subscribers: dict[str, list[asyncio.Queue[dict[str, Any]]]] = {}

    async def enqueue(self, task: Task) -> str:
        if not task.id:
            task = Task(
                id=str(uuid.uuid4()),
                task_type=task.task_type,
                payload=task.payload,
                priority=task.priority,
                retry_count=task.retry_count,
                max_retries=task.max_retries,
            )
        self._statuses[task.id] = TaskResult(task_id=task.id, status="queued")
        await self._queue.put(task)
        return task.id

    async def dequeue(self, *, timeout_seconds: float = 5.0) -> Task | None:
        try:
            task = await asyncio.wait_for(self._queue.get(), timeout=timeout_seconds)
        except TimeoutError:
            return None
        self._pending[task.id] = task
        self._statuses[task.id] = TaskResult(task_id=task.id, status="running")
        return task

    async def ack(self, task_id: str, *, result: dict[str, Any] | None = None) -> None:
        self._pending.pop(task_id, None)
        if task_id in self._statuses:
            self._statuses[task_id] = TaskResult(
                task_id=task_id, status="complete", result=result or {}
            )
        self._queue.task_done()

    async def nack(self, task_id: str, *, reason: str = "") -> None:
        task = self._pending.pop(task_id, None)
        if task is None:
            return
        self._queue.task_done()
        if task.retry_count < task.max_retries:
            retried = Task(
                id=task.id,
                task_type=task.task_type,
                payload=task.payload,
                priority=task.priority,
                retry_count=task.retry_count + 1,
                max_retries=task.max_retries,
            )
            self._statuses[task.id] = TaskResult(
                task_id=task.id, status="queued", error=reason
            )
            await self._queue.put(retried)
        else:
            self._statuses[task.id] = TaskResult(
                task_id=task.id, status="failed", error=reason
            )

    async def get_status(self, task_id: str) -> TaskResult | None:
        return self._statuses.get(task_id)

    async def is_available(self) -> bool:
        return True

    def qsize(self) -> int:
        """Return the number of tasks currently in the queue."""
        return self._queue.qsize()

    # ── Progress events ───────────────────────────────────────────────────────

    async def publish_progress(self, task_id: str, event: dict[str, Any]) -> None:
        for subscriber in self._progress_subscribers.get(task_id, []):
            subscriber.put_nowait(event)

    async def subscribe_progress(self, task_id: str) -> AsyncIterator[dict[str, Any]]:
        subscriber: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._progress_subscribers.setdefault(task_id, []).append(subscriber)
        try:
            while True:
                event = await subscriber.get()
                yield event
                if event.get("type") == "done":
                    return
        finally:
            subscribers = self._progress_subscribers.get(task_id)
            if subscribers and subscriber in subscribers:
                subscribers.remove(subscriber)
            if subscribers is not None and not subscribers:
                self._progress_subscribers.pop(task_id, None)
