# Research Tool — Redesign Proposal

Status: **draft, awaiting your approval — nothing in this doc has been built yet.**

## 1. What's actually wrong (diagnosed from the real code, not a guess)

The screenshot you shared is real — it's what `MainWindow.axaml` currently renders. Walking through it:

- **The middle column is fake.** The "Graphify" and "Vector" cards (`NET`/`CL`/`PX`, `DB`/`CL`/`RR`) are
  hardcoded `TextBlock` strings in the XAML (`MainWindow.axaml:175-224`) — not bound to any property,
  not fed by any real node/edge/chunk count. They will say "Nodes, edges, relationships" forever,
  whether you've indexed nothing or a 10,000-node repo.
- **"Chat Window" in the middle column is a dead placeholder** (`MainWindow.axaml:229-238`) that
  duplicates the real, working chat pane sitting in the third column — it does nothing and shows
  nothing.
- **"Collage or Export" buttons have no `Command` binding at all** (`MainWindow.axaml:246-247`) —
  clicking them does literally nothing.
- **"Include database source" / "Include other source types" checkboxes are dead.** They're backed by
  real properties (`MainWindowViewModel.cs:43,46`) but nothing ever reads `IncludeDatabaseSource` or
  `IncludeOtherSourceTypes` anywhere in `IndexRepositoryAsync` — checking them changes nothing. They
  were copy-pasted from the desktop app's repository pane without the logic that makes them real there.
- **"Open Graphify" just runs `graphify --help`** (`MainWindowViewModel.cs:81-112`) and reports whether
  it exits 0 — not a research action, just a dependency ping that duplicates what Index Repository's own
  error message already tells you if Graphify is missing. You want this button kept, so §2 repurposes it
  into something actually useful instead of cutting it.
- **"Create Benchmark" is broken.** You added this yourself after the initial build, and per your
  report it produces a folder instead of a benchmark JSON with questions/answers when clicked. I
  haven't diagnosed the root cause yet (`CreateBenchmarkAsync` in `MainWindowViewModel.cs:175-197`
  calls `PickSaveFileAsync` then `File.WriteAllTextAsync` with no try/catch around either — if the save
  dialog is misbehaving, any exception there is currently silently swallowed, the same
  `AsyncRelayCommand`-swallows-unhandled-faults issue found and documented earlier in the product
  app). Rather than debug a feature this proposal already recommends cutting, I'm folding it into the
  removal list below — confirm in your review and I won't spend time root-causing a button we're
  deleting.
- **"Load Benchmark" appears twice** — once in the "Resources" card, once in "Index State"
  (`MainWindow.axaml:125` and `:152`) — both wired to the same command.
- **Graph and Vector answers are stacked vertically in one bubble**, not side by side
  (`MainWindow.axaml:301-304`: a `StackPanel`, not a two-column `Grid`) — so the one thing you actually
  need for comparison, seeing both answers at a glance, doesn't exist.

None of this is a rendering bug — it's UI that was built out further than the actual research pipeline
underneath it, and the pipeline itself (indexing, chat, scoring, persistence) is solid and already
captures real per-answer data (`LatencyMs`, `ContextTokens`, `RetrievedSources`,
`FilePrecision`/`FileRecall`/`SymbolRecall` — see `AnswerViewModel.cs`). The fix is almost entirely
**subtraction** (remove the fake dashboard) plus **repointing real data at a real stats view** and
**turning the chat card into an actual split screen**.

## 2. Target layout — two columns, GUI-only, no CLI

```
┌─────────────────────┬──────────────────────────────────────────────┐
│  Setup (left)        │  Chat (right)                                │
│                      │                                              │
│  Repository           │  + New Chat        [ Stats ▾ ]              │
│  [ Select Folder ]     │  ─ session list ─                          │
│  path shown here       │                                              │
│                      │  ┌─ Turn ──────────────────────────────────┐ │
│  Answer model         │  │ "How does auth work?"                    │ │
│  (•) Ollama            │  │ ┌── Graph ─────────┐ ┌── Vector ────────┐│ │  ← graphify-based answer
│      [medgemma ▾]      │  │ │ 42ms · 310 tok   │ │ 118ms · 640 tok  ││ │  ← vector-based answer
│  ( ) Gemini            │  │ │ files touched:    │ │ files touched:   ││ │
│      [2.5 flash ▾]     │  │ │  AuthService.cs   │ │  AuthService.cs  ││ │
│                      │  │ │  TokenValidator.cs│ │  Login.razor     ││ │
│  Embed model [____]  │  │ │ "AuthService..."  │ │ "The code..."    ││ │
│                      │  │ │ Score: 0 1 2 3    │ │ Score: 0 1 2 3   ││ │
│  Vector backend      │  │ └──────────────────┘ └──────────────────┘│ │
│  (•) in-memory       │  └───────────────────────────────────────────┘ │
│  ( ) sqlite-vec      │                                              │
│                      │                                              │
│  [ Index Repository ]│                                              │
│  status text          │                                              │
│  progress (collapsed) │                                              │
│  [ Open Graphify ]    │                                              │
│  [ Load Benchmark… ]  │  [ type a question…                    ➤ ]  │
└─────────────────────┴──────────────────────────────────────────────┘
```

