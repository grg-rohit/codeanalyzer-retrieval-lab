# Getting Started

> Covers the current state through **Phase 10**.

## Prerequisites

- **Docker Desktop** (Windows/macOS) or **Docker Engine + Compose plugin** (Linux)
- **Git**
- 8 GB RAM recommended (Neo4j + Qdrant + Ollama are memory-hungry)
- No Python, Node.js, or database installations required on the host

---

## 1. Clone and configure

```bash
git clone <repo-url> DatabaseAnalyzer
cd DatabaseAnalyzer
make env         # copies .env.example → .env
```

Open `.env` and set at least:

```env
SECRET_KEY=<a-long-random-string-at-least-32-chars>
POSTGRES_PASSWORD=<choose-a-password>
NEO4J_AUTH=neo4j/<choose-a-password>
NEO4J_PASSWORD=<same-password>
```

Leave everything else at its default for local development.

---

## 2. Start the stack

```bash
make up          # docker compose up --build --wait
```

This builds the backend and frontend images, starts all nine services, and waits
until every health check passes. First run downloads ~4 GB of images.

Verify the stack is healthy:

```bash
make health      # curl http://localhost:8000/health | python -m json.tool
```

Expected output:

```json
{
  "status": "ok",
  "mode": "auto",
  "version": "0.1.0",
  "services": [...]
}
```

The interactive API docs are available at http://localhost:8000/api/docs.

---

## 3. Scan a repository

Mount your repository as a bind volume, or use an absolute host path:

```bash
# Via CLI (runs inside the api container)
docker compose exec api codeanalyzer scan /workspace

# Via REST
curl -s -X POST http://localhost:8000/api/v1/repositories/scan \
  -H "Content-Type: application/json" \
  -d '{"path": "/workspace", "branch": "main"}' | python -m json.tool
```

The `SCAN_PATH` env var in `.env` sets the default path the container mounts.
To scan your own project, add a bind mount in `docker-compose.yml`:

```yaml
services:
  api:
    volumes:
      - /path/to/your/project:/workspace:ro
```

---

## 4. Parse source files

```bash
docker compose exec api codeanalyzer parse /workspace
```

This extracts classes, functions, methods, variables, imports and their
relationships from Python, TypeScript/TSX, JavaScript/JSX, Java, Go, and
Ruby files using tree-sitter.

---

## 5. Build the graph

```bash
docker compose exec api codeanalyzer graph build /workspace
```

This runs scan → parse → graph population in one shot. Afterwards you can
query the graph:

```bash
# List nodes
curl "http://localhost:8000/api/v1/graph/nodes?repo=<repo-id>&type=class"

# Find path between two nodes
curl "http://localhost:8000/api/v1/graph/paths?source=<id>&target=<id>"
```

---

## 6. Embed and search

```bash
docker compose exec api codeanalyzer embed /workspace
```

This chunks all source files, embeds them with the local `all-MiniLM-L6-v2`
model, and upserts vectors into Qdrant. Source code text is never stored —
only metadata (file path, line numbers, entity type).

Search semantically:

```bash
curl "http://localhost:8000/api/v1/search?q=database+connection+pool&top_k=5"
```

---

## 7. Chat with your codebase

First make sure you've run `embed` so Ollama has context to work with:

```bash
# Interactive Q&A (streams from local Ollama)
docker compose exec api codeanalyzer chat

# Or via REST (streaming SSE)
curl -s -N -X POST http://localhost:8000/api/v1/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "What does the UserService class do?", "top_k": 8}'
```

---

## 8. Review a pull request diff

```bash
# Via CLI
docker compose exec api codeanalyzer review --diff /workspace/my.diff

# Via REST
curl -s -X POST http://localhost:8000/api/v1/review/diff \
  -H "Content-Type: application/json" \
  -d "{\"diff\": \"$(cat my.diff | sed 's/"/\\"/g' | tr -d '\n')\"}"
```

The review returns `summary`, `risk_areas`, `suggestions`, and `changed_entities`.
Source code is never transmitted to any external service unless `OPENROUTER_API_KEY` is set
and `RUNTIME_MODE=cloud`.

---

## 9. Multi-tenant auth (cloud mode only)

Every step above works with no login at all, because the default
`RUNTIME_MODE=auto` treats every request as a single implicit `local`
tenant. Auth only kicks in when `RUNTIME_MODE=cloud` or `hybrid` — set that
in `.env` to use PostgreSQL-backed multi-tenancy:

```bash
# Register a tenant + user (once)
curl -s -X POST http://localhost:8000/auth/register \
  -H "Content-Type: application/json" \
  -d '{"tenant_name": "acme", "username": "alice", "password": "<choose-a-password>"}'
```

The response includes an `access_token` — pass it on every `/api/v1/*`
request from here on:

```bash
curl -s http://localhost:8000/api/v1/repositories \
  -H "Authorization: Bearer <access_token>"
```

