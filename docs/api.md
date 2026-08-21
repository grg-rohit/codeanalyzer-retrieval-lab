# API Reference

> Auto-generated interactive docs: `http://localhost:8000/api/docs`
> Last updated after: **Phase 10**

All endpoints are prefixed with `/api/v1` except `/health` and `/auth/*`.

**Auth**: every `/api/v1/*` route requires `Authorization: Bearer <access_token>`
when `RUNTIME_MODE` is `cloud` or `hybrid`. In `local`/`auto` mode (the
default) no token is required — every request is treated as the implicit
`local` tenant. `/health` and every `/auth/*` route never require a token.

---

## Health

### `GET /health`

Returns the aggregated health status of all platform services.
Always returns HTTP 200; inspect the `status` field for actual health.

**Response**

```json
{
  "status": "ok",
  "mode": "auto",
  "version": "0.1.0",
  "services": [
    { "name": "postgres", "status": "ok",          "latency_ms": 1.2, "detail": "" },
    { "name": "neo4j",    "status": "ok",          "latency_ms": 2.1, "detail": "" },
    { "name": "qdrant",   "status": "ok",          "latency_ms": 0.9, "detail": "" },
    { "name": "redis",    "status": "ok",          "latency_ms": 0.5, "detail": "" },
    { "name": "ollama",   "status": "degraded",    "latency_ms": null,"detail": "connection refused" }
  ]
}
```

**Status values**: `ok` | `degraded` | `unavailable` | `unknown`

---

## Auth (Phase 7)

Only relevant in `cloud`/`hybrid` `RUNTIME_MODE` — see the note above. All
`/auth/*` endpoints are open (no token required).

### `POST /auth/register`

