"""RedisQueueProvider — Redis Streams-backed task queue with consumer groups.

Uses a single stream (``codeanalyzer:tasks``) and one consumer group
(``codeanalyzer-workers``) so every worker process gets at-least-once
delivery via XREADGROUP + XACK. Task status and progress events are kept
in separate keys/channels so ``GET /api/v1/jobs/{id}`` doesn't need to scan
the stream, and the SSE events endpoint doesn't need consumer-group state.

Retry bookkeeping (``Task.retry_count``/``max_retries``) is held in-process
in ``self._pending`` between dequeue and ack/nack, exactly like
InlineQueueProvider — the same RedisQueueProvider instance that dequeues a
task is the one that acks/nacks it (see worker.py's single long-lived
``queue`` instance), so this doesn't need to be shared across processes.
"""

from __future__ import annotations

import json
import socket
import uuid
from collections.abc import AsyncIterator
from typing import Any

import structlog

from codeanalyzer.providers.queue import QueueProvider, Task, TaskResult

logger = structlog.get_logger(__name__)

_STREAM_KEY = "codeanalyzer:tasks"
_GROUP_NAME = "codeanalyzer-workers"
_STATUS_TTL_SECONDS = 24 * 60 * 60  # keep status around long enough to be polled


def _status_key(task_id: str) -> str:
    return f"codeanalyzer:task:{task_id}:status"


def _entry_key(task_id: str) -> str:
    return f"codeanalyzer:task:{task_id}:entry"


def _progress_channel(task_id: str) -> str:
    return f"codeanalyzer:job:{task_id}:progress"


class RedisQueueProvider(QueueProvider):
    """QueueProvider backed by Redis Streams (consumer groups, at-least-once)."""

    name = "redis"

    def __init__(self, url: str = "") -> None:
        self._url = url
        self._client: Any | None = None
        self._consumer_name = f"worker-{socket.gethostname()}-{uuid.uuid4().hex[:8]}"
        self._group_ready = False
        self._pending: dict[str, Task] = {}

    def _get_client(self) -> Any:
        if self._client is None:
            import redis.asyncio as redis

            from codeanalyzer.config import get_settings

            url = self._url or get_settings().redis_url
            self._client = redis.from_url(url, decode_responses=True)  # type: ignore[no-untyped-call]
        return self._client

    async def _ensure_group(self) -> None:
        if self._group_ready:
            return
        client = self._get_client()
        try:
            await client.xgroup_create(_STREAM_KEY, _GROUP_NAME, id="0", mkstream=True)
        except Exception as exc:
            if "BUSYGROUP" not in str(exc):
                raise
        self._group_ready = True

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()
            self._client = None

    async def _set_status(self, task_id: str, result: TaskResult) -> None:
        client = self._get_client()
        data = {
            "task_id": result.task_id,
            "status": result.status,
            "result": result.result,
            "error": result.error,
        }
        await client.set(_status_key(task_id), json.dumps(data), ex=_STATUS_TTL_SECONDS)

    # ── QueueProvider ────────────────────────────────────────────────────────

    async def enqueue(self, task: Task) -> str:
        await self._ensure_group()
        client = self._get_client()
        task_id = task.id or str(uuid.uuid4())
        fields = {
            "task_id": task_id,
            "task_type": task.task_type,
            "payload": json.dumps(task.payload),
            "priority": str(task.priority),
            "retry_count": str(task.retry_count),
            "max_retries": str(task.max_retries),
        }
        await client.xadd(_STREAM_KEY, fields)
        await self._set_status(task_id, TaskResult(task_id=task_id, status="queued"))
        return task_id

    async def dequeue(self, *, timeout_seconds: float = 5.0) -> Task | None:
        await self._ensure_group()
        client = self._get_client()
        block_ms = max(1, int(timeout_seconds * 1000))
        response = await client.xreadgroup(
            _GROUP_NAME, self._consumer_name, {_STREAM_KEY: ">"}, count=1, block=block_ms
        )
        if not response:
            return None
        _, entries = response[0]
        if not entries:
            return None
        entry_id, fields = entries[0]
        task = Task(
            id=fields["task_id"],
            task_type=fields["task_type"],
            payload=json.loads(fields["payload"]),
            priority=int(fields.get("priority", 0)),
            retry_count=int(fields.get("retry_count", 0)),
            max_retries=int(fields.get("max_retries", 3)),
        )
        self._pending[task.id] = task
        await client.set(_entry_key(task.id), entry_id)
        await self._set_status(task.id, TaskResult(task_id=task.id, status="running"))
        return task

    async def _ack_stream_entry(self, task_id: str) -> None:
        client = self._get_client()
        entry_id = await client.get(_entry_key(task_id))
        if entry_id:
            await client.xack(_STREAM_KEY, _GROUP_NAME, entry_id)
            await client.delete(_entry_key(task_id))

    async def ack(self, task_id: str, *, result: dict[str, Any] | None = None) -> None:
        await self._ack_stream_entry(task_id)
        self._pending.pop(task_id, None)
        await self._set_status(
            task_id, TaskResult(task_id=task_id, status="complete", result=result or {})
        )

    async def nack(self, task_id: str, *, reason: str = "") -> None:
        await self._ack_stream_entry(task_id)
        task = self._pending.pop(task_id, None)

        if task is not None and task.retry_count < task.max_retries:
            retried = Task(
                id=task_id,
                task_type=task.task_type,
                payload=task.payload,
                priority=task.priority,
                retry_count=task.retry_count + 1,
                max_retries=task.max_retries,
            )
            client = self._get_client()
            await client.xadd(
                _STREAM_KEY,
                {
                    "task_id": retried.id,
                    "task_type": retried.task_type,
                    "payload": json.dumps(retried.payload),
                    "priority": str(retried.priority),
                    "retry_count": str(retried.retry_count),
                    "max_retries": str(retried.max_retries),
                },
            )
            await self._set_status(task_id, TaskResult(task_id=task_id, status="queued", error=reason))
        else:
            await self._set_status(task_id, TaskResult(task_id=task_id, status="failed", error=reason))

    async def get_status(self, task_id: str) -> TaskResult | None:
        client = self._get_client()
        raw = await client.get(_status_key(task_id))
        if raw is None:
            return None
        data = json.loads(raw)
        return TaskResult(
            task_id=data["task_id"],
            status=data["status"],
            result=data.get("result", {}),
            error=data.get("error"),
        )

    async def is_available(self) -> bool:
        try:
            return bool(await self._get_client().ping())
        except Exception:
            return False

    # ── Progress events ───────────────────────────────────────────────────────

    async def publish_progress(self, task_id: str, event: dict[str, Any]) -> None:
        client = self._get_client()
        await client.publish(_progress_channel(task_id), json.dumps(event))

    async def subscribe_progress(self, task_id: str) -> AsyncIterator[dict[str, Any]]:
        client = self._get_client()
        pubsub = client.pubsub()
        channel = _progress_channel(task_id)
        await pubsub.subscribe(channel)
        try:
            async for message in pubsub.listen():
                if message.get("type") != "message":
                    continue
                event = json.loads(message["data"])
                yield event
                if event.get("type") == "done":
                    return
        finally:
            await pubsub.unsubscribe(channel)
            await pubsub.close()
