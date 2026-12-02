# Scaling Validation Roadmap

A working checklist for reaching a conclusive answer to "is this any large/small repo
compatible?" — not a claim, a map of what's confirmed, what's missing, and what each
remaining step is actually for. Update the checkboxes as you go; don't skip a waypoint's
decision gate just because the run finished.

## Where this comes from

`ComputeTopK`/`ComputeSeedTopK`/`ComputeMaxToolLoopSeconds` (in `GraphSymbolVectorRetrievalStrategy.cs`
and `HybridRetrievalStrategy.cs`) are formulas tuned and verified against exactly two real
repositories. That's enough to prove the mechanism doesn't crash and doesn't regress the
small case — it is **not** enough to claim the formula "scales to any repo," because two
points can't distinguish a sensible curve from a coincidence that happens to work at both
ends. This roadmap exists to close that gap, or to honestly document that it wasn't closed.

## The two thresholds that actually matter

Before picking repos, know where the formulas actually move — otherwise you can spend a
session testing a "medium" repo that turns out to be numerically invisible to the fix:

| Formula | Floor | Starts moving above floor when... |
|---|---|---|
| `ComputeTopK` / `ComputeSeedTopK` (1% of chunks, floor 5) | 5 | chunk count > **500** |
| `ComputeMaxToolLoopSeconds` (10s + nodes/200) | 10s | node count > **200** |

A repo below both thresholds will produce numerically identical behavior to the small
test repo, no matter how different its actual content is. That's real — it just doesn't
tell you anything new about the scaling formula.

## Repository tiers — status as of 2026-09-08

| Tier | Repo | Chunks (graph-symbol) | Nodes | Edges | Computed top-K | Computed time budget | Role |
|---|---|---|---|---|---|---|---|
| Small (floor) | `fastapi_signin` | 18 | 36 | — | 5 (floor) | 10s (floor) | ✅ done — baseline, already verified |
| Small #2 | `python-hls-streaming` | 68 | 160 | 285 | 5 (floor) | 10s (floor) | ✅ numbers confirmed 2026-09-08 — still floor on both formulas, does **not** test interpolation |
| **Interpolation (missing)** | *unidentified* | need ~500–2,000 | need ~200–2,000 | — | would be > 5, < 24 | would be > 10s, < 31s | ⬜ **the critical gap** — nothing currently fills this row |
| Large (ceiling, one point) | `REOS` (app/ scope) | 2,379 | 4,232 | 12,022 | 24 | 31s | ✅ done — the only above-floor point |
| Large #2 (ceiling, second point) | `REOS` (root scope) | — | ~9,231 (observed) | — | — | 45s (likely at/near ceiling) | ⬜ not yet formally logged — the Hybrid run on 2026-09-06 showed a 45s budget from 9,231 nodes; worth confirming this is really the ceiling clamp firing, not a coincidence |
| **Beyond-ceiling (optional, missing)** | *unidentified* | need > 2,379 | need > 4,232 | — | 40 (ceiling) | 45s (ceiling) | ⬜ lower priority — only needed if you want to claim the ceiling itself is safe, not just that two real repos didn't hit it |

## Waypoint 1 — lock in what the three repos you already have can prove (do this first, it's free)

- [ ] Re-run `graphify update .` inside `python-hls-streaming` before testing it — its
      `GRAPH_REPORT.md` is dated 2026-08-23 and flags itself as possibly stale
      ("Run `git rev-parse HEAD` and compare"). Don't test against a graph that doesn't
      match the current source.
- [ ] Run the standard benchmark question set (architecture overview, a specific-file
      question like the docker-compose one, a dependency-identification question, an
      auth/flow question) against `python-hls-streaming` through all five methods.
- [ ] **Decision gate:** does Hybrid/graph-symbol behave identically to `fastapi_signin`
      on this repo (same top-K, same time budget, no new failures)? If yes, that's a real,
      useful confirmation — "floor behavior is stable across two independently-different
      small repos, not just one" — write it up as exactly that claim, not as "medium-repo
      validated."
- [ ] Separately, confirm the manifest-chunking fix generalizes here too: ask the
      docker-compose/Dockerfile question against this repo (it has both) and check the
      answer is grounded in the real file, the same way REOS was checked line-by-line
      before trusting it.
