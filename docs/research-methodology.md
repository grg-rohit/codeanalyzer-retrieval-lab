# Research Methodology — Graph RAG vs. Vector RAG vs. Direct

> Companion to [architecture.md](architecture.md) and [phases.md](phases.md), which cover the
> product application. This document covers `research/CodeAnalyzer.Research` — a separate,
> isolated Avalonia desktop tool, developed on its own `research` git branch, not part of the
> product's normal user workflow and not exposed anywhere in its UI.

## Research question

Does structural graph-based retrieval (Graphify) improve repository-level LLM question answering
compared with semantic vector retrieval — and how much does either actually buy you over an LLM
given nothing but raw filesystem access, for the kinds of questions a developer actually asks about
an unfamiliar codebase?

## Hypothesis

Graph-based retrieval should outperform vector retrieval specifically on **relationship** questions
("what calls X", "how does data flow from A to B") — the graph's edges encode exactly this
structurally, while a vector index only sees each chunk's semantic content in isolation, with no
representation of call/import/inheritance relationships between chunks. Vector retrieval should be
more robust on **vocabulary-gap** questions — where the phrasing of the question shares little
literal or structural overlap with the code's own identifiers — since it matches on meaning rather
than exact structure. Both Graph and Vector should outperform Direct (no index at all) on repositories
too large or too deep for a model to explore exhaustively within a bounded number of tool-call rounds —
though Direct's actual quality is expected to depend heavily on how good the selected answer model is
at agentic tool use in the first place, which is itself a real, worth-observing variable rather than a
constant.

## Interaction model: chat, not a batch experiment form

The tool's UI deliberately mirrors the product app's own chat experience (repository pane + session
list + chat pane) rather than a separate "configure an experiment, click Run, view a results dump"
screen. A research chat session **is** a `research_experiments` row; indexing happens once per
repository (`ExperimentRunner.IndexAsync`, triggered by "Index Repository"), and from then on every
typed question is one chat turn that runs every configured strategy and renders one answer card per
method side by side (Graph, Vector, and Direct) — auto-saved as it happens, with inline 0–3 scoring
buttons on each card writing straight to `llm_answers.score` on click (no separate "Save Results" step).
`ExperimentRunner.RunQuestionAsync` reuses the already-indexed strategies rather than re-indexing per
question, which matters specifically because a chat session can run many turns.

"Load Benchmark…" still exists for the original spec's batch/ground-truth use case, but now feeds the
same chat pipeline: it loads a JSON question list, starts one new chat session, and sends each
question through the identical `RunTurnAsync` path a typed message uses — so a benchmark run and a
manually-typed conversation produce indistinguishable, equally-queryable rows in `research.db`.

**Deliberately out of scope for this UI**: the product app's middle graph-visualization pane (WebView
rendering, node search box, community checklist). It's a large, separate feature in its own right and
isn't essential to this tool's actual purpose — comparing retrieval *quality* between two methods, not
visually exploring the graph — so the research tool's layout is repository pane + chat pane only (no
middle pane).

## Baseline: two retrieval strategies, one shared evaluation harness

Both methods run through the same `IRetrievalStrategy` interface and the same `ExperimentRunner`, so
only the retrieval step differs — same repository, same benchmark questions, same Ollama model for
answer generation, same prompt template.

### Method A — Graph RAG

```text
repository → graphify extract --code-only → graphify cluster-only → graphify query "<question>" → context → Ollama → answer
```

Implemented in `GraphRetrievalStrategy`, via a small research-scoped wrapper around the real
`graphify` CLI (`GraphifyRunner`) — not a reimplementation of Graphify, and not the product's own
`GraphifyService` (which carries product-only concerns — Postgres/DSN handling, multi-source merge —
this tool never needs). Source file paths are recovered from `graphify query`'s own text output,
which embeds each returned node's file as `[src=path ...]`.

### Method B — Vector RAG

```text
repository → line-based chunker (40 lines, 5-line overlap) → Ollama /api/embed (embeddinggemma) → vector index → cosine similarity search (top 5) → Ollama → answer
```

Implemented in `VectorRetrievalStrategy`, deliberately minimal per the original spec's "do not
over-engineer" instruction — no AST-aware chunking, no token-aware splitting.

**Vector backend is pluggable** (`IVectorIndex`), chosen at run time:

