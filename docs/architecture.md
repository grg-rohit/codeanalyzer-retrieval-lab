# CodeAnalyzer — Architecture

> Status: **implemented architecture with active refinements**. The desktop app, Graphify orchestration, SQLite persistence, repository chat, source-text FTS retrieval, and LLM provider abstraction are built. This document remains the source of truth for current structure plus explicitly marked future work.
>
> The previous Docker/FastAPI/Postgres/Neo4j platform is retired. See [old-architecture.md](old-architecture.md) for what it was and why it was replaced.
>
> The companion implementation sequence is documented in [phases.md](phases.md).

---

## Overview

CodeAnalyzer is a **native, local-first desktop application** for Windows, macOS, and Linux.

It lets a user:

* point at a local repository or supported database/schema source
* build and explore a knowledge graph of that source
* ask repository-aware questions through a local or hosted LLM
* keep multiple persistent chat sessions per repository
* reopen previously indexed repositories instantly after switching chats, restarting the app, or rebooting the machine
* work without running Postgres, Neo4j, Qdrant, Redis, Docker, or an application server

The application is intentionally divided into four responsibilities:

```text
CodeAnalyzer Desktop
    │
    ├── source selection + application state
    ├── Graphify orchestration + artifact caching
    ├── graph/context retrieval
    └── persistent LLM chat
```

Three external/persistence components support those responsibilities.

### Graphify

