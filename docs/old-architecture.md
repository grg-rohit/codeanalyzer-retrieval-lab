# CodeAnalyzer — Architecture

> Last updated after: **Phase 10**

## Overview

CodeAnalyzer is an **offline-first hybrid code intelligence platform**. It scans
local repositories, extracts structural entities from source files using tree-sitter,
stores them in a graph store and a metadata store, and exposes them through a REST
API and a CLI. A hosted LLM (OpenRouter) and a local LLM (Ollama) are used for
RAG-powered code Q&A and PR diff review.

The platform runs entirely inside Docker containers. Version pins live in
`docker-compose.yml` and individual `Dockerfile` files — no host-level language
runtimes are required beyond Docker itself.

---

## High-level component diagram

```
┌─────────────────────────────────────────────────────────────────────┐
│  Developer machine / CI                                              │
│                                                                      │
│  ┌──────────────┐   ┌──────────────────────────────────────────┐   │
│  │  CLI         │   │  Next.js frontend (port 3000)            │   │
│  │  codeanalyzer│   │  /graph  /chat  /repos  /search          │   │
│  └──────┬───────┘   └───────────────────┬────────────────────-─┘   │
│         │                               │ HTTP / SSE                │
│         │           ┌───────────────────▼──────────────────────┐   │
│         └──────────►│  FastAPI backend  (port 8000)             │   │
│                     │  /health  /api/v1                         │   │
│                     └─────┬──────┬─────────┬───────────────────┘   │
│                           │      │         │                        │
│              ┌────────────▼──┐ ┌─▼────┐ ┌─▼──────────────────┐   │
│              │ SQLite / PG   │ │Qdrant│ │ SQLite / Neo4j      │   │
│              │ MetadataStore │ │Vector│ │ GraphStore          │   │
│              └───────────────┘ └──────┘ └────────────────────-┘   │
│                     │                         │                     │
│              ┌──────▼───────┐         ┌───────▼──────────────┐    │
│              │ Redis queue  │         │ Ollama (local LLM)   │    │
│              │ Worker       │         │ OpenRouter (hosted)   │    │
│              └──────────────┘         └──────────────────────-┘   │
└─────────────────────────────────────────────────────────────────────┘
```

---

## Repository layout

```
DatabaseAnalyzer/
├── docker-compose.yml          # All services, pinned image tags
├── docker/
│   └── nginx.conf              # Reverse proxy config
├── Makefile                    # Developer shortcuts (up/down/test/lint…)
├── .env.example                # All environment variables documented
├── .github/workflows/ci.yml    # GitHub Actions CI pipeline
├── docs/                       # ← this directory
│   ├── architecture.md
│   ├── api.md
│   └── getting-started.md
└── packages/
    ├── backend/                # Python 3.12 FastAPI application
    │   ├── Dockerfile
    │   ├── pyproject.toml
    │   ├── alembic/            # Database migrations
    │   └── src/codeanalyzer/
    │       ├── api/v1/         # REST route handlers (protected by auth)
    │       ├── api/auth.py     # /auth/* — unprotected, issues tokens
    │       ├── auth/           # JWT, password hashing, device flow, tenant middleware
    │       ├── queue/          # InlineQueueProvider, RedisQueueProvider
    │       ├── sync/           # AES-256-GCM encrypted cloud sync (push/pull)
    │       ├── middleware/     # Rate limiting, request size/timeout limits
    │       ├── metrics.py      # Prometheus /metrics
    │       ├── db/             # SQLAlchemy models + session
    │       ├── graph/          # Graph store implementations
    │       ├── metadata/       # MetadataStore implementations
    │       ├── parsers/        # Tree-sitter language parsers (Python, TS, JS, Java, Go, Ruby)
    │       ├── export/         # Graphviz (DOT/PNG/SVG) + Mermaid markdown export
    │       ├── providers/      # Abstract base classes (ABCs)
    │       ├── scanner/        # File scanner + secret detection
    │       ├── config.py       # Pydantic settings
    │       ├── health.py       # /health endpoint provider
    │       ├── main.py         # FastAPI app factory
    │       └── worker.py       # Background worker entry point
    ├── cli/                    # Typer CLI (codeanalyzer command)
    └── frontend/               # Next.js 14 App Router UI
```

---

## Service inventory (docker-compose.yml)

| Service    | Image                    | Port(s)        | Purpose                           |
|------------|--------------------------|----------------|-----------------------------------|
| api        | python:3.12-slim (built) | 8000           | FastAPI REST + SSE                |
| worker     | python:3.12-slim (built) | —              | Background task processor         |
| frontend   | node:20-alpine (built)   | 3000           | Next.js dashboard                 |
| nginx      | nginx:1.27-alpine        | 80             | Reverse proxy (api + frontend)    |
| postgres   | postgres:16-alpine       | 5432           | Cloud/hybrid metadata store       |
| neo4j      | neo4j:5.19-community     | 7474, 7687     | Full graph database               |
| qdrant     | qdrant/qdrant:v1.9.4     | 6333, 6334     | Vector store for embeddings       |
| redis      | redis:7.2-alpine         | 6379           | Task queue + pub/sub              |
| ollama     | ollama/ollama:0.3.6      | 11434          | Local LLM inference               |

