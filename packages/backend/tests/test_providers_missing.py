"""Tests for InlineQueueProvider, LocalFileStorageProvider, and worker dispatch.

All tests are unit tests — no Docker stack, no real Redis, no filesystem
writes outside temp directories.
"""

from __future__ import annotations

import tempfile
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from codeanalyzer.providers.queue import Task, TaskResult

# ─────────────────────────────────────────────────────────────────────────────
# InlineQueueProvider
# ─────────────────────────────────────────────────────────────────────────────

class TestInlineQueueProvider:
    def _make(self):
        from codeanalyzer.queue.inline_queue import InlineQueueProvider
        return InlineQueueProvider()

    def _task(self, task_type: str = "scan", tid: str = "t1") -> Task:
        return Task(id=tid, task_type=task_type, payload={"path": "/tmp"})

    @pytest.mark.asyncio
    async def test_enqueue_returns_task_id(self):
        q = self._make()
        tid = await q.enqueue(self._task())
        assert tid == "t1"

    @pytest.mark.asyncio
    async def test_enqueue_generates_id_when_empty(self):
        from codeanalyzer.queue.inline_queue import InlineQueueProvider
        q = InlineQueueProvider()
        task = Task(id="", task_type="scan", payload={})
        tid = await q.enqueue(task)
        assert tid != ""

    @pytest.mark.asyncio
    async def test_status_is_queued_after_enqueue(self):
        q = self._make()
        await q.enqueue(self._task())
        status = await q.get_status("t1")
        assert status is not None
        assert status.status == "queued"

    @pytest.mark.asyncio
    async def test_dequeue_returns_task(self):
        q = self._make()
        await q.enqueue(self._task())
        task = await q.dequeue(timeout_seconds=1.0)
        assert task is not None
        assert task.id == "t1"

    @pytest.mark.asyncio
    async def test_dequeue_status_is_running(self):
        q = self._make()
        await q.enqueue(self._task())
        task = await q.dequeue(timeout_seconds=1.0)
        assert task is not None
        status = await q.get_status(task.id)
        assert status is not None
        assert status.status == "running"

    @pytest.mark.asyncio
    async def test_dequeue_timeout_returns_none(self):
        q = self._make()
        task = await q.dequeue(timeout_seconds=0.05)
        assert task is None

    @pytest.mark.asyncio
    async def test_ack_marks_complete(self):
        q = self._make()
        await q.enqueue(self._task())
        await q.dequeue(timeout_seconds=1.0)
        await q.ack("t1")
        status = await q.get_status("t1")
        assert status is not None
        assert status.status == "complete"

    @pytest.mark.asyncio
    async def test_nack_requeues_when_retries_remain(self):
        q = self._make()
        task = Task(id="retry1", task_type="scan", payload={}, max_retries=2)
        await q.enqueue(task)
        await q.dequeue(timeout_seconds=1.0)
        await q.nack("retry1", reason="transient error")
        # Task should be back in queue
        assert q.qsize() == 1
        requeued = await q.dequeue(timeout_seconds=1.0)
        assert requeued is not None
        assert requeued.retry_count == 1

    @pytest.mark.asyncio
    async def test_nack_fails_when_max_retries_exceeded(self):
        q = self._make()
        task = Task(id="fail1", task_type="scan", payload={}, max_retries=0)
        await q.enqueue(task)
        await q.dequeue(timeout_seconds=1.0)
        await q.nack("fail1", reason="permanent error")
        status = await q.get_status("fail1")
        assert status is not None
        assert status.status == "failed"
        assert q.qsize() == 0

    @pytest.mark.asyncio
    async def test_is_available(self):
        q = self._make()
        assert await q.is_available() is True

    @pytest.mark.asyncio
    async def test_fifo_ordering(self):
        q = self._make()
        for i in range(3):
            await q.enqueue(Task(id=f"t{i}", task_type="scan", payload={}))
        ids = []
        for _ in range(3):
            t = await q.dequeue(timeout_seconds=1.0)
            assert t is not None
            ids.append(t.id)
        assert ids == ["t0", "t1", "t2"]

    @pytest.mark.asyncio
    async def test_get_status_unknown_returns_none(self):
        q = self._make()
        assert await q.get_status("nonexistent") is None

    @pytest.mark.asyncio
    async def test_queue_factory_local_mode(self):
        import os
        os.environ["RUNTIME_MODE"] = "local"
        from codeanalyzer.config import get_settings
        get_settings.cache_clear()  # type: ignore[attr-defined]
        # reset singleton
        import codeanalyzer.queue.factory as qf
        from codeanalyzer.queue.factory import get_queue_provider
        from codeanalyzer.queue.inline_queue import InlineQueueProvider
        qf._instance = None
        provider = get_queue_provider()
        assert isinstance(provider, InlineQueueProvider)


