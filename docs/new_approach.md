                User Query: "Where is the HLS segment duration set?"
                                      │
                                      ▼

┌───────────────────────────────────────────────────────────────────────────┐
│ TIER 1: Hybrid RAG Scope Filtering │
│ • Graphify macro-prunes codebase down to a tight candidate file set │
│ • Local Vector Scorer runs cosine similarity ONLY on those target files │
└─────────────────────────────────────┬─────────────────────────────────────┘
│
▼
Tightly Pruned Seed Context Provided
│
▼
┌───────────────────────────────────────────────────────────────────────────┐
│ TIER 2: Bound Agent Tool Execution │
│ • Restricted GREP: Runs rapid string matches ONLY inside RAG-picked files│
│ • Target READ: Opens precise line segments to structurally verify content│
└─────────────────────────────────────┬─────────────────────────────────────┘
│
💡 Evaluates Context: Is the answer fully found?
├───► [YES] ──┐
│ │
▼ [NO] ▼
┌───────────────────────────────────────────┐ ┌─────────────────────────────┐
│ TIER 3: Dynamic Error-Correction │ │ 🎯 Final Output Pass │
│ • Escalates scope to repository-wide │ │ │
│ • GLOB/GREP: Scans unlinked orphan files │ │ • Highly Accurate Code Fix │
│ • Recovers context missed by Tier 1 │ │ • Zero Fluff Prompt Payload│
└─────────────────────┬─────────────────────┘ └─────────────────────────────┘
│
▼
Re-injects missing context