---

## Provider abstraction layer

Every capability is expressed as an abstract base class in
`src/codeanalyzer/providers/`. Concrete implementations are swapped at startup
via `RUNTIME_MODE`.

| Provider ABC          | Local implementation      | Cloud/hosted implementation  |
|-----------------------|---------------------------|------------------------------|
| `MetadataStore`       | `SQLiteMetadataStore`     | `PostgresMetadataStore` ✅   |
| `GraphStore`          | `SQLiteGraphStore`        | `Neo4jGraphStore`            |
| `VectorStore`         | `QdrantVectorStore` (Ph4) | same                         |
| `EmbeddingProvider`   | `LocalEmbedder` (Ph4)     | `OpenRouterEmbedder` (Ph4)   |
| `LLMProvider`         | `OllamaProvider` (Ph5)    | `OpenRouterProvider` (Ph5)   |
| `QueueProvider`       | `InlineQueueProvider`     | `RedisQueueProvider` ✅      |
| `FileStorageProvider` | `LocalFileStorageProvider`| `S3FileStorageProvider` (Ph10)|
| `RuntimeHealthProvider`| `DefaultHealthProvider`  | same                         |

`(PhN)` = implemented in Phase N.

### RUNTIME_MODE values

| Value    | MetadataStore | GraphStore  | LLM       | Queue   |
|----------|---------------|-------------|-----------|---------|
| `local`  | SQLite        | SQLite      | Ollama    | Inline  |
| `cloud`  | PostgreSQL    | Neo4j       | OpenRouter| Redis   |
| `hybrid` | PostgreSQL    | Neo4j/SQLite| Both      | Redis   |
| `auto`   | SQLite        | best available | best available | Inline |

---

## Data flow — graph build

```
repo directory
      │
      ▼
  file_scanner.scan_repository()
      │  hashes files, skips secrets, upserts FileModel rows
      ▼
  parse_service.parse_repository()
      │  tree-sitter → ParsedEntity + Relationship objects
      │  upserts entity rows (class/function/method/…)
      │  upserts RelationshipModel rows
      ▼
  build_service.build_graph()
      │  reads all entity rows from MetadataStore
      │  converts → GraphNode objects → GraphStore.upsert_node()
      │  reads RelationshipModel rows
      │  converts → GraphEdge objects → GraphStore.upsert_edge()
      ▼
  graph_nodes + graph_edges (SQLite or Neo4j)
```

---

## API surface (implemented so far)

| Method | Path                                | Phase | Description                     |
|--------|-------------------------------------|-------|---------------------------------|
| GET    | /health                             | 0     | Platform health + service probes|
| GET    | /api/v1/status                      | 0     | API liveness                    |
| GET    | /api/v1/repositories                | 1     | List scanned repositories       |
| GET    | /api/v1/repositories/{id}           | 1     | Get single repository           |
| POST   | /api/v1/repositories/scan           | 1     | Trigger file scan               |
| GET    | /api/v1/files                       | 1     | List files (filter by repo)     |
| GET    | /api/v1/files/{id}                  | 1     | Get single file                 |
| GET    | /api/v1/entities                    | 2     | List parsed entities            |
| GET    | /api/v1/entities/{type}/{id}        | 2     | Get single entity               |
| POST   | /api/v1/repositories/parse          | 2     | Trigger parse run               |
| GET    | /api/v1/relationships               | 2     | List structural relationships   |
| GET    | /api/v1/graph/nodes                 | 3     | List graph nodes                |
| GET    | /api/v1/graph/nodes/{id}            | 3     | Get single graph node           |
| GET    | /api/v1/graph/nodes/{id}/neighbours | 3     | Get neighbour nodes             |
| GET    | /api/v1/graph/paths                 | 3     | Shortest path between two nodes |
| POST   | /api/v1/graph/build                 | 3     | Trigger full scan+parse+build   |
| GET    | /api/v1/search                      | 4     | Semantic vector search          |
| POST   | /api/v1/chat                        | 5     | Streaming RAG chat (SSE)        |
| POST   | /api/v1/review/diff                 | 5     | Structured PR diff review       |
| POST   | /auth/register                      | 7     | Create tenant + user, returns tokens |
| POST   | /auth/login                         | 7     | Exchange credentials for tokens |
| POST   | /auth/token/refresh                 | 7     | Exchange refresh token for a new access token |
| POST   | /auth/device/code                   | 7     | Start device authorization flow |
| POST   | /auth/device/verify                 | 7     | Approve a pending device code   |
| POST   | /auth/device/token                  | 7     | Poll for tokens once approved   |
| POST   | /api/v1/jobs                        | 8     | Enqueue a scan/parse/embed/build job |
| GET    | /api/v1/jobs/{id}                   | 8     | Poll job status                 |
| GET    | /api/v1/jobs/{id}/events             | 8     | SSE job progress stream         |
| GET    | /api/v1/export                      | 9     | Graph export (DOT/PNG/SVG/Mermaid) |
| GET    | /metrics                            | 10    | Prometheus metrics (unauthenticated) |

