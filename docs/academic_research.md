# A Comparative Study of Graph, Vector, and Agentic Retrieval for Repository-Level Code Question Answering

**Research Report**

**Study area:** Empirical software engineering and retrieval-augmented generation

**Implementation:** CodeAnalyzer.Research, C#/.NET and Avalonia

**Report status:** Implemented research instrument and exploratory case-study results

**Revision date:** 9 October 2026

## Abstract

Repository-level code question answering requires locating evidence distributed across
functions, modules, configuration files, and dependency manifests. Structural graph
retrieval, semantic vector retrieval, and agentic filesystem exploration provide different
ways to select that evidence. This study describes an implemented desktop research
instrument comparing five configurations: graph traversal, line-window vector retrieval,
no-index agentic exploration, graph-seeded hybrid exploration, and graph-derived symbol
vector retrieval. A shared runner applies the same final answer provider and prompt
template to each configuration and persists results for inspection and comparison. The report
examines a seven-question benchmark session on a small FastAPI authentication repository
and a separate three-question exploratory session on the larger REOS application. In the
FastAPI session, Graph and Hybrid reported identical aggregate file-level precision and
recall, while Hybrid incurred greater retrieval-stage latency and supplied more context.
Graph-symbol vector retrieval reported lower retrieval-stage latency and smaller context
volume, but lower recall than Graph. These observations do not establish superior
answer correctness because aggregate human ratings are absent. Source inspection identifies
limitations in substring-based file scoring, path-based symbol recall, context word counts
labeled as tokens, and timing that excludes final answer generation. The study contributes
an implemented comparison instrument and an exploratory analysis of evidence coverage,
retrieval cost, and measurement validity. Its conclusions are restricted to the recorded
sessions and implementation examined; no statistical significance or general superiority
of a retrieval paradigm is claimed.

**Keywords:** repository question answering; retrieval-augmented generation; code retrieval;
graph traversal; vector search; agentic exploration; evidence coverage; empirical evaluation.

## Contents

