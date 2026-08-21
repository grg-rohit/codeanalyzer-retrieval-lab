"""PR diff review — analyse a unified diff and return a structured review.

The review uses graph context to understand what changed entities are
connected to, then generates:
  - summary: one-paragraph overview of the changes
  - risk_areas: list of risk observations
  - suggestions: list of actionable improvement suggestions
  - changed_entities: list of entity names identified in the diff

Privacy: source code from the diff is never logged. Only entity names
and file paths are included in prompts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import structlog

from codeanalyzer.providers.llm import LLMProvider, Message

logger = structlog.get_logger(__name__)

_REVIEW_SYSTEM_PROMPT = """You are a code review assistant.
You will be given metadata about changed code entities (file paths, entity names, relationships).
Do NOT reproduce source code. Focus on structural and architectural concerns.
Return your review as valid JSON with these keys:
  "summary": string — one-paragraph overview
  "risk_areas": array of strings — potential risks or concerns
  "suggestions": array of strings — actionable improvements
  "changed_entities": array of strings — entity names you identified in the diff"""

# Regex patterns to extract entity names from unified diffs
_DIFF_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("python_func",  re.compile(r"^[ +\-].*def\s+(\w+)\s*\(", re.MULTILINE)),
    ("python_class", re.compile(r"^[ +\-].*class\s+(\w+)\s*[:(]", re.MULTILINE)),
    ("ts_func",      re.compile(r"^[ +\-].*(?:function|const|let|var)\s+(\w+)\s*[=(]", re.MULTILINE)),
    ("ts_class",     re.compile(r"^[ +\-].*class\s+(\w+)\s*[{(]", re.MULTILINE)),
    ("file_path",    re.compile(r"^(?:\+\+\+|---)\s+(?:a/|b/)?(.+)$", re.MULTILINE)),
]


@dataclass
class DiffReview:
    """Structured result of a PR diff review."""

    summary: str
    risk_areas: list[str] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)
    changed_entities: list[str] = field(default_factory=list)
    model: str = ""
    usage: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "summary": self.summary,
            "risk_areas": self.risk_areas,
            "suggestions": self.suggestions,
            "changed_entities": self.changed_entities,
            "model": self.model,
            "usage": self.usage,
        }


def _extract_entities_from_diff(diff_text: str) -> tuple[list[str], list[str]]:
    """Return (entity_names, file_paths) extracted from a unified diff."""
    entity_names: list[str] = []
    file_paths: list[str] = []
    for name, pattern in _DIFF_PATTERNS:
        matches = pattern.findall(diff_text)
        if name == "file_path":
            file_paths.extend(m.strip() for m in matches)
        else:
            entity_names.extend(matches)
    # Deduplicate preserving order
    seen: set[str] = set()
    unique_entities: list[str] = []
    for e in entity_names:
        if e not in seen:
            seen.add(e)
            unique_entities.append(e)
    return unique_entities, list(dict.fromkeys(file_paths))


def _build_diff_context(
    diff_text: str,
    entity_names: list[str],
    file_paths: list[str],
    graph_facts: list[str],
) -> str:
    """Build the context block for the review prompt.

    Source code from the diff is NOT included — only entity metadata.
    """
    lines: list[str] = []

    # Diff statistics (safe summary, not the raw code)
    added = sum(1 for ln in diff_text.splitlines() if ln.startswith("+") and not ln.startswith("+++"))
    removed = sum(1 for ln in diff_text.splitlines() if ln.startswith("-") and not ln.startswith("---"))
    lines.append(f"## Diff statistics\n- Lines added: {added}\n- Lines removed: {removed}\n")

    if file_paths:
        lines.append("## Changed files\n" + "\n".join(f"- `{p}`" for p in file_paths[:20]))

    if entity_names:
        lines.append("\n## Changed entities (extracted from diff)\n"
                     + "\n".join(f"- `{e}`" for e in entity_names[:30]))

    if graph_facts:
        lines.append("\n## Graph context for changed entities\n"
                     + "\n".join(f"- {f}" for f in graph_facts[:20]))

    return "\n".join(lines)


async def review_diff(
    diff_text: str,
    llm: LLMProvider,
    *,
    graph_store: Any | None = None,
    repository_id: str | None = None,
    model: str | None = None,
    max_tokens: int = 1024,
) -> DiffReview:
    """Review a unified diff and return a structured DiffReview.

    Args:
        diff_text: Raw unified diff text.
        llm: Language model provider.
        graph_store: GraphStore for relationship hydration (optional).
        repository_id: Scope graph lookups (optional).
        model: Override LLM model name.
        max_tokens: Maximum tokens in response.
    """
    if not diff_text.strip():
        return DiffReview(
            summary="Empty diff provided.",
            risk_areas=["No changes to review."],
        )

    entity_names, file_paths = _extract_entities_from_diff(diff_text)

    # Hydrate graph context for changed entities
    graph_facts: list[str] = []
    if graph_store and entity_names:
        for name in entity_names[:5]:
            try:
                # Search by name — try exact node lookup
                nodes = await graph_store.list_nodes(
                    repository_id=repository_id, entity_type=None, limit=5
                )
                matching = [n for n in nodes if n.properties.get("name") == name]
                for node in matching[:2]:
                    neighbours = await graph_store.get_neighbours(node.id, limit=8)
                    for nb in neighbours:
                        graph_facts.append(
                            f"`{name}` → `{nb.properties.get('name', nb.id)}` "
                            f"({nb.entity_type})"
                        )
            except Exception:
                continue

    context_block = _build_diff_context(diff_text, entity_names, file_paths, graph_facts)
    user_content = f"{context_block}\n\nPlease review these changes and respond with JSON only."

    messages = [
        Message(role="system", content=_REVIEW_SYSTEM_PROMPT),
        Message(role="user", content=user_content),
    ]

    try:
        response = await llm.chat(messages, model=model, max_tokens=max_tokens)
    except Exception as exc:
        logger.error("pr_review_llm_failed", error=str(exc))
        return DiffReview(
            summary="LLM service unavailable.",
            changed_entities=entity_names,
        )

    # Parse JSON response
    return _parse_review_response(response.content, entity_names, response.model, response.usage)


def _parse_review_response(
    content: str,
    fallback_entities: list[str],
    model: str,
    usage: dict[str, int],
) -> DiffReview:
    """Parse LLM JSON response into DiffReview, tolerating partial JSON."""
    import json

    # Strip markdown code fences if present
    clean = re.sub(r"^```(?:json)?\s*", "", content.strip(), flags=re.MULTILINE)
    clean = re.sub(r"\s*```$", "", clean.strip(), flags=re.MULTILINE)

    try:
        data = json.loads(clean)
        return DiffReview(
            summary=str(data.get("summary", "No summary provided.")),
            risk_areas=[str(r) for r in data.get("risk_areas", [])],
            suggestions=[str(s) for s in data.get("suggestions", [])],
            changed_entities=[str(e) for e in data.get("changed_entities", fallback_entities)],
            model=model,
            usage=usage,
        )
    except (json.JSONDecodeError, TypeError):
        # LLM returned prose instead of JSON — wrap it gracefully
        logger.warning("pr_review_json_parse_failed")
        return DiffReview(
            summary=content[:500] if content else "Review unavailable.",
            risk_areas=["Could not parse structured review from LLM response."],
            changed_entities=fallback_entities,
            model=model,
            usage=usage,
        )