Every `/api/v1/*` route requires a Bearer access token when `RUNTIME_MODE` is
`cloud` or `hybrid` (see [Security properties](#security-properties)); it is
open in `local`/`auto` mode. `/health` and every `/auth/*` route never
require a token.

Full interactive docs at `http://localhost:8000/api/docs` when the stack is running.

---

## CLI commands (implemented so far)

```
codeanalyzer version            Print version and runtime mode
codeanalyzer health             Query /health and display service table
codeanalyzer scan <path>        Scan a repository (Phase 1)
codeanalyzer parse <path>       Parse source files (Phase 2)
codeanalyzer graph build <path> Full scan + parse + graph build (Phase 3)
codeanalyzer embed <path>       Embed source files into Qdrant (Phase 4)
codeanalyzer chat               Interactive RAG Q&A (streaming, Phase 5)
codeanalyzer review --diff <f>  Structured PR diff review (Phase 5)
codeanalyzer login              Device-flow login; stores tokens in OS keyring (Phase 7)
codeanalyzer logout             Remove stored credentials from OS keyring (Phase 7)
codeanalyzer sync <path>        Push/pull an encrypted graph delta (Phase 8)
codeanalyzer export <path>      Export graph as DOT/PNG/SVG/Mermaid (Phase 9)
```

---

## Security properties

- **Secret detection** — 15 regex patterns + filename matching. Secret files are
  never stored as entities and never transmitted. Matched content is flagged with
  pattern names only (values never logged).
- **No source code in logs** — `log_source_code=False` enforced in config; all
  log statements are structured JSON with no file content.
- **Parameterized queries** — all SQL (SQLAlchemy bound params) and Cypher
  (Neo4j driver params) use parameterized statements. No string interpolation of
  user data.
- **Upload policy** — defaults to `none`; source code is never sent to any remote
  service unless `UPLOAD_POLICY=approved-source` is explicitly set.
- **Non-root containers** — production Docker images run as uid 1001.
- **Tenant isolation (cloud/hybrid mode)** — every request resolves a tenant
  from a JWT; every `MetadataStore` read/write is filtered by `tenant_id`.
  On PostgreSQL this is defense-in-depth: Row-Level Security policies
  (migration `0003_tenant_and_users`) enforce isolation at the database
  layer even if application code forgets to filter.
- **Passwords** — hashed with bcrypt before storage; plaintext is never
  logged or persisted. Access tokens expire after `ACCESS_TOKEN_EXPIRE_MINUTES`
  (default 60); refresh tokens after `REFRESH_TOKEN_EXPIRE_DAYS` (default 30).
- **Rate limiting** — every route is limited (`RATE_LIMIT_DEFAULT`, default
  `120/minute` per client); `/auth/login` and `/auth/register` carry a
  stricter `RATE_LIMIT_AUTH` limit (default `10/minute`) against brute force.
- **Request size and timeout limits** — bodies over `MAX_REQUEST_BODY_BYTES`
  (default 10 MiB) are rejected with 413 before being read; handlers that
  exceed `REQUEST_TIMEOUT_SECONDS` (default 60s) return 504 instead of
  tying up a worker indefinitely. SSE routes (`/chat`, `/events`) are
  exempt from the timeout.
- **Secrets never committed** — `detect-secrets` runs as a pre-commit hook
  against this repository's own history (`.pre-commit-config.yaml` +
  `.secrets.baseline`), independent of `scanner/secrets.py`, which protects
  *scanned target* repositories, not this one.
- **Docker secrets in production** — `docker-compose.prod.yml` injects
  `SECRET_KEY`, `POSTGRES_PASSWORD`, `NEO4J_PASSWORD`, and
  `OPENROUTER_API_KEY` via `<FIELD>_FILE` env vars pointing at Docker
  secrets mounts, resolved in `config.py` before `Settings()` is
  constructed, rather than as plaintext env vars.

---

## Phase completion status

| Phase | Title                                  | Status      |
|-------|----------------------------------------|-------------|
| 0     | Monorepo skeleton + Docker Compose     | ✅ Complete |
| 1     | SQLite metadata store + file scanner   | ✅ Complete |
| 2     | Tree-sitter parsing + relationships    | ✅ Complete |
| 3     | Graph store + RUNTIME_MODE switching   | ✅ Complete |
| 4     | Vector store + embeddings              | ✅ Complete |
| 5     | LLM + RAG pipeline + PR review         | ✅ Complete |
| 6     | Frontend graph + chat UI               | ✅ Complete |
| 7     | PostgreSQL + JWT auth + multi-tenancy  | ✅ Complete |
| 8     | Redis worker queue + cloud sync        | ✅ Complete |
| 9     | Extra language parsers + exports       | ✅ Complete |
| 10    | Hardening + docs + production images   | ✅ Complete |