- **`InMemoryVectorIndex`** (default) — brute-force, exact cosine similarity, held in memory for one
  experiment run. No approximation error, no extra dependency. At the repository scale this tool
  targets (hundreds to low thousands of chunks), a linear scan is fast, and being exact is arguably
  *more* methodologically rigorous for this comparison than an ANN index would be — there's no
  approximation error to account for when interpreting results.
- **`SqliteVecIndex`** — a real ANN-capable vector index via the [sqlite-vec](https://github.com/asg017/sqlite-vec)
  SQLite extension, loaded through `SqliteConnection.LoadExtension("vec0")`, using
  `distance_metric=cosine` so its results are directly comparable to the in-memory backend's. Verified
  directly against a live loaded extension before use: table creation, insertion, and a `MATCH`-based
  KNN query all confirmed correct with real vectors (near-zero distance for a near-identical vector,
  ~1.0 for an orthogonal one). **Caveat**: the NuGet package used (`sqlite-vec` 0.1.7-alpha.2.1) is a
  third-party wrapper, not an official release from the sqlite-vec maintainers — their own repository
  has an open, unresolved GitHub issue asking for official .NET support. Pinned to this exact version;
  re-verify before ever bumping it.

- **`FaissVectorIndex`** — Meta's FAISS via the [FaissNet](https://www.nuget.org/packages/FaissNet)
  binding (a real .NET wrapper, not a Python subprocess — an earlier version of this document assumed
  no real .NET FAISS library existed; that assumption was wrong and has been corrected here rather than
  left standing). Verified directly before use: `Index.CreateDefault` + `AddWithIds` + `Search` against
  real vectors (near-zero for a near-identical vector, correct squared-L2 for an orthogonal one), plus
  the topK-exceeds-indexed-count edge case (pads with id `-1`, filtered out). FaissNet reports squared
  L2, not cosine — vectors are L2-normalized before indexing/querying so squared-L2/2 equals cosine
  distance for unit vectors, matching the other backends' convention.
- **`LangChainVectorIndex`** — the real, official LangChain.NET vector store
  ([`LangChain.Databases.Sqlite`](https://github.com/tryAGI/LangChain)'s `SqLiteVectorDatabase`, run
  in-memory via `:memory:`), not a hand-rolled substitute. Verified directly before use:
  `GetOrCreateCollectionAsync` + `AddAsync`/`SearchAsync` round-trips real vectors, text, and metadata
  correctly; LangChain's own `EDistanceMetrics` only offers Euclidean/Manhattan (no Cosine) at the
  database level and reports non-squared L2, so `(distance²)/2` is used for the same cosine-distance
  conversion FAISS needs. **Known, deliberately accepted trade-off**: this package transitively pulls
  in `Microsoft.SemanticKernel.Core`, which carries a critical CVE (CVE-2026-25592, arbitrary file
  write via `SessionsPythonPlugin`'s file operations) and an unpatched high-severity SQLite CVE
  (CVE-2025-6965, memory corruption via adversarial aggregate SQL) — see
  `CodeAnalyzer.Research.csproj`'s own comment. Neither vulnerable code path is reachable through how
  this tool uses the package (no Python plugin execution, no attacker-controlled SQL), so this was a
  deliberate, reviewed decision to accept the dependency rather than an oversight.

All four backends produced the same top-4 retrieved files in real testing against the same repository
and question — expected, since all four compute (near-)exact nearest-neighbor search over the same
embeddings, just via different execution paths (brute-force in-memory, a SQLite extension, FAISS, and
LangChain's own SQLite-backed store). This is itself a useful sanity check that all four integrations
are correct, not four different retrieval behaviors dressed up as "backend choice."

Also verified: running `SqliteVecIndex` and `LangChainVectorIndex` back-to-back in the same process
(both ultimately touch native SQLite, via different paths — `Microsoft.Data.Sqlite` with an extension
load, versus LangChain's own SQLite usage) caused no provider conflict — confirmed by actually indexing
and querying with all four backends sequentially in one running process before calling this done.

### Method C — Direct (no index at all)

```text
question → answer model explores the repository itself via grep/glob/read, one action per round → answer
```

Implemented in `GrepGlobReadRetrievalStrategy`. `IndexRepositoryAsync` is a genuine no-op — no
Graphify, no chunking, no embeddings, zero indexing cost, which is itself a real, meaningful number in
the comparison. `RetrieveContextAsync` runs a bounded (max 6 rounds) plain-text ReAct-style loop
against the selected answer model: a system prompt describes three real tools —
`grep <text>` (case-insensitive substring search across the repository), `glob <pattern>` (file
listing), `read <path> <start> <end>` (a bounded line range of one file) — and the model itself decides
every search term, every file to read, and when it has enough context; nothing is hinted or seeded by
this tool. Each parsed `ACTION:` line is executed for real against the actual repository (with a
path-traversal guard so a model-supplied path can't escape the repository root), and the result comes
back as an `OBSERVATION:` for the next round.

Deliberately not using each provider's native function-calling API — tool-calling support and
reliability vary too much across Ollama/Gemini/OpenRouter/xAI and whatever specific model is selected,
so a plain-text protocol works uniformly regardless of provider. The accumulated transcript becomes the
"context" handed to the same final-answer prompt template every other method uses, keeping the
comparison fair (identical instructions, identical "don't answer beyond this context" constraint) —
the ReAct loop's own draft answer, if any, is never used directly.

**Verified real result, not hypothetical**: on a real run against this repository (`medgemma:latest` as
the answer model, question "How does authentication work in this codebase?"), Graph and Vector both
found the real credential-storage code; Direct explored shallowly (touched a single file,
`OpenAiCompatibleProvider.cs`, finished in under a second) and answered based on a Bearer-token detail
from that one file rather than the actual `ICredentialStore`/`WindowsCredentialStore` implementation
Graph and Vector both surfaced. This isn't a bug in the strategy — it's real evidence that Direct's
quality depends heavily on the selected answer model's own agentic tool-use ability, not just on
whether it's given tools at all. A stronger tool-following model would be expected to explore more
rounds before answering; this is exactly the kind of model-dependent variable the comparison is meant
to expose, not hide behind a fixed baseline number.

**Real bug found and fixed — zero-action hallucination**: a model can produce a confident,
well-formatted answer on round 0 using only the auto-injected file *listing* (filenames, no content),
guessing a file's purpose from its name without ever verifying anything. Confirmed on a real run
(`qwen2.5-coder:14b`, question "which file/function determines the HLS segment duration during
encoding and where is a failed ffmpeg conversion retried?"): the model claimed `commands.txt`
"contains commands that may be used to retry a failed ffmpeg conversion" — the real file is two
unrelated `docker compose` commands, and `touchedFiles` was empty, proving it was never opened.
Fixed by refusing to accept a no-`ACTION` reply as final until at least one real action has run
(bounded so a model that keeps refusing to act still gets an answer out of the final round rather
than none at all).

**Real bug found and fixed — shell-flag-formatted grep**: models also commonly format `grep` like a
real shell command with a leading flag, e.g. `ACTION: grep -i "ffmpeg"` — the parser was treating
`-i "ffmpeg"` as one literal pattern, so it searched for the flag text itself and never matched
anything real. Re-running the same question after the zero-action fix (above) surfaced this
immediately: five flagged greps in a row, all failing, only reaching `glob *.py` (found the right
files) before running out of rounds. Fixed by stripping one leading flag-shaped token
(`-i`, `--ignore-case`, etc.) before the pattern.

**Known, still-open gap — trailing file-scope argument**: after both fixes above, a third real
variant surfaced on a repeat run: `ACTION: grep "ffmpeg" **/*.py` — the model appending a glob-style
scope *after* the quoted pattern, shell-style. The parser doesn't support scoping grep to a file
pattern at all, so this still searches for the literal text `"ffmpeg" **/*.py` and fails. The
zero-action fix still prevented hallucination here (the model fell back to a real `read` after the
failed greps and gave an honest "couldn't find it" rather than guessing), so the core problem this
round of fixes targeted stayed fixed — but retrieval quality for this specific question is still
incomplete. Left as a known limitation rather than fixed immediately: each fix in this sequence
surfaced a new model-formatting variant, and chasing every possible shell-like grep syntax a model
might improvise is its own open-ended tail — a reasonable point to stop and document rather than
keep patching reactively. Revisit if this specific variant (or others) recurs often enough in real
use to be worth it.

### Method D — Vector+Graph (Agentic hybrid)

```text
question → Tier 1: Graphify prune → localized vector score → candidate files + seed context
         → Tier 2: bounded grep/read loop, restricted to candidates
         → Tier 3 (only if the model escalates): same loop, repository-wide grep/glob
         → answer
```

Implemented in `HybridRetrievalStrategy`. Combines Graph's macro-level pruning and Vector's
localized scoring (Tier 1) with Direct's agentic exploration (Tier 2/3), rather than picking one
approach — the goal is cheaper than Vector's full-repo embedding pass, more precise than Graph's
broad traversal, and self-correcting where Tier 1 alone would miss an unimported "orphan" file.

Tier 1 embeds and scores chunks from *only* the graph-pruned candidate files (never the whole
repository) using a throwaway `InMemoryVectorIndex` built fresh per question — deliberately
bypassing the pluggable `IVectorIndex` backend selection Method B uses, since none of the four
backends support filtered/scoped search. Tier 2 gives the model `grep`/`glob` restricted to those
candidates plus unrestricted `read`, using the same plain-text ACTION protocol as Method C. An
explicit `ACTION: escalate <reason>` lifts the restriction (Tier 3) rather than the model silently
being denied — every action, including escalation, is logged and shown in the UI as a "tool
execution log," unique to this method (`GetExecutionLog()`, empty for every other method).

**Real bug found and fixed via live testing**: models very commonly quote their own search terms
(`ACTION: grep "architecture"`), and the ACTION parser was keeping the literal quote characters as
part of the pattern — every quoted grep/glob silently matched nothing. Verified before/after on a
real run against this repository (`qwen2.5-coder:14b`, question "Is there a README or docs file
that explains how to run this project locally, and what does it say?"): before the fix, the loop
escalated three times, `glob`-matched `README.md`'s filename twice, but never actually read its
content before hitting the round limit, producing a wrong "no README exists" answer. After
stripping one layer of wrapping quotes, the same question escalated once (a literal multi-word
phrase genuinely isn't in the candidate files — a legitimate escalation), found `README.md` via a
repository-wide glob, read both it and `docs/README.md`, and gave a grounded (still negative, but
now actually checked) answer. This was the same parsing pattern in `GrepGlobReadRetrievalStrategy`
(Method C), so the fix was applied there too.

**Verified real result on the architecture question** (same repository, same model): Tier 1 pruned
to 3 candidate files, one unquoted `grep "architecture"` hit inside `docs/architecture.md` on the
first attempt, one `read` — no escalation needed — and produced an answer citing the Conversion/
Serving pipeline split, FFmpeg, FastAPI, and the shared-folder communication pattern, comparable in
substance to Method A/B's answers on the same question but reaching it through targeted tool calls
rather than either a full graph traversal or a full-repository embedding pass.

**Real bug found and fixed — giving up immediately after escalating**: a model could escalate to
repository-wide search and then, on its very next reply, answer with no further lookup at all.
Confirmed on a real run: a vague follow-up question ("explain me how it works now") caused Tier 1
to seed a single, unhelpful candidate (`docs/encoding-quality.md`); one restricted `grep` against it
failed; the model escalated — then immediately replied "I am sorry, I am unable to provide any
information," having never actually searched the now-unlocked repository. Escalation exists
specifically to recover from a poor Tier 1 seed, so a model bailing without using it defeats the
entire point of Tier 3. Fixed by tracking whether at least one real action has run since escalating
and refusing to accept a no-`ACTION` reply as final until it has (same bounded-retry shape as Method
C's zero-action fix, above, just scoped to "since the last escalation" instead of "at all").

Paired with a second, smaller change: the system prompt originally gave only one escalate trigger
("grep/glob against the candidates comes up empty"). It now names a second: noticing a reference
inside a candidate file — a function/class/import call — that isn't defined in any candidate file
seen so far. **Verified together, same question, same seed**: the model read
`docs/encoding-quality.md`, recognized it names `app/ffmpeg_service.py` as holding the real
settings, escalated with that reason explicitly stated, then actually searched
(`glob app/ffmpeg_service.py` → `read`) and answered with the real `FULL_LADDER` bitrate table and
`SEGMENT_DURATION` value from the actual file — instead of the earlier flat refusal. Slower
(~264s vs ~2.5s for the original failing run), since correcting a model that wants to stop costs
extra round-trips — a real, worthwhile trade for no longer being wrong.

**Hybrid v2 — real bug found and fixed: one wrong guess could burn 71.5 seconds.** A `test_login`
run produced a fully correct answer, but at 71.5s — slowest of five methods — because the loop
guessed `grep "app.run"` (Flask idiom; this app calls `uvicorn.run`), got nothing, escalated on that
single miss, then repeated the same wrong guess repository-wide. The correct content came entirely
from Tier 1's seed; the agentic layer added nothing that run. Fixed with three changes: Tier 1 now
chunks via `GraphSymbolChunker` (Method E's real-symbol-boundary reader) instead of arbitrary line
windows; a 10-second wall-clock cap on the tool loop, independent of round count (round count was
never the bottleneck — slow individual LLM calls under real load were); and escalation now requires
2 real failed restricted searches, not 1, unless Tier 1 found zero candidates. Deliberately not a
hardcoded ban on `app.run` specifically — that wouldn't generalize to the next framework's wrong
guess. **Verified**: the same question type now resolves in ~43s with zero escalation (one correct
`grep`, model stopped correctly) instead of 6+ wasted calls chasing the wrong guess.

### Method E — Vector (graph-symbol)

```text
question → chunks anchored at real Graphify symbol boundaries (not arbitrary line windows) → embed → search → answer
```

Implemented in `GraphSymbolVectorRetrievalStrategy` + `GraphSymbolChunker`. Answers the narrow
question Method B's line-based chunking can't: does chunking at real function/class boundaries
retrieve better than arbitrary 40-line windows? Deliberately v1-scoped per direct instruction — no
generated community summaries, no route-specific logic, no new AST parser, no parent-child
expansion. Reuses Graphify's own already-built `graph.json` (the same file Method A and Hybrid's
Tier 1 already read) instead of parsing code a second time: each node has a starting line
(`source_location`, e.g. `"L401"`) but never an end line — Graphify records where a symbol starts,
not where it stops — so `GraphSymbolChunker` estimates the end as the next symbol's start line in
the same file (capped at 120 lines), falling back to a fixed 40-line window (same width Method B's
own chunker uses) for the last symbol in a file. `CodeChunk` gained three new optional fields
(`SymbolLabel`, `Community`, `RelatedSymbols`, all defaulting to `null`) rather than a second chunk
type, so every existing call site (Method B, Hybrid's Tier 1) compiles and behaves identically
unchanged. No backend choice, no on-disk persistence — deliberately, since a real repo's symbol
count is far smaller than its line-chunk count (see below), making fresh re-embedding on every index
cheap enough that the extra complexity isn't worth it for this comparison.

**Real bug found and fixed via live testing**: Graphify's `graph.json` nodes aren't all real
symbols — file-level nodes (one per file, `file_type: "code"` but not a function) and
docstring/comment nodes (`file_type: "rationale"`/`"document"`, `label` = the docstring's own prose
text) are mixed in with real functions. The first version chunked all of them indiscriminately,
producing junk 1-line chunks and symbol labels that were actually docstring prose (e.g. `symbol=
"FFmpeg service — multi-video, slug-based adaptive HLS encoding. Each video gets…"` instead of a
real function name). Verified against this repository's own `graph.json`: `"_callable": true`
cleanly separates 68 real function/class nodes (clean labels like `"slugify()"`) from 92
file/docstring/document nodes — fixed by filtering to `_callable: true` before chunking. Every node
(callable or not) still feeds the label lookup used to resolve `RelatedSymbols`, since a `"calls"`
edge could in principle target any node id.

**Verified real result, chunk count and quality both** (this repository, `embeddinggemma:latest`):
68 real function-level chunks (all `source_location`-anchored — spot-checked, every `StartLine`
lands exactly on a real `def` line, not off by one), max chunk length 87 lines (well under the
120-line cap), and indexing completed in ~4.8 seconds — vs. Method B's 10,261 line-based chunks
for the same repository, roughly 150x fewer embed calls. On "which file/function determines the HLS
segment duration during encoding," it retrieved `_build_cmd()` in `app/ffmpeg_service.py` — the
actual function constructing the real `ffmpeg` command with `-hls_time SEGMENT_DURATION` — a more
directly useful result than a documentation page mentioning the setting, and a genuine, real
data point in favor of the hypothesis this experiment exists to test (not yet a rigorous multi-question
benchmark, but a real first result rather than a hypothetical one).

## Evaluation metrics

- **Retrieval — file precision/recall**: exact (case-insensitive, substring) match between retrieved
  file paths and a benchmark question's `expectedFiles`. `NaN` (not a fabricated score) when a
  question has no expected files.
- **Retrieval — symbol recall**: whether each `expectedSymbols` name appears as a substring of some
  retrieved file path. Recall only — there's no meaningful per-symbol precision counterpart.
- **Context efficiency**: word-count of the retrieved context text (not a real tokenizer — a
  deliberately simple approximation, adequate for comparing relative context size between the two
  methods, which is all this metric is used for) and retrieval latency in milliseconds.
- **Human evaluation**: 0 (incorrect) to 3 (correct), clicked inline on each answer card in the chat
  UI, stored in `llm_answers.score` the moment it's clicked. Never auto-computed or claimed — a human
  has to actually judge each answer. Reopening a previously-scored session redundantly re-writes the
  same score value on load (a known, harmless idempotent side effect of how saved turns are
  rehydrated into view models — not worth a bypass mechanism in a research tool).

## Data storage

A completely separate SQLite database (`research.db`), never the product's `codeanalyzer.db` — see
`Persistence/ResearchDatabase.cs`'s own doc comment for why: this is developed on a separate git
branch that's switched to and from the product branch repeatedly, and app-data lives outside git
entirely, so this file is unaffected by which branch is checked out. A shared, version-tracked schema
would risk migration-number conflicts the moment the two branches' migration histories diverge, and
a shared file would let research tables show up in (or get confused with) the product's own database
across branch switches. Tables: `research_experiments`, `research_questions`, `retrieval_results`,
`llm_answers` — see the schema in `ResearchDatabase.cs`.

## Limitations

- **File precision penalizes Graph RAG's retrieval style, not necessarily its quality.** Verified in a
  real run: `graphify query`'s BFS traversal returned ~29-30 related files for a question with one
  expected file, giving a precision of ~0.03-0.05, while Vector RAG's top-5 chunk retrieval naturally
  landed around 0.25-0.33 for the same question — purely because it returns far fewer files by
  construction. Both methods correctly identified the right answer (verified: both produced accurate,
  on-topic answers naming the correct class). **Precision as computed here should not be read as
  "Vector RAG retrieves more accurately than Graph RAG"** — it mostly reflects that the two methods
  return very different amounts of context by design. Recall is a fairer comparison between them for
  this reason.
- **Substring-based symbol/file matching, not semantic matching.** A retrieved file path "matches" an
  expected symbol if it contains that symbol name as a substring — simple and transparent, but not
  robust to naming mismatches (e.g. an expected symbol `AuthService` won't match a file named
  `authentication_handler.py`).
- **Chunking is line-based, not AST-aware.** A chunk boundary can split a function or class in half,
  which may reduce Vector RAG's effective retrieval quality relative to a production-grade chunker.
- **Small-scale verification only.** Real runs so far have used a 2-question benchmark against one
  repository (this project's own desktop app). No claim of statistical significance is made or implied
  by anything in this document — a real study needs a larger, more diverse benchmark set before any
  conclusion should be drawn from the numbers this tool produces.
- **Answer quality itself is judged by the same Ollama model for both methods** (no separate,
  independent judge model) — human scoring exists specifically to provide an independent check on
  this, and should not be skipped when treating results as meaningful.
- **Real bug, now fixed: a path-separator mismatch silently zeroed out file precision/recall for
  Vector and Hybrid.** `RetrievalMetrics.ComputeByFiles`/`ComputeSymbolRecall` matched retrieved file
  paths against `expectedFiles` via plain substring containment. Benchmark JSON always authors
  `expectedFiles` with forward slashes (`"app/main.py"`), but `VectorRetrievalStrategy` and
  `HybridRetrievalStrategy` build their retrieved paths with `Path.Combine`/`Path.GetRelativePath` on
  Windows, which uses backslashes — `"app\main.py".Contains("app/main.py")` is `false`, so every
  expected-file match silently failed for those two methods regardless of actual retrieval quality.
  `GraphRetrievalStrategy` and `GraphSymbolVectorRetrievalStrategy` happened to already normalize to
  forward slashes internally, so their scores were unaffected — which is exactly why the discrepancy
  wasn't obvious from the numbers alone. Confirmed via a real export where Vector (faiss) showed
  0.03 precision / 0.04 recall despite its own "files touched" list visibly overlapping the question's
  real `expectedFiles`; recomputing the same real data through the fixed method gave 0.75 / 0.64.
  **Any file precision/recall numbers collected before this fix are invalid for Vector and Hybrid and
  must be re-collected — do not use them in analysis or the paper.** Fixed by normalizing both sides
  to forward slash inside `RetrievalMetrics` before comparing, so the fix applies uniformly regardless
  of which strategy's path-building produced the mismatch.
