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

**Deliberately out of scope**: the product's graph-visualization WebView
pane (node search, communities panel) — not essential to comparing
retrieval quality, which is this tool's actual purpose.

## Retrieval layer

Unchanged in shape from earlier in this branch's history — see
`Retrieval/IRetrievalStrategy.cs`:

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

## Answer-generation provider abstraction

`ExperimentRunner` no longer talks to a single hardcoded Ollama client —
it takes any `ILLMProvider` (`Services/Providers/`), ported standalone from
the product app: `OllamaProvider`, `GeminiProvider` (standalone — Gemini's
API shape has no OpenAI-compatible parts), and `OpenAiCompatibleProvider`
with `OpenRouterProvider`/`XaiProvider` subclasses. `LlmProviderExtensions.GenerateAsync`
collects `StreamChatAsync`'s chunks into the single string the research
pipeline persists (it needs a complete answer for `research.db`, not a live
token stream for a UI).

**Load-bearing constraint**: the same selected provider/model answers
*both* the Graph and Vector side of every turn — switching providers
changes which LLM answers future turns, but never lets the two sides use
different models. See `ExperimentRunner`'s own doc comment: if Graph and
Vector were answered by different LLMs, a difference between the two
answers could be the LLM talking, not the retrieval method, which would
break the actual comparison this tool exists to make.

**Known gap**: only Ollama's answer-generation path has been exercised
against a real running instance. Gemini/OpenRouter/xAI are ported from the
product app's own already-verified implementations (same real API
behavior, including Gemini's HTTP-400-for-bad-key quirk), but no real API
key was available in this environment to run a live `StreamChatAsync`
against them from the research tool itself — same category of gap the
product app's own OpenRouter/xAI integration has had since it was built.

## Persistence

`research.db`, `research_experiments`/`research_questions`/
`retrieval_results`/`llm_answers` — unchanged schema from
research-methodology.md. Added this round: `ResearchChatRepository.GetAggregateStatsForSession`/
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
