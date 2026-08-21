# CodeAnalyzer — Architecture

> Status: **design target** — nothing below is built yet except Graphify and Ollama
> themselves, which already run standalone on this machine. The previous
> Docker/FastAPI/Postgres/Neo4j platform is retired; see
> [old-architecture.md](old-architecture.md) for what it was and why it was
> replaced.

## Overview

CodeAnalyzer is now a **native desktop app** that lets you point at a local
repository, see it as an explorable knowledge graph, and ask questions about
it — with no server infrastructure to run or maintain.

Two things it delegates to rather than reimplements:

- **[Graphify](https://github.com/Graphify-Labs/graphify)** does the actual
  codebase understanding: local tree-sitter AST parsing across ~40 languages,
  cross-file relationship resolution, community detection, and an interactive
  HTML graph — all as a plain CLI the desktop app shells out to.
- **[Ollama](https://ollama.com)**, already installed natively on this
  machine, serves local LLM inference over a plain HTTP API.

Neither needs Docker. Docker is only relevant again if a future need brings
back something that genuinely benefits from containerization (a shared
multi-user service, for instance) — not for anything in this design.

---

## Why the rewrite

The original platform (Postgres, Neo4j, Qdrant, Redis, FastAPI, Next.js, all
in Docker) hit the same wall repeatedly: **file access**. A process inside a
container can only see host paths mounted in at container start, so
"scan any repo the user points at" never worked cleanly — it needed either
per-repo bind mounts (manual, not dynamic) or a broad-root mount (a real
security/scope tradeoff). Every workaround made things worse before they got
better.

Separately, once a native CLI *was* built to work around that, it surfaced a
second, unrelated problem: the platform's own graph-build pipeline stored
relationship endpoints by parser-provided name (`"os"`, `"config.Settings"`)
but keyed graph nodes by a hashed id — so every relationship ever built, in
every backend (SQLite or Neo4j), was silently dangling. Fixed in
`build_service.py`, but it's the kind of bug that erodes confidence in
maintaining a bespoke graph pipeline at all.

Graphify solves the same problem — turn a codebase into a browsable,
queryable graph — without either issue: it runs as a normal native process
(full filesystem access, no mounts), resolves relationships correctly out of
the box, and auto-clusters graphs too large to render node-by-node (the
custom pipeline's Mermaid export just failed past a few hundred nodes;
Graphify aggregated a 5,247-node graph into 329 communities and rendered it
in one file). Rebuilding and re-hardening that pipeline was not worth it next
to a tool that already does it better.

---

## Component diagram

```
┌───────────────────────────────────────────────────────────────────────┐
│  Local machine — no containers, no server processes to manage          │
│                                                                        │
│   ┌───────────────────────────────────────────────────────────────┐   │
│   │  Desktop app (.NET)                                            │   │
│   │                                                                │   │
│   │   folder picker ──► shells out to `graphify extract` /        │   │
│   │                      `graphify cluster-only`                  │   │
│   │                                                                │   │
│   │   WebView2 pane  ──► renders graphify-out/graph.html directly │   │
│   │                                                                │   │
│   │   chat panel     ──► reads graphify-out/graph.json for        │   │
│   │                      context (or shells `graphify query`),    │   │
│   │                      then calls Ollama for the answer         │   │
│   └───────────────────────┬───────────────────────┬───────────────┘   │
│                            │                       │                   │
│                  subprocess│                       │ HTTP              │
│                            ▼                       ▼                   │
│                  ┌──────────────────┐   ┌───────────────────────┐    │
│                  │  graphify (CLI)   │   │  Ollama (native)      │    │
│                  │  native process,  │   │  localhost:11434       │    │
│                  │  full file access │   │  local LLM inference   │    │
│                  └──────────────────┘   └───────────────────────┘    │
└───────────────────────────────────────────────────────────────────────┘
```

---

## Data flow

```
user picks a folder in the desktop app
      │
      ▼
graphify extract <path> --code-only     (or with docs/PDFs if wanted)
      │  local tree-sitter AST parsing, cross-file resolution
      │  writes graphify-out/graph.json
      ▼
graphify cluster-only <path>
      │  community detection (Leiden), aggregates large graphs
      │  writes graphify-out/graph.html + GRAPH_REPORT.md
      ▼
desktop app loads graph.html into WebView2 — done, no server round-trip
      │
      │  user types a question in the chat panel
      ▼
app pulls relevant nodes/context from graph.json
(directly, or via `graphify query "<question>"`)
      │
      ▼
app sends {question, retrieved context} to Ollama's /api/chat
      │
      ▼
streamed answer shown in the chat panel
```

---

## Desktop app responsibilities

- Native folder picker (no typed paths, no container mount problem)
- Shell out to `graphify extract` / `graphify cluster-only`, stream their
  progress output into the UI
- Embed `graphify-out/graph.html` in a WebView2 control
- A chat panel that retrieves context from `graphify-out/graph.json` and
  calls Ollama's HTTP API (`POST /api/chat`, streaming) for answers
- Packaged as a single self-contained `.exe`
  (`dotnet publish -r win-x64 --self-contained`) — no separate runtime
  install required

Framework choice: .NET (WPF or WinForms — either is sufficient at this
scope), chosen over Java specifically for WebView2's tight native
integration, which is most of the value here (rendering Graphify's HTML
output directly instead of rebuilding a graph visualization).

---

## What's not part of this design

Retired along with the old platform — not reused, not planned to come back
unless a concrete need reappears:

- FastAPI backend, REST API surface, SSE streaming
- Next.js frontend
- Postgres, Neo4j, Qdrant, Redis
- Multi-tenant JWT auth, device-flow login, Row-Level Security
- AES-256-GCM cloud sync
- The custom tree-sitter parsers, metadata store, and graph-build pipeline
  under `packages/backend/src/codeanalyzer/` (scanner, parsers, graph,
  metadata, providers) and the `codeanalyzer` CLI/`packages/cli`
- `docker-compose.yml` and everything it orchestrates

These still exist on disk and still work (as of the last session, including
the dangling-edge fix) — they're just no longer the direction. See
[old-architecture.md](old-architecture.md) for what they did.

---

## Open questions

- Exact desktop UI framework: plain WPF vs. a lighter WinForms shell —
  not yet decided, doesn't block starting.
- Whether Graphify's `neo4j`/`falkordb` push extras are ever worth enabling
  (probably not — the point of this redesign is to not run a graph database).
- Whether to keep Qdrant around for anything now that Graphify's own graph
  traversal covers most of what vector search was for — leaning no.
- Community labeling currently falls back to placeholder names
  (`Community 1`, `Community 2`, …) because it defaults to an OpenAI backend
  that isn't configured. Worth pointing it at the native Ollama instance
  instead (`graphify cluster-only . --backend ollama`) so labeling works
  fully offline too.
