# CodeAnalyzer Research Architecture

Current implementation on `research_v3`, reviewed 6 December 2026.
Product application: [architecture.md](architecture.md).

## Scope and Isolation

`research/CodeAnalyzer.Research` is a .NET 10/Avalonia desktop research tool
comparing five repository question-answering configurations. It has its own
Graphify wrapper, provider adapters, view models, and SQLite database, without
a `ProjectReference` to `CodeAnalyzer.Desktop`.

It intentionally shares the product's credential-store target/key convention
so an existing provider key can be reused. It does not share product tables
or snapshot caches. The GUI supports setup, indexing, graph inspection,
questions, benchmark loading, manual scoring, statistics, and report export.

## Component Map

| Component | Responsibility |
|---|---|
| `Views/MainWindow*` | Native shell, page composition, graph placement and owned confirmations |
| `Views/Pages/`, `Views/Controls/` | Research comparison, repository, settings, analytics, benchmark and graph views |
| `MainWindowViewModel.Workbench.cs` | Navigation, session filtering, active/draft configuration and busy guards |
| `Styles/`, `Presentation/` | Shared visual tokens, focus styles, metric formatting |
| `MainWindowViewModel.cs` | Repository/model/backend selection, index lifecycle, benchmark/export |
| `MainWindowViewModel.Setup.cs` | Dependency checks and installation actions |
| `ResearchChatViewModel` | Global sessions, turn lifecycle, runner, scoring and aggregate views |
| `Evaluation/ExperimentRunner.cs` | Sequential indexing and retrieval/answer execution |
| `Retrieval/IRetrievalStrategy.cs` | Index, retrieve, sources, optional execution log contract |
| `Retrieval/IVectorIndex.cs` | Vector insertion, search, count, backend identity, disposal |
| `Embeddings/` | Deterministic line chunking and Ollama embedding requests |
| `Services/Providers/` | Common answer provider interface and implementations |
| `Persistence/` | Research database, session/results repository, vector cache |

## Startup and Dependency Repair

The desktop shell has a collapsible navigation rail and dedicated Research,
Repository, Graph, Statistics, Benchmarks and Settings destinations. Setup repair
opens Settings automatically. Repository actions retain Continue/Fresh/Cancel;
Fresh Index and session deletion now use owned confirmation dialogs.

Research presents a selected question, A–E summaries and Single/Compare 2/All
results views. These only select visible results; every configured retrieval
method still runs. Two answers stack at narrower widths. Sources, diagnostics
and execution logs expand beneath selectable Markdown answers. Markdig parses
Markdown into native selectable controls; Lucide supplies icons. Code can be
copied, while HTML and remote images are not executed.

One NativeWebView is retained across inspector/explorer placement. Graphify's
own HTML supplies search, community controls and graph interactions. Inspector
visibility adapts to available width without changing the selected repository.

Statistics retains Current Chat/Repository scope and adds numerical latency/
context bars. Missing metrics display N/A. Benchmarks exposes current question,
completed/failed counts and processed progress, alongside existing JSON loading,
sample generation and Markdown export.

Active runner configuration is displayed separately from editable settings.
Changes require Continue Index before another send. Busy guards prevent UI
session/configuration changes during preparation, benchmark execution or answering.
Saved score hydration preserves zero versus null without a database update.

See [redesign verification](ui-redesign/IMPLEMENTATION-STATUS.md) for actual checks
and remaining native desktop validation. The isolated headless UI harness does
not verify the native WebView, real providers or persisted-session behavior.

Startup checks `graphify --version` and Ollama's local `/api/tags` endpoint.
The dependency panel opens when either tool is unavailable and can always be
opened manually. Indexing rechecks dependencies and stops with a setup message
until both are ready, including when a hosted answer provider is selected:
embeddings still use Ollama.

- **Install Ollama** opens the official download page; the user completes
  installation and starts the application.
- **uv installation** opens uv's installation instructions.
- **Install Graphify** checks uv and runs `uv tool install graphifyy`.
- **Recheck dependencies** refreshes live status after installation or repair.

`DependencySetup.Resolve` searches process PATH, refreshed Windows user/machine
PATH, the common Windows Ollama directory, and the user's `.local/bin`.
`GraphifyRunner` uses that resolver for real extraction and query calls too.
Setup subprocesses have explicit timeouts. Installers are not automatically
executed on launch, and runtime installation does not install embedding or
answer models.

All historical sessions load on startup, with the most recent selected.
Selecting another repository's session switches repository state and attempts
to reopen its index. Prior history and statistics can be read without a new
successful index; sending questions requires an active indexed runner.

## Indexing and Question Execution

