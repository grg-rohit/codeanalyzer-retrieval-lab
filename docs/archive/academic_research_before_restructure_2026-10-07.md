# Evidence Coverage, Query Sensitivity, and Cost in Repository Question Answering

> Research assessment updated 2026-10-05. The assessment and protocol below supersede
> conflicting claims in the historical paper draft retained afterward. Implementation
> statements were checked against current source; historical runs were not re-executed.

## Research Position

This is an **empirical software-engineering project on retrieval for repository-level
LLM question answering**, supported by a C#/Avalonia evaluation tool. Its academic value
should come from explaining when and why retrieval configurations succeed, fail, and
incur cost. Implementing five configurations is useful infrastructure, but does not
by itself establish algorithmic novelty or superiority of a retrieval paradigm.

The strongest potential contributions are:

1. A reproducible comparison instrument with persisted answers, sources, ratings, and traces.
2. A coverage study of symbol-anchored retrieval, including scripts and manifests.
3. A paired query-wording study separating identifier matching from semantic robustness.
4. An ablation study of the additional evidence and cost supplied by Hybrid exploration.

These are candidate contributions to validate. Current evidence supports a preliminary
case study and engineering failure analysis, rather than a generalizable comparative result.

## Corrections to the Historical Draft

| Earlier claim | Source-grounded qualification |
|---|---|
| Retrieval is the only independent variable | The final provider/template are shared, but agentic methods make additional model calls, use different exploration prompts, and receive different context sizes and source coverage |
| Methods run under identical conditions | `ExperimentRunner` runs methods sequentially; fixed order can affect cache state, model loading, and timing |
| Reported latency is overall speed | `LatencyMs` times `RetrieveContextAsync` and excludes final answer generation; agentic decision calls are included in that retrieval stage |
| Context size is tokens | `ContextTokens` is a whitespace word count; report words until a model tokenizer is used |
| File matching is exact | `RetrievalMetrics.ComputeByFiles` normalizes separators but uses substring containment, not exact canonical path equality |
| Symbol recall measures symbol retrieval | It searches symbol names in file paths, not retrieved code or verified definitions; exclude it from semantic symbol coverage claims |
| Symbol chunks use exact function boundaries | Graphify supplies start locations; end locations are estimated using nearby anchors and caps |
| A fixed ten-second cap bounds Hybrid latency | Current Hybrid uses a size-dependent 10-45 second budget checked between iterations; it cannot interrupt a slow in-flight model call |
| Four changed runs show stochastic non-convergence | Runs separated by fixes are different configurations, not repeated trials of a frozen implementation |
| Small-repository results support H3 | H3 concerns repositories too large for bounded exploration; the pilot does not test that condition |
| Equal Graph/Hybrid file scores prove equal retrieval value | Hybrid includes Graph sources unconditionally; file sets alone cannot measure incremental evidence or answer quality |

One additional metric defect matters: current file recall divides the number of matched
retrieved paths by the number of expected paths. Multiple retrieved paths can match one
expected substring, overcounting recall and potentially exceeding 1. Formal evaluation
needs canonical repository-relative path sets and intersection counts, with a documented
case policy. Fixing separators alone does not solve this problem.

Treat the numbers in the historical results table as **reported pilot values** until the
exact session, code commit, benchmark version, configuration, per-question rows, and
aggregation procedure are attached. Do not interpret retrieval latency as end-to-end
latency or file precision as answer correctness. Repeated synthesis is necessary even
when retrieval is deterministic.

## Related Work and Research Gap