Everything happens through clicks and native file/folder dialogs — Graphify still runs as a background
subprocess (same as the product app does), but you never type a command or open a terminal.

### Left pane (Setup) — matches the product app's repository pane shape

- Select Folder (native picker) + path display — identical pattern to the desktop app.
- **Answer model — provider + model selection, same as the desktop Settings pattern** (radio buttons
  per provider, model field per provider). Replaces the old plain "Chat model" text box. See §3a below
  — this is a real scope addition, not cosmetic.
- Embedding model text field — stays Ollama-only for now (see open question 4).
- Vector backend radio (in-memory / sqlite-vec) — the original genuinely-new thing from your first ask.
- Index Repository button + status text + collapsible progress log.
- **Open Graphify — kept, repurposed to do something real.** See §3b below.
- Load Benchmark… (once, not twice).
- **Removed**: the dead database-source checkboxes, the decorative drag-and-drop "Resources" card,
  "Create Benchmark" (see open question 1 on the database checkboxes).

### Right pane (Chat) — the actual comparison surface

- Session list + New Chat, same as now (this part already works correctly).
- **A "Stats" toggle** next to New Chat that swaps the turn list for the real statistics panel
  described in §3 — collapses back to chat with the same toggle.
- Each turn: question header, then **Graph and Vector answer cards side by side in a two-column grid**
  (not stacked), each showing latency, token count, retrieved/touched files, precision/recall, the
  answer text, and inline 0-3 scoring — all of this data already exists in `AnswerViewModel`, it just
  needs a `Grid ColumnDefinitions="*,*"` instead of a `StackPanel`.

## 3a. Answer model selection — Ollama / Gemini, like the desktop Settings pattern

Right now the "chat model" that actually *writes* both answers is a single hardcoded Ollama-only text
field (`medgemma:latest` default). You want the same provider/model picker the desktop app has —
Ollama → pick a model (e.g. `medgemma:latest`), or Gemini → pick a model (e.g. `gemini-2.5-flash`) —
so the research tool can use whichever LLM you actually want to evaluate with, not just whatever's
running locally.

**Important constraint, so the comparison stays valid**: the selected provider/model answers *both*
the Graph side and the Vector side of every turn — never a different model per side. If Graph used
one LLM and Vector used another, a difference in the two answers could be the LLM, not the retrieval
method — that would break the entire point of this tool (comparing retrieval, not comparing LLMs).
Switching providers changes which LLM writes both answers for future turns; it doesn't let you mix.

What this needs under the hood:

- A small provider abstraction, standalone in the research module (same relationship
  `GraphifyRunner` has to the product's `GraphifyService` — mirrors the real, verified pattern without
  a `ProjectReference` to the desktop app). Two implementations to start: an Ollama one (already exists
  as `OllamaChatClient`, just needs wrapping behind the new interface) and a `GeminiProvider`
  (ported from the desktop app's already-verified one — same real API details: `?key=` query param,
  `contents:[{role,parts}]`, `systemInstruction`, HTTP 400 for a bad key).
- A **Gemini API key field**, stored through the OS's real secure credential store (Windows Credential
  Manager / macOS Keychain / Linux Secret Service) under its own research-scoped entry — never in
  `research.db`, matching the same reasoning `docs/architecture.md`'s "Secret storage" section already
  applies to the desktop app. Not reusing the desktop app's stored key automatically (they're isolated
  git branches/apps by design), so you'd enter it once here too.
- Model field behavior matches Settings: free-text/autocomplete, not a locked dropdown, since a
  freshly-released model may not be in any hardcoded list yet.

## 3b. Open Graphify — kept, made real

Currently this button just runs `graphify --help` and reports whether it exited cleanly — a dependency
ping, not a research action, and Index Repository already tells you if Graphify is missing. Repurposed
instead to **open the graph Graphify just built** — the cached `graph.html` artifact — using the OS's
default handler (`Process.Start` with `UseShellExecute = true`, opens in your default browser), so you
can visually inspect the graph structure Graph RAG is retrieving from while you're comparing answers.
No embedded WebView pane is being added (that's the larger, separately-flagged scope decision from the
earlier proposal) — this just hands the already-generated HTML file to your OS to open normally, the
same way double-clicking it in Explorer would. If nothing's been indexed yet, the button reports that
instead of failing silently.