```text
Repository + model/backend selection
    -> dependency readiness
    -> index each configured strategy sequentially
    -> active runner + indexing statistics

Typed or benchmark question
    -> strategy A: retrieve -> diagnostics -> final answer
    -> strategy B: retrieve -> diagnostics -> final answer
    -> strategy C: retrieve -> diagnostics -> final answer
    -> strategy D: retrieve -> diagnostics -> final answer
    -> strategy E: retrieve -> diagnostics -> final answer
    -> show each answer as its method completes
    -> persist completed answers when the run finishes or a later method fails
```

`ExperimentRunner` awaits each strategy in order; methods do not run concurrently.
The UI inserts a loading turn immediately. The runner invokes a completion
callback after each method's final answer, before starting the next method.
Completed answer cards appear immediately while the loading status remains for
the rest of the run. This is per-method delivery, not token streaming or parallel
execution. At completion the available answers are persisted together. If a later
method fails, earlier completed answers remain visible and are saved as a partial
turn; the benchmark question is still counted as failed. Scoring is disabled until
the answer has been attached to its saved question. A database failure leaves the
visible answers marked unsaved and scoring disabled.

The selected answer provider/model and final prompt template are common to all
methods within a runner. Direct and Hybrid additionally call that model during
exploration. Context, internal prompts, call count, corpus coverage, and costs
therefore differ across configurations. The final prompt asks for answers based
only on supplied repository context, with abstention when unsupported.

## Retrieval Strategies

| Method | Preparation | Question-time behavior |
|---|---|---|
| A: Graph | Build or reuse Graphify graph | `graphify query`; source paths recovered from `src=` markers |
| B: Vector | Line chunks, embeddings, selected vector index | Query embedding, cosine-distance top-five retrieval |
| C: Direct | No index | Bounded model-directed grep/glob/read exploration |
| D: Vector+Graph (Agentic) | Build or reuse graph | Graph candidates, local vector ranking, bounded tool exploration |
| E: Vector (graph-symbol) | Graph-derived chunks, fallbacks/manifests, in-memory embeddings | Size-dependent vector retrieval over all indexed chunks |

### A: Graph

`GraphRetrievalStrategy` composes `GraphifyRunner`. Extraction runs
`graphify extract <repository> --code-only`, followed by
`cluster-only <repository> --no-label`, unless the repository already contains
`graphify-out/graph.json`. Node, edge, and community counts are read from the
graph's nodes, links, and community attributes.

Queries delegate to Graphify rather than implementing an in-app traversal.
Seed matching and empty-query behavior depend on Graphify. A no-result message
can be returned as context without a process error or source markers.

### B: Line-Window Vector Retrieval

`CodeChunker` walks supported source files in deterministic order, excluding
build/dependency directories. It constructs 40-line windows with five-line
overlap. Ollama embeds chunk text in batches of 16 through `/api/embed`.
Question-time search returns up to five nearest chunks.

The backend is recorded separately from the method name:
- `InMemoryVectorIndex`: exact cosine-distance scan, session-only.
- `SqliteVecIndex`: SQLite vec0 search with cosine distance and metadata table.
- `FaissVectorIndex`: normalized vectors and squared-L2/2 distance conversion.
- `LangChainVectorIndex`: SQLite-backed store with normalized Euclidean-distance
  conversion to comparable cosine distance.

These are implementation choices, not separately numbered retrieval methods.

### C: Direct Exploration

`GrepGlobReadRetrievalStrategy` performs no indexing. The selected model uses a
plain-text ACTION/OBSERVATION protocol with grep, glob, and bounded file reads,
up to six rounds. File operations exclude common generated/dependency folders,
and reads enforce repository containment.

The accumulated exploration transcript becomes context for the common final
answer call. Parser cleanup handles common quoting and leading search flags;
malformed model-generated operations can still reduce retrieval quality.
A correction discourages stopping before any action has run, within the round
budget. This baseline measures the model's tool-use behavior as well as search.

### D: Graph-Seeded Hybrid Retrieval

1. Query Graphify and retain graph context and reported source paths.
2. Construct symbol-anchored chunks from candidate files; if no candidate chunks
   result, fall back to line chunking. When candidates exist, supported manifest
   chunks are also added, regardless of graph candidate membership.
3. Embed these chunks and the question into a throwaway in-memory index.
   Rank by cosine distance and select
   `clamp(ceil(chunkCount * 0.01), 5, 40)` chunks.
4. Explore with grep/glob initially limited to the selected seed files.
   Reads remain unrestricted by that candidate set, subject to path containment.
5. Accept escalation after at least two failed restricted searches. With no seed
   files, exploration starts repository-wide.

