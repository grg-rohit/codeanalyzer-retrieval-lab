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

- **`HybridRetrievalStrategy`** ("Vector+Graph (Agentic)") — a 3-tier
  method combining Graph and Vector's macro-level narrowing with Direct's
  agentic exploration, rather than any one of them alone. See its own
  subsection below for the diagram, the Tier 3 implementation, and the
  real bug found while verifying it.
- **`GraphSymbolVectorRetrievalStrategy`** ("Vector (graph-symbol)") — same
  embed-then-search shape as `VectorRetrievalStrategy`, but chunks come
  from `GraphSymbolChunker` reading Graphify's own `graph.json` symbol
  nodes (real function/class boundaries) instead of `CodeChunker`'s
  arbitrary 40-line windows — see research-methodology.md's "Method E" for
  the full design, the real `_callable`-filtering bug found and fixed, and
  a verified real result (68 clean function chunks vs. 10,261 line chunks
  for the same repository, ~150x fewer embed calls).

Adding a method generalized the turn/persistence plumbing that used to
hardcode exactly two named answers (Graph, Vector) into a list — see
`TurnViewModel.Answers`, `SavedTurn.Answers`, and
`ResearchChatRepository.AddTurn(..., IReadOnlyList<ExperimentResult>)`. A
new method needs no further changes there; `MainWindow.axaml`'s
per-turn card list is a plain `ItemsControl` over `Answers` inside a
`UniformGrid`, so it renders however many methods ran (now four) without
XAML column changes.

## `HybridRetrievalStrategy` in depth ("Vector+Graph (Agentic)")

```text
                              question
                                 │
                                 ▼
 ┌─────────────────────────────────────────────────────────────────────┐
 │ TIER 1 — Hybrid RAG scope filtering                                  │
 │                                                                       │
 │  GraphRetrievalStrategy (composed, not duplicated)                   │
 │     graphify query  ──►  candidate file list (raw, POSIX-style)      │
 │                              │ NormalizePath (/ → OS separator)      │
 │                              ▼                                       │
 │  CodeChunker.ChunkFiles(candidates)  ──►  chunks (ONLY these files)  │
 │                              │                                       │
 │                              ▼                                       │
 │  Ollama /api/embed  ──►  throwaway InMemoryVectorIndex.SearchAsync   │
 │                              │  (top SeedTopK = 5, bypasses          │
 │                              │   IVectorIndex's 4-backend selection) │
 └──────────────────────────────┼───────────────────────────────────────┘
                                 ▼
                  seedFiles (candidates) + seed context text
                                 │
                                 ▼
 ┌─────────────────────────────────────────────────────────────────────┐
 │ TIER 2 — Bound agent tool loop (allowedFiles = HashSet<string>)      │
 │                                                                       │
 │   loop, up to MaxToolRounds = 6:                                     │
 │     model emits ONE "ACTION: <verb> <args>" line                     │
 │       grep <text>   → matches only within allowedFiles               │
 │       glob <pattern>→ filters only within allowedFiles               │
 │       read <path> a b → never restricted                             │
 │       escalate <reason> → see Tier 3                                 │
 │     result appended as "OBSERVATION:" for the next round             │
 │     no ACTION line in the reply  ⇒  model considers itself done      │
 └──────────────────────────────┬────────────────────────────────────────┘
                                 │
                    ACTION: escalate <reason>
                                 │
                                 ▼
 ┌─────────────────────────────────────────────────────────────────────┐
 │ TIER 3 — Dynamic error-correction (allowedFiles = null)              │
 │                                                                       │
 │   same loop, same round budget (escalating consumes a round) —       │
 │   grep/glob now walk the WHOLE repository tree                       │
 │   (same file-walk EnumerateFiles Direct uses), recovering files      │
 │   Tier 1's graph traversal never linked (e.g. an unimported          │
 │   "orphan" file) — re-injected as OBSERVATIONs into the same loop    │
 └──────────────────────────────┬────────────────────────────────────────┘
                                 ▼
              seed context (Tier 1) + full ACTION/OBSERVATION
                    transcript (Tier 2/3) = "context"
                                 │
                                 ▼
              ExperimentRunner's usual single final-answer call
                    (same BuildPrompt + GenerateAsync every
                     other method already goes through — no
                     special-casing needed for this method)
```

### Tier 1 — implementation

`IndexRepositoryAsync` composes a `GraphRetrievalStrategy` instance and delegates entirely to its
`IndexRepositoryAsync` (build-or-reuse `graphify-out/graph.json` — no duplicated Graphify logic) —
deliberately does *no* embedding at index time, since the whole point is a cheap index and
targeted, per-question embedding only. `RetrieveContextAsync` then calls the composed strategy's
own `RetrieveContextAsync`/`GetRetrievedSources()` to get the graph-pruned file list, normalizes
its paths (see "Path-separator normalization" below), and hands that list to
`ScoreCandidateFilesAsync`: `CodeChunker.ChunkFiles` (a new method, extracted from
`ChunkRepository`'s per-file loop — deliberately skips the extension allowlist, since these files
are already graph-verified as relevant) chunks *only* the candidates, `OllamaEmbeddingClient` embeds
them in batches of 16 (same batching `VectorRetrievalStrategy` uses), and a throwaway
`InMemoryVectorIndex` — built fresh, thrown away after the call — scores them, bypassing
`IVectorIndex`'s pluggable-backend selection entirely (none of the four backends support
filtered/scoped search, and FAISS/LangChain have no clean metadata-filter API to add one to). The
top `SeedTopK = 5` chunks' distinct files become `seedFiles`; their text becomes the seed context.