## 4. Real statistics panel (replaces the fake dashboard)

Toggled in, not a separate fake middle column. Two sections, both computed from real rows in
`research.db` — nothing invented or hardcoded:

**Indexing stats** (captured once per "Index Repository" click):

| | Graph | Vector |
|---|---|---|
| Nodes / Edges / Communities | from Graphify's own output | — |
| Chunks indexed / embedding dims | — | from the chunker + embedding client |
| Indexing time | separately timed per strategy | separately timed per strategy |
| Backend | `graphify` CLI | in-memory / sqlite-vec |

**Comparison stats** (aggregated across every turn in the current session, or across the whole
repository — toggle):

| | Graph | Vector |
|---|---|---|
| Turns answered | N | N |
| Avg retrieval latency (ms) | | |
| Avg context tokens | | |
| Avg file precision / recall | | |
| Avg symbol recall | | |
| Avg human score (0-3) | | |
| Times faster than the other method | | |

Plus a per-turn table (question · Graph latency/files · Vector latency/files · which was faster) for
scrolling back through a whole session at a glance instead of reading each card individually.

## 5. What needs to change under the hood to make this real

- `IVectorIndex` gets a `Count` property (trivial for both `InMemoryVectorIndex` and `SqliteVecIndex`).
- `ExperimentRunner.IndexAsync` returns an `IndexingStats` record (node/edge/community counts, chunk
  count, per-strategy elapsed time) instead of `void`, so the Setup pane and Stats panel can show real
  numbers immediately after indexing.
- `GraphRetrievalStrategy` needs a way to surface node/edge/community counts. I have **not** assumed
  the exact field — before wiring this I'll check what Graphify actually writes (`graph.json`,
  `GRAPH_REPORT.md`, or `manifest.json` all exist in `graphify-out/`) and use whichever one really
  has these numbers, the same "verify before hardcoding" approach already used for `graphify query`.
- `ResearchChatRepository` gets a new aggregate query (e.g. `GetAggregateStatsForRepository`) that
  averages latency/tokens/precision/recall/score per method — powers the comparison table.
- `MainWindow.axaml`: drop the middle column, widen the chat column, change the per-turn answer layout
  from `StackPanel` to a two-column `Grid`, add the Stats toggle + panel.
- New standalone `IAnswerLlmProvider` (naming TBD) with `OllamaAnswerProvider` (wraps the existing
  `OllamaChatClient`) and `GeminiAnswerProvider` (ported from the desktop app's verified
  `GeminiProvider`) — `MainWindowViewModel` picks one instance to pass into `ExperimentRunner` based on
  the selected radio button, same instance used for both strategies' answer generation.
- A standalone credential-store service for the research module (mirrors the desktop app's
  `ICredentialStore` pattern rather than referencing it directly) to hold the Gemini API key securely,
  plus a new Setup-pane field for entering/testing it.
- "Open Graphify" changes from a `graphify --help` ping to opening the indexed repository's
  `graphify-out/graph.html` via `Process.Start(UseShellExecute: true)`.

## 6. Open questions — pick before I build

1. **Database-attach checkboxes** ("Include database source" / "other source types"): the product app
   has this as a real, working feature (SQL schema file or Postgres DSN, attached to the same
   Graphify build). Do you want it wired for real here too (true "exact copy" of the desktop flow), or
   dropped entirely since the original research spec scoped this tool to code-only repositories?
2. **Where does the Stats toggle live** — a button next to "New Chat" that swaps out the turn list (as
   sketched above), or a separate always-visible collapsible strip under the Index status text?
3. **Export**: worth keeping a real "Export Comparison Report" (dumps the stats table to CSV/Markdown),
   or cut it from scope entirely until you actually ask for it?
4. **Answer-model providers**: you named Ollama and Gemini specifically — is that the full set for now,
   or should OpenRouter/xAI (the desktop app's other two) be included too? And should the *embedding*
   model (used for Vector RAG's chunk embeddings, separate from the answer-writing model) stay
   Ollama-only, or should Gemini's embedding API be wired in as a second embedding option as well?

Once you approve (and answer the open questions above), I'll implement this, verify it end-to-end
against a real repository the same way the rest of this tool has been verified (never claim it works
without actually running it), and update `docs/research-methodology.md` to match.