| Primary source | Connection and scope |
|---|---|
| [RepoQA](https://arxiv.org/abs/2406.06025) | Long-context code understanding through function search; this project instead evaluates explanatory QA, evidence coverage, and retrieval cost |
| [CodeRepoQA](https://arxiv.org/abs/2412.14764) | Repository-level software-engineering QA; a relevant direction for broader evaluation beyond seven local questions |
| [CoReQA](https://arxiv.org/abs/2501.03447) | Repository QA from issues and comments across repositories and languages; motivates realistic external questions |
| [ReAct](https://arxiv.org/abs/2210.03629) | Established reasoning/action approach underlying the bounded Direct and Hybrid loops |
| [SWE-bench](https://arxiv.org/abs/2310.06770) | Repository issue repair, which is a different outcome from explaining code correctly |

These verified primary sources provide a starting literature review, not an exhaustive one.
Add closely related graph/code-retrieval studies before claiming a novel combination or
that controlled comparisons are rare. The defensible gap to investigate is the effect of
source coverage, query wording, and hybrid exploration under explicit cost budgets.

## Testable Research Questions

| Question | Experiment | Required evidence |
|---|---|---|
| How sensitive is each method to wording? | Pair identifier-explicit questions with equivalent identifier-free paraphrases | Paired evidence recall, answer score, and no-result rate |
| What does symbol anchoring gain or omit? | Line windows versus symbol anchors; script/manifest fallbacks on/off | Relevant source-span coverage, answer correctness, chunks and embedding cost |
| Does exploration improve a Hybrid seed? | Seed-only, restricted tools, and escalation-enabled configurations | Additional relevant evidence, answer-score change, extra calls and latency |
| How do quality and cost change with scale? | Consistent question categories across measured repository sizes | Quality-cost curves and observed failure boundaries |

Register directional hypotheses before collecting held-out results. Graph relationships
may help cross-file questions, vectors may tolerate vocabulary gaps, fallbacks may repair
coverage gaps, and exploration may rescue weak seeds. Each prediction can fail.

## Proposed Evaluation Protocol

The following is planned work, not completed validation:

1. Freeze the implementation, prompts, Graphify version, models, and generation settings.
   Separate tuning questions/repositories from held-out evaluation.
2. Start with a feasible target of 3-5 repositories and 15-20 independently checked questions
   each. Record language, LOC, files, nodes, edges, chunks, and exclusions. This is a scope
   target, not a statistical power calculation.
3. Separate question category from difficulty. Categories include architecture, relationships,
   local behavior, dependencies, configuration, and unanswerable questions. Define difficulty
   by required evidence and cross-file hops. Include paired paraphrases.
4. Annotate required answer facts and supporting file/line spans. Allow alternative sufficient
   evidence sets. Have a second reader check the annotations and corpus coverage.
5. Repeat trials at a frozen configuration, including final synthesis for every method.
   Start with five repeats where feasible, report uncertainty, and expand if estimates remain
   unstable. Rotate method order; log failures, timeouts, and cold/warm model state.
6. Blind and shuffle answer ratings. Use 0: incorrect/unsupported; 1: major errors or omissions;
   2: mostly correct with minor gaps; 3: correct, sufficient, and supported. Track unsupported
   claims and appropriate abstentions separately. Double-rate a subset and report agreement.
7. Report paired differences by question and summaries by repository/category, with effect
   sizes and uncertainty intervals. Account for clustering within repositories: repeated
   runs and paraphrases do not create independent repositories. With few repositories,
   keep conclusions descriptive rather than asserting broad significance.

Use both practical configurations and a controlled track with matched corpus and context
budget. Equal top-k is not equal evidence volume when chunk sizes differ. Record truncation.
Keep precision and recall together; neither alone establishes useful answer grounding.

Separate graph candidates, ranked chunks, grep hits, listed paths, and source content
actually read. Evaluate which supplied spans support the answer, rather than treating
every reported path as equivalent evidence. Leave semantic symbol recall unreported until
the instrument measures identifiers or definitions in supplied source.

## Cost, Ablations, and Reproducibility

Prioritize Hybrid seed-only versus tools versus escalation, and symbol retrieval with
and without script/manifest fallbacks. Test fixed versus size-dependent breadth at
matched context budgets. Query translation should be an explicit experimental condition:
retain the raw-query baseline and log transformed queries and added model cost.

Measure cold indexing, cache reuse, per-question embedding, tool-loop model calls,
filesystem work, final synthesis, and total time separately. Track application RAM
separately from Ollama RAM/VRAM and child processes. Graph-symbol indexing depends on
graph construction, whose cost must be counted in a cold-start comparison.

For N questions, report amortized cost as `cold_index_cost / N + mean_query_cost`.
Keep time, monetary cost, and memory as distinct outcomes. Present quality-cost tradeoffs
instead of declaring an overall winner from retrieval speed alone.

Archive repository commits/licenses, benchmark annotations, implementation commit,
tool versions, prompts, model settings, hardware, cache state, execution order, raw
per-question results, ratings, and aggregation scripts. Preserve failed and empty runs.
The [scaling roadmap](testing-roadmap.md) records additional size-validation observations;
those do not retroactively turn the historical pilot table into a controlled multi-repository
study. Size heuristics need held-out validation, including their interpolation region.

## Technical Interview Value

| Engineering area | Concrete discussion supported by this project |
|---|---|
| Architecture | Strategy interface, shared runner/provider, isolated research persistence |
| Retrieval | Structural traversal, semantic ranking, model-driven filesystem search |
| Measurement | Path normalization, substring overcounting, timing boundaries, words versus tokens |
| Reliability | Action parsing, cancellation, retries, index resumption and stale-cache risks |
| Performance | Embedding volume, batching, cold/warm indexing, model residency, amortized cost |
| Debugging | Trace wrong answers through source coverage, supplied context, actions, and synthesis |
| Engineering judgment | Distinguish a successful demo from a reproducible experimental conclusion |

A defensible portfolio description today:

> Built a C#/Avalonia tool comparing five repository retrieval configurations through a
> shared LLM answer pipeline, with SQLite persistence, benchmark loading, retrieval metrics,
> and human scoring. Investigated evidence-coverage and measurement failures in pilot runs
> and designed paired query and hybrid ablation experiments to test quality-cost tradeoffs.

Add numerical outcomes only when their dataset/configuration and raw evidence are recoverable.
A strong interview demo follows one question from ground truth to evidence and answer,
including a failure case and its diagnosis. Avoid claims of invented graph RAG, eliminated
hallucination, universal scaling, or proven paradigm superiority.

## Immediate Deliverables

1. Correct metric definitions and verify evidence provenance and timing labels.
2. Freeze a baseline and attach recoverable pilot artifacts.
3. Collect blinded scores and paired wording trials on held-out questions.
4. Run coverage and Hybrid ablations, then expand across repository sizes.
5. Write conclusions from the evidence, including negative results and uncertainty.

## Historical Paper Draft

The original narrative below is retained as a record of earlier claims and observations.
It needs reconciliation with the assessment above before submission or citation as results.

> Companion to [research-architecture.md](research-architecture.md) (engineering build log) and
> [research-methodology.md](research-methodology.md) (original design spec). This document is
> structured for citation and paper-writing use, following the section shape common to empirical
> systems papers (Abstract → Introduction → Background → System Design → Comparative Rationale →
> Experimental Setup → Results → Threats to Validity → Conclusion). Every claim below was checked
> against real running code, a real repository, or a real model — nothing is a projection of expected
> behavior. Preliminary claims are marked as such explicitly.

## Abstract

Retrieval-augmented question answering over source code repositories can be grounded in structural
information (a call/import graph), semantic information (embedding similarity), or no pre-built index
at all (an agent issuing its own filesystem searches). This work implements and empirically compares
five such retrieval strategies — graph traversal, vector similarity search, a no-index agentic
baseline, a three-tier hybrid combining graph-pruning with agentic search, and a symbol-boundary
variant of vector search — under one shared evaluation harness, so that retrieval strategy is the only
variable that changes between compared answers. Beyond a preliminary quantitative comparison on a real
FastAPI repository, this work documents nine independently-verified findings surfaced during
development: three concern the evaluation instrument itself (a path-separator bug that silently zeroed
precision/recall for two of five methods; a literal-wording confound in which agentic methods echoed
the question's or the prompt's own vocabulary as a search query; and a structural blind spot in which
symbol-boundary chunking made an entire class of source file permanently unretrievable). The remaining
six concern the retrieval methods' actual behavior: a demonstrated separation between retrieval
determinism and answer-synthesis determinism; measurable non-convergence of the no-index baseline's
retrieval quality across repeated identical trials; two documented cases of confident, structurally
well-formed code fabrication presented as direct quotation from the repository; a recurring
package-identification error pattern; and a structural relationship between two of the five methods
that explains their identical measured performance. Results and findings are reported with explicit
scope limitations (single repository, single language, un-tagged hypothesis axis) rather than
generalized claims.

## 1. Introduction

Large language models answering questions about an unfamiliar code repository need some mechanism to
retrieve relevant context, since a repository's full source rarely fits a model's context window and
even when it does, unfiltered inclusion of irrelevant code degrades answer quality. Two retrieval
paradigms dominate current practice: graph-based retrieval, which exploits a repository's explicit
structural relationships (function calls, imports, class hierarchies), and vector-based retrieval,
which embeds chunks of code and retrieves by semantic similarity to the question. A third, increasingly
common paradigm gives the model direct, agentic access to search primitives (grep, glob, file read) and
lets it decide its own retrieval strategy at question time, with no pre-built index at all.

These three paradigms are rarely compared directly under a controlled setup — most reported systems
adopt one paradigm and evaluate it in isolation, or compare against a different paradigm evaluated
under different conditions (different model, different prompt, different repository). This work builds
one shared evaluation harness in which five retrieval strategies, spanning all three paradigms and two
hybrid combinations of them, answer the identical questions against the identical repository using the
identical answer-generation model and prompt template — isolating retrieval strategy as the only
independent variable.

**Research question.** Does structural graph-based retrieval improve repository-level question
answering compared with semantic vector retrieval — and how much does either buy over an LLM given
only raw filesystem access, for the kinds of questions a developer asks about an unfamiliar codebase?

**Hypothesis**, stated as three linked, independently testable predictions:

- **H1.** Graph-based retrieval outperforms vector retrieval on *relationship* questions ("what calls
  X", "how does data flow from A to B"), since a graph's edges encode call/import/inheritance
  relationships structurally, while a vector index sees each chunk's content in isolation.
- **H2.** Vector retrieval outperforms graph-based retrieval on *vocabulary-gap* questions, where a
  question's phrasing shares little literal or structural overlap with the code's own identifiers,
  since semantic similarity is robust to phrasing mismatches that structural/lexical matching is not.
- **H3.** Both graph- and vector-based retrieval outperform a no-index agentic baseline on repositories
  too large to explore exhaustively within a bounded number of search rounds — though the baseline's
  actual quality is expected to depend heavily on the answering model's own agentic search competence,
  itself a variable worth observing rather than a fixed floor.

As reported in Section 6, the benchmark data collected to date has not yet been tagged along the H1/H2
axis (relationship vs. vocabulary-gap); the quantitative results below speak to the general ordering in
H3 and to nine specific, verified findings (Section 7), not yet to a confirmation or rejection of H1/H2.

## 2. Background

**Graph-based code retrieval** builds an explicit structural representation of a repository — typically
an AST-derived graph of functions, classes, and their call/import/inheritance relationships — and
answers a query by traversing that graph from some relevant starting point. This work uses
[Graphify](https://github.com/Graphify-Labs/graphify), a tree-sitter-based extraction and clustering
tool, as the graph-construction backend; retrieval is performed via Graphify's own query interface
rather than a custom traversal.

**Vector-based code retrieval** chunks a repository's source (by fixed-width windows, or by other
boundaries — see Section 3.5), embeds each chunk, and retrieves the top-k chunks by similarity to an
embedded query. This work evaluates four interchangeable nearest-neighbor backends (exact brute-force,
sqlite-vec, FAISS, and LangChain's SQLite-backed store) and confirms they agree on retrieved results
for identical queries, treating backend choice as an implementation detail rather than an independent
variable.

**Agentic retrieval** gives the answering model direct tool access (search, file listing, file read)
and no pre-built index, delegating the retrieval strategy itself to the model at question time. This
paradigm's quality is inherently entangled with the specific model's own tool-use competence, which
this work treats as an explicit, observable variable (Section 7.2) rather than abstracting it away.

**Hybrid combinations** of the above are less commonly evaluated as a first-class category; this work
includes one (Section 3.4) specifically to test whether combining graph-based macro-pruning with
agentic fine-grained search recovers precision without vector retrieval's full-repository embedding
cost.

## 3. System Design

Five retrieval strategies, each implementing one shared interface and driven by one shared experiment
runner: identical repository, identical benchmark questions, identical answer-generation model and
prompt template per run, so that a difference between two methods' answers is attributable to
retrieval, not to which LLM happened to answer.

| # | Method | Index-time cost | Retrieval mechanism |
|---|---|---|---|
| A | Graph | AST extraction + clustering | BFS traversal from a keyword-matched start node |
| B | Vector | Line-based chunking (40 lines, 5-line overlap) + embedding | Cosine-similarity top-5 over chunk embeddings |
| C | Direct | None (zero cost by construction) | Bounded ReAct loop: the model issues grep/glob/read against the raw filesystem itself, up to 6 rounds |
| D | Hybrid (Vector+Graph, Agentic) | Graph extraction only | 3-tier: graph-prune → localized vector re-score of only the pruned files → bounded, initially-restricted ReAct loop with an explicit escalation path to repository-wide search |
| E | Vector (graph-symbol) | Symbol-boundary chunking from the graph's own AST output + embedding | Cosine-similarity top-5, chunk boundaries are real function/class definitions rather than arbitrary line windows |

### 3.1 Method A — Graph

Retrieval is delegated entirely to `graphify query`, which performs a breadth-first traversal seeded
from whichever graph node's label lexically matches the question text. This is a real, confirmed
property of the underlying tool: a question using only abstract vocabulary that shares no token with
any function/class name in the graph returns no results even when the graph itself is well-formed,
while a question containing a concrete identifier succeeds. This is treated as an external
characteristic of the retrieval mechanism being evaluated, not a defect in the evaluation harness.

### 3.2 Method B — Vector

Standard embed-and-retrieve RAG: fixed-width line chunks, batched embedding calls, and nearest-neighbor
search. Backend choice (Section 2) is an implementation axis, verified not to affect retrieved results.

### 3.3 Method C — Direct

No retrieval infrastructure. The model receives three primitive tools — substring search, filename
listing, and bounded file read — and must independently decide what to search for, translating the
question into code-shaped search terms with no assistance from this system. Its measured quality is a
joint function of (a) whether grep-based search is inherently sufficient for a given question and (b)
the specific model's own agentic search competence; per H3 this joint dependence is treated as an
intentional property of the baseline, except where it manifests as a measurement confound (Section
7.1, F2).

### 3.4 Method D — Hybrid (Vector+Graph, Agentic)

Combines Method A's macro-level pruning, Method B's localized re-scoring, and Method C's agentic
exploration into one pipeline. Tier 1 narrows the repository to a small candidate file set (graph
traversal, then a vector re-score restricted to only those files); Tier 2 restricts the model's
grep/glob to that candidate set (read remains unrestricted); Tier 3 is the same loop after an explicit,
model-issued escalation, which lifts the restriction to repository-wide search. Every tool invocation,
including escalation itself, is logged in full.

### 3.5 Method E — Vector (graph-symbol)

Isolates one variable from Method B: does chunking at real function/class boundaries — reusing the
graph's own AST output rather than a second parser — retrieve better than arbitrary line windows, at a
fraction of the embedding cost? On the benchmark repository (Section 5), this produced an order of
magnitude fewer chunks than Method B for the same source.

## 4. Why Compare These Five Methods

The five methods are not five arbitrary configurations; they instantiate a small number of independent
design axes, and the comparison is structured to let each axis's effect be read off separately rather
than conflated.

- **Structural vs. semantic vs. agentic retrieval** is the primary axis under test (H1–H3): Methods A,
  B, and C are the three paradigms in their least-combined form.
- **Chunking granularity, held separately from retrieval paradigm**: Methods B and E differ *only* in
  chunk boundary construction (arbitrary line windows vs. real symbol boundaries), isolating whether
  chunking granularity — independent of retrieval paradigm — affects retrieval quality and cost.
  Without this pair, an improvement from graph-derived chunking could be misattributed to "more
  structural information" rather than to chunk-boundary quality specifically.
- **Combination vs. substitution**: Method D tests whether combining two paradigms' cost/precision
  trade-offs (Section 7.3, F9) outperforms either alone, or whether one paradigm's contribution is
  simply redundant with the other's once combined — a question that cannot be answered by evaluating A,
  B, and C in isolation.

This structure is what allows Section 7's findings to attribute a given result to a specific mechanism
(e.g. F9 isolates *why* two specific methods perform identically, rather than only reporting that they
do) rather than to the comparison as an undifferentiated whole.

## 5. Experimental Setup

- **Repository.** `fastapi_signin`, a small real FastAPI + SQLAlchemy + JWT authentication service
  (Python), chosen over a synthetic repository so retrieved code and generated answers could be checked
  against real, non-trivial application logic.
- **Benchmark.** Seven hand-authored questions spanning architecture, a specific control-flow trace
  (login), token validation, database configuration, data-model definitions, a utility script's
  behavior, and dependency identification (`docs/fastapi_signin_benchmark.json`). Each question carries
  an `expectedFiles` ground-truth list; `expectedSymbols` is deliberately left empty (Section 6.2).
- **Answer-generation model.** Held constant across all five methods within a given run — `qwen2.5-
  coder:14b` for the majority of reported data; a second provider (Gemini) was exercised live at least
  once as a cross-model spot check, not as a controlled comparison arm.
- **Scope.** Single repository, single natural language, single primary answer-generation model — a
  deliberate methodological choice: evaluating one language controls for AST-parser maturity varying
  by language, which would otherwise be entangled with retrieval-strategy quality if left uncontrolled.
  Generalization beyond this scope is not claimed.

## 6. Results

### 6.1 Quantitative comparison

The most recent trial, collected after every known measurement-instrument bug (Section 7.1) was fixed
and independently verified:

| Method | Avg. latency | Avg. context tokens | File precision | File recall |
|---|---|---|---|---|
| Graph | ~2.0 s | 458 | 0.55 | **0.87** |
| Vector | ~0.7 s | 301 | 0.75 | 0.64 |
| Direct | ~49 s | 238 | 0.75 | 0.59 |
| Hybrid | ~14 s | 618 | 0.55 | **0.87** |
| Vector (graph-symbol) | **~0.3 s** | 136 | **0.89** | 0.54 |

Graph and Hybrid post identical precision/recall — a structural consequence of their implementation
(F9), not coincidence — while Hybrid incurs roughly 7× Graph's latency and comparable-or-greater
context cost for no measured retrieval-quality gain on this benchmark. Vector (graph-symbol) leads on
both precision and speed by a wide margin. Direct's figures are the least trustworthy of the five
(F5) and should not be cited as a stable point estimate without the repeated-trial treatment that
finding describes.

### 6.2 Evaluation metrics used

- **File precision / recall** — exact, case-insensitive substring match between a method's retrieved
  files and a question's hand-authored ground truth. `NaN` (not a fabricated zero) when a question
  defines no expected files.
- **Symbol recall** — whether an expected symbol name appears as a substring of a retrieved file
  *path*. Structurally inapplicable to per-module (rather than per-symbol-file) codebases such as the
  one evaluated here, where no symbol name can appear in a file path regardless of retrieval quality;
  not collected for this reason.
- **Context efficiency** — retrieved-context word count (a coarse proxy, not a real tokenizer) and
  retrieval latency, measured around retrieval only.
- **Human score (0–3)** — intended as the one quality signal independent of the answering model judging
  its own output; not yet exercised on any data reported here (Section 8).

## 7. Findings

Each finding was independently confirmed against real code, a real repository, or a real model
output — not inferred from expected behavior.

### 7.1 Findings affecting measurement validity

**F1 — A path-separator mismatch silently zeroed file precision/recall for two of five methods.**
The scoring routine matched retrieved paths against ground truth via substring containment. Two methods
built retrieved paths with Windows-native backslashes while the benchmark's expected-file paths use
forward slashes; the two never matched, so precision/recall for exactly those two methods read near
zero regardless of actual retrieval quality, while the other three methods happened to already
normalize path separators internally — masking the discrepancy from the aggregate numbers alone until
traced to source. Any figure for the two affected methods collected before the fix is instrument error,
not a result.

**F2 — Two agentic methods echoed the question's or the evaluation prompt's own wording back as a
search query, a construct-validity confound rather than a retrieval-quality signal.** Both agentic
methods were observed searching for literal English phrases lifted from the question itself or from
the tool's own guidance text, rather than translating the question into a code-shaped search term.
Because the resulting failure depends on whether a specific phrasing happens to lexically overlap the
codebase's vocabulary, it measures an accident of wording rather than the retrieval strategy's actual
capability — a real threat to the internal validity of any comparison drawn from affected runs.
Mitigated via prompt rewording and a deterministic wording-echo detector; residual risk from phrasings
not covered by the detector is not claimed to be eliminated.

**F3 — A structural blind spot in symbol-boundary chunking made an entire class of file permanently
unretrievable, independent of ranking.** Two methods chunk only nodes identified as real function/class
definitions. A file consisting entirely of top-level script statements produces zero such chunks and is
therefore structurally absent from the index regardless of relevance. Confirmed reproducible across
three independent runs on an identical question before a whole-file fallback was added for the
zero-symbol case, after which the same file's chunk ranked first for the same question. This is a
general property of symbol-boundary chunking applied to any codebase containing non-declarative
(script-style) files, not specific to the repository evaluated here.

### 7.2 Findings about retrieval-method behavior

**F4 — Retrieval determinism and answer-synthesis determinism are separate properties, and only the
former held for graph-based retrieval.** Across repeated identical runs, Method A's retrieved file set
was identical every time. Its final answer text, generated from that identical context, was not: across
three runs on the same question, the answer was respectively fully correct, a flat refusal, and a
subtly incorrect variant conflating two distinct functions in the real call chain. Precision/recall
stability across runs does not imply the produced answers are equally stable.

**F5 — The no-index agentic baseline's retrieval-quality metrics have not converged across repeated
trials, even across successive fixes targeting specific failure modes.** Across four successive runs of
the identical benchmark, each following a real fix to a previously-identified failure mode, Method C's
(precision, recall) pair moved (0.81, 0.55) → (0.74, 0.28) → (0.60, 0.32) → (0.75, 0.59); the other four
methods' precision/recall were identical, to two decimal places, across every one of the same runs.
This is consistent with Method C's retrieved-file set being determined by a multi-round, stateful
decision process rather than a single deterministic lookup, and indicates single-run point estimates
for this method specifically should not be treated as representative.

**F6 — Elevated precision for the no-index baseline reflects retrieval narrowness, not retrieval
accuracy.** On questions where Method C succeeds, it frequently retrieves exactly one narrowly-correct
file and stops — mechanically producing high precision alongside low recall. This is a property of
*how* the method searches (narrow, early-stopping) rather than evidence of superior search targeting
relative to the graph- or vector-based methods.

**F7 — Two independent methods produced fully-formed, confidently-stated code that does not exist in
the repository, presented as direct quotation.** On an architecture question, the no-index baseline
produced an entire plausible-but-fictitious module structure resembling a generic tutorial rather than
the verified repository content. On a separate database-configuration question in a later run, the
Hybrid method produced a fabricated connection string built from configuration fields that do not exist
anywhere in the real settings class, which in fact exposes a single URL string. Both were verified
against source and are unambiguous fabrications. This failure mode — confident, well-formed fabrication
presented as quotation — occurred in a method with substantial retrieved context available, not only in
the weakest-context method, indicating that additional retrieved context does not by itself prevent it.

**F8 — Package/library identification is a recurring, specific weak point for graph-based and
agentic-hybrid retrieval, independent of F7.** On a dependency-identification question asked
identically across multiple runs, the graph-based and hybrid methods repeatedly named plausible but
incorrect libraries where the real repository's manifest names different ones; the vector-based and
no-index methods, when they answered the question at all, named the real dependencies correctly on
every observed run. This suggests the graph traversal and hybrid tool loop, as currently prompted, are
more prone to substituting generic domain knowledge for the retrieved package manifest specifically.

### 7.3 A structural relationship between two methods

**F9 — One method's retrieved-file set is a superset-or-equal of another's by construction, explaining
their identical measured performance.** Method D's first tier directly composes Method A and includes
its entire output in the final retrieved-file set unconditionally; later tiers can only add further
files, never remove from that base. On the benchmark evaluated here, the later tiers never added a file
outside what Method A alone would have touched, so the two methods' file-based metrics came out
numerically identical while Method D incurred substantially higher latency and token cost for no
measured retrieval-quality benefit. Whether this holds on a benchmark where the later tiers' escalation
path is actually load-bearing (i.e., where Method A's own traversal misses a relevant file) is untested.

## 8. Threats to Validity

- **Sample size.** One repository, seven questions, effectively one trial per method for four of the
  five methods (justified by F4/F5's determinism finding for those four) but explicitly not sufficient
  for Method C, which F5 shows requires repeated trials. No claim of statistical significance is made.
- **Benchmark not yet tagged along the H1/H2 hypothesis axis** (Section 1) — required before the
  results in Section 6 can speak to H1/H2 specifically, rather than only the general ordering in H3.
- **No human scoring collected yet** on any of the data reported here (Section 6.2).
- **Symbol recall not reported**, for the structural reason given in Section 6.2, not by omission.
- **Single language, single repository, single primary answer-generation model** (Section 5) — a
  deliberate, stated scope, not yet extended.
- **Two enhancement mechanisms are implemented but excluded from Section 6's results**: a deterministic
  check using the graph's own call-edges to detect when Method D's first tier missed a referenced file,
  and a universal self-consistency pass re-checking each draft answer against its retrieved context.
  Both are unit-verified but not yet run against the benchmark, to avoid conflating two different
  measurement instruments in one results table (Section 9).
- **Qualitative answer-quality judgments in Section 7.2** were made by manual inspection against real
  source files during development, not via the tool's own persisted scoring mechanism.

## 9. Conclusion

Under one shared evaluation harness holding repository, benchmark, answering model, and prompt
constant, five retrieval strategies spanning graph-based, vector-based, and agentic paradigms were
implemented and empirically compared. Beyond a preliminary quantitative ordering consistent with H3,
this work's primary contribution is a set of nine independently-verified findings: three that identify
and resolve specific threats to the evaluation instrument's own validity (F1–F3), and six that
characterize real, reproducible properties of the retrieval methods themselves — most notably a
demonstrated separation between retrieval determinism and answer-synthesis determinism (F4), measurable
non-convergence of a no-index baseline's retrieval quality across repeated trials (F5), two documented
cases of confident code fabrication presented as direct quotation (F7), and a structural explanation
for why two of the five methods perform identically (F9). Confirming H1 and H2 specifically, extending
beyond a single repository and language, and evaluating the two implemented-but-untested enhancement
mechanisms against this same harness are identified as the immediate next steps (Section 8, Section 9
of the companion methodology document).

## References

- Graphify — AST extraction and clustering tool used for graph construction: https://github.com/Graphify-Labs/graphify
- sqlite-vec — SQLite vector search extension: https://github.com/asg017/sqlite-vec
- FaissNet — .NET binding for Meta's FAISS: https://www.nuget.org/packages/FaissNet
- LangChain.NET — `LangChain.Databases.Sqlite` vector store: https://github.com/tryAGI/LangChain
- `docs/fastapi_signin_benchmark.json` — benchmark question set used in Section 5–6.

> A conventional Related Work section (prior published work on graph-based and vector-based RAG for
> code, agentic retrieval, and hybrid retrieval-augmented systems) is intentionally left for you to
> populate with real, peer-reviewed citations relevant to your specific venue — none are fabricated
> here, since none were independently verified during this development process.