# ─────────────────────────────────────────────────────────────────────────────
# LocalFileStorageProvider
# ─────────────────────────────────────────────────────────────────────────────

class TestLocalFileStorageProvider:
    def _make(self) -> Any:
        from codeanalyzer.storage.local_storage import LocalFileStorageProvider
        tmp = tempfile.mkdtemp()
        return LocalFileStorageProvider(base_dir=tmp)

    @pytest.mark.asyncio
    async def test_write_and_read(self):
        store = self._make()
        uri = await store.write("dir/hello.txt", b"hello world")
        assert uri.startswith("file://")
        data = await store.read("dir/hello.txt")
        assert data == b"hello world"

    @pytest.mark.asyncio
    async def test_exists_after_write(self):
        store = self._make()
        assert not await store.exists("x.bin")
        await store.write("x.bin", b"data")
        assert await store.exists("x.bin")

    @pytest.mark.asyncio
    async def test_delete_removes_file(self):
        store = self._make()
        await store.write("del.txt", b"bye")
        await store.delete("del.txt")
        assert not await store.exists("del.txt")

    @pytest.mark.asyncio
    async def test_delete_nonexistent_is_noop(self):
        store = self._make()
        await store.delete("ghost.txt")  # must not raise

    @pytest.mark.asyncio
    async def test_read_nonexistent_raises(self):
        store = self._make()
        with pytest.raises(FileNotFoundError):
            await store.read("missing.txt")

    @pytest.mark.asyncio
    async def test_list_keys(self):
        store = self._make()
        for name in ["a.txt", "b.txt", "sub/c.txt"]:
            await store.write(name, b"x")
        keys = await store.list_keys()
        assert "a.txt" in keys
        assert "b.txt" in keys
        assert "sub/c.txt" in keys or "sub\\c.txt" in keys  # Windows path sep

    @pytest.mark.asyncio
    async def test_list_keys_prefix_filter(self):
        store = self._make()
        await store.write("foo/a.txt", b"x")
        await store.write("bar/b.txt", b"x")
        keys = await store.list_keys(prefix="foo")
        assert all("foo" in k for k in keys)

    @pytest.mark.asyncio
    async def test_is_available(self):
        store = self._make()
        assert await store.is_available() is True

    @pytest.mark.asyncio
    async def test_path_traversal_blocked(self):
        store = self._make()
        with pytest.raises(ValueError, match="path traversal"):
            await store.write("../escape.txt", b"bad")

    @pytest.mark.asyncio
    async def test_nested_dirs_created_automatically(self):
        store = self._make()
        await store.write("deep/nested/file.bin", b"ok")
        assert await store.exists("deep/nested/file.bin")

    @pytest.mark.asyncio
    async def test_write_overwrites_existing(self):
        store = self._make()
        await store.write("ow.txt", b"first")
        await store.write("ow.txt", b"second")
        assert await store.read("ow.txt") == b"second"

    @pytest.mark.asyncio
    async def test_storage_factory_returns_local(self):
        from codeanalyzer.storage.factory import get_file_storage_provider
        from codeanalyzer.storage.local_storage import LocalFileStorageProvider
        provider = get_file_storage_provider()
        assert isinstance(provider, LocalFileStorageProvider)


# ─────────────────────────────────────────────────────────────────────────────
# Worker dispatch
# ─────────────────────────────────────────────────────────────────────────────

