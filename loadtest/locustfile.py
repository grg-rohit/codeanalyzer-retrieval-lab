"""Load test — Phase 10 acceptance criterion 5.

Hits /api/v1/search and /api/v1/chat with concurrent users and asserts:
  - search p95 < 2s
  - chat p95 < 30s (bounded by local Ollama inference time)

Requires a running stack (`make up`) with at least one repository already
scanned + embedded (`codeanalyzer embed <path>`) so /search has real vectors
to return and /chat has retrieval context — against an empty index both
endpoints respond fast but meaninglessly, defeating the point of the test.

Usage:
    pip install locust==2.29.1   # or: pip install -e ".[loadtest]"

    # Interactive UI at http://localhost:8089
    locust -f loadtest/locustfile.py --host http://localhost:8000

    # Headless, 20 users, matching this phase's acceptance criterion,
    # ramped up over 10s, running for 2 minutes:
    locust -f loadtest/locustfile.py --host http://localhost:8000 \
        --users 20 --spawn-rate 2 --run-time 2m --headless \
        --csv loadtest/results

If RUNTIME_MODE=cloud, set CODEANALYZER_TOKEN to a valid access token
(`codeanalyzer login`, or POST /auth/login) — every request below sends it
as a Bearer header; in local/auto mode (the default) it's simply unused.
"""

from __future__ import annotations

import json
import os

from locust import HttpUser, between, events, task

REPOSITORY_ID = os.environ.get("CODEANALYZER_REPO_ID", "")
AUTH_TOKEN = os.environ.get("CODEANALYZER_TOKEN", "")

SEARCH_P95_TARGET_MS = 2_000
CHAT_P95_TARGET_MS = 30_000

_SEARCH_QUERIES = [
    "database connection pool",
    "user authentication",
    "error handling",
    "background task queue",
    "graph traversal",
]

_CHAT_QUESTIONS = [
    "What does this codebase do?",
    "How is authentication implemented?",
    "Summarize the main entry point.",
]


class CodeAnalyzerUser(HttpUser):
    wait_time = between(1, 3)

    def _headers(self) -> dict[str, str]:
        if AUTH_TOKEN:
            return {"Authorization": f"Bearer {AUTH_TOKEN}"}
        return {}

    @task(5)
    def search(self) -> None:
        import random

        query = random.choice(_SEARCH_QUERIES)
        params = {"q": query, "top_k": 5}
        if REPOSITORY_ID:
            params["repo"] = REPOSITORY_ID
        self.client.get(
            "/api/v1/search",
            params=params,
            headers=self._headers(),
            name="/api/v1/search",
        )

    @task(1)
    def chat(self) -> None:
        import random

        payload = {
            "message": random.choice(_CHAT_QUESTIONS),
            "top_k": 5,
            "max_tokens": 256,
        }
        if REPOSITORY_ID:
            payload["repository_id"] = REPOSITORY_ID

        with self.client.post(
            "/api/v1/chat",
            json=payload,
            headers=self._headers(),
            name="/api/v1/chat",
            stream=True,
            catch_response=True,
        ) as resp:
            if resp.status_code != 200:
                resp.failure(f"unexpected status {resp.status_code}")
                return
            # Consume the full SSE stream — response time should reflect
            # end-to-end completion, not just the first byte.
            try:
                for line in resp.iter_lines():
                    if not line:
                        continue
            except Exception as exc:  # noqa: BLE001
                resp.failure(f"stream read error: {exc}")


@events.quitting.add_listener
def _check_p95_targets(environment, **kwargs) -> None:
    """Fail the run (non-zero exit) if either endpoint misses its p95 target —
    this is what makes `--headless` usable as a CI/release gate.
    """
    stats = environment.stats
    failures: list[str] = []

    search_entry = stats.entries.get(("/api/v1/search", "GET"))
    if search_entry is not None and search_entry.num_requests > 0:
        p95 = search_entry.get_response_time_percentile(0.95)
        if p95 > SEARCH_P95_TARGET_MS:
            failures.append(f"/api/v1/search p95={p95:.0f}ms > {SEARCH_P95_TARGET_MS}ms target")

    chat_entry = stats.entries.get(("/api/v1/chat", "POST"))
    if chat_entry is not None and chat_entry.num_requests > 0:
        p95 = chat_entry.get_response_time_percentile(0.95)
        if p95 > CHAT_P95_TARGET_MS:
            failures.append(f"/api/v1/chat p95={p95:.0f}ms > {CHAT_P95_TARGET_MS}ms target")

    if failures:
        print("\nLOAD TEST FAILED — p95 targets missed:")
        for f in failures:
            print(f"  - {f}")
        environment.process_exit_code = 1
    else:
        summary = {
            "search_p95_ms": search_entry.get_response_time_percentile(0.95) if search_entry else None,
            "chat_p95_ms": chat_entry.get_response_time_percentile(0.95) if chat_entry else None,
        }
        print(f"\nLOAD TEST PASSED — {json.dumps(summary)}")