### Tier 2/3 — implementation

Both tiers are the *same* loop and the *same* `HashSet<string>? allowedFiles` field — Tier 2 is
simply "loop while `allowedFiles` is non-null," Tier 3 is "loop after it becomes `null`." Concretely
(`HybridRetrievalStrategy.RetrieveContextAsync`):

- `allowedFiles` starts as `seedFiles.ToHashSet(OrdinalIgnoreCase)` (or `null` outright if Tier 1
  found zero candidates, in which case the loop starts already unrestricted — Tier 3 becomes the
  only path, matching "graph pruning found nothing" as a legitimate all-repo fallback rather than a
  dead end).
- Each round, `ParseAction` extracts one `(Verb, Args)` from the model's reply. If the verb is
  `escalate`, the handler doesn't call `ExecuteAction` at all — it directly sets
  `allowedFiles = null`, appends `[TOOL] Escalating to repository-wide search: {reason}` to the
  execution log, and synthesizes a fixed observation ("Scope unlocked…") rather than running a real
  search — escalation is a pure scope change, not itself a lookup.
- `Grep`/`Glob` both branch on whether `allowedFiles` is `null`: restricted, they iterate
  `allowedFiles` directly (a handful of known paths — genuinely cheap, no tree walk, matching Tier
  2's "don't touch the whole repo" goal) and use `FileSystemName.MatchesSimpleExpression` for glob's
  filename matching; unrestricted, they fall back to the same `EnumerateFiles` stack-based tree walk
  `GrepGlobReadRetrievalStrategy` (Direct) uses, with the same `ExcludedDirectoryNames` set
  (`bin`/`obj`/`node_modules`/`.git`/etc.). `Read` never checks `allowedFiles` at all — reading a
  path the model already has isn't a scope concern, restricted or not.
- Restricted responses append a scope note (`"... (restricted to candidate files — ACTION: escalate
  to search the whole repository)"`) so a genuinely-empty restricted result *tells the model itself*
  that escalating is the next available move, rather than leaving it to infer that from silence.
- The round budget (`MaxToolRounds = 6`) is shared across both tiers — escalating consumes a round
  like any other action, so a model that escalates late has fewer rounds left to actually use the
  unlocked scope. This was a deliberate simplicity choice (one counter, one loop) over giving Tier 3
  its own separate budget.
- Every action — including `escalate` itself — is appended to `_lastExecutionLog`, which
  `GetExecutionLog()` exposes (a new `IRetrievalStrategy` default-interface member, `=> []` for
  every other strategy, so nothing else needed to change) for the UI's "tool execution log" panel,
  and persisted via a new `executionLog` key inside the existing `retrieved_items_json` JSON blob —
  no database migration needed, since that column was already a flexible JSON payload.
- Two extra booleans, `hasEscalated` and `searchedSinceEscalation`, enforce that escalating actually
  gets used: `hasEscalated` flips true the moment `allowedFiles` becomes `null` (either via
  `escalate` or because Tier 1 found nothing to begin with); `searchedSinceEscalation` resets to
  `false` on every escalation and flips `true` the moment any real `grep`/`glob`/`read` executes
  afterward. If the model tries to end the loop (no `ACTION` line) while `hasEscalated` is true but
  `searchedSinceEscalation` is still false, the reply is rejected with a corrective user message
  ("you escalated but haven't actually searched yet") instead of accepted as final — bounded to
  `round < MaxToolRounds - 1` so a model that keeps refusing still gets a real answer out of the
  last round rather than none. See "Real bug found and fixed" below for the real run this came from.

### Hybrid v2 — tighter Tier 1 grounding, capped Tier 2/3 cost, gated escalation

A real screenshot (`test_login` repo) showed Hybrid producing a fully correct, well-grounded answer
at **71.5 seconds** — slowest of five methods compared — because the tool loop guessed
`grep "app.run"` (a Flask idiom; this repo actually calls `uvicorn.run`), got nothing, escalated on
that single miss, then repeated the same wrong guess repository-wide. The correct answer came
entirely from Tier 1's seed context; the agentic layer added zero value that run. Four targeted
changes, all confined to `HybridRetrievalStrategy.cs`:

1. **Tier 1 now chunks via `GraphSymbolChunker` instead of `CodeChunker.ChunkFiles`** — the same
   real-symbol-boundary reader `GraphSymbolVectorRetrievalStrategy` (Method E) already uses, filtered
   to the graph-pruned candidate files, with a fallback to the original line-based chunker if it
   produces nothing (e.g. a file type Graphify's AST extraction doesn't cover).
2. **A wall-clock cap, `MaxToolLoopSeconds = 10`, independent of round count** — checked
   unconditionally at the top of every loop iteration, taking priority over every other rule
   (including "must search since escalating") when they conflict. `MaxToolRounds = 6` alone never
   protected against slow individual LLM round-trips, which is what actually produced the 71.5s run,
   not round count.
3. **Escalation now requires `MinRestrictedMissesBeforeEscalation = 2` real failed restricted
   searches**, tracked via a `restrictedMisses` counter fed by `Grep`/`Glob`'s return type changing
   from a plain `string` to `(string Observation, bool Found)`. One wrong guess is no longer
   sufficient to abandon a correct Tier 1 seed — unless Tier 1 found zero candidates to begin with,
   in which case escalation is still immediate (nothing to try restricted). Deliberately **not** a
   hardcoded ban on specific guessed strings like `app.run` — that fix wouldn't generalize to the
   next framework's wrong guess; requiring real evidence does.
4. The system prompt now explicitly says skipping tools entirely is a good outcome when the
   candidates already answer the question, not just a technically-available shortcut.

**Verified real result**: re-running the exact `test_login` question type that produced the
71.5s/`app.run` run — Tier 1's seed now cites real function-anchored chunks (every `StartLine`
lands on a real `def`, spot-checked the same way Method E's chunks were), the model's one `grep
login` succeeded on the first try, and it correctly stopped with **zero escalation** — down to
43 seconds, with the remaining time attributable to two genuinely necessary LLM round-trips (decide
the one correct search, decide it's done) rather than 6+ wasted calls chasing a wrong guess. A second
run (the earlier `docs/encoding-quality.md`-only weak-seed case) resolved via a lucky first grep +
read without ever needing to escalate — a benign outcome, not proof of the 2-miss-then-unlock path
specifically. That path (`seedFiles.Count > 0 && restrictedMisses < 2` → reject; otherwise → unlock)
is deterministic control flow, not model-dependent behavior, and was verified by direct code review
rather than forcing a third multi-minute live run — noted here explicitly rather than overclaiming
"verified live" for that one branch.

**Real bug found via a live Gemini run — malformed glob patterns crashed and were retried verbatim.**
With Gemini actually connected for the first time this session (closing the earlier-documented
"never exercised live" gap), a real run produced `ACTION: glob \*routes\*` — a backslash-wrapped
pattern. `Directory.EnumerateFiles`' search-pattern parameter treats an embedded `\` as introducing a
rooted path fragment, throwing `"Second path fragment must not be a drive or UNC name"` — caught (no
crash), but the model then reissued the *identical* broken pattern three times in a row, burning the
whole tool budget on one dead end and producing a near-empty answer. Fixed two ways in
`HybridRetrievalStrategy`: `Glob` now strips all `\`/`/` characters from the pattern before use
(patterns here are filename globs, never real paths, so there's nothing legitimate to preserve —
`\*routes\*` → `*routes*`, verified directly against the exact failing pattern), and a new
`failedActions` set blocks re-running any `grep`/`glob` whose cleaned `(verb, pattern)` already failed
this call, short-circuiting with a corrective observation instead of repeating doomed work.

**A second, separate finding from the same comparison, now fixed — models grepping literal wording
instead of code, as a research-validity confound, not just a quality bug.** Both Direct and Hybrid
grepped the literal words `"entrypoint"` and `"route registration"` — pulled verbatim from this app's
own system-prompt guidance — and, separately, a real run of Direct grepped `"validate"` and
`"access token"` straight from the QUESTION itself (`"How does the app validate an access token..."`),
found nothing (the real code says `decode_access_token`/`get_current_user`), and confidently reported
"this repository doesn't implement that." This isn't just Direct being weak at search — it's a
confound for the research comparison itself: it measures whether the question's/prompt's wording
happens to overlap the code's vocabulary, not whether grep-based retrieval is a good strategy, which
directly undermines the internal validity of the Graph vs. Direct (and Hybrid) comparison the
methodology's hypothesis depends on. Fixed two ways, in both `GrepGlobReadRetrievalStrategy` and
`HybridRetrievalStrategy` (the only two methods with an agentic tool loop where the model chooses its
own search terms — Graph, Vector, and Vector (graph-symbol) don't have this mechanism at all):
1. The system prompt's guidance no longer lists quotable English category names ("entrypoint files,
   route registration...") as examples — it now points at concrete, non-quotable syntax fragments
   (`def `, `class `, `import `, `@app.`, `@router.`) instead.
2. A deterministic backstop, `LooksLikeQuestionEcho`: since the prompt already told the model not to
   repeat the question's own wording and a real run did it anyway (prompt wording alone isn't reliable
   enforcement, matching every other agentic fix this session), a grep that finds nothing AND whose
   pattern is a substring of the original question gets a stronger corrective observation naming the
   problem explicitly, instead of a plain "no matches" that reads exactly like a genuine negative
   finding. A pattern that's also a real code identifier (e.g. `decode_access_token`) still succeeds
   normally and never reaches this branch — verified via a reflection-based harness against the exact
   real question and patterns from the failing run, plus deliberately-chosen real-identifier and
   too-short-token cases that must NOT trigger it.

### Real bug found and fixed via live testing — Direct's "found the file, never read it" gap

A real run (fastapi_signin, login-flow and data-models questions) showed Direct globbing its way to
exactly the right filename, then answering "the code snippets and file contents do not show any
implementation details" without ever issuing a `grep` or `read` on it — a different, milder version
of the already-fixed zero-action bug: finding a file's *name* isn't the same as having looked at its
*content*. Fixed by tracking a separate `hasSeenContent` flag (true only after a grep that actually
matched something, or a real successful read — `IsRealReadContent` filters out `Read`'s own usage/
refused/not-found/out-of-range messages) and extending the existing "you haven't used a real ACTION
yet" guard to fire on this case too, with its own more specific correction ("you've found file names
but haven't looked at any real code content yet"). Verified via a reflection-based harness confirming
`IsRealReadContent` correctly classifies all of `Read`'s own failure-message shapes as "not real
content" and a genuine successful read as "real content."

A second, unrelated bug surfaced from the same run: `GrepGlobReadRetrievalStrategy`'s "files touched"
list showed the identical file twice (`app/routers/auth.py` and `app\routers\auth.py`) — `Grep`/`Glob`
normalize paths via `Path.GetRelativePath` before adding to `touchedFiles` (native separator —
backslash on Windows), but `Read()` added whatever raw path string the model typed in its own ACTION
line, unnormalized. Same root cause and fix pattern as the `RetrievalMetrics` path-separator bug —
normalize before adding.

The first pass at this fix (normalizing only `Read()`) turned out to be incomplete, caught on a real
follow-up run: it just moved which two conventions collided, since `Grep`/`Glob` still added the
unnormalized native separator. Completing it required normalizing **every** `touchedFiles.Add` call
site in both strategies, not just `Read()`'s: `Grep` and `Glob` in `GrepGlobReadRetrievalStrategy`
(toward forward-slash, matching `Read()`'s existing direction), and in `HybridRetrievalStrategy`,
three separate sites — `Grep`, `Glob`, and (a second real bug this same audit turned up) the
`seedFiles` loop, whose paths come straight from `GraphSymbolChunker`/`CodeChunker`'s `CodeChunk.FilePath`
(forward-slash, Graphify's convention) and were never normalized like `graphFiles` — all toward
backslash via the existing `NormalizePath`, Hybrid's own established convention. `seedFiles` also feeds
`allowedFiles` (Tier 2/3's restricted-mode candidate set), so a restricted-mode `Grep`/`Glob` match's
`touchedFiles.Add` needed the same fix even after the `seedFiles` loop itself was corrected — the
inconsistency could otherwise re-enter through that second path. Verified against a real fresh export
covering all 7 benchmark questions: zero duplicate entries in either strategy's "files touched" list,
where the unpatched code had shown a visible duplicate.

### Real bug found and fixed via live testing — a script-only file was structurally invisible to Vector (graph-symbol) and Hybrid's Tier 1

Vector (graph-symbol) failed the exact same seed-script question identically across three separate
runs ("the context does not contain any information about a seed script"), which stopped looking like
anecdotal variance and started looking systematic. A direct check of the real chunk list (`fastapi_signin`)
confirmed the cause: `seed.py` produced **zero** chunks from `GraphSymbolChunker.ChunkFromGraph`, in
either direction — not a ranking or embedding problem. `ChunkFromGraph` only chunks `_callable: true`
nodes (real function/class definitions) by design (see the docstring/junk-node fix above), and
`seed.py`'s real content is pure top-level script code — imports and plain statements, zero
`def`/`class` anywhere — so Graphify correctly extracts zero callable symbols from it, and the chunker
correctly (but unhelpfully) produces nothing for it. Any script-only file has this exact blind spot,
invisible to both Vector (graph-symbol) and to `HybridRetrievalStrategy`'s Tier 1 seed-scoring (same
chunker), regardless of how relevant its content is.

Fixed by tracking every file the graph mentions at all (`allSourceFiles`, populated from every node,
callable or not) alongside which files ended up with at least one real symbol chunk
(`filesWithSymbolChunks`); any file in the first set but not the second gets one whole-file fallback
chunk (capped to `FallbackChunkLines`, same width as a trailing symbol's own tail chunk) instead of
silently vanishing. Files that already have real symbol chunks are completely unaffected — this only
fires for the genuinely-empty case. A real edge case surfaced immediately: at least one non-callable
node (a root/repository-level entry) has a blank `source_file`, which `Path.Combine` resolves to the
repository directory itself — `File.ReadAllLines` on a directory throws `UnauthorizedAccessException`,
not `IOException`, crashing the new fallback loop on first run. Fixed by filtering blank `source_file`
values out of `allSourceFiles` before they're ever treated as a path, and broadening the fallback
loop's catch to `IOException or UnauthorizedAccessException` as a second line of defense against any
other degenerate path shape. **Verified against the real repository, before and after**: `seed.py`
went from zero chunks (confirmed absent from the real 17-chunk list) to one real chunk (18 total),
ranking **#1** (distance 0.545, comfortably inside `TopK = 5`) for the exact question that had failed
identically three runs in a row.

### Real bug found and fixed via live testing — fixed-breadth retrieval and a wall-clock cap tuned only against a toy repository both broke on a real large repository

A real comparison against REOS (a large production monorepo — 4,232 graph nodes, 12,022 edges, 2,379
graph-symbol chunks, roughly two orders of magnitude bigger than this session's small `fastapi_signin`
test repository) showed both Hybrid and Vector (graph-symbol) degrading sharply on broad "give me the
system architecture overview" questions, in three distinct, independently diagnosed ways:

1. **Fixed top-5 retrieval breadth doesn't scale with repository size.** `GraphSymbolVectorRetrievalStrategy.TopK`
   and `HybridRetrievalStrategy.SeedTopK` were both hardcoded at 5. On the 18-chunk test repository,
   top-5 covers roughly a quarter of the whole codebase — enough breadth for even a broad question. On
   REOS's 2,379 chunks, top-5 covers about 0.2% of it. Confirmed on real runs: Vector (graph-symbol)
   retrieved only 3-4 files (45-93 tokens of context) for an architecture question, touching an
   arbitrary narrow slice (a billing API file, one CRM repository, an error-tracking file) and never
   mentioning the application's actual core — FastAPI setup, Celery workers, the dozen-plus real domain
   modules. This hits graph-symbol hardest of all the vector-based methods specifically because its
   chunks are the smallest and most granular (one function each) — five whole-file or 40-line windows
   accidentally cover more ground than five individual functions ever could. Fixed by replacing the
   fixed constant with `ComputeTopK`/`ComputeSeedTopK`, scaling `K` off the real indexed chunk count
   (`Math.Clamp(ceil(totalChunks × 0.01), 5, 40)`): unaffected on the small test repo (18 chunks still
   clamps to 5, no regression on already-verified small-repo results), meaningfully broader on REOS
   (2,379 chunks → 24). Verified directly: `ComputeTopK(18) == 5`, `ComputeTopK(2379) == 24`,
   `ComputeTopK(0) == 5` (no divide-by-zero/degenerate case), and a huge-repo case correctly clamps to
   the 40 ceiling rather than growing unbounded.

2. **Hybrid's own exported answers showed the same lines repeated verbatim dozens of times — a real
   quality bug, not just a cost one.** On REOS, one Hybrid answer repeated the identical four bullet
   points (`app.models.enums: Contains the enum definitions`, etc.) roughly 40 times in a row; a
   separate question's answer degenerated into repeating two paragraphs about storage backends roughly
   15 times before cutting off. This is consistent with Graphify's own BFS traversal on a dense,
   12,022-edge graph revisiting the same node through multiple paths and emitting the same NODE/EDGE
   line more than once — content `HybridRetrievalStrategy` never deduplicated before handing it to the
   model, which then mirrored that repetition in its own final answer. Fixed with `DeduplicateLines`,
   applied only to the copy of the graph context `HybridRetrievalStrategy` builds its own answer from —
   deliberately **not** applied inside `GraphRetrievalStrategy` itself, since Method A (Graph) reads
   that same context and was explicitly out of scope for this round of fixes; Graph's own output is
   completely untouched. Exact-line, not fuzzy, deduplication — a byte-identical repeated line carries
   no information the first occurrence didn't already provide. Verified directly: 40 copies of an
   identical line collapse to exactly 1 with content preserved, genuinely distinct lines keep their
   original order with duplicates removed, and already-unique text passes through unchanged.

3. **The agentic loop's wall-clock cap was tuned entirely against a 36-node repository and never
   re-validated at scale.** `MaxToolLoopSeconds = 10` was fixed earlier this session specifically to
   stop a 71-second run on `fastapi_signin`. A 4,232-node repository got the identical 10 seconds to
   explore a codebase two orders of magnitude larger. Fixed with `ComputeMaxToolLoopSeconds`, scaling
   the cap off the graph's own already-computed node count (`BaseToolLoopSeconds + nodeCount / 200`,
   clamped to `[10, 45]`): unaffected on the small test repo (36 nodes still clamps to 10s), meaningfully
   more room on REOS (4,232 nodes → 31s), with a ceiling so a bad run still can't run away indefinitely.
   Verified directly: `ComputeMaxToolLoopSeconds(36) == 10`, `ComputeMaxToolLoopSeconds(4232) == 31`,
   and a huge-repo case correctly clamps to the 45s ceiling.

All three fixes are scoped entirely to `HybridRetrievalStrategy.cs` and `GraphSymbolVectorRetrievalStrategy.cs`
— Graph, Vector, and Direct are untouched, per direct instruction to improve only these two methods.
The scaling constants (1% fraction, 5/40 bounds for top-K; 200-node divisor, 10/45s bounds for the time
cap) are a reasoned starting point informed by the one large real repository tested, not a proven-optimal
formula — re-running the REOS benchmark with these fixes in place, and treating the resulting numbers as
a fresh baseline rather than comparable to any pre-fix run, is the next required step before drawing
conclusions from them.

**What "scales to any repo size" actually means here, stated precisely rather than claimed broadly.**
The mechanism is a continuous function of real repository size, not a second hardcoded constant
swapped in for "large" — so every repository, of any size, gets a `K` and a time budget computed from
its own real chunk/node count rather than an arbitrary bucket. Two real data points confirm the
formula lands on sensible values: the small test repo (18 chunks / 36 nodes, both clamp to the
original floor — no regression) and REOS (2,379 chunks / 4,232 nodes, both meaningfully above the
floor). **Not yet tested**: a repository in between those two points, to confirm the interpolation
behaves sensibly rather than just happening to work at the two endpoints it was tuned against; and a
repository larger than REOS, to see whether the 40-chunk/45-second ceilings still provide enough
breadth and time once a repo is another order of magnitude bigger, or whether the same narrow-retrieval
problem this round of fixes targeted would simply reappear past that ceiling. One genuinely
scale-independent guarantee, confirmed by reading `InMemoryVectorIndex.SearchAsync` directly rather
than assumed: it uses `.Take(topK)`, which gracefully returns however many chunks actually exist if a
repository has fewer chunks than the computed `K` calls for — a request for 5 chunks against a 2-chunk
repository returns 2, not an exception. The floor/ceiling clamps and the fixed-`K`-per-source-file
assumption elsewhere in this pipeline are not re-verified beyond that one safe case.

### Real bug found and fixed via live testing — infrastructure/manifest files were structurally absent from every index, not just poorly ranked

A real REOS question — "what contribution does docker-compose.yml have in this repo?" — failed on 4 of
5 methods. Checking the real `docker-compose.yml` (12 services: postgres, redis, api, worker, emailer,
beat, sse, matcher, sse-relay, graphql, public-pages, error-tracker) against each method's answer showed
this wasn't a ranking problem:

- **Vector (faiss)** correctly declined to answer — it had genuinely nothing, because YAML isn't in
  `CodeChunker.IndexableExtensions` at all.
- **Vector+Graph (Agentic)** escalated to repository-wide search and still failed, but its own tool log
  showed why: `grep docker-compose\.yml`, `grep docker`, `grep Dockerfile` were all run as **content**
  searches inside candidate files, never as an attempt to locate or read the file itself by name.
  `docker-compose.yml` isn't a Graphify graph node (Graphify only parses Python), so it was never a
  candidate file Hybrid's `Read` action could target in the first place — escalation widened the grep
  scope, but grep searching file *contents* for the literal string "docker-compose.yml" can never find a
  file whose *name* is that string.
- **Direct** read the real file and got the postgres block exactly right (`postgres:16-alpine`,
  `restart: unless-stopped`), but stopped there — one service block out of twelve, consistent with F6's
  already-documented early-stopping behavior.
- **Graph** and **Vector (graph-symbol)** both answered correctly (`public-pages` service, port `8001`,
  `public_pages_service/Dockerfile` — all confirmed exact against the real file) but neither had actually
  indexed the compose file. Both derived the answer from `tests/test_public_pages_service.py`, whose
  test function `test_docker_compose_has_public_pages_service` asserts those exact properties. Correct,
  but a proxy — accuracy arriving via a test file that happens to encode the compose file's requirements,
  not via the compose file itself.

**Root cause, not a per-method bug:** Graphify's graph only parses Python, and every chunker in this
pipeline (`CodeChunker`, `GraphSymbolChunker`) only ever walks or derives chunks from files a Python-aware
process already found relevant. Infrastructure/manifest files (`docker-compose.yml`, `Dockerfile`,
`package.json`, CI workflow files, ...) are never nodes, never chunks, in any of the five methods' indexes
— a structural blind spot shared across the whole comparison, independent of retrieval strategy.

**The fix that was rejected, and why:** the obvious patch is "if the normal approach finds nothing, fall
back to a repo-wide glob/grep/read, like Direct" for Hybrid and Vector (graph-symbol). Rejected — that
would import Direct's undirected, LLM-driven trial-and-error search into two methods whose entire
comparative value in this study is being a *structurally different* strategy (graph-symbol is supposed
to stay a fast, deterministic, single-shot method — F5 depends on it being bit-identical across runs;
Hybrid is supposed to stay index-first with search as an escalation, not the default). Giving every
method an escape hatch to Direct's behavior on a miss would make all five methods converge toward the
same worst case whenever their primary index misses, undermining the comparison's ability to say
anything about five *distinct* techniques rather than five ways of eventually doing Direct.

**The fix that was applied — `ManifestChunker.cs`, a new file, index-time only, no new branching logic.**
A small, fixed, closed set of well-known filename patterns (`docker-compose*.yml`, `Dockerfile`/
`Dockerfile.*`, `package.json`, `requirements.txt`, `pyproject.toml`, `.env.example`, `Makefile`,
`.github/workflows/*.yml`) is chunked once, the same way any other file is chunked (200-line windows with
20-line overlap, whole-file if shorter) and labeled `SymbolLabel: "manifest"`. Wired into both methods
at the point they already build their own chunk list:

- `GraphSymbolVectorRetrievalStrategy.IndexRepositoryAsync` — concatenated onto `GraphSymbolChunker`'s
  output before embedding, so manifest chunks compete for ranking in the same single-shot vector search
  as every code chunk, decided purely by the existing embedding-similarity mechanism. No tool loop, no
  escalation, no change to the method's deterministic, single-shot identity.
- `HybridRetrievalStrategy.ScoreCandidateFilesAsync` — concatenated onto Tier 1's candidate chunk list
  *after* the existing `CodeChunker` fallback check, unconditionally (not filtered by Graphify's
  candidate-file set, since Graphify can never surface these files as candidates to filter by in the
  first place). If a manifest chunk ranks into Tier 1's seed context, the tool loop may never need to run
  at all for this class of question — the fix removes the need for escalation here rather than teaching
  escalation to search harder.

This is a coverage fix, not a strategy fix: it changes what's *in* each method's index, not *how* either
method decides what to retrieve from it. Retrieval strategy stays the actual variable under comparison;
corpus coverage of non-code artifacts is now a controlled, identically-applied constant across both
methods, the same category of change as the three scaling fixes above.

**Verified directly against the real REOS repository** (not just unit-tested in isolation): `docker-compose.yml`
is found and chunked at repo-root scope, its chunk text contains the real `public-pages` service block
including port `8001` (confirmed via direct grep of the source file), all four real per-service
`Dockerfile`s (root, `public_pages_service/`, `graphql_service/`, `sse_service/`) are found, no `.py`
source files or `node_modules`/`.git`/`venv` directories are swept in as false positives, the app-scoped
run correctly finds no `docker-compose.yml` (it lives one level above that scope, unaffected), and the
small `fastapi_signin` test repo's one real manifest file (`requirements.txt`) is found with no spurious
matches and no regression in chunk count. 15/15 checks pass.

**What this does not yet fix, stated precisely:** this closes the "manifest files are invisible" gap for
questions phrased about a specific file, or ones where a manifest file's content is genuinely the closest
embedding match. It does not give any method real dependency-level reasoning — e.g. understanding that
`sse-relay` depends on `redis` via `docker-compose.yml`'s `depends_on` field, or that `graphql` is proxied
through `api`. That would require treating compose relationships as actual graph edges, which would need
its own separate synthetic graph (Graph/Method A must stay untouched, so it can't be layered onto
Graphify's existing one) — worth pursuing only once the benchmark set has questions that actually require
traversal-style reasoning over infrastructure relationships, not just retrieval of a single file's content.

### Real bug found and fixed via live testing

Models very commonly quote their own search terms (`ACTION: grep "architecture"`, matching normal
shell/grep conventions) — the ACTION parser was keeping the literal quote characters as part of the
pattern, so every quoted grep/glob silently matched nothing. This was driving spurious escalations
(the loop reading "no match" as "the candidates don't have this," when really it was "the search
itself is broken") — verified via a real before/after run against this repository
(`qwen2.5-coder:14b`): a question about local run instructions escalated three times, glob-matched
`README.md`'s filename twice, but never actually read its content before exhausting
`MaxToolRounds`, producing a wrong "no README exists" answer. Fixed with `StripWrappingQuotes` (one
layer of symmetric `"`/`'` stripping, applied in `ParseAction` and again to `Read`'s assembled path,
since a multi-token `read "path" 1 50` only has its first token quoted) in both
`HybridRetrievalStrategy` and, since it's the identical parsing pattern, `GrepGlobReadRetrievalStrategy`
(Direct) too. After the fix, the same question correctly escalated once (a literal multi-word
phrase genuinely isn't in the candidate files — a legitimate escalation), found and read both
READMEs, and gave a grounded (still negative, but now genuinely checked) answer. On a simpler
architecture question, the fix took Tier 2 from "escalate immediately because grep never worked" to
answering correctly with a single unrestricted `grep` + `read`, no escalation needed at all.

A related follow-up bug, found the same way in Direct (see research-methodology.md's Method C
section for the full before/after): models also format `grep` like a real shell command with a
leading flag (`ACTION: grep -i "ffmpeg"`), which the quote fix alone didn't cover since the pattern
no longer starts with a quote character. Fixed with `CleanSearchPattern` (strips one leading
flag-shaped token, then re-applies `StripWrappingQuotes`) in both `HybridRetrievalStrategy` and
`GrepGlobReadRetrievalStrategy`. A third variant — a trailing glob-style scope argument after the
pattern (`grep "ffmpeg" **/*.py`) — surfaced on a repeat run and is not yet handled; see
research-methodology.md's Method C section for why it was left as a documented gap rather than
chased immediately.

A separate, third bug: a model could escalate and then immediately give up with zero repository-wide
searching. Confirmed on a real run: a vague follow-up question ("explain me how it works now") made
Tier 1 seed a single unhelpful candidate (`docs/encoding-quality.md`), one restricted `grep` against
it failed, the model escalated, and its very next reply was "I am sorry, I am unable to provide any
information" — never having searched the now-unlocked repository at all. Escalation exists
specifically to recover from a weak Tier 1 seed, so a model bailing without using it defeats Tier
3's whole purpose. Fixed with the `hasEscalated`/`searchedSinceEscalation` tracking described above.
Paired with a system-prompt change: escalation was previously only motivated by "grep/glob against
the candidates came up empty" — it now also names noticing an unresolved reference (a function/
class/import used in a candidate file but not defined in any candidate file seen) as a trigger.
Verified together on the same question/seed: the model read `docs/encoding-quality.md`, recognized
it names `app/ffmpeg_service.py` as holding the real settings, escalated with that reasoning stated
explicitly in its own `ACTION: escalate` text, searched for real this time, and answered with the
actual `FULL_LADDER` bitrate table and `SEGMENT_DURATION` value — instead of the earlier flat
refusal. Slower (~264s vs ~2.5s for the original failing run) since correcting a model that wants to
stop costs extra round-trips, a real, worthwhile trade for no longer being wrong.

### Path-separator normalization

Tier 1 mixes `graphify query`'s raw POSIX-style `src=` paths with Tier 2/3's OS-native paths (from
`CodeChunker`/`EnumerateFiles`) — normalized (`.Replace('/', Path.DirectorySeparatorChar)`)
immediately after extracting Tier 1's file list, before it's used for chunking, `allowedFiles`, or
merged into the final sources set. Verified via harness: no source in the final list still contains
`/`, and no case-insensitive duplicates (the same file appearing once per separator style) survive.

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

**Unload on app close**: `MainWindow.axaml.cs` hooks `Window.Closing` —
first entry cancels the close (`e.Cancel = true`), awaits
`MainWindowViewModel.UnloadModelsOnExitAsync()` (unloads the embedding
model always, the answer model only if it's the Ollama provider, both via
the same `OllamaModelControl.UnloadAsync` the manual "Stop Model" buttons
use, run concurrently and bounded to ~3s total via one shared
`CancellationTokenSource` so an unresponsive daemon can't hang shutdown),
then closes for real. Verified end-to-end through the built `.exe`, not
just the isolated HTTP call: loaded both a model the app was actually
configured to use (`embeddinggemma:latest`) and an unrelated one outside
its knowledge (`qwen2.5-coder:14b`, loaded manually via `ollama run`),
sent the window a graceful close request, and confirmed via `ollama ps`
afterward that only the app's own model was unloaded, the unrelated one
was correctly left alone, and the process actually exited (not hung).

**Resumable indexing after a mid-run failure**: real diagnosis of a failed indexing run (against
this repository's `python-hls-streaming` target, 10,261 real chunks — confirmed via a harness, not
assumed) via `%LOCALAPPDATA%\Ollama\server.log` found the embedding runner had already successfully
processed thousands of `/api/embed` calls before finally failing one — a long-running llama-server
instance degrading under sustained sequential load on this hardware, not an upfront VRAM race (an
earlier, partially wrong read of the same symptom — corrected once the real cause became clear). The
compounding problem this app *does* control: on every "Index Repository" click,
`_currentVectorIndex` was unconditionally disposed and rebuilt from scratch, even on a retry right
after a failure — for in-memory/FAISS (no on-disk form by design) this meant every retry restarted
chunking+embedding completely, piling more cumulative load onto the same struggling runner instead
of less. `VectorRetrievalStrategy.IndexRepositoryAsync` also had a related, independent bug: its
`if (vectorIndex.Count > 0) return;` guard treated *any* existing progress — including a partial
count left by a failed attempt — as "fully done," silently leaving a partially-indexed repository
stuck incomplete forever on every subsequent retry (this affected sqlite-vec/LangChain too, since
reopening their cache file naturally reloads a partial row count).

Fixed in two places: `VectorRetrievalStrategy.IndexRepositoryAsync` now resumes from
`vectorIndex.Count` instead of skipping entirely — `CodeChunker.ChunkRepository` is a deterministic,
ordered walk (same repo content → same order), so `.Skip(alreadyIndexed)` correctly continues where
a failed attempt left off. `MainWindowViewModel.IndexRepositoryAsync` now reuses the existing
`_currentVectorIndex` instance across a same-session retry instead of disposing and rebuilding it,
tracked via a new `_currentVectorIndexEmbeddingModel` field compared against the current
backend/model selection (mismatch, or no existing instance, still triggers a fresh build); `Rebuild
Index` is unaffected since it already nulls `_currentVectorIndex` itself before calling this,
correctly forcing a genuine fresh start. Verified via a real harness: pre-populated an
`InMemoryVectorIndex` with the first half of the repository's real chunks (fake vectors — only
`Count` matters to the resume logic), called `IndexRepositoryAsync` again, and confirmed the final
count was exactly the full chunk count (10,261) — not `5,130 + 10,261`, which is what a broken
"resume" that actually re-embedded everything would have produced. A second call against an
already-fully-indexed instance completed in ~1.2s doing zero embedding work (chunking is a real
filesystem walk even when nothing new gets embedded, so this isn't instant, but it does no `/api/embed`
calls at all).

**Unload the answer model before indexing**: this GPU has only 8GB VRAM, and indexing needs to
spawn a fresh Ollama runner for the embedding model — real diagnosis of a live failure (via
`%LOCALAPPDATA%\Ollama\server.log`, not guessed) found that a large answer model (e.g. a 14B model)
left resident from a recent chat turn can leave too little free VRAM for that spawn, surfacing as
`Ollama /api/embed returned 400 ... dial tcp ... failed to respond` — an Ollama-internal runner
startup race, not a bug in this app's own code. Stopping only the *embedding* model (a separate,
unrelated runner) didn't fix it, since the answer model was the one actually holding the VRAM.
`IndexRepositoryAsync` now unloads the answer model first (best-effort, via the same
`OllamaModelControl.UnloadAsync`, only when `IsOllamaAnswerSelected`; failures are swallowed —
indexing proceeds regardless) before building the vector index, freeing VRAM before the embedding
runner needs to spawn. Verified the unload mechanism itself directly: loaded `qwen2.5-coder:14b` via
a real `/api/generate` call (confirmed via `ollama ps`), issued the exact `keep_alive: 0` unload call
`OllamaModelControl.UnloadAsync` makes, and confirmed `ollama ps` emptied immediately
(`"done_reason":"unload"`). The full integration (this firing at the right point inside a real
"Index Repository" click) needs a GUI click to confirm end-to-end — handed off for visual
confirmation rather than built out as a separate harness, given the underlying mechanism was already
proven reliable earlier this session (including in the shutdown-unload path above).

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
