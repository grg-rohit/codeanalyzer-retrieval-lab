# Research Tool Architecture

> Companion to [architecture.md](architecture.md) (the product app) and
> [research-methodology.md](research-methodology.md) (the experiment
> methodology — hypotheses, metrics, limitations). This document covers how
> `research/CodeAnalyzer.Research` itself is built: an isolated Avalonia
> desktop tool, developed on its own `research` git branch, sharing no
> `ProjectReference` with the product app.

## Why isolated, and what "isolated" actually means

The original spec was explicit: don't redesign the product application,
don't replace Graphify, don't make Vector RAG part of the normal product
workflow. In practice that means:

- **No `ProjectReference` to `CodeAnalyzer.Desktop`.** Anywhere the research
  tool needs behavior that also exists in the product (Graphify
  orchestration, LLM providers, credential storage, file pickers), it's a
  standalone port — same real API details, same verified behavior, its own
  files. `GraphifyRunner` mirrors `GraphifyService`; the provider classes
  under `Services/Providers/` mirror the product's own.
- **A separate database** (`research.db`, not `codeanalyzer.db`) — see
  `Persistence/ResearchDatabase.cs`'s own doc comment. This matters
  concretely: research is developed on a branch that's switched to and from
  the product branch repeatedly, and a shared, version-tracked schema would
  risk migration-number conflicts the moment the two diverge.
- **One exception, deliberately**: OS-level credential storage
  (`Services/Credentials/`) uses the *exact same* target prefix and key
  names as the product app's own credential store (see
  `WindowsCredentialStore`'s doc comment). A Windows Credential Manager
  entry isn't git-scoped or schema-versioned — it's the same real API key
  either way — so sharing it means entering a Gemini/OpenRouter/xAI key
  once, not twice. This is a narrower, more deliberate exception to
  isolation than a shared database would be, not an inconsistency with it.

## UI shape: same interaction model as the product app, GUI-only

No batch "configure an experiment, click Run" screen, and no CLI usage
required anywhere — select a repository, click Index Repository, then chat.
Two panes:

```text
Setup (left)                    Chat (right)
─────────────                   ────────────
Repository                      Session list, + New Chat, Stats toggle
Answer model (provider + model) Turn transcript — Graph | Vector side by side
Embedding model                 Composer
Vector backend
Index Repository / Open Graphify / Load Benchmark / Export Report
```

A chat session **is** a `research_experiments` row; indexing happens once
per repository, and every question afterward is one chat turn that runs
both retrieval strategies and renders a Graph answer card next to a Vector
answer card — auto-saved as it happens, with inline 0–3 scoring writing
straight to `llm_answers.score` on click. See research-methodology.md for
why this chat-driven shape replaced the original spec's batch-experiment
screen.

