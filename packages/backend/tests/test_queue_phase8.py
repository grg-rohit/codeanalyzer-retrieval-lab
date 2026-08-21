"""Phase 8 tests: InlineQueueProvider progress pub/sub, RedisQueueProvider
(mocked redis client — no live Redis in this environment), and the queue
factory's RUNTIME_MODE selection.
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from codeanalyzer.providers.queue import Task, TaskResult
from codeanalyzer.queue.inline_queue import InlineQueueProvider


class TestInlineQueueProgress:
    @pytest.mark.asyncio
    async def test_subscriber_receives_published_events(self) -> None:
        q = InlineQueueProvider()
        events: list[dict] = []

        async def _collect() -> None:
            async for event in q.subscribe_progress("t1"):
                events.append(event)

        task = asyncio.ensure_future(_collect())
        await asyncio.sleep(0)  # let the subscriber register itself
        await q.publish_progress("t1", {"type": "started"})
        await q.publish_progress("t1", {"type": "done", "status": "complete"})
        await asyncio.wait_for(task, timeout=2.0)

        assert events == [{"type": "started"}, {"type": "done", "status": "complete"}]

    @pytest.mark.asyncio
    async def test_subscriber_stops_after_done_event(self) -> None:
        q = InlineQueueProvider()

        async def _collect() -> list[dict]:
            out = []
            async for event in q.subscribe_progress("t2"):
                out.append(event)
            return out

        task = asyncio.ensure_future(_collect())
        await asyncio.sleep(0)
        await q.publish_progress("t2", {"type": "done", "status": "complete"})
        result = await asyncio.wait_for(task, timeout=2.0)
        assert result == [{"type": "done", "status": "complete"}]
        # No subscribers should remain registered after completion
        assert "t2" not in q._progress_subscribers

    @pytest.mark.asyncio
    async def test_publish_with_no_subscribers_is_a_noop(self) -> None:
        q = InlineQueueProvider()
        await q.publish_progress("nobody-listening", {"type": "started"})  # must not raise


class TestQueueFactory:
    def test_local_mode_returns_inline(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("RUNTIME_MODE", "local")
        from codeanalyzer.config import get_settings

        get_settings.cache_clear()  # type: ignore[attr-defined]
        from codeanalyzer.queue.factory import get_queue_provider, reset_queue_provider
        from codeanalyzer.queue.inline_queue import InlineQueueProvider as IQP

        reset_queue_provider()
        store = get_queue_provider()
        assert isinstance(store, IQP)
        reset_queue_provider()
        get_settings.cache_clear()  # type: ignore[attr-defined]

    def test_cloud_mode_returns_redis(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("RUNTIME_MODE", "cloud")
        from codeanalyzer.config import get_settings

        get_settings.cache_clear()  # type: ignore[attr-defined]
        from codeanalyzer.queue.factory import get_queue_provider, reset_queue_provider
        from codeanalyzer.queue.redis_queue import RedisQueueProvider

        reset_queue_provider()
        store = get_queue_provider()
        assert isinstance(store, RedisQueueProvider)
        reset_queue_provider()
        get_settings.cache_clear()  # type: ignore[attr-defined]

    def test_auto_mode_with_no_redis_url_falls_back_to_inline(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("RUNTIME_MODE", "auto")
        monkeypatch.setenv("REDIS_URL", "")
        from codeanalyzer.config import get_settings

        get_settings.cache_clear()  # type: ignore[attr-defined]
        from codeanalyzer.queue.factory import get_queue_provider, reset_queue_provider
        from codeanalyzer.queue.inline_queue import InlineQueueProvider as IQP

        reset_queue_provider()
        store = get_queue_provider()
        assert isinstance(store, IQP)
        reset_queue_provider()
        get_settings.cache_clear()  # type: ignore[attr-defined]

    def test_force_inline_overrides_mode(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("RUNTIME_MODE", "cloud")
        from codeanalyzer.config import get_settings

        get_settings.cache_clear()  # type: ignore[attr-defined]
        from codeanalyzer.queue.factory import get_queue_provider
        from codeanalyzer.queue.inline_queue import InlineQueueProvider as IQP

        store = get_queue_provider(force_inline=True)
        assert isinstance(store, IQP)
        get_settings.cache_clear()  # type: ignore[attr-defined]


class TestRedisQueueProvider:
    """RedisQueueProvider logic, exercised against a mocked async redis client
    (no live Redis in this environment — connectivity is an integration concern).
    """

    def _mock_provider(self):
        from codeanalyzer.queue.redis_queue import RedisQueueProvider

        provider = RedisQueueProvider(url="redis://fake:6379/0")
        mock_client = AsyncMock()
        provider._client = mock_client
        provider._group_ready = True  # skip xgroup_create in these tests
        return provider, mock_client

    @pytest.mark.asyncio
    async def test_enqueue_calls_xadd_and_sets_status(self) -> None:
        provider, client = self._mock_provider()
        task = Task(id="", task_type="scan", payload={"path": "/x"})

        job_id = await provider.enqueue(task)

        assert job_id  # a uuid was generated
        client.xadd.assert_awaited_once()
        stream, fields = client.xadd.call_args.args
        assert stream == "codeanalyzer:tasks"
        assert fields["task_type"] == "scan"
        client.set.assert_awaited_once()
        status_key, status_json = client.set.call_args.args
        assert status_key == f"codeanalyzer:task:{job_id}:status"
        assert '"status": "queued"' in status_json

    @pytest.mark.asyncio
    async def test_dequeue_parses_stream_entry_into_task(self) -> None:
        provider, client = self._mock_provider()
        client.xreadgroup.return_value = [
            (
                "codeanalyzer:tasks",
                [
                    (
                        "1234-0",
                        {
                            "task_id": "abc",
                            "task_type": "scan",
                            "payload": '{"path": "/x"}',
                            "priority": "0",
                            "retry_count": "0",
                            "max_retries": "3",
                        },
                    )
                ],
            )
        ]

        task = await provider.dequeue(timeout_seconds=1.0)

        assert task is not None
        assert task.id == "abc"
        assert task.task_type == "scan"
        assert task.payload == {"path": "/x"}
        assert "abc" in provider._pending

    @pytest.mark.asyncio
    async def test_dequeue_returns_none_on_empty_response(self) -> None:
        provider, client = self._mock_provider()
        client.xreadgroup.return_value = []
        task = await provider.dequeue(timeout_seconds=1.0)
        assert task is None

    @pytest.mark.asyncio
    async def test_ack_acks_stream_entry_and_marks_complete(self) -> None:
        provider, client = self._mock_provider()
        client.get.return_value = "1234-0"

        await provider.ack("abc")

        client.xack.assert_awaited_once_with("codeanalyzer:tasks", "codeanalyzer-workers", "1234-0")
        client.delete.assert_awaited_once_with("codeanalyzer:task:abc:entry")
        status_key, status_json = client.set.call_args.args
        assert '"status": "complete"' in status_json

    @pytest.mark.asyncio
    async def test_nack_requeues_when_retries_remain(self) -> None:
        provider, client = self._mock_provider()
        client.get.return_value = "1234-0"
        provider._pending["abc"] = Task(
            id="abc", task_type="scan", payload={"path": "/x"}, retry_count=0, max_retries=3
        )

        await provider.nack("abc", reason="boom")

        # Requeued via a second xadd call
        assert client.xadd.await_count == 1
        status_json = client.set.call_args.args[1]
        assert '"status": "queued"' in status_json
        assert '"error": "boom"' in status_json

    @pytest.mark.asyncio
    async def test_nack_fails_permanently_when_retries_exhausted(self) -> None:
        provider, client = self._mock_provider()
        client.get.return_value = "1234-0"
        provider._pending["abc"] = Task(
            id="abc", task_type="scan", payload={"path": "/x"}, retry_count=3, max_retries=3
        )

        await provider.nack("abc", reason="boom")

        client.xadd.assert_not_awaited()
        status_json = client.set.call_args.args[1]
        assert '"status": "failed"' in status_json

    @pytest.mark.asyncio
    async def test_get_status_returns_none_when_missing(self) -> None:
        provider, client = self._mock_provider()
        client.get.return_value = None
        assert await provider.get_status("unknown") is None

    @pytest.mark.asyncio
    async def test_get_status_parses_stored_json(self) -> None:
        provider, client = self._mock_provider()
        client.get.return_value = (
            '{"task_id": "abc", "status": "complete", "result": {"n": 1}, "error": null}'
        )
        result = await provider.get_status("abc")
        assert result == TaskResult(task_id="abc", status="complete", result={"n": 1}, error=None)

    @pytest.mark.asyncio
    async def test_is_available_true_on_successful_ping(self) -> None:
        provider, client = self._mock_provider()
        client.ping.return_value = True
        assert await provider.is_available() is True

    @pytest.mark.asyncio
    async def test_is_available_false_on_connection_error(self) -> None:
        provider, client = self._mock_provider()
        client.ping.side_effect = ConnectionError("refused")
        assert await provider.is_available() is False

    @pytest.mark.asyncio
    async def test_publish_progress_calls_publish_with_channel(self) -> None:
        provider, client = self._mock_provider()
        await provider.publish_progress("abc", {"type": "started"})
        client.publish.assert_awaited_once_with(
            "codeanalyzer:job:abc:progress", '{"type": "started"}'
        )

    @pytest.mark.asyncio
    async def test_subscribe_progress_yields_until_done(self) -> None:
        provider, client = self._mock_provider()
        pubsub = MagicMock()
        pubsub.subscribe = AsyncMock()
        pubsub.unsubscribe = AsyncMock()
        pubsub.close = AsyncMock()

        async def _listen():
            yield {"type": "message", "data": '{"type": "started"}'}
            yield {"type": "subscribe", "data": 1}  # non-message events are skipped
            yield {"type": "message", "data": '{"type": "done", "status": "complete"}'}

        pubsub.listen = _listen
        # client is an AsyncMock, so its attributes default to AsyncMock too — but
        # the real redis-py client's .pubsub() is synchronous, so override it
        # explicitly rather than let it become an unawaited coroutine factory.
        client.pubsub = MagicMock(return_value=pubsub)

        events = [e async for e in provider.subscribe_progress("abc")]

        assert events == [{"type": "started"}, {"type": "done", "status": "complete"}]
        pubsub.unsubscribe.assert_awaited_once_with("codeanalyzer:job:abc:progress")
        pubsub.close.assert_awaited_once()