- [Chapter 1: Introduction](#chapter-1-introduction)
- [Chapter 2: Literature Review](#chapter-2-literature-review)
- [Chapter 3: Research Methodology](#chapter-3-research-methodology)
- [Chapter 4: System Architecture](#chapter-4-system-architecture)
- [Chapter 5: Preliminary Results](#chapter-5-preliminary-results)
- [Chapter 6: Discussion and Threats to Validity](#chapter-6-discussion-and-threats-to-validity)
- [Chapter 7: Conclusion](#chapter-7-conclusion)
- [References](#references)
- [Appendix A: Research Artifact and Implementation Map](#appendix-a-research-artifact-and-implementation-map)
- [Appendix B: Professional and Technical Interview Relevance](#appendix-b-professional-and-technical-interview-relevance)

## Chapter 1: Introduction

This study examines how different retrieval methods support question answering over source
code repositories. It presents an implemented comparison system that retrieves repository
evidence through five configurations and uses a shared language model to generate final
responses. The main concern is how these configurations differ in the evidence they supply,
the retrieval-stage cost they incur, and the limitations affecting their evaluation.

The report describes the implemented system and examines results from existing repository
sessions. It distinguishes retrieval performance from answer correctness and interprets
the observations within the limits of the available data.

### 1.1 Background of the Study

Understanding an unfamiliar repository involves more than identifying individual functions.
Developers need to trace execution across modules, connect configuration to runtime behavior,
locate dependency declarations, and distinguish implemented behavior from conventional
framework patterns. A language model can produce a plausible explanation without having
retrieved the source required to support it. Repository question answering therefore needs
both evidence selection and evidence-grounded synthesis.

Retrieval-augmented generation provides a foundation for grounding generated answers in
external information (Lewis et al., 2020). For source code, that information may be selected
using structural relationships, similarity between query and code embeddings, or model-chosen
filesystem operations. These mechanisms expose different evidence and incur different
indexing and query-time costs. Their comparison is relevant to developer tools that must
operate within bounded context windows and available compute resources.

### 1.2 Problem Statement

A retrieval configuration may perform well when questions include explicit function, class,
or module names, but struggle when equivalent questions are expressed in ordinary developer
language. A symbol-focused index
can retrieve concise function evidence while omitting relevant module-level statements or
manifests. An agentic method can recover missing evidence, but may spend additional model
calls pursuing unsuccessful search terms. Moreover, a correct retrieved-file set does not
guarantee a correct answer.

The problem addressed by this study is how the implemented configurations differ in
reported evidence coverage and retrieval-stage cost, and how reliably the existing metrics
represent these differences. A common final answer model reduces variation caused by model
selection, but does not eliminate differences in exploration prompts, context volume,
model-call count, or index preparation. Interpreting the results therefore requires examining
both the recorded outputs and the evaluation implementation.

### 1.3 Aim and Objectives

The aim is to document and examine the implemented retrieval comparison system and the
exploratory evidence already produced by it.

The objectives addressed in this report are:

1. Describe the five implemented configurations and their shared evaluation workflow.
2. Present recorded retrieval diagnostics from the annotated FastAPI benchmark session.
3. Examine the larger-repository session as a separate exploratory observation.
4. Identify differences in reported source coverage, context volume, and retrieval-stage time.
5. Analyze measurement limitations and documented failure cases affecting interpretation.

### 1.4 Research Questions

**Table 1. Research questions addressed using the existing implementation and records.**

| ID  | Research question                                                                     | Evidence examined                                                                       |
| --- | ------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------- |
| RQ1 | How do the five configurations differ in reported source coverage and context volume? | FastAPI expected-file annotations, reported file metrics, and per-method context counts |
| RQ2 | How does retrieval-stage cost differ across the configurations?                       | Timing boundaries in ExperimentRunner and recorded session averages                     |
| RQ3 | What do the recorded source sets reveal about Graph and Hybrid's relationship?        | Hybrid source accounting and equal aggregate file metrics in the FastAPI session        |
| RQ4 | Which measurement and retrieval limitations affect the comparison?                    | Scoring implementation, chunk construction, export provenance, and development records  |

The questions are descriptive and diagnostic. Earlier directional hypotheses about
relationship questions, vocabulary gaps, and repository scale are not treated as tested
outcomes in this report.

### 1.5 Scope and Limitations

The implemented system answers questions about repositories through five retrieval
configurations and a common final synthesis stage. The annotated pilot concerns a Python
FastAPI service. A separate export records exploratory use on a larger Python application.
Neither constitutes a controlled multilingual or multi-model study.

The report does not evaluate autonomous issue repair, code-generation correctness, or
production deployment outcomes. The report covers existing retrieval and evaluation behavior. Application persistence
stores research sessions and results; this is not a claim of adaptive agent memory.

### 1.6 Significance of the Study

The instrument makes contrasting retrieval behaviors visible within one application and
retains outputs for later inspection. The case study also exposes how metrics, source
accounting, and synthesis behavior limit conclusions drawn from a working system.
The contribution is an implementation and evidence-based diagnostic report; integrating
established retrieval components does not independently establish algorithmic novelty.

## Chapter 2: Literature Review

### 2.1 Retrieval-Augmented Generation

Lewis et al. (2020) combine generation with retrieved non-parametric information for
knowledge-intensive tasks. This provides a conceptual foundation for conditioning answers
on external evidence. The present system applies that principle to repository context;
it does not reproduce the original paper's trained retriever-generator architecture.
[Primary source](https://arxiv.org/abs/2005.11401)

### 2.2 Repository-Level Code Understanding and Question Answering

RepoQA evaluates long-context code understanding through Searching Needle Function, where
a model locates a function from its natural-language description (Liu et al., 2024).
This motivates testing meaning-based retrieval rather than identifier matching alone.
Function location, however, is narrower than an explanation requiring several source files.
[Primary source](https://arxiv.org/abs/2406.06025)

CodeRepoQA provides a large-scale, multi-turn software-engineering QA benchmark
(Hu et al., 2024). It offers a direction for evaluating questions beyond a locally
authored pilot. This instrument currently runs questions through a common pipeline;
its conversation interface should not be equated with a controlled multi-turn benchmark.
[Primary source](https://arxiv.org/abs/2412.14764)

CoReQA constructs repository questions from GitHub issues and comments and evaluates
answer quality across multiple dimensions (Chen et al., 2025). Its emphasis on realistic
questions supports treating file retrieval and answer correctness as distinct outcomes.
[Primary source](https://arxiv.org/abs/2501.03447)

### 2.3 Structural and Semantic Retrieval

Structural retrieval follows relationships in a repository representation. This project
uses Graphify's query interface rather than implementing a new graph traversal algorithm.
The existing project notes describe lexical matching for query seeds, making seed discovery
a potential limitation separate from the graph's relationship coverage.

Semantic retrieval ranks embedded source chunks against an embedded question. In this
instrument, line windows and graph-derived symbol anchors provide two context-construction
approaches. They differ in boundary construction and corpus inclusion: symbol fallbacks and manifest
handling change which evidence is available.

### 2.4 Agentic Exploration

ReAct interleaves model outputs with actions that obtain external information
(Yao et al., 2023). The Direct and Hybrid configurations adopt a bounded, plain-text
action-observation loop over filesystem operations. Their results depend on the selected
model, tool descriptions, parsing rules, and stopping policy, as well as repository content.
[Primary source](https://arxiv.org/abs/2210.03629)

### 2.5 Research Gap and Positioning

The cited work provides foundations for grounded generation, repository understanding,
and model-directed exploration. This report does not claim an exhaustive review or the
absence of earlier comparisons. Its focus is an inspectable implementation-level comparison
of five configurations, together with the measurement and coverage issues observed in its
local records. This is narrower than evaluating a new retrieval algorithm or establishing
a state-of-the-art result.

## Chapter 3: Research Methodology

### 3.1 Research Design

The study uses an implementation-based exploratory case-study design. The research
instrument was built to compare retrieval configurations through a common final synthesis
pipeline. This report examines the current source, the existing benchmark, exported
session summaries, and documented development observations.

No new model trials were performed for this report. The recorded sessions are historical,
and the current implementation may differ from the version used to generate them.
Implementation inspection establishes present behavior; exports establish what was
reported in particular sessions. Neither substitutes for the other.

The observational unit is a repository-question-configuration result. Questions within
one repository are related observations. The two sessions are not a balanced, controlled
multi-repository experiment.

### 3.2 Retrieval Configurations

**Table 2. Implemented configurations and their distinguishing mechanisms.**

| Method                 | Index preparation                                        | Query-time mechanism                                                                    |
| ---------------------- | -------------------------------------------------------- | --------------------------------------------------------------------------------------- |
| A: Graph               | Graphify extraction and clustering, or graph-cache reuse | Graphify query and returned structural context                                          |
| B: Vector              | Line windows, embeddings, selected vector backend        | Query embedding and nearest-neighbor retrieval                                          |
| C: Direct              | No retrieval index                                       | Model-directed grep, glob, and bounded reads                                            |
| D: Hybrid              | Graph preparation                                        | Graph candidates, localized vector scoring, restricted exploration, optional escalation |
| E: Graph-symbol vector | Graph-derived anchors, fallbacks, manifests, embeddings  | Query embedding and size-dependent nearest-neighbor retrieval                           |

All configurations use the selected final provider and prompt template within a run.
Direct and Hybrid make additional model calls during retrieval. The comparison concerns
complete implemented configurations, not a single isolated algorithmic variable.

### 3.3 Data Sources

The [FastAPI benchmark](fastapi_signin_benchmark.json) contains seven hand-authored
questions covering architecture, login, token validation, database setup, models and schemas,
seed-script behavior, and dependencies. Each question defines expected files. Expected
symbols are empty. The difficulty field mixes labels such as easy, medium, architecture,
and dependency, so it is not treated as a calibrated measure of task complexity.

The [28 August FastAPI export](Chat_8_28_2026_12_54_PM_comparison.md) provides aggregate
and per-turn records for seven questions across five methods. The
[2 September REOS export](Chat_9_2_2026_12_41_PM_comparison.md) provides three turns
on a larger repository scope without expected-file or human-rating aggregates.

The [research architecture](research-architecture.md) and
[methodology notes](research-methodology.md) provide development observations. Such notes
are distinguished from directly inspectable exported measurements.

### 3.4 Execution Procedure

Repository selection and indexing precede question evaluation. Graph extraction can be
reused from an existing cache, while vector preparation depends on the selected configuration.
A typed question and a loaded benchmark question enter the same research chat pipeline.

For each question, ExperimentRunner performs the following implemented sequence:

1. Call the next configuration's RetrieveContextAsync and time that call.
2. Obtain its reported source paths and compute file and symbol diagnostics.
3. Construct the common final prompt using the retrieved context and original question.
4. Generate the final answer using the selected provider and model.
5. Collect the answer, sources, timing, context count, and available execution log.
6. Continue with the next configuration and return the result list to the chat pipeline.

Configurations run sequentially. Research results are persisted, and optional manual
scores can be assigned through the interface. Benchmark loading iterates the questions;
it is not documented here as an automated repeated-trial or randomized-order experiment.

### 3.5 Implemented Evaluation Metrics

For reported file matching, the implementation creates distinct source and expected-path
sets after replacing backslashes with forward slashes. Let M be the number of retrieved
paths containing at least one expected path as a case-insensitive substring:

`Reported precision = M / number of distinct retrieved paths`

`Reported recall = M / number of distinct expected paths`

When expected files are absent, both metrics are missing (NaN). When expected files exist
but no files are retrieved, both values are zero. This describes the current implementation,
rather than conventional exact-set precision and recall.

Multiple retrieved paths can match one expected substring. Consequently, M can overcount
the number of expected files found, and reported recall can potentially exceed one. The
separator correction addresses platform formatting but does not eliminate substring
ambiguity. These diagnostics should not be represented as verified exact evidence metrics.

**Table 3. Implemented measurements and interpretation limits.**

| Measure               | Implemented behavior                                      | Interpretation limit                                                               |
| --------------------- | --------------------------------------------------------- | ---------------------------------------------------------------------------------- |
| File precision/recall | Separator-normalized, case-insensitive substring matching | Diagnostic overlap; ambiguous paths can overcount recall                           |
| Symbol recall         | Expected symbol substring in a reported file path         | Does not establish that a symbol definition was supplied                           |
| ContextTokens         | Whitespace-split word count                               | Represents words, not model-token consumption                                      |
| LatencyMs             | Time inside RetrieveContextAsync                          | Includes agentic retrieval calls but excludes final synthesis                      |
| Human score           | Optional persisted rating from 0 to 3                     | Unscored records cannot establish answer correctness                               |
| Sources/logs          | Configuration-reported paths and available execution logs | Candidates, search hits, listings, and read content may differ in evidential value |

The exported context counts are relabeled as words in this report. File and symbol metrics
are absent when annotations are unavailable. Missing human scores are not replaced with
informal automatic ratings.

### 3.6 Analysis Procedure

The report reproduces existing session averages and checks their meaning against the
implementation. It compares timing and context volume descriptively and examines the
Graph/Hybrid source relationship. It does not compute significance tests, uncertainty
intervals, or pooled cross-repository rankings from these limited records.

Exported index times are interpreted with cache reuse in mind. The report separates
retrieval-stage time from total response latency and treats development cases as qualitative
observations rather than counted error rates.

### 3.7 Persistence and Research Data

The tool uses a research-specific SQLite database for sessions, questions, retrieval
outputs, answers, and optional scores. Session- and repository-level aggregate views
and Markdown exports make existing results inspectable. Persistence supports traceability,
but available summaries do not recover all model settings, source commits, or cache state
for the historical runs.

This report uses local files and source inspection. It does not change the live database
or remove user sessions.

## Chapter 4: System Architecture

### 4.1 Overview

CodeAnalyzer.Research is an isolated desktop application with a shared retrieval interface,
provider abstraction, experiment runner, and separate SQLite research database. Repository
indexing is performed before question evaluation. The runner subsequently evaluates each
configured method and persists outputs through the chat pipeline.

![Implemented sequential evaluation workflow showing indexing, retrieval, diagnostics, answer generation, and research persistence.](figures/research-evaluation-workflow.png)

_Figure 1. Implemented evaluation workflow. Retrieval configurations execute sequentially;
the diagram does not represent parallel evaluation of A-E._

### 4.2 Graph and Vector Retrieval

Graph retrieval delegates querying to Graphify and recovers source paths from its output.
Its observed seed-matching behavior is a property of that implementation, not of all
structural retrieval systems. Vector retrieval embeds fixed-width line chunks and ranks
them against a query embedding. Pluggable backends provide alternative search execution
paths; limited agreement checks do not establish equivalence for all datasets or settings.

### 4.3 Direct and Hybrid Exploration

Direct uses a bounded action-observation loop without a prebuilt index. Hybrid first obtains
graph candidates, scores localized chunks, and supplies the seed to exploration. Restricted
grep/glob can escalate to repository-wide search; reads are not restricted to the candidate
set. Final Hybrid context combines seed text, graph text, and the exploration transcript.

Hybrid retains graph sources in its reported source set. Consequently, source-level equality
with Graph does not establish equality of supplied evidence or synthesized answers. Its
current size-dependent loop budget is checked between iterations and cannot interrupt a
slow in-flight request; it is a soft stopping policy.

![Hybrid retrieval pipeline showing graph candidates, vector ranking, restricted exploration, escalation, and retained seed and graph evidence.](figures/research-hybrid-retrieval.png)

_Figure 2. Implemented Hybrid retrieval. Restricted and repository-wide exploration share
one bounded tool loop. The vector seed and graph context remain in the final context.
When no seed files are available, exploration starts with repository-wide scope._

### 4.4 Graph-Symbol Context Construction

GraphSymbolChunker anchors chunks at extracted symbol starts. Ends are estimated from the
next start and line caps, with a fixed window for the final symbol. A fallback covers a
bounded prefix for files without usable symbol chunks, while ManifestChunker supplies
additional infrastructure evidence. These are source-coverage decisions as well as
boundary decisions. A bounded prefix does not establish complete whole-file coverage.

Method E uses size-dependent retrieval breadth. The current implementation therefore cannot be described as fixed top-five in every case.
The historical exports do not fully identify the corresponding retrieval settings.

![Graph-symbol vector pipeline separating graph-derived chunk construction and embedding at index time from cosine-distance retrieval at question time.](figures/research-graph-symbol-vector.png)

_Figure 3. Implemented graph-symbol vector retrieval. Graphify supplies chunk anchors
during indexing; question-time retrieval ranks the prepared vector index without a
graph traversal or an agentic tool loop._

### 4.5 Persistence and Observation

Sessions, questions, retrieval outputs, answers, and optional ratings are persisted in a
research-specific database. Available execution logs permit inspection of some exploration
behavior. The available records are not complete structured trajectories; persistence is described
according to the information actually retained.

## Chapter 5: Preliminary Results

### 5.1 Evidence Sources and Status

The following tables reproduce values from existing local exports, inspected for this report.
They are historical observations, not newly executed experiments. Exact repository commits,
generation settings, and implementation versions are not recoverable from these summaries
alone. The metrics retain the limitations in Section 3.5.

### 5.2 Annotated FastAPI Pilot

The [28 August 2026 export](Chat_8_28_2026_12_54_PM_comparison.md) contains seven turns per
configuration, matching the seven-question pilot benchmark. No aggregate human score is
reported. Exported context-token values are relabeled as words in Table 4.

**Table 4. Historical FastAPI pilot averages, as reported by the export.**

| Method              | Retrieval-stage latency (ms) | Context words | Reported file precision | Reported file recall |
| ------------------- | ---------------------------- | ------------- | ----------------------- | -------------------- |
| Graph               | 1,542.86                     | 457.86        | 0.55                    | 0.87                 |
| Vector              | 1,385.29                     | 301.00        | 0.75                    | 0.64                 |
| Direct              | 90,646.29                    | 270.43        | 0.81                    | 0.55                 |
| Hybrid              | 15,585.57                    | 839.00        | 0.55                    | 0.87                 |
| Graph-symbol vector | 107.14                       | 131.29        | 0.93                    | 0.58                 |

Graph and Hybrid have identical aggregate reported file scores in this session, while
their retrieval-stage times and context volumes differ. This is compatible with shared
source accounting, but does not prove that exploration adds no answer value. Graph-symbol
retrieval has lower reported latency and context volume alongside lower recall than Graph.
Absent independent ratings, the table cannot identify an overall answer-quality winner.

The export also reports 10 line-window chunks and 17 graph-symbol chunks. Therefore,
fewer symbol chunks are not an inherent property of every repository. Other development
examples must not be substituted for this session's counts.

### 5.3 Larger-Repository Exploratory Session

The [2 September 2026 REOS export](Chat_9_2_2026_12_41_PM_comparison.md) records three turns
and a graph with 4,232 nodes, 12,022 edges, and 212 communities. It reports 2,162 line-window
chunks and 2,379 graph-symbol chunks. File metrics and human scores are absent.

**Table 5. Historical REOS exploratory averages; answer correctness was not scored.**

| Method              | Retrieval-stage latency (ms) | Context words |
| ------------------- | ---------------------------- | ------------- |
| Graph               | 1,627.33                     | 572.67        |
| Vector              | 1,778.33                     | 286.67        |
| Direct              | 76,484.00                    | 527.67        |
| Hybrid              | 22,829.67                    | 1,324.00      |
| Graph-symbol vector | 82.00                        | 53.00         |

The export's indexing backend label and per-turn vector label differ, limiting configuration
provenance. Very small reported graph indexing time may reflect cache reuse and should not
be interpreted as fresh extraction performance. This session demonstrates larger-repository
use, not successful scaling of answer quality.

### 5.4 Qualitative Failure Cases

Development notes describe separator mismatches in scoring, quoted or shell-shaped tool
arguments, searches echoing abstract question wording, missing non-symbol source, and
unsupported generated code. These are useful cases for structured reproduction. The evidence reproduced here does not establish independently replicated failure rates.

Runs collected after different fixes must be analyzed as different configurations.
Their variation does not establish stochastic non-convergence. Similarly, stable file
sets do not establish stable answer quality, and the presence of context does not ensure
that synthesis uses it faithfully.

## Chapter 6: Discussion and Threats to Validity

### 6.1 Interpretation

The preliminary evidence shows why reported coverage and retrieval-stage cost need joint interpretation. A broad graph
result may contain required files and unrelated material; a narrow vector result may be
efficient but omit important evidence. Agentic exploration introduces opportunities for
recovery and additional failure modes. The current observations characterize the recorded configurations without establishing
causal effects or a general ordering of answer quality.

### 6.2 Construct Validity

File paths are an incomplete proxy for useful evidence. A filename listing, a grep hit,
and a full relevant source span are not interchangeable. Substring scoring and path-based
symbol recall weaken the relationship between measured values and actual coverage.
Whitespace words do not measure model tokens, and retrieval timing does not measure total
user-perceived latency. These limitations restrict the strength of conclusions supported by the current instrument.

### 6.3 Internal Validity

Unequal source corpora, context budgets, model-call counts, and exploration prompts can
explain differences attributed to configuration. Fixed execution order can bias timing.
Graph-derived methods share infrastructure and source accounting, so they are not independent
mechanisms in every respect. Prompt changes made in response to pilot failures create a risk of benchmark overfitting.

### 6.4 External Validity

The annotated pilot is small and language-specific. The larger session is unannotated and
does not establish generalization. Model tool-use competence, parser coverage, repository
layout, and workload type may change outcomes. The available data supports only a bounded case-study interpretation.

### 6.5 Conclusion Validity

The exports lack blinded ratings, uncertainty estimates, and frozen repeated trials.
Deterministic lookup does not remove synthesis variability. Historical values whose exact
configuration is unresolved should remain exploratory. No statistical significance,
universal scaling, or paradigm superiority is claimed.

## Chapter 7: Conclusion

This study documents an implemented instrument comparing five retrieval configurations
for repository-level code question answering. A common final synthesis pipeline and
persistent research records allow contrasting source sets, context volumes, and retrieval
behavior to be inspected.

The annotated FastAPI session reports identical aggregate file scores for Graph and
Hybrid despite different retrieval-stage costs. Graph-symbol retrieval reports lower
retrieval-stage latency and smaller context, but lower recall than Graph. The larger REOS
session provides additional exploratory observations without ground-truth scores.
Neither session identifies an overall winner in answer correctness.

Implementation inspection exposes limitations in substring matching, symbol measurement,
source accounting, and cost labels. The contribution supported by the present evidence
is a working comparison instrument and an exploratory diagnostic analysis. The report
does not claim a new retrieval algorithm, statistical superiority, or universal scalability.

## References

Chen, J., et al. (2025). _CoReQA: Uncovering Potentials of Language Models in Code Repository
Question Answering_. arXiv:2501.03447. https://doi.org/10.48550/arXiv.2501.03447

Hu, R., et al. (2024). _CodeRepoQA: A Large-scale Benchmark for Software Engineering Question
Answering_. arXiv:2412.14764. https://doi.org/10.48550/arXiv.2412.14764

Lewis, P., et al. (2020). _Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks_.
NeurIPS 2020. https://arxiv.org/abs/2005.11401

Liu, J., et al. (2024). _RepoQA: Evaluating Long Context Code Understanding_.
arXiv:2406.06025. https://doi.org/10.48550/arXiv.2406.06025

Yao, S., et al. (2023). _ReAct: Synergizing Reasoning and Acting in Language Models_.
ICLR 2023. https://arxiv.org/abs/2210.03629

The cited literature is a starting foundation rather than a systematic review.

## Appendix A: Research Artifact and Implementation Map

**Table A1. Local artifacts supporting this report.**

| Artifact                                                                                                   | Purpose                                                                      |
| ---------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| [Research architecture](research-architecture.md)                                                          | Engineering design and development observations                              |
| [Research methodology](research-methodology.md)                                                            | Earlier methodology and implementation notes; some statements are historical |
| [FastAPI benchmark](fastapi_signin_benchmark.json)                                                         | Seven pilot questions and expected-file annotations                          |
| [FastAPI export](Chat_8_28_2026_12_54_PM_comparison.md)                                                    | Source of Table 4                                                            |
| [REOS export](Chat_9_2_2026_12_41_PM_comparison.md)                                                        | Source of Table 5                                                            |
| [Previous academic draft](archive/academic_research_before_restructure_2026-10-07.md)                      | Preserved history, including superseded claims                               |
| [ExperimentRunner](../research/CodeAnalyzer.Research/Evaluation/ExperimentRunner.cs)                       | Sequential execution, final prompt, timing, and word-count boundaries        |
| [RetrievalMetrics](../research/CodeAnalyzer.Research/Evaluation/RetrievalMetrics.cs)                       | Existing scoring implementation                                              |
| [Hybrid strategy](../research/CodeAnalyzer.Research/Retrieval/HybridRetrievalStrategy.cs)                  | Seed, exploration, escalation, and budget behavior                           |
| [GraphSymbolChunker](../research/CodeAnalyzer.Research/Retrieval/GraphSymbolChunker.cs)                    | Symbol anchors, estimated boundaries, and source fallback                    |
| [Graph-symbol strategy](../research/CodeAnalyzer.Research/Retrieval/GraphSymbolVectorRetrievalStrategy.cs) | Manifest inclusion and size-dependent retrieval                              |

The chapter structure follows the supplied LawGPT example's introduction, literature,
methodology, architecture, conclusion, and reference organization. Results and discussion
chapters are added for the exploratory case study. The sample is a formatting reference,
not scientific evidence for the claims made here.

## Appendix B: Professional and Technical Interview Relevance

The implementation supports discussion of strategy interfaces, provider contracts,
SQLite persistence, vector integration, index lifecycle, model residency, tool parsing,
cancellation, and measurement boundaries. An effective demonstration follows one question
from expected evidence to retrieval and synthesis, including a failure and its diagnosis.

A defensible portfolio description is:

> Built a C#/Avalonia instrument comparing five repository retrieval configurations through
> a shared LLM answer pipeline, with benchmark loading, SQLite persistence, retrieval
> diagnostics, and human scoring. Examined pilot results and investigated source-coverage
> and measurement limitations affecting interpretation.

Numerical claims should identify the relevant workload, configuration, measurement, and
supporting artifact. Professional relevance is separate from proof of scientific novelty.