- [ ] Log whatever the Hybrid "reads the right file but stops at 50 lines" gap (found
      2026-09-06 on REOS) does here — does it recur on a much smaller manifest file, or
      is it REOS/384-line-file-specific? This is a real open finding, not yet named F-something.

## Waypoint 2 — find or build the interpolation repo (the actual missing piece)

This is the step that determines whether you can make the "scales continuously" claim at
all. Two options, in order of preference:

- [ ] **Find one you already have access to.** Check `trade\backend`,
      `wellbore\ROG_wellbore_II`, or any other Python backend in your existing projects —
      run a quick node/chunk count check (same one-liner used on `python-hls-streaming`:
      `grep -o '"_callable": true' graphify-out/graph.json | wc -l` after a `graphify`
      run) before committing time to the full benchmark. Target: **500–2,000 chunks,
      200–2,000 nodes.** Don't skip this check — assuming a repo is "medium-sized" by file
      count alone was already shown this session to be wrong for `python-hls-streaming`.
- [ ] **If nothing real is available**, consider a well-known, permissively-licensed
      medium-sized open-source Python repo (something like a mid-sized FastAPI/Django app
      with a few hundred files) rather than fabricating one — the whole point of every
      finding so far has been grounding in a real, checkable codebase; an invented repo
      would break that standard for exactly this one data point.
- [ ] Once identified, verify its real chunk/node counts *before* running the full
      benchmark (same discipline as above) and confirm they land inside the target range.
- [ ] Run the same standard question set as Waypoint 1.
- [ ] **Decision gate — this is the actual conclusion, not a formality:**
      - Compute what `ComputeTopK`/`ComputeMaxToolLoopSeconds` output for this repo's real
        numbers. Confirm the values land strictly between the small-repo floor and REOS's
        values (not equal to either).
      - Check retrieval quality at that midpoint qualitatively — does it look like a
        reasonable interpolation (breadth/time proportionate to repo size), or does
        something break in a way the two endpoint tests couldn't have revealed (e.g. the
        breadth is technically "more than floor" but still too narrow for this repo's
        actual complexity)?
      - **If it looks sensible:** you can now honestly write "verified at three points
        spanning roughly two orders of magnitude; the interpolation behaves as intended"
        instead of "verified at two endpoints."
      - **If it doesn't:** that's a real finding too — document the failure mode
        precisely (what repo size, what went wrong) and treat it as a boundary condition
        of the current formula rather than discarding the result.

## Waypoint 3 — beyond-REOS ceiling (optional, lower priority)

Only pursue this if you want to claim the 40-chunk/45-second ceiling itself is safe,
rather than just "not yet hit by anything tested."

- [ ] Identify a repo larger than REOS (> 2,379 chunks / > 4,232 nodes) — a large
      monorepo or a bigger real production codebase, if one is available to you.
- [ ] Run the standard question set.
- [ ] **Decision gate:** does the 40-chunk/45s ceiling still provide enough breadth/time,
      or does the original narrow-retrieval failure this whole fix was built to solve
      start reappearing past REOS's scale? Either answer is a legitimate, citable result —
      the ceiling holding is good news; the ceiling being insufficient is a real limitation
      worth stating precisely (at what scale, what evidence) rather than leaving as a
      vague caveat.

## Waypoint 4 — consolidate into the paper

- [ ] Update `docs/research-architecture.md`'s existing "what 'scales to any repo size'
      actually means here" paragraph with whatever Waypoints 1–3 actually produced —
      replace "two real data points" with the real final count and the real conclusion,
      not an upgraded claim beyond what was actually tested.
- [ ] Update `docs/academic_research.md`'s Threats to Validity section the same way.
- [ ] If Waypoint 2's interpolation repo produced a new finding (good or bad), give it its
      own F-number alongside F1–F9, with the same real-evidence structure (what broke,
      what proved it, what was verified).
- [ ] If the Hybrid "under-reads a long file" gap from Waypoint 1 recurs elsewhere, decide
      then whether it needs its own fix or just its own documented finding — don't fix it
      preemptively before confirming it's a repeatable pattern, same standard already
      applied to every other bug this session.

## Keep the benchmark questions consistent across repos

Use the same question *categories* worded consistently across every repo tested (architecture
overview, a specific-manifest-file question, a dependency/package-identification question, an
auth/business-logic-flow question) rather than ad hoc per-repo questions — that's what makes
"F4 held across three repos" a real cross-repo claim instead of three separate anecdotes.
