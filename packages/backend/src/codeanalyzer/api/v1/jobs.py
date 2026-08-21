"""Background job endpoints — Phase 8.

POST /api/v1/jobs?type=scan|parse|embed|build   enqueue a task, returns job_id
GET  /api/v1/jobs/{job_id}                      poll job status
GET  /api/v1/jobs/{job_id}/events               SSE progress stream
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from codeanalyzer.auth.middleware import TenantContext, get_current_tenant

router = APIRouter(prefix="/jobs", tags=["jobs"])

JobType = Literal["scan", "parse", "embed", "build"]


class JobRequest(BaseModel):
    path: str
    branch: str = "main"
    commit_hash: str = ""
    skip_scan: bool = False
    skip_parse: bool = False


class JobEnqueueResponse(BaseModel):
    job_id: str
    status: str


class JobStatusResponse(BaseModel):
    job_id: str
    status: str
    result: dict[str, Any] = {}
    error: str | None = None


@router.post("", response_model=JobEnqueueResponse)
async def enqueue_job(
    body: JobRequest,
    type: JobType = Query(..., description="scan | parse | embed | build"),
    tenant: TenantContext = Depends(get_current_tenant),
) -> dict[str, Any]:
    """Enqueue a scan/parse/embed/build task and return immediately."""
    from codeanalyzer.providers.queue import Task
    from codeanalyzer.queue.factory import get_queue_provider

    task = Task(
        id="",
        task_type=type,
        payload={
            "path": body.path,
            "branch": body.branch,
            "commit_hash": body.commit_hash,
            "skip_scan": body.skip_scan,
            "skip_parse": body.skip_parse,
            "tenant_id": tenant.tenant_id,
        },
    )
    queue = get_queue_provider()
    job_id = await queue.enqueue(task)
    return {"job_id": job_id, "status": "queued"}


@router.get("/{job_id}", response_model=JobStatusResponse)
async def get_job_status(job_id: str) -> dict[str, Any]:
    """Poll the status of a previously enqueued job."""
    from codeanalyzer.queue.factory import get_queue_provider

    queue = get_queue_provider()
    result = await queue.get_status(job_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return {
        "job_id": result.task_id,
        "status": result.status,
        "result": result.result,
        "error": result.error,
    }


@router.get("/{job_id}/events")
async def job_events(job_id: str) -> StreamingResponse:
    """Stream job progress as Server-Sent Events until a terminal event arrives.

    Each event is ``data: {"type": "started"|"retry"|"done", ...}\\n\\n``.
    """
    from codeanalyzer.queue.factory import get_queue_provider

    queue = get_queue_provider()

    async def _generate() -> AsyncIterator[str]:
        async for event in queue.subscribe_progress(job_id):
            yield f"data: {json.dumps(event)}\n\n"

    return StreamingResponse(
        _generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