Or use the CLI, which runs the device-authorization flow and stores tokens
in your OS keyring:

```bash
codeanalyzer login --tenant acme --username alice
```

Requests without a valid token return `401`. `/health` and every `/auth/*`
route never require one. See [docs/api.md](api.md#auth-phase-7) for the
full register / login / refresh / device-flow endpoint reference.

---

## 10. Background jobs and cloud sync

Scan/parse/embed/build can run as background jobs instead of blocking the
request — useful for large repositories. Locally this runs in the same `api`
process (`InlineQueueProvider`); in `cloud`/`hybrid` mode with `REDIS_URL`
set, a separate `worker` container picks up the job instead.

```bash
# Enqueue a scan job
curl -s -X POST "http://localhost:8000/api/v1/jobs?type=scan" \
  -H "Content-Type: application/json" \
  -d '{"path": "/workspace", "branch": "main"}'
# -> {"job_id": "...", "status": "queued"}

# Poll status
curl -s http://localhost:8000/api/v1/jobs/<job_id>

# Or watch progress live via SSE
curl -s -N http://localhost:8000/api/v1/jobs/<job_id>/events
```

To sync a repository's graph to a remote cloud endpoint, set
`CLOUD_SYNC_URL` in `.env` (empty by default — sync is disabled), then:

```bash
codeanalyzer sync /workspace --direction push   # or pull, or both
```

The payload is encrypted with AES-256-GCM before it leaves the machine.
Pulling applies the remote delta with last-write-wins conflict resolution;
any conflicts are logged to a local JSONL file next to the SQLite database
(`<sqlite dir>/sync_conflicts.jsonl`).

---

## 11. Run the test suite

```bash
make test         # runs pytest inside the api container
make lint         # ruff lint check
make typecheck    # mypy strict check
make check        # all three in sequence
```

---

## 12. Export the graph

```bash
# Graphviz DOT, PNG, or SVG
docker compose exec api codeanalyzer export /workspace --format png --out /tmp/graph.png

# Mermaid markdown (flowchart, class diagram, or ER diagram)
docker compose exec api codeanalyzer export /workspace --format mermaid --diagram class --out /tmp/classes.md

# Or via REST
curl "http://localhost:8000/api/v1/export?repo=<repo-id>&format=mermaid&diagram=graph"
```

PNG/SVG rendering needs the `dot` binary, which is already installed in the
`api` Docker image — no extra setup required.

---

## 13. Production deployment

For a production-like deployment (non-root images, resource limits, restart
policies, secrets instead of plaintext env vars — see
[docker-compose.prod.yml](../docker-compose.prod.yml)):

```bash
# Create the secret files it reads (see secrets/README.md for details)
mkdir -p secrets
openssl rand -hex 32 > secrets/secret_key.txt
openssl rand -base64 24 > secrets/postgres_password.txt
openssl rand -base64 24 > secrets/neo4j_password.txt
echo -n "" > secrets/openrouter_api_key.txt

docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
```

Check `/metrics` (Prometheus format, unauthenticated like `/health`) once
it's up:

```bash
curl http://localhost:8000/metrics
```

A starter Grafana dashboard is at `docker/grafana-dashboard.json` — import
it into a Grafana instance pointed at a Prometheus scraping `/metrics`.

Every route is rate-limited by default (120/minute; 10/minute on
`/auth/login` and `/auth/register`) and request bodies over 10 MiB are
rejected — see `RATE_LIMIT_DEFAULT`, `RATE_LIMIT_AUTH`, and
`MAX_REQUEST_BODY_BYTES` in `.env.example` to tune them.

---

## 14. Stop the stack

```bash
make down         # stops containers, keeps volumes
make down-volumes # stops containers AND deletes all data volumes (destructive)
```

---

## Common environment variables

| Variable          | Default       | Description                                 |
|-------------------|---------------|---------------------------------------------|
| `RUNTIME_MODE`    | `auto`        | `local`, `cloud`, `hybrid`, or `auto`       |
| `SECRET_KEY`      | (required)    | JWT signing key, min 32 chars               |
| `SQLITE_PATH`     | `/data/sqlite/codeanalyzer.db` | SQLite metadata DB path    |
| `SCAN_PATH`       | `/workspace`  | Default path scanned by CLI commands        |
| `OLLAMA_MODEL`    | `llama3.2`    | Local LLM model name                        |
| `OPENROUTER_API_KEY` | (empty)   | Set to enable hosted LLM; leave empty for local-only |
| `UPLOAD_POLICY`   | `none`        | `none` — no source code ever leaves the machine |
| `CLOUD_SYNC_URL`  | (empty)       | Set to enable `codeanalyzer sync`; empty disables it |
| `LOG_LEVEL`       | `INFO`        | Structured JSON log level                   |

Full reference: `.env.example`
