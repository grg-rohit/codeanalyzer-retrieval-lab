"""Parser dispatcher — selects the correct LanguageParser by file extension.

Falls back to a plain-file record (no entities extracted) for unsupported
extensions so every file the scanner sees gets at least an entity record.
"""

from __future__ import annotations

from pathlib import Path

from codeanalyzer.parsers.base import LanguageParser, ParsedEntity, ParseResult


class PlainFileParser(LanguageParser):
    """Fallback parser — records the file as a plain entity, no structure extracted."""

    language = "unknown"

    def can_parse(self, file_path: Path) -> bool:
        return True  # accepts everything as a fallback

    def parse_file(self, file_path: Path, content: str) -> ParseResult:
        result = ParseResult(file_path=file_path, language="unknown")
        result.entities.append(
            ParsedEntity(
                entity_type="file",
                name=file_path.name,
                source_location=None,
                extra={"lines": content.count("\n") + 1 if content else 0},
            )
        )
        return result


def _build_registry() -> list[LanguageParser]:
    """Instantiate all parsers once at module load."""
    from codeanalyzer.parsers.go_parser import GoParser
    from codeanalyzer.parsers.java_parser import JavaParser
    from codeanalyzer.parsers.javascript_parser import JavaScriptParser
    from codeanalyzer.parsers.python_parser import PythonParser
    from codeanalyzer.parsers.ruby_parser import RubyParser
    from codeanalyzer.parsers.typescript_parser import TypeScriptParser

    return [
        PythonParser(),
        TypeScriptParser(),
        JavaScriptParser(),
        JavaParser(),
        GoParser(),
        RubyParser(),
    ]


_REGISTRY: list[LanguageParser] | None = None
_PLAIN_PARSER = PlainFileParser()


def get_parser(file_path: Path) -> LanguageParser:
    """Return the best parser for *file_path*, falling back to PlainFileParser."""
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = _build_registry()

    for parser in _REGISTRY:
        if parser.can_parse(file_path):
            return parser
    return _PLAIN_PARSER


def parse_file(file_path: Path, content: str) -> ParseResult:
    """Convenience wrapper: pick parser and return ParseResult."""
    parser = get_parser(file_path)
    try:
        return parser.parse_file(file_path, content)
    except Exception as exc:
        result = ParseResult(file_path=file_path, language="unknown")
        result.errors.append(f"Parse error: {exc}")
        return result
