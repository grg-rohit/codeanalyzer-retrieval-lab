"""Abstract LanguageParser base class and result dataclasses.

Every language-specific parser returns a ParseResult containing:
  - entities: discovered code structures (classes, functions, variables, …)
  - relationships: edges between entities (CALLS, DEFINES, IMPORTS, …)

All tree-sitter parsing is done here; no raw AST nodes escape to callers.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class SourceLocation:
    """Precise location of a code entity in a file."""

    file_path: str
    start_line: int
    end_line: int
    start_col: int
    end_col: int


@dataclass
class ParsedEntity:
    """A single structural entity extracted from code."""

    entity_type: str  # "class", "function", "method", "variable", "import", etc.
    name: str
    qualified_name: str | None = None
    source_location: SourceLocation | None = None
    confidence: float = 1.0
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "entity_type": self.entity_type,
            "name": self.name,
            "qualified_name": self.qualified_name,
            "confidence": self.confidence,
            "extra": self.extra,
        }
        if self.source_location:
            d["source_file"] = self.source_location.file_path
            d["start_line"] = self.source_location.start_line
            d["end_line"] = self.source_location.end_line
            d["start_col"] = self.source_location.start_col
            d["end_col"] = self.source_location.end_col
        return d


@dataclass
class Relationship:
    """A relationship (edge) between two entities."""

    source_entity: str  # entity name or ID
    target_entity: str  # entity name or ID
    relationship_type: str  # CALLS, DEFINES, IMPORTS, EXTENDS, etc.
    confidence: float = 1.0
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_entity": self.source_entity,
            "target_entity": self.target_entity,
            "relationship_type": self.relationship_type,
            "confidence": self.confidence,
            "extra": self.extra,
        }


@dataclass
class ParseResult:
    """Complete result of parsing a single file."""

    file_path: Path
    language: str
    entities: list[ParsedEntity] = field(default_factory=list)
    relationships: list[Relationship] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    def entity_count(self) -> int:
        return len(self.entities)

    def relationship_count(self) -> int:
        return len(self.relationships)

    def has_errors(self) -> bool:
        return bool(self.errors)


class LanguageParser(ABC):
    """Abstract base class for all language parsers.

    Each concrete parser uses tree-sitter to extract entities and relationships.
    """

    language: str = "unknown"

    @abstractmethod
    def parse_file(self, file_path: Path, content: str) -> ParseResult:
        """Parse a single file and return entities + relationships.

        Args:
            file_path: Path of the file (for metadata, not read).
            content: File text content.

        Returns:
            A ParseResult with all discovered entities and relationships.
        """

    @abstractmethod
    def can_parse(self, file_path: Path) -> bool:
        """Return True if this parser can handle *file_path* (by extension)."""
