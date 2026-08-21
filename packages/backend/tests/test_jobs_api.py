"""Tests for /api/v1/jobs — Phase 8 acceptance criteria:
1. POST /api/v1/jobs?type=scan returns job_id and status=queued.
2. Worker processes the job; GET /api/v1/jobs/{id} returns status=complete.
3. SSE progress events arrive during processing.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient

FIXTURE_REPO = Path(__file__).parent / "fixtures" / "simple_repo"


@pytest.fixture(autouse=True)
def _isolated_queue():
    """get_queue_provider() is a process-wide singleton; without resetting it
    between tests, a task enqueued (and never dequeued) by one test would
    still be sitting in the queue for the next test's dequeue() call to pop.
    """
    from codeanalyzer.queue.factory import reset_queue_provider

    reset_queue_provider()
    yield
    reset_queue_provider()


@pytest.mark.asyncio
class TestJobsEndpoint:
    async def test_enqueue_scan_returns_queued(self, client: AsyncClient) -> None:
        resp = await client.post(
            "/api/v1/jobs?type=scan",
            json={"path": str(FIXTURE_REPO), "branch": "main"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "queued"
        assert body["job_id"]

    async def test_get_unknown_job_returns_404(self, client: AsyncClient) -> None:
        resp = await client.get("/api/v1/jobs/does-not-exist")
        assert resp.status_code == 404

    async def test_worker_processes_job_end_to_end(self, client: AsyncClient) -> None:
        """Enqueue via the API, run one worker dequeue/process cycle directly
        (no live worker process in tests), then poll status via the API.
        """
        from codeanalyzer.queue.factory import get_queue_provider
        from codeanalyzer.worker import process_task

        mock_stats = MagicMock()
        mock_stats.to_dict.return_value = {"repository_id": "repo-x", "total_files": 3}

        with (
            patch(
                "codeanalyzer.scanner.file_scanner.scan_repository",
                new_callable=AsyncMock,
                return_value=mock_stats,
            ),
            patch(
                "codeanalyzer.metadata.sqlite_store.SQLiteMetadataStore.initialize",
                new_callable=AsyncMock,
            ),
        ):
            resp = await client.post(
                "/api/v1/jobs?type=scan",
                json={"path": str(FIXTURE_REPO), "branch": "main"},
            )
            job_id = resp.json()["job_id"]

            queue = get_queue_provider()
            task = await queue.dequeue(timeout_seconds=1.0)
            assert task is not None
            await process_task(task, queue)

        status_resp = await client.get(f"/api/v1/jobs/{job_id}")
        assert status_resp.status_code == 200
        body = status_resp.json()
        assert body["status"] == "complete"
        assert body["result"]["repository_id"] == "repo-x"

    async def test_sse_events_stream_arrive_during_processing(self, client: AsyncClient) -> None:
        """Verify the SSE endpoint correctly formats and streams whatever the
        queue's subscribe_progress() yields.

        The queue's publish/subscribe *semantics* (a subscriber must be
        registered before an event is published — inherent to pub/sub, real
        Redis included) are already covered deterministically in
        test_queue_phase8.py::TestInlineQueueProgress. Racing a real worker
        against a real SSE connection over HTTP has no reliable
        synchronization point without either polling or a fixed sleep, so
        this test instead verifies the endpoint's proxying/formatting logic
        against a queue whose events are deterministic.
        """
        from codeanalyzer.queue.factory import get_queue_provider

        resp = await client.post(
            "/api/v1/jobs?type=scan",
            json={"path": str(FIXTURE_REPO), "branch": "main"},
        )
        job_id = resp.json()["job_id"]
        queue = get_queue_provider()

        async def fake_events():
            yield {"type": "started", "task_type": "scan"}
            yield {"type": "done", "status": "complete", "task_type": "scan", "result": {"ok": True}}

        events: list[dict] = []
        with patch.object(queue, "subscribe_progress", side_effect=lambda _tid: fake_events()):
            async with client.stream("GET", f"/api/v1/jobs/{job_id}/events") as stream:
                async for line in stream.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    events.append(json.loads(line[len("data: ") :]))

        assert events[0] == {"type": "started", "task_type": "scan"}
        assert events[-1]["type"] == "done"
        assert events[-1]["status"] == "complete"