Create a tenant (if it doesn't exist yet) and a user, and return tokens.

**Body**
```json
{ "tenant_name": "acme", "username": "alice", "password": "hunter22" }
```

**Response**
```json
{
  "access_token": "eyJ...",
  "refresh_token": "eyJ...",
  "token_type": "bearer",
  "tenant_id": "tenant-abc123"
}
```

Returns 409 if the username is already taken within that tenant.

### `POST /auth/login`

Exchange `tenant_name` + `username` + `password` for tokens. Same request/response
shape as `/auth/register`. Returns 401 on invalid credentials.

### `POST /auth/token/refresh`

**Body**: `{ "refresh_token": "eyJ..." }`
**Response**: `{ "access_token": "eyJ...", "token_type": "bearer" }`

Returns 401 if the refresh token is invalid, expired, or is actually an
access token (the `type` claim is checked).

### `POST /auth/device/code`

Start the device authorization flow for headless CLI login (used by
`codeanalyzer login`). No body required.

**Response**
```json
{
  "device_code": "opaque-long-string",
  "user_code": "ABCD-1234",
  "verification_uri": "/auth/device/verify",
  "expires_in": 300,
  "interval": 5
}
```

### `POST /auth/device/verify`

The human-in-the-loop approval step — called with the `user_code` shown by
the CLI plus real credentials.

**Body**
```json
{ "user_code": "ABCD-1234", "tenant_name": "acme", "username": "alice", "password": "hunter22" }
```

**Response**: `{ "status": "approved" }`. Returns 400 for an unknown/expired
`user_code`, 401 for invalid credentials.

### `POST /auth/device/token`

Poll for tokens once the device code has been approved.

**Body**: `{ "device_code": "opaque-long-string" }`

Returns the same token shape as `/auth/register` once approved. Before
approval, returns 400 with `{"detail": "authorization_pending"}`; after
expiry, 400 with `{"detail": "expired_token"}`.

---

## Repositories (Phase 1)

### `GET /api/v1/repositories`

List all scanned repositories.

**Query params**: `limit` (1–1000, default 100), `offset` (default 0)

### `GET /api/v1/repositories/{repository_id}`

Get a single repository by ID. Returns 404 if not found.

### `POST /api/v1/repositories/scan`

Trigger a file scan for a repository path.

**Body**
```json
{ "path": "/workspace", "branch": "main", "commit_hash": "" }
```

**Response**
```json
{
  "repository_id": "repo-abc123",
  "total_files": 42,
  "new_files": 38,
  "updated_files": 0,
  "skipped_unchanged": 4,
  "skipped_secret": 1,
  "skipped_binary": 2,
  "errors": 0
}
```

---

## Files (Phase 1)

### `GET /api/v1/files`

List file entities. Filter by `?repo=<repository_id>`.

**Query params**: `repo`, `limit`, `offset`

### `GET /api/v1/files/{file_id}`

Get a single file entity by ID. Returns 404 if not found.

---

## Entities (Phase 2)

Code structure entities extracted by the tree-sitter parsers.

**Entity types**: `class`, `function`, `method`, `variable`, `component`, `hook`,
`endpoint`, `interface`, `module`, `package`, `service`, `event`, `queue`,
`controller`, `serializer`, `schema`, `configuration`, `environment_variable`,
`test`, `model`, `table`, `column`, `migration`, `repository`, `branch`,
`commit`, `pull_request`, `directory`, `file`, `external_package`

### `GET /api/v1/entities`

List entities. Defaults to `type=function`.

**Query params**: `type` (entity type, required), `repo`, `file`, `limit`, `offset`

### `GET /api/v1/entities/{entity_type}/{entity_id}`

Get a single entity by type and ID. Returns 400 for invalid types, 404 if not found.

### `POST /api/v1/repositories/parse`

Trigger a parse run on a repository directory.

**Body**
```json
{ "path": "/workspace", "branch": "main", "commit_hash": "" }
```

**Response**
```json
{
  "repository_id": "repo-abc123",
  "files_parsed": 18,
  "files_skipped_unchanged": 24,
  "files_skipped_secret": 1,
  "files_skipped_unsupported": 3,
  "entities_upserted": 142,
  "relationships_upserted": 87,
  "errors": 0
}
```

---

## Relationships (Phase 2)

Structural edges between entities (CALLS, DEFINES, IMPORTS, EXTENDS, …).

### `GET /api/v1/relationships`

List relationship records.

**Query params**: `repo`, `type` (relationship type), `source` (source entity name),
`limit`, `offset`

**Response item**
```json
{
  "id": "rel-abc123",
  "repository_id": "repo-xyz",
  "source_entity": "mymodule.MyClass",
  "target_entity": "mymodule.MyClass.helper",
  "relationship_type": "DEFINES",
  "source_file": "src/mymodule.py",
  "confidence": 1.0
}
```

**Relationship types** (36 total): `DEFINES`, `CONTAINS`, `IMPORTS`, `CALLS`,
`EXTENDS`, `IMPLEMENTS`, `USES`, `REFERENCES`, `DEPENDS_ON`, `INHERITS`,
`OVERRIDES`, `RETURNS`, `ACCEPTS`, `RAISES`, `EMITS`, `HANDLES`,
`SUBSCRIBES_TO`, `PUBLISHES_TO`, `READS_FROM`, `WRITES_TO`, `CONNECTS_TO`,
`CONFIGURES`, `TESTS`, `MOCKS`, `DECORATES`, `WRAPS`, `EXPOSES`, `VALIDATES`,
`SERIALIZES`, `MIGRATES`, `SEEDS`, `INDEXES`, `CACHES`, `TRIGGERS`,
`AUTHORIZES`, `AUTHENTICATES`

---

## Graph (Phase 3)

### `GET /api/v1/graph/nodes`

List graph nodes.

**Query params**: `repo`, `type` (entity type), `limit` (1–1000), `offset`

**Response item**
```json
{
  "id": "clas-abc123def456",
  "entity_type": "class",
  "repository_id": "repo-xyz",
  "branch": "main",
  "confidence": 1.0,
  "properties": { "name": "UserService", "source_file": "src/services.py" }
}
```

### `GET /api/v1/graph/nodes/{node_id}`

Get a single node by ID. Returns 404 if not found.

### `GET /api/v1/graph/nodes/{node_id}/neighbours`

Get nodes directly connected to a node.

**Query params**: `relationship` (filter by type), `direction` (`in`|`out`|`both`,
default `both`), `limit` (1–200, default 50)

### `GET /api/v1/graph/paths`

Find the shortest path between two nodes using BFS.

**Query params**: `source` (required), `target` (required), `max_depth` (1–10,
default 5)

Returns 404 if no path exists within `max_depth`.

**Response**
```json
{
  "nodes": [ { "id": "...", "entity_type": "function", ... }, ... ],
  "edges": [ { "source_id": "...", "target_id": "...", "relationship": "CALLS", ... } ]
}
```

### `POST /api/v1/graph/build`

Trigger a full scan + parse + graph population pipeline.

**Body**
```json
{
  "path": "/workspace",
  "branch": "main",
  "commit_hash": "",
  "skip_scan": false,
  "skip_parse": false
}
```

**Response**
```json
{
  "repository_id": "repo-abc123",
  "files_scanned": 46,
  "files_parsed": 18,
  "nodes_upserted": 201,
  "edges_upserted": 312,
  "errors": 0
}
```

---

## Search (Phase 4)

### `GET /api/v1/search`

Semantic vector search over embedded code chunks using cosine similarity.

**Query params**

| Param            | Type   | Default | Description                              |
|------------------|--------|---------|------------------------------------------|
| `q`              | string | —       | Natural-language query (required)        |
| `repo`           | string | —       | Filter by repository_id (optional)       |
| `top_k`          | int    | 10      | Max results (1–50)                       |
| `score_threshold`| float  | 0.0     | Minimum cosine similarity (0.0–1.0)      |

**Response** — array of result objects

```json
[
  {
    "id": "chk-abc123",
    "score": 0.9142,
    "entity_id": "func-def456",
    "entity_type": "function",
    "file_path": "src/services.py",
    "start_line": 12,
    "end_line": 28,
    "repository_id": "repo-xyz"
  }
]
```

Source code text is never returned — only metadata.
Results are sorted by score descending.

---

## Chat (Phase 5)

### `POST /api/v1/chat`

Stream a RAG-augmented chat response as Server-Sent Events.

**Body**
```json
{
  "message": "What does the UserService class do?",
  "repository_id": "repo-abc123",
  "top_k": 8,
  "model": null,
  "max_tokens": 1024,
  "temperature": 0.2
}
```

**Response** — `text/event-stream`

Each SSE event is a JSON object:
```
data: {"type": "chunk", "text": "The UserService class ..."}
data: {"type": "chunk", "text": "handles user lifecycle ..."}
data: {"type": "done", "sources": [{"entity_type": "class", "file_path": "src/services.py", "start_line": 12, "end_line": 45, "score": 0.94}]}
```

Source code text is never returned. The `done` event always arrives last.

---

## PR Diff Review (Phase 5)

### `POST /api/v1/review/diff`

Analyse a unified diff and return a structured review.

**Body**
```json
{
  "diff": "--- a/src/auth.py\n+++ b/src/auth.py\n...",
  "repository_id": "repo-abc123",
  "model": null,
  "max_tokens": 1024
}
```

**Response**
```json
{
  "summary": "Improved authentication validation with proper credential checking.",
  "risk_areas": ["Password hashing not visible in diff — verify bcrypt is used."],
  "suggestions": ["Add rate limiting to the login endpoint."],
  "changed_entities": ["authenticate", "AuthService"],
  "model": "llama3.2",
  "usage": {"prompt_tokens": 312, "completion_tokens": 148}
}
```

Returns 400 if `diff` is empty.

---

## Jobs (Phase 8)

Move expensive operations (scan/parse/embed/build) off the request path.
Enqueued via `QueueProvider` — `InlineQueueProvider` locally (processed by
the same `api` process), `RedisQueueProvider` in cloud/hybrid mode
(processed by the separate `worker` container/process).

### `POST /api/v1/jobs?type=scan|parse|embed|build`

Enqueue a background job. Returns immediately.

**Body**
```json
{ "path": "/workspace", "branch": "main", "commit_hash": "", "skip_scan": false, "skip_parse": false }
```
(`skip_scan`/`skip_parse` are only used by `type=build`.)

**Response**
```json
{ "job_id": "b3f1...", "status": "queued" }
```

### `GET /api/v1/jobs/{job_id}`

Poll job status.

**Response**
```json
{
  "job_id": "b3f1...",
  "status": "complete",
  "result": { "repository_id": "repo-abc123", "total_files": 42, "...": "..." },
  "error": null
}
```

`status` is one of `queued` | `running` | `complete` | `failed`. `result` is
the handler's stats dict (same shape as the equivalent synchronous endpoint,
e.g. `POST /api/v1/repositories/scan`'s response for `type=scan`). Returns
404 if `job_id` is unknown.

### `GET /api/v1/jobs/{job_id}/events`

Stream job progress as Server-Sent Events until a terminal event arrives.

**Response** — `text/event-stream`
```
data: {"type": "started", "task_type": "scan"}
data: {"type": "done", "status": "complete", "task_type": "scan", "result": {...}}
```

A `{"type": "retry", ...}` event may appear instead of `done` if the task
failed and is being retried (up to `Task.max_retries`, default 3) before a
final `done` event arrives.

---

## Export (Phase 9)

### `GET /api/v1/export`

Export a repository's graph as Graphviz DOT/PNG/SVG or Mermaid markdown.
Requires a graph already built for the repository (`POST /api/v1/graph/build`
or `codeanalyzer graph build`). Returns 404 if no nodes exist for `repo`.

**Query params**

| Param     | Type   | Default | Description                                    |
|-----------|--------|---------|-------------------------------------------------|
| `repo`    | string | —       | Repository ID (required)                        |
| `format`  | string | `dot`   | `dot` \| `mermaid` \| `png` \| `svg`             |
| `diagram` | string | `graph` | `graph` \| `class` \| `er` — Mermaid only, ignored for `dot`/`png`/`svg` |

**Response** — content type varies by `format`:
- `dot` → `text/vnd.graphviz` (DOT source text)
- `mermaid` → `text/plain` (Mermaid markdown block)
- `png` → `image/png`
- `svg` → `image/svg+xml`

`png`/`svg` require the system `dot` binary (present in the `api` Docker
image); returns 503 if it's unavailable.

---

## Observability (Phase 10)

### `GET /metrics`

Prometheus-format request count and latency histograms. Unauthenticated,
like `/health` — Prometheus scrapers don't carry app tokens, and only
counts/latencies/route-labels are exposed, never request bodies or
source-code content. Routes are labeled by their path *template*
(`/api/v1/jobs/{job_id}`), not the raw path, so per-ID traffic doesn't
create unbounded label cardinality.

**Response** — `text/plain; version=0.0.4` (standard Prometheus exposition format)
```
codeanalyzer_http_requests_total{method="GET",path="/health",status_code="200"} 42.0
codeanalyzer_http_request_duration_seconds_bucket{method="GET",path="/api/v1/search",le="0.5"} 38.0
```

A starter Grafana dashboard is at `docker/grafana-dashboard.json` (request
rate, error rate, p50/p95/p99 latency by route, and search/chat p95
stat panels matching this project's own load-test targets).

---

## Rate limiting and request limits (Phase 10)

Every `/api/v1/*` and `/auth/*` route is rate-limited per client
(`RATE_LIMIT_DEFAULT`, default `120/minute`); `/auth/login` and
`/auth/register` carry a stricter `RATE_LIMIT_AUTH` (default `10/minute`).
Exceeding it returns `429`.

Request bodies over `MAX_REQUEST_BODY_BYTES` (default 10 MiB) are rejected
with `413` before being read. Handlers that exceed `REQUEST_TIMEOUT_SECONDS`
(default 60s) return `504` — except `/api/v1/chat` and any route ending in
`/events` (SSE), which are long-lived by design and exempt.