class TestWorkerDispatch:
    @pytest.mark.asyncio
    async def test_process_task_calls_handler(self):
        from codeanalyzer.worker import process_task

        queue = MagicMock()
        queue.ack = AsyncMock()
        queue.nack = AsyncMock()
        queue.publish_progress = AsyncMock()

        results = []

        async def fake_handler(task: Task) -> dict:
            results.append(task.id)
            return {"done": True}

        task = Task(id="w1", task_type="fake_scan", payload={})
        with patch("codeanalyzer.worker._HANDLERS", {"fake_scan": fake_handler}):
            await process_task(task, queue)

        assert "w1" in results
        queue.ack.assert_awaited_once_with("w1", result={"done": True})
        queue.nack.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_process_task_nacks_on_handler_error(self):
        from codeanalyzer.worker import process_task

        queue = MagicMock()
        queue.ack = AsyncMock()
        queue.nack = AsyncMock()
        queue.publish_progress = AsyncMock()
        queue.get_status = AsyncMock(return_value=TaskResult(task_id="w2", status="failed"))

        async def failing_handler(task: Task) -> dict:
            raise RuntimeError("disk full")

        task = Task(id="w2", task_type="fail_task", payload={})
        with patch("codeanalyzer.worker._HANDLERS", {"fail_task": failing_handler}):
            await process_task(task, queue)

        queue.nack.assert_awaited_once()
        call_args = queue.nack.call_args
        assert "disk full" in call_args.kwargs.get("reason", "") or "disk full" in str(call_args)
        queue.ack.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_process_task_nacks_unknown_type(self):
        from codeanalyzer.worker import process_task

        queue = MagicMock()
        queue.ack = AsyncMock()
        queue.nack = AsyncMock()
        queue.publish_progress = AsyncMock()

        task = Task(id="w3", task_type="definitely_not_registered", payload={})
        with patch("codeanalyzer.worker._HANDLERS", {}):
            await process_task(task, queue)

        queue.nack.assert_awaited_once()
        queue.ack.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_scan_handler_registered(self):
        from codeanalyzer.worker import _HANDLERS
        assert "scan" in _HANDLERS

    @pytest.mark.asyncio
    async def test_parse_handler_registered(self):
        from codeanalyzer.worker import _HANDLERS
        assert "parse" in _HANDLERS

    @pytest.mark.asyncio
    async def test_embed_handler_registered(self):
        from codeanalyzer.worker import _HANDLERS
        assert "embed" in _HANDLERS

    @pytest.mark.asyncio
    async def test_build_handler_registered(self):
        from codeanalyzer.worker import _HANDLERS
        assert "build" in _HANDLERS

    @pytest.mark.asyncio
    async def test_scan_handler_calls_scan_repository(self):
        """Scan handler should call scan_repository with correct args."""
        from codeanalyzer.worker import _HANDLERS

        mock_stats = MagicMock()
        mock_stats.to_dict.return_value = {"repository_id": "r1"}

        with patch(
            "codeanalyzer.scanner.file_scanner.scan_repository",
            new_callable=AsyncMock,
            return_value=mock_stats,
        ) as mock_scan, patch(
            "codeanalyzer.metadata.sqlite_store.SQLiteMetadataStore.initialize",
            new_callable=AsyncMock,
        ):
            task = Task(id="s1", task_type="scan", payload={"path": "/tmp", "branch": "main"})
            result = await _HANDLERS["scan"](task)

        assert result["repository_id"] == "r1"
        mock_scan.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_worker_processes_enqueued_task(self):
        """Integration: enqueue a task, run one iteration of the worker loop."""
        from codeanalyzer.queue.inline_queue import InlineQueueProvider

        q = InlineQueueProvider()
        task = Task(id="int1", task_type="no_op", payload={})
        await q.enqueue(task)

        processed = []

        async def no_op_handler(t: Task) -> dict:
            processed.append(t.id)
            return {}

        # Patch handlers and queue factory, then run one dequeue cycle manually
        with patch("codeanalyzer.worker._HANDLERS", {"no_op": no_op_handler}):
            from codeanalyzer.worker import process_task
            dequeued = await q.dequeue(timeout_seconds=1.0)
            assert dequeued is not None
            await process_task(dequeued, q)

        assert "int1" in processed
        status = await q.get_status("int1")
        assert status is not None
        assert status.status == "complete"