Ranking is vector similarity within the candidate corpus, not numerical fusion
of graph and vector scores. The graph and vector seed are retained in the final
context alongside the tool transcript, even when exploration adds no evidence.

The loop permits up to six rounds and computes a soft time budget:
`clamp(10 + graphNodes / 200, 10, 45)` seconds using integer node division.
The elapsed-time check occurs between iterations and cannot interrupt an
in-flight model request. Escalation and corrective replies consume rounds.
Repeated failed search actions are blocked, and a corrective message asks for
a real search after escalation when budget permits.

Sources include graph candidates, seed sources, and tool-touched files;
they do not represent only evidence newly discovered by tools.

### E: Graph-Symbol Vector Retrieval

`GraphSymbolChunker` reads Graphify symbol starts and filters callable nodes.
Chunk ends are estimated from the next symbol start, capped at 120 lines;
the final symbol uses a 40-line tail window. Graph-referenced source files
without usable symbols receive a fallback covering their first 40 lines.
This is not exact AST end-boundary extraction or complete module coverage.

`ManifestChunker` adds supported infrastructure/manifests using 200-line
windows with 20-line overlap. E embeds the combined corpus at indexing time
into its own in-memory index. It retrieves
`clamp(ceil(totalChunks * 0.01), 5, 40)` chunks at question time.

Graphify supplies chunk anchors; E does not traverse graph relationships per
question or run an agentic loop. Its index is rebuilt per indexing run and is
not controlled by B's backend selector. Symbol chunks need not be fewer than
line chunks for every repository.

## Index Persistence and Cancellation

Graph artifacts remain under the selected repository's `graphify-out/`.
B's sqlite-vec and LangChain caches live under
`CodeAnalyzer/research-index-cache/` in platform application data.
A cache key combines repository path, embedding model, and backend; manifests
record chunk count and index date. In-memory and FAISS are session-only.

B resumes at the existing index count and reuses the current instance on a
same-session retry when model/backend match. Resume assumes unchanged source
content and deterministic chunk order. E is rebuilt separately; Hybrid's
per-question ranking index is temporary.

**Continue Index** follows this reuse/resume path. **Cancel Indexing** requests
cancellation and retains completed work. **Fresh Index** disposes the current
vector index, deletes the repository's `graphify-out/` and selected persistent
backend cache, then indexes again. SQLite pools are cleared before cache deletion.
There is no automatic source-change detection; caches can be stale until rebuilt.

## UI, Benchmark, and Report Flow

The window has a setup sidebar, a resizable/hideable graph WebView, and a chat
workspace. Graphify's embedded HTML provides its own graph interactions.
**Open Graphify** also opens `graph.html` using the OS default handler.

Sessions are global across repositories, with rename/delete and reopen.
The stats panel switches between Current Chat and Repository aggregation.
Each completed turn renders one card per method with sources, diagnostics,
available tool logs, answer text, and optional 0-3 human scoring.

**Load Benchmark** reads a JSON array, creates a new session, and sends each
question through the same turn path. The selected repository must be indexed;
the benchmark is not an automatic multi-repository execution engine.
**Generate Sample Benchmark** saves an editable JSON template. Minimal shape:

```json
[
  {
    "repository": "C:/path/to/repository",
    "question": "How does authentication work?",
    "expectedFiles": ["src/auth.py"],
    "expectedSymbols": [],
    "difficulty": "medium"
  }
]
```

Difficulty is stored as a string; examples are not a validated difficulty scale.
Expected paths must be authored for the selected repository. Unannotated
questions can run but do not yield meaningful expected-evidence metrics.
**Export Comparison Report** writes session/indexing statistics and per-turn
answers to a chosen Markdown file.

## Metrics and Interpretation

Pilot follow-up: Direct and Hybrid share a narrow tool parser accepting explicit
ACTION lines or one standalone bare/fenced command. Wrapping quotes/backticks and
conventional leading search flags are normalized. Prose, multiple bare commands
and shell chains are rejected; commands still dispatch to internal file tools,
never a shell. Both loops stop repeated searches before executing them again;
Hybrid keys this check by restricted versus repository-wide scope. This changes
pilot exploration behavior and should be evaluated separately from earlier runs.
Hybrid normalizes both graph candidate paths and symbol chunk paths before
filtering, preserving symbol seeds on Windows rather than accidentally falling
back to line chunks. Fixture checks cover bare/fenced commands, backticks,
repetition and actual mixed-separator symbol selection. Round limits and
final-answer prompts are unchanged.

### Observation logs

