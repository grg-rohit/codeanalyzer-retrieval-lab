"""Background worker — task dispatch loop.

Dequeues tasks from the QueueProvider and routes them to registered
handlers.  Handlers are registered by task_type string.

Phase 0–7 tasks registered here:
  scan   — scan a repository directory
  parse  — parse source files
  embed  — embed source files
  build  — full scan + parse + graph build

Phase 8 adds Redis-backed queue; until then the InlineQueueProvider
is used (local mode).

Run via:
    python -m codeanalyzer.worker
"""

from __future__ import annotations

import asyncio
import signal
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any

import structlog

from codeanalyzer import __version__
from codeanalyzer.config import get_settings
from codeanalyzer.providers.queue import Task

logger = structlog.get_logger(__name__)

# ── Handler registry ──────────────────────────────────────────────────────────

TaskHandler = Callable[[Task], Coroutine[Any, Any, dict[str, Any]]]
_HANDLERS: dict[str, TaskHandler] = {}


def register_handler(task_type: str) -> Callable[[TaskHandler], TaskHandler]:
    """Decorator: register a coroutine function as a task handler."""

    def decorator(fn: TaskHandler) -> TaskHandler:
        _HANDLERS[task_type] = fn
        return fn

    return decorator


# ── Built-in task handlers ────────────────────────────────────────────────────

@register_handler("scan")
async def _handle_scan(task: Task) -> dict[str, Any]:
    """Scan a repository directory."""
    path = Path(task.payload.get("path", ""))
    branch = task.payload.get("branch", "main")
    commit_hash = task.payload.get("commit_hash", "")
    tenant_id = task.payload.get("tenant_id")

    from codeanalyzer.metadata.factory import get_metadata_store
    from codeanalyzer.scanner.file_scanner import scan_repository

    store = get_metadata_store()
    stats = await scan_repository(
        path, store, branch=branch, commit_hash=commit_hash, tenant_id=tenant_id
    )
    return stats.to_dict()


@register_handler("parse")
async def _handle_parse(task: Task) -> dict[str, Any]:
    """Parse source files in a repository."""
    path = Path(task.payload.get("path", ""))
    branch = task.payload.get("branch", "main")
    tenant_id = task.payload.get("tenant_id")

    from codeanalyzer.metadata.factory import get_metadata_store
    from codeanalyzer.parsers.parse_service import parse_repository

    store = get_metadata_store()
    stats = await parse_repository(path, store, branch=branch, tenant_id=tenant_id)
    return stats.to_dict()


@register_handler("embed")
async def _handle_embed(task: Task) -> dict[str, Any]:
    """Embed source files and upsert vectors into Qdrant."""
    path = Path(task.payload.get("path", ""))
    branch = task.payload.get("branch", "main")

    from codeanalyzer.embeddings.factory import get_embedding_provider
    from codeanalyzer.metadata.factory import get_metadata_store
    from codeanalyzer.vector.embed_service import embed_repository
    from codeanalyzer.vector.qdrant_store import QdrantVectorStore

    store = get_metadata_store()
    vector_store = QdrantVectorStore()
    embedder = get_embedding_provider()
    stats = await embed_repository(path, store, vector_store, embedder, branch=branch)
    return stats.to_dict()


@register_handler("build")
async def _handle_build(task: Task) -> dict[str, Any]:
    """Run full scan + parse + graph build."""
    path = Path(task.payload.get("path", ""))
    branch = task.payload.get("branch", "main")
    skip_scan = bool(task.payload.get("skip_scan", False))
    skip_parse = bool(task.payload.get("skip_parse", False))
    tenant_id = task.payload.get("tenant_id")

    from codeanalyzer.graph.build_service import build_graph
    from codeanalyzer.graph.factory import get_graph_store
    from codeanalyzer.metadata.factory import get_metadata_store

    meta_store = get_metadata_store()
    graph_store = get_graph_store()
    stats = await build_graph(
        path, meta_store, graph_store,
        branch=branch, skip_scan=skip_scan, skip_parse=skip_parse,
        tenant_id=tenant_id,
    )
    return stats.to_dict()


# ── Worker loop ───────────────────────────────────────────────────────────────

_shutdown = asyncio.Event()


def _handle_signal(sig: int) -> None:
    logger.info("worker_shutdown_signal", signal=sig)
    _shutdown.set()


async def process_task(task: Task, queue: Any) -> None:
    """Route *task* to its registered handler and ack/nack accordingly.

    Publishes progress events for GET /api/v1/jobs/{id}/events (SSE) at
    start and completion. The final event always has type "done" so
    subscribers (including InlineQueueProvider's in-process ones) know to
    stop listening.
    """
    handler = _HANDLERS.get(task.task_type)
    if handler is None:
        logger.warning("worker_unknown_task_type", task_type=task.task_type, task_id=task.id)
        await queue.publish_progress(
            task.id, {"type": "done", "status": "failed", "task_type": task.task_type}
        )
        await queue.nack(task.id, reason=f"No handler for task_type={task.task_type!r}")
        return

    logger.info("worker_task_start", task_type=task.task_type, task_id=task.id)
    await queue.publish_progress(task.id, {"type": "started", "task_type": task.task_type})
    try:
        result = await handler(task)
        await queue.ack(task.id, result=result)
        logger.info("worker_task_done", task_type=task.task_type, task_id=task.id, result=result)
        await queue.publish_progress(
            task.id, {"type": "done", "status": "complete", "task_type": task.task_type, "result": result}
        )
    except Exception as exc:
        logger.error(
            "worker_task_failed",
            task_type=task.task_type,
            task_id=task.id,
            error=type(exc).__name__,
            detail=str(exc),
        )
        await queue.nack(task.id, reason=str(exc))
        # nack() may have requeued the task for retry rather than failing it
        # permanently — only publish the terminal "done" event once the
        # queue itself reports the task as failed, so SSE subscribers don't
        # stop listening while a retry is still in flight.
        status = await queue.get_status(task.id)
        if status is not None and status.status == "queued":
            await queue.publish_progress(
                task.id,
                {"type": "retry", "task_type": task.task_type, "error": str(exc)},
            )
        else:
            await queue.publish_progress(
                task.id,
                {"type": "done", "status": "failed", "task_type": task.task_type, "error": str(exc)},
            )


async def run(*, poll_interval: float = 1.0) -> None:
    """Main worker loop — dequeues and processes tasks until shutdown."""
    settings = get_settings()
    logger.info(
        "worker starting",
        version=__version__,
        mode=settings.runtime_mode.value,
        handlers=sorted(_HANDLERS.keys()),
    )

    from codeanalyzer.queue.factory import get_queue_provider

    queue = get_queue_provider()

    loop = asyncio.get_running_loop()
    import contextlib
    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(OSError, NotImplementedError):
            loop.add_signal_handler(sig, _handle_signal, sig)

    logger.info("worker ready", registered_handlers=sorted(_HANDLERS.keys()))

    while not _shutdown.is_set():
        task = await queue.dequeue(timeout_seconds=poll_interval)
        if task is None:
            continue
        # Process task concurrently so the dequeue loop stays responsive
        asyncio.create_task(process_task(task, queue))

    logger.info("worker stopped")


def main() -> None:
    asyncio.run(run())


if __name__ == "__main__":
    main()