**Scope decision reversed on request**: the graph-visualization WebView
pane was originally deliberately left out ("not essential to comparing
retrieval quality"). It's now embedded — same `Avalonia.Controls.WebView`
package/version and the same `Source`/`IsVisible` binding pattern as the
product app's own graph pane, showing the just-indexed repository's cached
`graph.html`. A "⛶ Hide/Show Graph" button in the chat header (ported from
the product app's `OnToggleGraphPane`, adapted to this window's column
indices) collapses the pane and lets chat expand to fill the freed space,
same column-manipulation approach as the product app for the same reason
(`ColumnDefinition` elements don't participate in Avalonia's XAML name
scope, so the root `Grid` needs `x:Name` and columns are addressed by
index). Two `GridSplitter`s make both the graph and chat panes resizable.
Not included: the product's node-search box and communities checklist —
those weren't part of this specific request, and the plain WebView already
supports Graphify's own in-page search/pan/zoom.

## Session list: global, cross-repository, click-to-reopen

`Chat.Sessions` is not scoped to whichever repository happens to be
selected — `ResearchChatRepository.GetAllSessions()` loads every session
across every repository ever indexed here (newest first, capped at 200),
the same way a normal chat app's conversation list shows every past
conversation regardless of what's currently open. Each `ChatSessionSummary`
now carries its own `Repository`, not just `Id`/`Name`/`CreatedAt`.

Selecting a session for a repository different from the one currently
active — by clicking it, or via the startup auto-select described below —
disposes the old `_currentVectorIndex`, resets graph-pane state, switches
`RepositoryPath` to that session's repository, and auto-triggers
`IndexRepositoryCommand`, which (per the indexing-persistence section
below) reuses the on-disk graph/vector cache when one already exists for
that repo+model+backend rather than rebuilding from scratch. Selecting a
session for the repository that's *already* active is a no-op beyond
loading its turns — no redundant re-index. `MainWindowViewModel` reacts to
this via `Chat.PropertyChanged` on `SelectedSession`, not a direct method
call, since the session list itself lives on `ResearchChatViewModel`.

On startup, `MainWindowViewModel.InitializeAsync()` loads all sessions and
auto-selects the most recent one, which — through that same
`SelectedSession`-changed handling — auto-reopens its repository and
index, mirroring the product app's own "remember and reopen the last
repository" behavior, just expressed at session granularity instead of a
single remembered path.

The turn transcript and the Stats panel both gate their visibility on
`Chat.SelectedSession is not null`, not on `Chat.IsIndexed` — a real bug
where an old session's already-loaded history and stats stayed invisible
behind an "indexing" check even though `LoadTurnsAsync` had already
populated them correctly underneath. `IsIndexed` still gates whether a
*new* message can be sent (`CanSend`), which is the only thing it should
ever have gated.

Verified via a real, read-only harness against the live `research.db`:
`GetAllSessions()` returns all 4 real user sessions with correct
`Repository` values, every one of those repository paths exists on disk,
and `GetSessionsForRepository` (still used by nothing in the UI directly
now, kept for potential reuse) agrees with `GetAllSessions()` filtered by
the same repository. The full click-in-the-GUI path (auto-switch,
auto-index, cache reuse) was verified by code reading plus this data-level
check, not by GUI automation — confirm visually in the running app.

## Retrieval layer

See `Retrieval/IRetrievalStrategy.cs` — every strategy is driven identically
by `ExperimentRunner`, so adding a method never touches the runner itself,
only the list passed into it:

- **`GraphRetrievalStrategy`** — wraps `GraphifyRunner` (a minimal
  standalone wrapper around the real `graphify` CLI, using
  `ProcessStartInfo.ArgumentList` throughout, never interpolated strings —
  the product app hit a real trailing-backslash argv bug from doing that).
  After indexing, `GraphStats` is populated by reading the just-built
  `graph.json` directly — verified against a real `graphify extract` +
  `cluster-only` run before writing this code (not assumed): the file is a
  networkx node-link export, so node/edge counts come from the top-level
  `nodes`/`links` arrays' lengths, and community count comes from the
  distinct `community` integer on each node (there's no separate top-level
  community-count field).
- **`VectorRetrievalStrategy`** — chunk (line-based, 40 lines/5-line
  overlap) → Ollama `/api/embed` → a pluggable `IVectorIndex`, chosen at
  index time: `InMemoryVectorIndex` (brute-force), `SqliteVecIndex` (the
  sqlite-vec SQLite extension), `FaissVectorIndex` (Meta's FAISS via the
  real FaissNet .NET binding), or `LangChainVectorIndex` (the real,
  official LangChain.NET vector store, `LangChain.Databases.Sqlite`'s
  `SqLiteVectorDatabase` run in-memory). All four were verified directly
  against real vectors before use and produce comparable cosine-distance
  values (0 = identical, ~1 = orthogonal) despite each library reporting
  distance differently internally — see research-methodology.md's "Method
  B" section for the exact conversions and the one deliberately-accepted
  dependency trade-off (LangChain's package). `IVectorIndex.Count` reports
  real chunks-indexed for the Setup/Stats display.
- **`GrepGlobReadRetrievalStrategy`** ("Direct") — no index at all;
  `IndexRepositoryAsync` is a genuine no-op. The answer model itself
  explores the repository through a bounded, plain-text ReAct loop over
  real `grep`/`glob`/`read` operations — see research-methodology.md's
  "Method C" for the full design and a real, verified example of the
  result being highly dependent on the selected model's own agentic
  tool-use ability, not a fixed baseline.

Adding "Direct" generalized the turn/persistence plumbing that used to
hardcode exactly two named answers (Graph, Vector) into a list — see
`TurnViewModel.Answers`, `SavedTurn.Answers`, and
`ResearchChatRepository.AddTurn(..., IReadOnlyList<ExperimentResult>)`. A
fourth method needs no further changes there; `MainWindow.axaml`'s
per-turn card list is a plain `ItemsControl` over `Answers` inside a
`UniformGrid`, so it renders however many methods ran without XAML
changes either.

## Answer-generation provider abstraction

`ExperimentRunner` no longer talks to a single hardcoded Ollama client —
it takes any `ILLMProvider` (`Services/Providers/`), ported standalone from
the product app: `OllamaProvider`, `GeminiProvider` (standalone — Gemini's
API shape has no OpenAI-compatible parts), and `OpenAiCompatibleProvider`
with `OpenRouterProvider`/`XaiProvider` subclasses. `LlmProviderExtensions.GenerateAsync`
collects `StreamChatAsync`'s chunks into a single string the research
pipeline persists (it needs a complete answer for `research.db`, not a live
token stream for a UI) — a second overload accepts a full message list
rather than one prompt, needed by `GrepGlobReadRetrievalStrategy`'s
multi-round ReAct loop, which must preserve conversation history across
rounds.

**Load-bearing constraint**: the same selected provider/model answers
*every* method's side of every turn (Graph, Vector, and Direct's own
exploration loop) — switching providers changes which LLM answers future
turns, but never lets different methods use different models. See
`ExperimentRunner`'s own doc comment: if the methods were answered by
different LLMs, a difference between their answers could be the LLM
talking, not the retrieval method, which would break the actual comparison
this tool exists to make.

**Known gap**: only Ollama's answer-generation path has been exercised
against a real running instance. Gemini/OpenRouter/xAI are ported from the
product app's own already-verified implementations (same real API
behavior, including Gemini's HTTP-400-for-bad-key quirk), but no real API
key was available in this environment to run a live `StreamChatAsync`
against them from the research tool itself — same category of gap the
product app's own OpenRouter/xAI integration has had since it was built.

## Persistence

`research.db`, `research_experiments`/`research_questions`/
`retrieval_results`/`llm_answers` — see research-methodology.md for the
table shapes. `retrieval_results`/`llm_answers` originally had
`method CHECK(method IN ('Graph', 'Vector'))`, baked in before "Direct"
existed; adding a third method needed the first real schema migration this
database has ever required (`ResearchDatabase.RelaxMethodCheckConstraintIfNeeded`)
— `CREATE TABLE IF NOT EXISTS` alone is a no-op against an already-existing
table, so simply editing the schema text in code would have left every
existing database's old constraint in place and rejected every "Direct"
row at insert time. The migration detects the old constraint via
`sqlite_master` and only then performs SQLite's standard rebuild-and-copy
procedure (there's no `ALTER TABLE ... DROP CONSTRAINT`); verified directly
against this machine's own `research.db` — including a real pre-existing
session from actual use, not just this branch's test data — with a manual
backup taken first and the real session confirmed intact afterward.

## Indexing persistence across app restarts

Originally every "Index Repository" click unconditionally redid everything
— Graphify extraction and every embedding call — even if nothing had
changed since the last run, including across app restarts. Now:

- **Graph**: `GraphRetrievalStrategy.IndexRepositoryAsync` skips
  `graphify extract`/`cluster-only` entirely when `graphify-out/graph.json`
  already exists for the repository.
- **Vector**: `sqlite-vec` and LangChain both already run on SQLite
  internally — pointing them at a real file (`VectorIndexCache`, under
  `%LOCALAPPDATA%\CodeAnalyzer\research-index-cache\`, keyed by a SHA-256
  hash of repository path + embedding model + backend, sibling to
  `research.db`, never inside the target repo or touching
  `codeanalyzer.db`) instead of `:memory:` means the embeddings themselves
  survive a restart. `VectorRetrievalStrategy.IndexRepositoryAsync` checks
  `vectorIndex.Count > 0` at the very top and skips re-chunking/re-embedding
  entirely when a reopened file already has rows — `SqliteVecIndex` reloads
  its rowid→CodeChunk map from a companion `chunk_metadata` table on
  construction (vec0's own virtual table only stores the embedding, never
  the chunk's file/lines/text); `LangChainVectorIndex` needs no companion
  table since `SearchAsync` already reconstructs each CodeChunk from the
  response's own Text/Metadata — it only needed a `knownChunkCount` seed
  (from the cache manifest) since `IVectorCollection` exposes no row-count
  method. **In-memory and FAISS stay session-only, deliberately** — neither
  has a natural on-disk form the way the two SQLite-backed ones do, and
  persistence would cut against their appeal as the lightweight, zero-setup
  options.
- **A real bug found via this work, not assumed**: disposing a
  `SqliteConnection` doesn't release its OS file handle —
  Microsoft.Data.Sqlite pools connections by default, so a "Rebuild Index"
  immediately after an "Index Repository" in the same session threw a real
  `IOException` trying to delete a file whose connection was only
  logically closed. Fixed with `SqliteConnection.ClearAllPools()` in
  `VectorIndexCache.DeleteCache`. A related, quieter version of the same
  gap — nothing ever disposed the *previous* index run's `IVectorIndex`
  before building a new one — is fixed by `MainWindowViewModel` tracking
  `_currentVectorIndex` and disposing it before every re-index, rebuild, or
  repository switch.
- **No staleness detection** — real code changes since the last index
  aren't noticed automatically; "Rebuild Index" (deletes `graphify-out/`
  and the current backend's cache file, then re-indexes) is the only way to
  pick those up. Same category of known gap as the product app's own
  non-Git staleness detection.

Verified end-to-end, not just compiled: a fresh index, a same-session
re-index (confirmed instant, zero embedding/extraction time), a
same-session Rebuild (confirmed real work happened again, and confirmed no
file-lock exception), and a brand-new `MainWindowViewModel` instance
afterward (simulating a real restart) correctly reusing the just-rebuilt
cache with real, correct search results.

## Ollama model management

`Services/Providers/OllamaModelControl` — verified directly against a live
Ollama instance before wiring in: `POST /api/generate {model, keep_alive:0}`
unloads a model immediately (confirmed via `ollama ps` showing it move to
"Stopping..."), and `POST /api/pull {model, stream:true}` streams real
NDJSON download progress. Exposed in the UI as "Stop Model" (both the
Ollama answer model and the embedding model — the latter always relevant
since embedding always runs on Ollama regardless of answer-provider
choice) and, for the Ollama answer model specifically, an editable
dropdown of common code models (`MainWindowViewModel.AnswerModelOptions`,
each an `OllamaModelOption` with its own `IsInstalled` flag refreshed from
one `/api/tags` call) with a checkmark per already-installed entry and an
"Install Model" action (real streamed progress bar, cancellable via a
`CancellationTokenSource`) for ones that aren't.

Added this round: `ResearchChatRepository.GetAggregateStatsForSession`/
`GetAggregateStatsForRepository`, which power the Stats panel. These
deliberately aggregate in C#, not via SQL `AVG()`/`json_extract()` —
`filePrecision`/`fileRecall`/`symbolRecall` live inside each row's
`retrieved_items_json` (and can be JSON `null` for "no expected files"), so
reusing the same parsing `GetTurnsForSession` already does avoids depending
on the SQLite build's JSON1 support for an equivalent, harder-to-verify
SQL-side computation.

**Testing this tool**: if you write a verification harness against
`research.db`, never delete "everything in `research_experiments`" as
cleanup — list the rows first and delete only the exact session ID your
harness created. `research.db` can hold real sessions from real use
alongside test data, and a blanket delete can't be undone (no `.db-wal`
survives a checkpoint to recover from). This was learned the costly way
during this branch's own development.

## Real stats, not placeholders

The `IndexingStats` record (`Evaluation/IndexingStats.cs`) is returned by
`ExperimentRunner.IndexAsync` — real node/edge/community counts from
Graphify's own output, real chunk count and per-strategy indexing
milliseconds, surfaced in the Stats panel and in "Export Comparison
Report" (a real Markdown export via `MainWindowViewModel.BuildMarkdownReport`,
not a placeholder button). An earlier draft of this tool's UI had a middle
column of hardcoded strings ("Nodes, edges, relationships") that never
reflected the real graph regardless of what was indexed — that column no
longer exists; everything shown now traces back to a real query or a real
just-completed indexing run.

## Open Graphify

Repurposed from a `graphify --help` dependency ping (redundant with Index
Repository's own failure message) into opening the just-built
`graphify-out/graph.html` via the OS's default handler
(`Process.Start(UseShellExecute: true)`) — the same as double-clicking it
in a file browser. No embedded WebView; that remains the separately-flagged,
larger scope decision this tool isn't taking on.