[Graphify](https://github.com/Graphify-Labs/graphify) performs the actual codebase understanding:

* local tree-sitter AST parsing
* cross-file relationship resolution
* graph generation
* community detection
* graph querying
* interactive HTML visualization

CodeAnalyzer does **not** reimplement this graph pipeline.

The desktop app invokes Graphify as a normal native subprocess and caches the resulting artifacts.

### Ollama and hosted LLM providers

[Ollama](https://ollama.com) provides local LLM inference over its HTTP API.

The application supports:

* OpenRouter
* Grok / xAI direct
* Google Gemini

Provider-specific behavior is hidden behind a common application abstraction.

### SQLite

SQLite is CodeAnalyzer's local application database.

It stores:

* known repositories
* repository index/snapshot metadata
* chat sessions
* chat messages
* retrieval metadata
* application settings
* optional full-text indexes

SQLite does **not** replace Graphify's graph files.

Graphify artifacts remain ordinary files on disk.

---

## Design goals

The architecture is built around these constraints.

### Native filesystem access

The application must be able to analyze any folder the user selects without preconfigured mounts, container volumes, or server-side filesystem restrictions.

### Instant reopening

Previously indexed repositories must not require another Graphify run merely because:

* the app restarted
* the laptop rebooted
* the user switched repositories
* the user switched chat sessions

### Zero application-server infrastructure

The normal desktop product should not require:

* Docker
* Postgres
* Neo4j
* Qdrant
* Redis
* FastAPI
* another locally running CodeAnalyzer service

Graphify and Ollama remain independent native tools rather than infrastructure owned by CodeAnalyzer.

### Persistent local conversations

Chats belong to repositories and survive application restarts.

Old conversations must remain readable even if the underlying repository is later modified and re-indexed.

### Offline-first operation

With Graphify and Ollama installed, the core application must be usable completely offline.

Hosted LLM providers are optional.

### No unnecessary vector database

Graph structure and lexical search should be used first.

An embedding index is added only if retrieval evaluation demonstrates that semantic search materially improves real queries.

---

## Why the rewrite

The original platform used:

* Postgres
* Neo4j
* Qdrant
* Redis
* FastAPI
* Next.js
* Docker

That architecture repeatedly ran into a fundamental problem: **host filesystem access**.

A process inside a container only sees host paths explicitly mounted into that container.

For a tool whose primary interaction is:

> "Select any repository on this computer and analyze it."

that produces an awkward mismatch.

Supporting arbitrary folders required either:

* creating bind mounts for every repository
* restarting/reconfiguring containers as repositories changed
* mounting an excessively broad host directory into the container

None of those are appropriate for a normal desktop file-selection experience.

A native process has no such problem.

The user chooses a folder and Graphify receives that exact path.

---

A second issue emerged independently in the previous custom graph pipeline.

Relationship endpoints were stored using parser-provided names such as:

```text
os
config.Settings
```

while graph nodes were keyed using hashed identifiers.

The resulting relationships were therefore dangling.

That bug was fixed in `build_service.py`, but it demonstrated the maintenance burden of owning an entire parsing, graph-resolution, metadata, visualization, and retrieval stack.

Graphify already solves the same higher-level problem:

```text
source code
    ↓
parsed symbols
    ↓
resolved relationships
    ↓
knowledge graph
    ↓
communities
    ↓
interactive visualization/query
```

It also handles graph sizes that the previous Mermaid export could not.

For example, a graph containing thousands of nodes can be aggregated into communities and rendered as an interactive graph rather than failing because the visualization format cannot practically represent the full node set.

The new design therefore delegates graph construction to Graphify rather than rebuilding and re-hardening a duplicate pipeline.

---

## High-level architecture

```text
┌──────────────────────────────────────────────────────────────────────────┐
│                Local machine — Windows / macOS / Linux                  │
│                                                                          │
│   ┌──────────────────────────────────────────────────────────────────┐   │
│   │                CodeAnalyzer Desktop (.NET / Avalonia)            │   │
│   │                                                                  │   │
│   │  Source UI        Graph UI           Chat UI       Settings      │   │
│   │      │                │                  │              │         │   │
│   │      │                │                  │              │         │   │
│   │      ▼                │                  ▼              ▼         │   │
│   │  Graphify          cached          Retrieval       Provider      │   │
│   │  orchestration     graph.html      layer           config        │   │
│   │      │                                   │                         │   │
│   └──────┼───────────────────────────────────┼─────────────────────────┘   │
│          │                                   │                             │
│          │ subprocess                        │ HTTP                        │
│          ▼                                   ▼                             │
│   ┌──────────────────┐             ┌─────────────────────────┐             │
│   │     Graphify     │             │      LLM provider       │             │
│   │                  │             │                         │             │
│   │ extract          │             │ Ollama / OpenRouter /   │             │
│   │ cluster-only     │             │ xAI / Gemini            │             │
│   │ query / update   │             └─────────────────────────┘             │
│   └────────┬─────────┘                                                     │
│            │                                                               │
│            ▼                                                               │
│   ┌──────────────────────┐      ┌─────────────────────────────────────┐    │
│   │ Graphify artifact    │      │              SQLite                 │    │
│   │ cache                │      │                                     │    │
│   │                      │      │ repositories                        │    │
│   │ graph.json           │      │ repository_snapshots                │    │
│   │ graph.html           │      │ chat_sessions                       │    │
│   │ GRAPH_REPORT.md      │      │ chat_messages                       │    │
│   │                      │      │ app_settings                        │    │
│   └──────────────────────┘      │ optional FTS indexes                │    │
│                                 └─────────────────────────────────────┘    │
│                                                                          │
└──────────────────────────────────────────────────────────────────────────┘
```

---

## Local application-data layout

CodeAnalyzer owns a small application-data directory.

Conceptually:

```text
CodeAnalyzer/
├── codeanalyzer.db
│
├── repos/
│   ├── <repository-id>/
│   │   ├── <snapshot-id>/
│   │   │   ├── graph.json
│   │   │   ├── graph.html
│   │   │   └── GRAPH_REPORT.md
│   │   │
│   │   └── <snapshot-id>/
│   │       ├── graph.json
│   │       ├── graph.html
│   │       └── GRAPH_REPORT.md
│   │
│   └── <repository-id>/
│       └── ...
│
└── logs/
```

The actual base directory must use the platform-appropriate application-data location rather than assuming one hard-coded Unix path.

Examples conceptually include:

```text
Windows
%LOCALAPPDATA%/CodeAnalyzer/

macOS
~/Library/Application Support/CodeAnalyzer/

Linux
$XDG_DATA_HOME/CodeAnalyzer/
```

Exact path selection should be handled through .NET/platform APIs.

---

## Why SQLite

CodeAnalyzer is currently a:

* single-user
* local
* desktop
* offline-first

application.

SQLite fits that deployment model directly.

It provides:

* durable disk persistence
* transactions
* relational integrity
* indexing
* fast local reads
* no network sockets
* no service process
* no user-managed credentials
* no independent installation
* no server lifecycle to supervise

Using Postgres would reintroduce infrastructure without solving a current requirement.

Postgres becomes appropriate only if CodeAnalyzer becomes a shared or remotely hosted product with requirements such as:

* multiple concurrent users
* centralized repository indexes
* cloud synchronization
* shared chat history
* remote access
* authentication/authorization
* high concurrent write volume

That would be a different architecture.

---

## SQLite responsibilities

SQLite is the application's **metadata and conversation store**.

It should not become a replacement graph database or binary artifact store.

Primary responsibilities:

```text
SQLite
├── repository identity
├── index/snapshot history
├── chat session history
├── chat messages
├── retrieval provenance
├── non-secret settings
└── optional FTS5 text search
```

---

## Repository identity and snapshots

A repository and an index of that repository are different things.

Do not identify a repository using:

```text
hash(repo path + current git commit)
```

Doing so would make every commit appear to be an entirely different repository.

Instead:

```text
repository
    │
    ├── snapshot A
    ├── snapshot B
    └── snapshot C
```

The repository receives a stable identifier.

Each Graphify indexing operation produces a snapshot.

Conceptual schema:

```sql
CREATE TABLE repositories (
    id TEXT PRIMARY KEY,
    repo_path TEXT NOT NULL UNIQUE,
    name TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_opened_at TEXT
);

CREATE TABLE repository_snapshots (
    id TEXT PRIMARY KEY,
    repository_id TEXT NOT NULL,

    git_commit TEXT,
    content_fingerprint TEXT NOT NULL,

    graph_json_path TEXT,
    graph_html_path TEXT,
    graph_report_path TEXT,

    indexed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY(repository_id)
        REFERENCES repositories(id)
        ON DELETE CASCADE
);
```

This distinction allows CodeAnalyzer to preserve historical chat context correctly.

---

## Snapshot invalidation

Git commit alone is not sufficient to determine whether an index is current.

For example:

```text
HEAD = abc123

user modifies:
    AuthService.cs
    UserRepository.cs

but does not commit
```

The commit hash has not changed, but the repository content has.

The snapshot fingerprint therefore needs to account for relevant source state.

Potential inputs include:

```text
Git HEAD
+
working-tree state
+
selected paths
+
scope
+
Graphify configuration
+
Graphify version
+
file metadata/hashes where necessary
```

The exact fingerprinting strategy can evolve.

The important architectural rule is:

> repository identity stays stable; index state is versioned separately.

Where Graphify exposes a reliable incremental-update mechanism, CodeAnalyzer should prefer that instead of inventing a second change-tracking engine.

---

## Why Graphify artifacts remain files

The primary Graphify artifacts should remain ordinary files:

```text
graph.json
graph.html
GRAPH_REPORT.md
```

SQLite stores their locations and metadata.

It should not store the only copy of `graph.json` inside a large `TEXT` column.

This keeps responsibilities clean.

### `graph.json`

Consumed by:

* Graphify query operations
* CodeAnalyzer's own lightweight graph/context retrieval
* debugging/export
* future retrieval experiments

### `graph.html`

Consumed directly by the Avalonia WebView.

### `GRAPH_REPORT.md`

Useful for:

* summaries
* diagnostics
* community metadata
* future chat context

Keeping them as files also allows Graphify itself to continue working naturally against its own output format.

---

## Source selection

Confirmed against Graphify 0.9.48 directly (not assumed): `graphify extract`
always operates on a repository folder — there is no mode where Graphify
analyzes a database with no folder involved. A database is therefore
modeled as **an optional additional input attached to a repository build**,
not a parallel analysis mode:

```text
Repository (required)
    │
    ├── source code           (the folder itself)
    │
    └── database (optional)
          ├── SQL schema file, or
          └── PostgreSQL connection
```

Earlier drafts of this document described three exclusive scopes
("Files" / "Database" / "Files + Database"). That was replaced once
building against it confirmed Graphify has no folder-free database mode —
a three-way exclusive choice would have misrepresented what the tool
actually does.

### Repository (primary, always required)

A folder, selected via Avalonia's native folder picker.

```bash
graphify extract <path> --code-only
graphify cluster-only <path>
```

### Database (optional, attached to the same build)

Two ways to attach a database, confirmed by direct testing against a real
Postgres instance and a real `.sql` file — not from documentation alone:

**PostgreSQL connection** — `--postgres <DSN>` is a flag on the *same*
`extract` call as the folder, not a separate command:

```bash
graphify extract <path> --code-only --postgres "postgresql://user:pass@host:5432/db"
```

One call, one graph — no merge step needed. Verified: extracting a small
C# folder plus a live Postgres DB (2 tables, 1 FK) produced exactly
13 code nodes + 3 database nodes = 16 total in a single `graph.json`.

Requires **both** the `postgres` and `sql` extras installed
(`uv tool install "graphifyy[postgres,sql]"`) — Graphify silently returns
zero nodes with no error message if only `postgres` is installed (a real
bug in Graphify itself: `extract_sql()`'s `ImportError` path returns an
empty result with an `error` field the CLI never prints). CodeAnalyzer's
`GraphifyService` cannot detect this case from the outside — it looks
identical to "the database has no tables." Worth a first-run prerequisite
check in Phase 10 if this keeps surprising people.

**SQL schema file** — if the file is already inside the selected
repository folder, nothing special is needed: normal folder scanning picks
up `.sql` files automatically via the same `sql` extra (verified: a
standalone `.sql` file with 2 tables + 1 FK, scanned normally, produced
exactly 3 nodes/3 edges with no flags). Only a schema file **outside** the
repository folder needs extra work: extract it separately into a temp
staging directory, then combine with `graphify merge-graphs`:

```bash
graphify extract <path> --code-only
graphify extract <temp-dir-with-just-the-schema-file> --code-only --force
graphify merge-graphs <path>/graphify-out/graph.json <temp-dir>/graphify-out/graph.json --out <path>/graphify-out/graph.json
graphify cluster-only <path>   # regenerates graph.html/report from the merged graph.json
```

Verified end-to-end: an external schema file (`products`/`reviews` tables)
merged into a code-only graph correctly produced a combined `graph.json`
containing both table names.

The exact CLI invocation stays isolated inside `IGraphifyService`/
`GraphifyService`, never scattered through Views/ViewModels. A DSN carries
a password — `GraphifyService` masks it before any progress line reaches
the UI-visible log, and it is never persisted to SQLite (see
[Secret storage](#secret-storage): no secure credential store exists yet,
so a Postgres connection string is re-entered each session until Phase 6).

---

## Runtime dependencies

CodeAnalyzer owns:

```text
desktop UI
SQLite database
repository management
Graphify orchestration layer
retrieval layer
LLM provider abstraction
```

External runtime dependencies — never bundled, embedded, or run through
Docker:

```text
Graphify
    required for graph extraction
    invoked as a subprocess
    produces graph artifacts (graph.json / graph.html / GRAPH_REPORT.md)

Ollama
    optional local inference provider
    accessed through its HTTP API (localhost:11434)
    manages its own models independently
```

Ollama specifically is never bundled: models are large (multiple GB per
model), GPU acceleration is machine-specific, and Ollama already owns
model lifecycle management well. CodeAnalyzer is an HTTP client to
whatever Ollama instance the user already has running — the same
relationship it has with OpenRouter or xAI, just pointed at
`localhost` instead of a hosted endpoint.

The distinction that matters: the product *experience* is one integrated
flow (install → setup wizard → analyze → chat), but the *components*
stay strictly separated — CodeAnalyzer never assumes ownership of
Graphify's or Ollama's lifecycle, only detects, guides, and talks to them.

```text
CodeAnalyzer
      │
      ├── Graphify CLI      (subprocess)
      ├── Ollama HTTP API   (localhost:11434)
      └── SQLite            (local file)
```

### `IDependencyService`

Detects what's actually available before the application assumes it can
use Graphify or Ollama — surfaced through a first-run setup wizard
(Phase 6) rather than failing opaquely the first time a build or chat is
attempted.

```text
IDependencyService

CheckGraphifyAsync() -> DependencyStatus
CheckOllamaAsync() -> DependencyStatus
CheckModelsAsync() -> DependencyStatus
RunSetupDiagnosticsAsync() -> runs all three together
```

```text
DependencyStatus
{
    Name,
    Installed,
    Version,
    Location,
    ErrorMessage
}
```

`CheckGraphifyAsync` delegates to `IGraphifyService` rather than
duplicating detection logic — it's the same
`CheckInstallationAsync`/`GetVersionAsync` calls `IGraphifyService`
already exposes. `CheckOllamaAsync` and `CheckModelsAsync` are new: a
`GET /api/tags` call against `localhost:11434`, reachability and the
presence of at least one model respectively.

Graphify's executable path is configurable — not everyone has it on
PATH, and a desktop app should never tell a user to manually edit PATH.
An optional `graphify_path` app setting overrides the default `"graphify"`
PATH-resolved command.

---

## Graphify integration layer

The UI should not invoke `Process.Start()` directly from Views/ViewModels.

Graphify should sit behind an application service abstraction.

Conceptually:

```text
IGraphifyService

CheckInstallationAsync()
BuildGraphAsync(...)
UpdateGraphAsync(...)
QueryGraphAsync(...)
GetVersionAsync()
```

The implementation owns:

* command construction
* executable discovery
* subprocess lifecycle
* stdout streaming
* stderr streaming
* cancellation
* exit-code handling
* output discovery
* artifact copying
* error translation

This keeps Graphify-specific CLI behavior outside the UI layer.

**Bug found and fixed via real usage (2026-08-21):** command construction originally interpolated
paths into a single quoted string (`$"extract \"{sourcePath}\" --code-only"`) assigned to
`ProcessStartInfo.Arguments`. Windows' argv-parsing rule (`CommandLineToArgvW`) treats a backslash
immediately before a closing `"` as escaping that quote into a literal character rather than closing
the argument — so any source path ending in `\` (routine output from a folder picker) caused the
closing quote to not actually close, silently absorbing the next token (`--code-only`) into the path
argument. Real symptom hit by a real folder selection: `graphify extract failed (exit 1): error: path
not found: C:\...\python-hls-streaming" --code-only` — the stray `"` and swallowed flag are visible
directly in that error text. Fixed by building every command (`extract`, `cluster-only`,
`merge-graphs`, `update`) via `ProcessStartInfo.ArgumentList` instead (each argument its own array
element, no manual quoting at all) — the same approach `QueryAsync` already used for exactly this
reason (a chat question's arbitrary text). Verified: re-ran the exact failing scenario (a real source
path with a trailing backslash) through a full `BuildGraphAsync` end-to-end — extract + cluster-only
both completed successfully.

---

## Graph build flow

A first-time repository build looks like:

```text
user selects repository
        │
        ▼
repository record created/found in SQLite
        │
        ▼
calculate current source/index state
        │
        ▼
Graphify extract
        │
        ▼
Graphify clustering/community generation
        │
        ▼
Graphify produces:
    graph.json
    graph.html
    GRAPH_REPORT.md
        │
        ▼
create snapshot ID
        │
        ▼
copy/cache artifacts under:
repos/<repository-id>/<snapshot-id>/
        │
        ▼
write snapshot metadata to SQLite
        │
        ▼
set snapshot as repository's current usable index
        │
        ▼
load cached graph.html
```

---

## Cached reopening flow

After CodeAnalyzer or the machine has restarted:

```text
app starts
    │
    ▼
open codeanalyzer.db
    │
    ▼
load recent repositories
    │
    ▼
user opens repository
    │
    ▼
find most recent usable snapshot
    │
    ▼
verify cached artifacts exist
    │
    ├── graph exists
    │       │
    │       ▼
    │   load immediately
    │
    └── missing/corrupt
            │
            ▼
        offer rebuild
```

There is no Graphify call simply because the app reopened.

That is one of the central differences between:

```text
indexing a repository
```

and:

```text
opening a repository
```

---

## Graph visualization

Implemented (Phase 5). The active snapshot's cached `graph.html` is
rendered directly in `Avalonia.Controls.WebView`. The original
repository's `graphify-out/` directory is not required to still exist —
verified: deleting it and calling Update Index reconstructs it from the
cached `graph.json` first, producing an identical result to when it was
never touched.

`RepositoryIndexState` (`Models/RepositoryIndexState.cs`):

```text
NotIndexed
Indexing
Indexed
ModifiedSinceIndex
IndexUnavailable
IndexFailed
```

Computed in `MainWindowViewModel.ComputeIndexState`, called whenever a
repository is selected/reopened — never as a side effect of a Graphify
call.

### Open Graph

`OpenGraphCommand`. Loads the existing cached `graph.html`. No Graphify
work — verified by construction, the command has no path to
`IGraphifyService`.

### Update Index

`UpdateIndexCommand`, via `IGraphifyService.UpdateGraphAsync`, which wraps
Graphify's own `graphify update <path>` — its genuinely incremental
re-extraction (confirmed directly: a one-function code change was
detected and added without a full re-extraction). Refreshes code only; a
database input attached to the snapshot (Postgres or an external schema
file) is carried forward unchanged rather than re-fetched — Rebuild Index
is what refreshes those.

### Rebuild Index

Same underlying operation as the first-ever `Build Graph` — a full
`extract` + `cluster-only`, ignoring whatever's already in
`graphify-out/`. One command in the implementation
(`BuildGraphCommand`); only the button label changes between "Build
Graph" (`NotIndexed`) and "Rebuild Index" (anything else), since it's the
identical operation either way.

Used when:

* cache is corrupted (`IndexUnavailable`)
* a database input needs refreshing (Update Index won't touch it)
* user explicitly wants a complete rebuild

### Known gap: non-Git staleness detection

`ModifiedSinceIndex` detection is fully implemented for Git repositories
(HEAD change or a dirty working tree via `git status --porcelain`) but
**not** for non-Git folders — there's no cheap way to detect source
changes without walking/hashing the tree, which this phase didn't scope
in. A non-Git folder's existing snapshot is trusted as current until the
user manually chooses Update or Rebuild. Documented here deliberately, not
silently missing — matches this document's own "exact fingerprint
implementation can evolve later" allowance under Snapshot invalidation.

### Collapsible panes

The repository pane and the graph pane can each be hidden independently (`OnToggleRepositoryPane`/
`OnToggleGraphPane` in `MainWindow.axaml.cs`), so the chat pane can expand to fill the freed space —
requested directly ("show graph or hide graph button preferably inside chat... the whole chat session
can be expanded"). Implemented by manipulating `RootGrid.ColumnDefinitions` widths directly in
code-behind rather than through bindings, because `ColumnDefinition` elements don't participate in
Avalonia's XAML name scope — the `Grid` itself needs `x:Name="RootGrid"` and its columns are addressed
by index. This is purely a presentation toggle: it has no effect on `RepositoryIndexState`, snapshot
selection, or any Graphify call.

---

## Persistent chat model

Chat sessions belong to repositories.

They do not belong exclusively to one index snapshot.

```text
repository
    │
    ├── chat: Auth investigation
    ├── chat: Database layer
    └── chat: Refactoring questions
```

Individual messages may record which snapshot supplied context.

Conceptual schema:

```sql
CREATE TABLE chat_sessions (
    id TEXT PRIMARY KEY,
    repository_id TEXT NOT NULL,
    title TEXT NOT NULL,

    archived_at TEXT,

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY(repository_id)
        REFERENCES repositories(id)
        ON DELETE CASCADE
);

CREATE TABLE chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    session_id TEXT NOT NULL,
    snapshot_id TEXT,

    role TEXT NOT NULL
        CHECK(role IN ('user', 'assistant', 'system')),

    content TEXT NOT NULL,
    retrieved_context_json TEXT,

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY(session_id)
        REFERENCES chat_sessions(id)
        ON DELETE CASCADE,

    FOREIGN KEY(snapshot_id)
        REFERENCES repository_snapshots(id)
);
```

This makes historical conversations reproducible.

Example:

```text
Monday
repository snapshot = A
question:
"How does authentication work?"

Tuesday
user changes repository
repository snapshot = B

Wednesday
user reopens Monday's chat
```

The Monday answer can still identify:

```text
retrieved using snapshot A
```

while a new Wednesday question uses:

```text
current snapshot B
```

---

## Chat retrieval architecture

CodeAnalyzer should not send the entire `graph.json` to an LLM.

Instead:

```text
question
    │
    ▼
retrieval
    │
    ▼
small relevant context
    │
    ▼
LLM
```

**Verified (Phase 8):** `ChatViewModel.SendAsync` implements this pipeline end-to-end — retrieve via
`graphify query` against the active snapshot's cached `graph.json`, build a grounded system prompt
(repository name, active snapshot id, retrieved context, an instruction not to answer beyond it),
call the active `ILLMProvider.StreamChatAsync` (read fresh from `app_settings`/`ICredentialStore` on
every send, so a Settings change applies to the next message), stream chunks into a live
`ChatMessageRecord.Content` (made an `ObservableObject` property for this reason — see
`ChatMessageRecord.cs`), then persist the finished message with `retrieved_context_json`. A
provider/network failure removes the in-progress draft and persists a visible error reply instead —
confirmed via a real harness run: chat history stayed exactly 1 user+assistant pair per turn, in
order, after both a "no provider configured" case and a real connection failure to an unreachable
Ollama. **Resolved (2026-08-21):** Ollama became genuinely installed/running here; ran a real
end-to-end exchange through `ChatViewModel.SendAsync` against a real 494-node graph and a real model
(`medgemma:latest`) — got back a real, coherent, on-topic streamed answer, persisted correctly. See
"HttpClient timeout" below for a real bug this real test caught that no mocked/unreachable-path test
ever could have.

### HttpClient timeout (bug found via the first real Ollama test)

The first real end-to-end test above failed — not from a pipeline bug, but because `HttpClient`'s
100-second default `Timeout` killed the request while a ~3GB model was still loading into Ollama's
memory, before it had generated anything. Every earlier "Ollama unreachable" test failed fast
(connection refused) and never exercised this path — a real, available, slow-to-load model was
necessary to find it. Fixed: the shared `HttpClient` instances in `MainWindow.axaml.cs` and
`App.axaml.cs` now use `Timeout = TimeSpan.FromMinutes(10)` instead of the default — chat streaming
(and a cold model load) is inherently open-ended, unlike quick reachability/version checks, which
already bound themselves independently via a linked `CancellationTokenSource` with a short explicit
timeout (unaffected by the shared client's ceiling either way). `GetModelsAsync` on both
`OllamaProvider` and `OpenAiCompatibleProvider` got the same explicit 10-second bound added, since
listing models is metadata-only (no model load) and should still fail fast. Re-verified: the same real
exchange completed in 5.3 seconds once the model was warm.

### Stale `CanExecute` (bug found via real UI use, not test harnesses)

Every chat command that gates on `SelectedSession` (`RenameCommand`, `ArchiveCommand`,
`DeletePermanentlyCommand`) and on `NewMessageText`/`IsSending` (`SendCommand`) went permanently
disabled from app launch onward in the real running app — invisible to every harness test up to that
point, because those tests all called `SomeCommand.ExecuteAsync()` directly, which bypasses the
`CanExecute` gate a real click respects. Root cause: `CommunityToolkit.Mvvm`'s `[RelayCommand]` only
re-evaluates `CanExecute` for properties carrying an explicit
`[NotifyCanExecuteChangedFor(nameof(SomeCommand))]` — `_selectedSession` and `_newMessageText` lacked
it, so each command's `CanExecute` was cached from its value at construction (`null`/empty) and never
re-ran no matter what the user later selected or typed. Fixed in `ChatViewModel.cs` (see its own
comments at the `_selectedSession`/`_newMessageText`/`_isSending` property declarations); re-verified
by checking `CanExecute()` transitions directly, not just `ExecuteAsync()` success, this time. The
same pattern was applied proactively (not discovered the hard way a second time) throughout the
research module's `ResearchChatViewModel`/`MainWindowViewModel` — see
[research-methodology.md](research-methodology.md).

While fixing this, `SendAsync`'s precondition changed too: `CanSend()` no longer requires
`SelectedSession is not null` — the composer is always usable, and `SendAsync` auto-starts a new
session via `NewChatAsync()` when none is selected yet, rather than silently disabling Send with no
visible reason for why. The message-persist call also moved inside `SendAsync`'s own try/catch (with
a nested try/catch around the error-reply persist itself), since it previously ran before the
try/catch — a real failure there (a stale snapshot ID after a database reset, violating a foreign key)
was silently swallowed by `AsyncRelayCommand`'s default unhandled-fault behavior, leaving `IsSending`
stuck `true` with no visible error.

Initial retrieval should prioritize graph structure and deterministic search.

Recommended initial stack:

```text
             user question
                  │
        ┌─────────┴─────────┐
        │                   │
        ▼                   ▼
Graphify graph/query    SQLite FTS5
structural context     lexical context
        │                   │
        └─────────┬─────────┘
                  ▼
             merge/rank
                  │
                  ▼
             LLM provider
```

---

## Graph retrieval

For questions involving:

* callers/callees
* dependencies
* inheritance
* imports
* module relationships
* database relationships
* execution paths

Graphify's graph should be the primary source of truth.

Examples:

```text
What calls ValidateToken()?
```

```text
Trace the authentication flow from the HTTP endpoint to database access.
```

```text
Which components depend on UserRepository?
```

These are graph problems rather than embedding problems.

CodeAnalyzer can either:

* invoke `graphify query` against the cached `graph.json`
* inspect/traverse the graph JSON directly

The implementation should compare both approaches and use whichever gives better-scoped, more reliable context.

**Verified (Phase 8):** ran `graphify query "<question>" --graph <cached graph.json>` against a real
345-node/620-edge graph of this repository's own desktop project. A single call returned a
37-node/56-edge BFS slice (community-aware, budget-limited to ~2000 tokens by default) as plain
`NODE .../EDGE ...` text with file/line provenance for every node — already ranked and scoped, with
no client-side ranking or traversal code required. Chose `graphify query` over direct `graph.json`
traversal: reimplementing Graphify's own BFS + community-aware relevance scoring client-side would
duplicate real logic for no benefit. `IGraphifyService.QueryAsync` wraps this call (see
`GraphifyService.cs`); a missing/never-indexed snapshot or a failed query falls back to answering
without repository context rather than blocking the chat message.

---

## SQLite FTS5

SQLite's full-text search can supplement graph retrieval.

Useful searchable material may include:

* filenames
* symbol names
* comments
* Graphify summaries
* Markdown/docs
* community labels
* previously extracted textual descriptions

This helps with exact and lexical questions without adding another database.

Example:

```text
Where is retry handling implemented?
```

may be resolved by:

```text
FTS hit on "retry"
+
Graphify traversal around matching symbols
```

**Implemented (Phase 9), reversing the Phase 8 deferral:** Phase 8's one test question happened to use
identifier-adjacent phrasing, so no gap showed up. Phase 9's evaluation set included conceptual
questions with no matching identifier at all (e.g. "where does the code stop a bad API key from being
accepted?" — the answer is a `return` statement's string literal and a `BadKey` constant; Graphify
extracts types/methods/imports as graph nodes, never a constant's string *value*). Verified: for that
question `graphify query` found **zero** relevant start nodes — not a ranking miss, the graph
genuinely has no node to start a traversal from. A raw-source-content FTS5 index (`source_text_index`,
one row per source file, `snippet()`/`rank` at query time) found the exact line
(`OpenAiCompatibleProvider.cs`, the `ProviderErrorCodes.BadKey` rejection) directly. `ISourceTextIndexRepository`
(`SqliteSourceTextIndexRepository`) implements this: `ReplaceForSnapshotAsync` re-walks and re-indexes
a snapshot's source tree (extension allowlist, excluded build/vendor directories, a 512KB per-file cap
and 5000-file cap — deliberately simple, revisit only if a real repository hits them) after every
Build/Rebuild/Update; `SearchAsync` builds an FTS5 `MATCH` query from the question's word tokens
(OR-joined, each quoted so a token colliding with an FTS5 keyword like `NOT` is still treated as
literal text) and returns ranked snippets. `ChatViewModel.SendAsync` merges this with `graphify query`'s
structural context into one prompt context block, and persists both sources separately in
`retrieved_context_json`.

**Known limitation, also verified for real:** lexical ranking is not always reliable when many files
share similar vocabulary — for the same "bad API key" question, `OpenAiCompatibleProvider.cs` ranked
8th (still present, just buried) at the original phrasing, and dropped out of the top 8 entirely under
a rephrasing ("reject an invalid credential") that used different words for the same concept. This is
real, reproducible evidence for the vocabulary-gap category architecture.md's "Embeddings and vector
search" section describes — see that section for the resulting decision on whether to add semantic
retrieval.

---

## Embeddings and vector search

Vector search is **not part of the core initial architecture**.

That is deliberate.

CodeAnalyzer already has:

```text
Graphify structural retrieval
+
SQLite lexical retrieval
```

which should be evaluated before another persistence technology is introduced.

Embeddings are most useful when the user describes a concept without knowing the repository's terminology.

For example:

```text
Where is the code that handles users being unable to sign in?
```

The repository may use terms such as:

```text
AuthenticationFailure
CredentialValidator
LoginAttempt
AccessDenied
```

Semantic retrieval could help bridge that vocabulary gap.

It should therefore be introduced only after retrieval evaluation shows that this class of question is not handled sufficiently by Graphify + FTS5.

**Verified (Phase 9):** ran the evaluation set phases.md's Phase 9 calls for. Graphify + FTS5 (see
"SQLite FTS5" above) handled most of it well, but produced one clear, reproducible miss of exactly
this kind: asking "where does the code stop a bad API key from being accepted?" ranked the actual
answer 8th (out of vocabulary-overlap noise from other credential/API-key files), and a same-meaning
rephrase ("reject an invalid credential") dropped it out of the top 8 entirely — both BM25 ranking
failures, not retrieval failures (the answer was indexed; the ranker just couldn't tell "reject" and
"stop... from being accepted" were the same request). This is real evidence for the vocabulary-gap
case described above, not hypothetical. See phases.md's Phase 9 section for the resulting decision on
whether/how to add semantic retrieval given this finding.

---

## Future semantic retrieval

If semantic retrieval becomes justified, it should remain local and embedded if possible.

Preferred architecture:

```text
                    question
                       │
         ┌─────────────┼─────────────┐
         │             │             │
         ▼             ▼             ▼
      Graphify       FTS5        embeddings
      structural     lexical       semantic
         │             │             │
         └─────────────┼─────────────┘
                       ▼
                 merge / rerank
                       │
                       ▼
                      LLM
```

Potential local options can be evaluated at that time, such as:

* SQLite vector extensions
* an embedded local vector store

A remote/networked vector service should not be introduced into the current desktop architecture without a concrete need.

---

## LLM provider abstraction

The chat layer should not depend directly on Ollama-specific HTTP code.

Conceptually:

```text
ILLMProvider
    │
    ├── OllamaProvider
    ├── OpenRouterProvider
    ├── XaiProvider
    └── GeminiProvider
```

Actual interface (`ILLMProvider`):

```text
TestConnectionAsync()
GetVersionAsync()
GetModelsAsync()
StreamChatAsync(model, messages, ct)
```

Provider-specific concerns remain behind implementations:

```text
URL format
authentication headers
streaming format
model discovery
error mapping
```

This keeps chat orchestration provider-neutral.

**Deliberate deviations from an earlier version-resilience spec, and why:**
- No `CheckConnectionAsync()`/`ListModelsAsync()` renames — `TestConnectionAsync()`/`GetModelsAsync()`
  already exist, are already tested, and every caller already uses those names. Renaming for
  terminology-matching alone would be pure churn with no behavior change.
- No non-streaming `ChatAsync()`. That spec's own text argued against designing one ("do not design
  `ChatAsync()` returns entire response... instead `StreamChatAsync()`"), nothing in the app needs a
  non-streaming call, and `StreamChatAsync` already covers every real usage (see Phase 8).
- No `GenerateEmbeddingAsync()` on the interface — there is no embeddings feature yet (Phase 9
  deliberately deferred it); adding the method now would be an unused abstraction with nothing to
  call it.

### Version resilience

`ILLMProvider.GetVersionAsync()` returns the provider's own runtime version when it has one:
meaningful for `OllamaProvider` (`GET {baseUrl}/api/version`, a local, independently-upgradeable
service), and always `null` for hosted providers (`OpenAiCompatibleProvider` and its
`OpenRouterProvider`/`XaiProvider` subclasses, plus standalone `GeminiProvider`) — a hosted API has
no client-visible "version" to report, so there's nothing to compare.

`OllamaCompatibility.CheckCompatibility(detectedVersion)` (`Services/Providers/OllamaCompatibility.cs`)
compares a detected Ollama version against `MinSupportedVersion` (currently `0.4.0`) and returns a
non-blocking warning string when older, or `null` otherwise — including when the version string can't
be parsed at all (never guess-block on an unrecognized format, e.g. a future Ollama version scheme).
Deliberately has **no** maximum/"too new" ceiling: the whole point of a version-resilient design is
that CodeAnalyzer keeps working across Ollama upgrades (it only ever talks to Ollama's stable HTTP
API, never anything version-specific), so a newer Ollama is the expected, desired case — flagging it
as a compatibility risk would generate a false warning on every routine Ollama update, undermining the
goal. `DependencyService.CheckOllamaAsync` calls this and surfaces the result as
`DependencyStatus.CompatibilityWarning`, shown (non-blockingly — `CanProceed` is unaffected) in the
setup wizard.

**Verified:** `OllamaCompatibility.CheckCompatibility` tested directly against `"0.3.0"` (warns,
correctly below 0.4.0), `"0.4.0"` and `"0.9.2"` (no warning), `"v0.5.4-rc1"` (v-prefix and suffix
stripped correctly, no warning), and `"garbage"`/`null` (unparsable/unknown, no false warning).
**Resolved (2026-08-21):** Ollama became genuinely installed/running here (version `0.32.15`).
`GetVersionAsync()` correctly returned `"0.32.15"` from a real `/api/version` call, and
`CheckCompatibility("0.32.15")` correctly produced no warning (well above the `0.4.0` floor) — the
live path now matches what the synthetic-string tests already predicted.

### Per-provider configuration (`llm_configuration`)

Each provider remembers its own model and endpoint independently:

```sql
CREATE TABLE llm_configuration (
    provider TEXT PRIMARY KEY,      -- 'Ollama' | 'OpenRouter' | 'xAI' | 'Gemini'
    model_name TEXT,
    endpoint TEXT,                  -- Ollama's base URL only; null for hosted providers (fixed URLs)
    last_verified_at TEXT
);
```

Fixes a real UX gap the earlier flat `app_settings.selected_model`/`ollama_base_url` design had:
switching the active provider in Settings used to silently discard whatever model you'd typed for the
provider you switched away from. `ILlmConfigurationStore`/`SqliteLlmConfigurationStore` load/save per
provider name; `SettingsViewModel` reloads the selected provider's own row on every radio-button
switch. `AppSettingsKeys.ActiveProvider` (plain `app_settings`) still holds which provider is
currently selected — that's app-level UI state, not any one provider's configuration, so it stays
where it was.

`SettingsViewModel.TestConnectionAsync` also now calls `provider.GetVersionAsync()` (surfacing an
Ollama compatibility warning inline in Settings, not just the setup wizard). The Settings window's
Model field is a `ComboBox`, not free text. Its first option is always `Auto`; the remaining options
come from the selected provider's `GetModelsAsync()` result after provider-specific filtering removes
models that are known not to work for text chat. **Deliberately no embedding-model selector**: that
would be UI for a feature (Phase 9's deferred embeddings) that doesn't exist — matches this doc's
"don't design for hypothetical future requirements."

**Model discovery is automatic, but provider-aware.** `RefreshAvailableModelsAsync()` runs the moment a
provider is selected (`OnIsOllamaSelectedChanged`/etc. → `LoadProviderStateAsync`) and again after a
successful Test Connection. Ollama needs no credential, so it can list local models immediately.
Hosted providers use the API key currently typed into Settings, not a local dependency check and not
only a previously saved key. If a hosted provider is selected and the API key box is empty,
`TestConnectionAsync` fails early with a clear "Enter a ... API key first" message. `ModelsHintText`
reports what happened ("3 models found.", "No models found — pull one first: ollama pull llama3.1:8b",
"Could not list models.") instead of a static instruction.

`AutoPickModelCommand` is available for every provider and stores the literal `Auto` sentinel. During
chat send, `ChatViewModel.BuildActiveProviderAsync()` resolves `Auto` against the provider's current
model list and uses the first available model. If a previously saved concrete model no longer appears
in the current provider list, the same fallback is used instead of sending a stale model id and
surfacing a late 404/400 provider error.

**Model filtering:** Gemini exposes only models whose `supportedGenerationMethods` include
`generateContent`; OpenRouter exposes only text-capable `:free` models to avoid listing paid models
that fail with 402 on no-credit keys; xAI/OpenAI-compatible providers exclude non-text models when
provider metadata exposes input/output modalities.

**Verified:** real round-trip — saved distinct models for Ollama (`llama3.1:8b`) and OpenRouter,
confirmed `xAI` (never saved) returns null rather than a stale row, confirmed `MarkVerifiedAsync`
stamps `last_verified_at` without touching `model_name`, confirmed switching `SettingsViewModel`
between providers reloads each provider's own remembered model rather than clobbering it, and
confirmed Gemini/OpenRouter can produce streamed answers through the current provider abstraction.

### Dependency status caching (`app_dependencies`)

```sql
CREATE TABLE app_dependencies (
    dependency_name TEXT PRIMARY KEY,   -- 'Graphify' | 'Ollama'
    version TEXT,
    path TEXT,
    status TEXT NOT NULL,               -- 'OK' | 'Missing'
    last_checked_at TEXT NOT NULL
);
```

`DependencyService` persists each live check result here (`IAppDependencyStatusStore`/
`SqliteAppDependencyStatusStore`); `SetupWizardViewModel.LoadCachedStatusAsync()` paints last-known
status immediately on the wizard's first paint and on "Check Again", before the live re-check (which
always still runs and is authoritative) completes — this is Phase 10's "verify the wizard's Check
Again flow feels fast, not a full app restart" requirement, actually implemented rather than just
noted as a goal. **Verified:** real round-trip through `DependencyService.CheckOllamaAsync` (against
this machine's genuinely-unreachable Ollama) confirmed the cache correctly stores `status: "Missing"`,
and `SetupWizardViewModel.LoadCachedStatusAsync()` correctly repaints that cached state.

---

## Ollama

Ollama is the default local provider.

Typical local endpoint:

```text
http://localhost:11434
```

CodeAnalyzer communicates directly with the native Ollama service.

The application does not:

* run Ollama in Docker
* proxy Ollama through FastAPI
* duplicate Ollama's model management
* require an internet connection for Ollama chat

Connection testing can use the Ollama API before the first chat request.

---

## Hosted providers

Optional hosted providers:

```text
OpenRouter
xAI / Grok
Google Gemini
```

Hosted requests follow the same retrieval path as Ollama.

Only inference destination changes:

```text
question
+
retrieved repository context
        │
        ▼
provider abstraction
        │
        ├── Ollama
        ├── OpenRouter
        ├── xAI
        └── Gemini
```

No provider receives repository content unless the user has explicitly selected that hosted provider for inference.

### Gemini — why it's a standalone implementation, not another OpenAiCompatibleProvider subclass

OpenRouter and xAI both expose an OpenAI-compatible `/chat/completions` API (Bearer auth, `messages: [{role, content}]`, SSE `data: {choices:[{delta:{content}}]}`), so `OpenRouterProvider`/`XaiProvider` are thin subclasses of `OpenAiCompatibleProvider`. Gemini's API (`generativelanguage.googleapis.com/v1beta`) has none of that shape: the API key is a `?key=` query parameter (not a header), chat history is `contents: [{role, parts:[{text}]}]` with roles `"user"`/`"model"` (not `"assistant"`), there's no `"system"` role in that array at all — a leading system message goes into a separate `systemInstruction` field — and streaming is `POST /models/{model}:streamGenerateContent?alt=sse` returning SSE frames shaped as `candidates[0].content.parts[].text`. `GeminiProvider` is implemented standalone (same pattern as `OllamaProvider`), mapping `ChatMessage.Role == "system"` to `systemInstruction` and `"assistant"` to `"model"` before building the request.

**Verified against Google's real, live API (not assumed from docs alone — the same discipline that caught OpenRouter/xAI's wrong key-check endpoint earlier):** a garbage API key against the real `/v1beta/models` endpoint returned HTTP 400 with `INVALID_ARGUMENT`/`API_KEY_INVALID` — Gemini uses 400 for a bad key, not 401/403 like every other provider here. `TestConnectionAsync` checks for `HttpStatusCode.BadRequest` specifically for this reason; using the generic "non-success = ProviderError" fallback the other providers use would have misclassified every bad-key case as a generic provider error instead of `BadKey`.

**Deliberately did not** follow an external spec's suggested `ILlmProvider` interface (`CheckConnectionAsync()`, `GetProviderInfoAsync()`, `GetAvailableModelsAsync()`, `StreamChatAsync(ChatRequest)`, `GenerateEmbeddingAsync()`) — same reasoning as the earlier Ollama version-resilience addendum: the current interface (`TestConnectionAsync`, `GetVersionAsync`, `GetModelsAsync`, `StreamChatAsync(model, messages, ct)`) already exists, is already tested, and every caller already uses those names; renaming for terminology-matching alone is pure churn. No `GenerateEmbeddingAsync()` either — there's still no embeddings feature (Phase 9 deferred it), so the method would have nothing to call it.

**Verified:** Gemini model discovery is filtered to `generateContent` models and real streamed chat
responses have been observed with a valid Gemini API key. Earlier 404 failures were traced to models
listed by `/models` that were not valid for `streamGenerateContent`; filtering by
`supportedGenerationMethods` keeps those out of Settings and Auto selection.

### Streaming reliability

All providers use streaming responses, but the app now guards against two common failure modes:

* explicit output budgets are sent with each request (`num_predict = 2048` for Ollama, `max_tokens =
  2048` for OpenRouter/xAI, and `maxOutputTokens = 2048` for Gemini) so providers do not fall back to
  unexpectedly tiny defaults;
* if a provider throws after some chunks have already streamed, `ChatViewModel.SendAsync` preserves
  the partial assistant draft and appends a visible "[Response stopped early: ...]" note instead of
  deleting the answer and replacing it with only "Couldn't get a response".

---

## Secret storage

API keys are not stored in SQLite or plaintext configuration files.

They belong in each operating system's secure credential store.

Target behavior:

```text
Windows
Credential Manager

macOS
Keychain

Linux
Secret Service / libsecret
```

SQLite may store references such as:

```text
active provider
model
endpoint
credential identifier
```

but not the actual hosted-provider secret.

A credential-store service abstraction should isolate OS-specific implementation details.

---

## Application settings

Non-secret persistent settings can live in SQLite.

Examples:

```text
active provider
selected model
last repository
recent repositories
last scope
window/layout settings
Graphify executable override
Ollama base URL
```

Sensitive secrets remain outside SQLite.

---

## Community labeling

Graphify's community labels should use the local Ollama instance where supported rather than falling back to an unavailable OpenAI configuration.

Desired offline workflow:

```bash
graphify cluster-only <path> --backend ollama
```

This allows:

```text
Community 17
```

to become a useful semantic label rather than a placeholder, while preserving the offline/local architecture.

The exact supported Graphify flags should be verified during implementation rather than hard-coded from assumptions.

---

## Database/schema analysis

The UI exposes three conceptual scopes:

```text
Files
Database
Files + Database
```

Database support is still dependent on confirming Graphify's actual available interfaces.

Possible Graphify capabilities include:

* parsing local SQL schema files
* live database introspection through optional extras
* graph merging

CodeAnalyzer should treat Graphify as the source of truth here.

The application should not implement its own:

* SQL parser
* database schema crawler
* relation inference engine

unless Graphify fundamentally cannot provide the required capability.

---

## Data flow — first repository scan

```text
user selects repository
        │
        ▼
CodeAnalyzer creates/finds repository in SQLite
        │
        ▼
Graphify extracts source
        │
        ▼
Graphify resolves graph relationships
        │
        ▼
Graphify clusters graph
        │
        ▼
graph.json
graph.html
GRAPH_REPORT.md
        │
        ▼
CodeAnalyzer caches artifacts
        │
        ▼
repository snapshot written to SQLite
        │
        ▼
cached graph.html opened in WebView
```

---

## Data flow — reopen after reboot

```text
CodeAnalyzer starts
        │
        ▼
open SQLite
        │
        ▼
load recent repositories/chats
        │
        ▼
user selects repository
        │
        ▼
load latest cached snapshot metadata
        │
        ▼
open cached graph.html
```

Graphify is not invoked.

Expected work is only:

```text
SQLite reads
+
local file reads
```

---

## Data flow — switch chat

```text
user selects another chat
        │
        ▼
SELECT messages
FROM chat_messages
WHERE session_id = ...
ORDER BY created_at
        │
        ▼
render chat
```

No Graphify call.

No LLM call.

No repository re-index.

---

## Data flow — ask a new question

```text
user question
        │
        ▼
find current repository snapshot
        │
        ▼
read/query cached graph.json
        │
        ├── Graphify structural retrieval
        │
        └── optional FTS5 lexical retrieval
        │
        ▼
build compact context
        │
        ▼
persist user message
        │
        ▼
send question + context to active LLM provider
        │
        ▼
stream answer into UI
        │
        ▼
persist assistant message
        │
        ▼
record snapshot + retrieved context metadata
```

Again:

> asking a question must not cause repository extraction.

---

## Data flow — repository changed

```text
repository indexed at snapshot A
        │
        ▼
source files change
        │
        ▼
CodeAnalyzer detects changed source state
        │
        ▼
UI shows:
"Modified since index"
        │
        ▼
user chooses Update Index
        │
        ▼
Graphify update/rebuild
        │
        ▼
snapshot B
        │
        ▼
future questions use B
```

Historical messages remain associated with A where applicable.

---

## Desktop app responsibilities

The Avalonia application owns:

### Source management

* native folder picker (the repository — always required)
* optional database input attached to the same build (SQL schema file
  picker, or a PostgreSQL connection field)
* recent repositories
* repository identity
* index-status UI

### Dependency setup

* `IDependencyService` — Graphify/Ollama/model detection
* first-run setup wizard, skipped entirely once everything checks out
* "Check Again" re-verification after the user installs something
* configurable Graphify executable path (never "edit your PATH")

### Graphify orchestration

* executable discovery
* version detection
* process invocation
* progress streaming
* cancellation
* error reporting
* update/rebuild logic
* artifact caching

### Graph visualization

* load cached `graph.html`
* refresh after index update
* graph empty/error states

### Local persistence

* initialize SQLite
* database migrations
* repository records
* snapshot records
* chat sessions
* chat messages
* settings
* optional FTS indexes

### Provider configuration

* Ollama
* OpenRouter
* xAI
* Gemini
* provider/model selection
* connection testing
* secure secret storage

### Retrieval

* Graphify graph querying
* direct graph traversal if useful
* FTS5 lexical retrieval where useful
* merge/rank retrieved context
* store retrieval provenance

### Chat

* create sessions
* switch sessions
* rename/delete sessions
* stream responses
* persist messages
* load history instantly

### Packaging

Produce self-contained native builds such as:

```text
win-x64
osx-x64
osx-arm64
linux-x64
```

Target machines do not need a separate .NET runtime installation.

The installer packages the CodeAnalyzer executable, the Avalonia runtime
files, and application resources. It does **not** package Ollama's
runtime, Ollama's models, or Graphify's source/executable — those are
external tools the setup wizard detects and guides the user to install,
never things CodeAnalyzer bundles or owns the lifecycle of.

---

## Avalonia

Framework choice: **Avalonia UI**.

Reasons:

* C# / XAML
* pure .NET application model
* desktop-first
* Windows support
* macOS support
* Linux support
* no Electron runtime
* no JavaScript frontend required
* no Rust/Tauri stack required
* avoids Windows-only WPF

The graph pane uses:

```text
Avalonia.Controls.WebView
```

to display Graphify's interactive HTML artifact.

The application should use Avalonia's modern storage-provider APIs for native folder/file selection rather than binding the design to Windows-specific dialog APIs.

---

## Application layering

The desktop project should keep UI concerns separate from integrations.

A target structure could resemble:

```text
desktop/
├── CodeAnalyzer.Desktop/
│   ├── Views/
│   ├── ViewModels/
│   ├── Models/
│   │
│   ├── Services/
│   │   ├── Graphify/
│   │   ├── Persistence/
│   │   ├── Retrieval/
│   │   ├── Providers/
│   │   ├── Credentials/
│   │   └── Repositories/
│   │
│   └── App.axaml
│
└── ...
```

Conceptually:

```text
Views
   ↓
ViewModels
   ↓
Application services
   ↓
Graphify / SQLite / HTTP / credential store
```

Views should not directly manage:

* SQL
* subprocesses
* API keys
* HTTP streaming
* repository fingerprints

---

## Persistence reliability

SQLite should be treated as real application state, not an incidental cache.

Implementation should include:

* schema versioning
* migrations
* transactions
* foreign-key enforcement
* safe concurrent read/write behavior
* graceful handling of interrupted operations
* database corruption/error reporting
* WAL mode evaluation

Graph generation should also be transactional from the application's perspective.

Do not expose a new snapshot as valid until all required artifacts have been generated and cached successfully.

Conceptually:

```text
build begins
    ↓
temporary snapshot/artifact location
    ↓
Graphify succeeds
    ↓
all expected files verified
    ↓
SQLite transaction
    ↓
snapshot committed
```

If Graphify fails, the previous valid snapshot remains usable.

---

## Error model

Failures should be surfaced as application-level errors rather than raw process exceptions.

Examples:

```text
GraphifyNotInstalled
GraphifyVersionUnsupported
GraphBuildFailed
GraphArtifactMissing
RepositoryUnavailable
OllamaUnavailable
ProviderAuthenticationFailed
ProviderRateLimited
DatabaseMigrationFailed
CredentialStoreUnavailable
```

The UI can then provide useful guidance instead of generic stack traces.

Detailed diagnostics may still be written to local logs.

---

## What's not part of this design

The following are intentionally excluded from the current desktop architecture.

### Application backend

No:

* FastAPI
* CodeAnalyzer REST API
* SSE backend
* application HTTP server

LLM streaming happens directly between the desktop process and the selected provider.

### Web frontend

No:

* Next.js
* browser-hosted CodeAnalyzer UI

The UI is Avalonia.

### Server databases

No:

* Postgres
* Neo4j
* FalkorDB
* Qdrant
* Redis

SQLite is the application database.

Graphify files are the graph artifacts.

### Vector database

No vector database is required initially.

Initial retrieval is:

```text
Graphify
+
SQLite FTS5 where useful
```

Semantic/vector retrieval is a measured future enhancement, not a baseline dependency.

### Custom parsing pipeline

Not reused:

```text
packages/backend/src/codeanalyzer/
```

including the retired:

* scanner
* custom tree-sitter parsers
* graph builder
* metadata system
* old retrieval providers

Graphify replaces those responsibilities.

### Old CLI

The retired:

```text
codeanalyzer
packages/cli
```

is not part of the new desktop architecture.

### Docker

`docker-compose.yml` and the services it orchestrates remain historical/reference material only.

### Multi-user infrastructure

Not currently required:

* JWT authentication
* device-flow login
* Row-Level Security
* tenant isolation
* cloud synchronization
* centralized repository hosting
* account management

CodeAnalyzer is currently a single-user local desktop tool.

---

## When Postgres would return

Postgres is not rejected permanently.

It is simply inappropriate for the current deployment model.

A future architecture might look like:

```text
Alice ─┐
Bob ───┼── CodeAnalyzer Server ── PostgreSQL + pgvector
Jane ──┘
```

That becomes reasonable if the requirements change to:

* teams
* shared indexes
* remote access
* synchronization
* centralized persistence
* concurrent users
* server-side retrieval

At that point:

```text
PostgreSQL + pgvector
```

would likely be preferable to restoring separate Postgres + Qdrant infrastructure unless a concrete scale requirement justified a dedicated vector service.

That future server architecture should not influence the simplicity of the current desktop architecture.

---

## Open questions

### Graphify database integration

Confirm the exact supported Graphify behavior for:

* SQL schema-file parsing
* PostgreSQL introspection
* database extras
* graph merging

The UI should be built from confirmed Graphify capabilities rather than assumptions.

### Graph query strategy

Determine whether chat retrieval works better through:

```text
graphify query
```

or direct traversal/search of:

```text
graph.json
```

A hybrid may ultimately be best.

### Community labeling

Confirm and use Graphify's Ollama backend for offline community labels where supported.

The goal is to avoid placeholder names such as:

```text
Community 1
Community 2
```

without introducing an OpenAI dependency.

### FTS scope

Determine which textual data gives the highest value when indexed with SQLite FTS5:

* symbols
* docs
* comments
* Graphify reports
* community summaries
* filenames

### Embeddings

Evaluate semantic retrieval only after Graphify + FTS5 has been tested against a real question set.

If embeddings become necessary, prefer an embedded/local solution.

### Cache retention

Determine policy for old repository snapshots.

Possible choices:

* keep all
* keep last N
* keep snapshots referenced by chats
* automatically prune unreferenced old snapshots

Snapshots referenced by historical chat messages should not be silently removed without considering reproducibility.

---

## Target architecture

```text
┌──────────────────────────────────────────────────────────────────────┐
│                       CodeAnalyzer Desktop                           │
│                       Avalonia / .NET                                │
│                                                                      │
│   ┌─────────────┐     ┌─────────────┐     ┌────────────────────┐    │
│   │ Source      │     │ Graph       │     │ Persistent Chat    │    │
│   │ Selection   │     │ Viewer      │     │                    │    │
│   └──────┬──────┘     └──────▲──────┘     └─────────┬──────────┘    │
│          │                   │                      │               │
│          ▼                   │                      ▼               │
│   ┌─────────────┐            │             ┌───────────────────┐   │
│   │ Graphify    │            │             │ Retrieval Layer   │   │
│   │ Service     │            │             │                   │   │
│   └──────┬──────┘            │             │ Graphify + FTS5   │   │
│          │                   │             └─────────┬─────────┘   │
│          ▼                   │                       │             │
│   Graphify CLI               │                       ▼             │
│          │                   │               Provider Abstraction │
│          ▼                   │                  │      │      │    │
│   ┌─────────────────────┐    │                  ▼      ▼      ▼    │
│   │ Cached artifacts    │────┘          Ollama OpenRouter xAI Gemini │
│   │                     │                                       │
│   │ graph.json          │                                       │
│   │ graph.html          │                                       │
│   │ GRAPH_REPORT.md     │                                       │
│   └─────────────────────┘                                       │
│                                                                  │
│   ┌──────────────────────────────────────────────────────────┐   │
│   │                       SQLite                             │   │
│   │                                                          │   │
│   │ repositories                                             │   │
│   │ repository_snapshots                                     │   │
│   │ chat_sessions                                            │   │
│   │ chat_messages                                            │   │
│   │ app_settings                                             │   │
│   │ optional FTS5                                            │   │
│   └──────────────────────────────────────────────────────────┘   │
│                                                                  │
└──────────────────────────────────────────────────────────────────┘
```

---

## Architectural summary

The core system is intentionally small:

```text
Avalonia
+
SQLite
+
Graphify artifacts
+
Graphify CLI
+
LLM provider
```

SQLite handles **persistent application state**.

Graphify handles **code understanding and graph construction**.

Graphify files handle **cached graph artifacts**.

SQLite FTS5 can handle **lexical retrieval**.

Ollama or an optional hosted provider handles **LLM inference**.

The application does not re-run Graphify merely because the user switches chats or restarts the machine.

It does not require a server database.

It does not require a graph database.

It does not require a vector database before one has proven necessary.

The resulting design remains:

**native, local-first, persistent, offline-capable, cross-platform, single-user, and free of unnecessary infrastructure.**