All five methods now expose observation logs in the answer panel and Markdown
comparison export. The existing executionLog field in retrieved-items JSON stores
them alongside each completed result; no schema migration is required. Older
answers retain only the logs that were recorded when they ran.

Graph records the query path, extracted source count and a bounded CLI-output
preview. Vector methods record index size, requested/returned top K, ranked
file/line/symbol metadata and cosine distances. Direct records its automatic
listing, parsed actions, actual tool observations, corrective prompts and stop
reason. Hybrid additionally records graph/seeding results, scope changes,
blocked searches and budget termination. Model replies without a parsed action
are explicitly labeled as replies, not executed commands.

The runner appends context word/source counts and final-generation completion.
Logs are separate diagnostics, never added to retrieval context or model prompts.
Text previews are capped and marked when truncated. Source references and glob
matches are not proof of file-content reads, and distances are not confidence
scores. Logs describe observed behavior; they do not establish answer correctness.

- `LatencyMs` times retrieval only, including exploration-model calls in C/D;
  final synthesis time is excluded.
- `ContextTokens` is a whitespace word count, not actual model tokens.
- File metrics normalize separators and use case-insensitive substring matches.
  Matched retrieved paths divided by expected-path count can overcount recall.
- Symbol recall matches symbol names in source paths, not definitions or content.
- Missing expectations produce missing metrics; optional human scores are not
  automatically inferred.
- Equal file metrics do not establish equal supplied context or answer quality.
  Graph source retention can obscure Hybrid's incremental evidence contribution.
- Fixed sequential order and cache/model warm-up affect timing. Existing
  observations do not establish statistical superiority or universal scaling.

## Providers, Models, and Credentials

Answers support Ollama, Gemini, OpenRouter, and xAI behind `ILLMProvider`.
Exploration and final synthesis use the runner's chosen model. Changing UI
provider configuration alone does not mutate an already-created runner.

Embedding always uses Ollama. Model management supports answer-model discovery,
installation with streamed progress/cancellation, and manual model unloading.
Indexing best-effort unloads the Ollama answer model before embedding to free
resources. Window shutdown requests unloading of the configured embedding model
and, when applicable, answer model, bounded by a shared cancellation deadline.

API keys use the same OS credential target names as the product, never research
database fields. Provider adapters are standalone research files.

## Research Database and Local Paths

`ResearchDatabase` opens `research.db` with WAL and foreign keys enabled.
Tables are `research_experiments` (sessions), `research_questions`,
`retrieval_results`, and `llm_answers`.
Retrieved-items JSON holds source/metric/backend/log metadata. Answers and
optional scores are stored separately. A compatibility migration removes the
original Graph/Vector-only method constraint from existing databases.

The application-data root follows the same OS convention as the product:
Windows LocalAppData, macOS Application Support, or Linux XDG_DATA_HOME with
the user-local fallback. Product and research databases remain separate.
Do not clear real user sessions during verification; remove only test-owned rows.

## Build and Release

The research project explicitly pins Microsoft.SemanticKernel.Core 1.71.0,
overriding the older transitive version brought by LangChain.Databases.Sqlite.
This addresses CVE-2026-25592 / GHSA-2ww3-72rp-wpp4. Compatibility checks cover
LangChain insertion/search, metadata, cosine-distance conversion and reopening
test-owned SQLite vector data. The post-upgrade NuGet audit, including transitive
packages, reported no known vulnerable packages from the configured NuGet source.
This is an advisory-database check, not a guarantee of absence of vulnerabilities.

```powershell
dotnet build research/CodeAnalyzer.Research/CodeAnalyzer.Research.csproj
dotnet run --project research/CodeAnalyzer.Research
```

`.github/workflows/research-release.yml` builds and publishes self-contained
Windows x64 artifacts with .NET 10. It always packages a ZIP and includes a
standalone EXE only when no required runtime sidecars remain. Extract the whole
ZIP when distributed. Ollama and Graphify remain external runtime dependencies.

The workflow listens to main/research branch pushes, v-prefixed tags, and manual
dispatch. Its job condition allows the public repository or the named research
branches. GitHub Release publication is restricted to
`grg-rohit/codeanalyzer-retrieval-lab` and v-prefixed tag pushes.
A branch build uploads artifacts; it does not update an existing release.
Tag pushes in the source repository can be skipped by that job condition.

## Known Boundaries

This is a comparison instrument, not a self-learning multi-agent assistant.
Adaptive repository memory, reusable learned skills, explicit delegated planning,
complete structured trajectories, and randomized repeated-run orchestration are
not implemented. Source inclusion, model tool competence, parser behavior, and
external Graphify versions all affect results. Clean-machine installer verification
is separate from a successful application build.
