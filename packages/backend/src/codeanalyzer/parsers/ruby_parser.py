"""Ruby language parser using tree-sitter.

Extracts:
  Entities      — class, module, method (including `def self.x` class
                  methods), import (`require`/`require_relative`)
  Relationships — DEFINES, CONTAINS, IMPORTS, CALLS, EXTENDS
"""

from __future__ import annotations

from pathlib import Path

import tree_sitter_ruby as tsruby
from tree_sitter import Language, Node, Parser

from codeanalyzer.parsers.base import (
    LanguageParser,
    ParsedEntity,
    ParseResult,
    Relationship,
    SourceLocation,
)

_RUBY_LANGUAGE = Language(tsruby.language())

_RUBY_EXTENSIONS: frozenset[str] = frozenset({".rb"})

_REQUIRE_METHODS = {"require", "require_relative"}


def _loc(node: Node, fp: str) -> SourceLocation:
    sr, sc = node.start_point
    er, ec = node.end_point
    return SourceLocation(
        file_path=fp, start_line=sr + 1, end_line=er + 1, start_col=sc, end_col=ec
    )


def _text(node: Node, src: bytes) -> str:
    return src[node.start_byte : node.end_byte].decode("utf-8", errors="replace").strip()


def _child_by_type(node: Node, *types: str) -> Node | None:
    for c in node.children:
        if c.type in types:
            return c
    return None


def _children_by_type(node: Node, *types: str) -> list[Node]:
    return [c for c in node.children if c.type in types]


class RubyParser(LanguageParser):
    """Tree-sitter-based Ruby parser."""

    language = "ruby"

    def __init__(self) -> None:
        self._parser = Parser(_RUBY_LANGUAGE)

    def can_parse(self, file_path: Path) -> bool:
        return file_path.suffix.lower() in _RUBY_EXTENSIONS

    def parse_file(self, file_path: Path, content: str) -> ParseResult:
        src = content.encode("utf-8")
        tree = self._parser.parse(src)
        fp = str(file_path)
        result = ParseResult(file_path=file_path, language="ruby")
        ctx = _RubyContext(src=src, file_path=fp, module_name=file_path.stem)
        _visit_program(tree.root_node, ctx, result)
        return result


class _RubyContext:
    def __init__(self, src: bytes, file_path: str, module_name: str) -> None:
        self.src = src
        self.file_path = file_path
        self.module_name = module_name


def _visit_program(node: Node, ctx: _RubyContext, result: ParseResult) -> None:
    for child in node.children:
        _visit_toplevel(child, ctx, result, parent=None)


def _visit_toplevel(node: Node, ctx: _RubyContext, result: ParseResult, parent: str | None) -> None:
    if node.type == "class":
        _handle_class(node, ctx, result, parent)
    elif node.type == "module":
        _handle_module(node, ctx, result, parent)
    elif node.type == "method":
        _handle_method(node, ctx, result, parent, is_class_method=False)
    elif node.type == "singleton_method":
        _handle_method(node, ctx, result, parent, is_class_method=True)
    elif node.type == "call":
        _handle_call_or_require(node, ctx, result, caller=parent or ctx.module_name)


def _handle_require(node: Node, ctx: _RubyContext, result: ParseResult, method_name: str) -> bool:
    """If *node* is a require/require_relative call, record it and return True."""
    if method_name not in _REQUIRE_METHODS:
        return False
    args = _child_by_type(node, "argument_list")
    if args is None:
        return False
    string_node = _child_by_type(args, "string")
    if string_node is None:
        return False
    content_node = _child_by_type(string_node, "string_content")
    name = _text(content_node, ctx.src) if content_node else _text(string_node, ctx.src).strip('"\'')

    result.entities.append(
        ParsedEntity(
            entity_type="import",
            name=name,
            source_location=_loc(node, ctx.file_path),
            extra={"kind": method_name},
        )
    )
    result.relationships.append(
        Relationship(source_entity=ctx.module_name, target_entity=name, relationship_type="IMPORTS")
    )
    return True


def _call_method_name(node: Node, ctx: _RubyContext) -> str | None:
    idents = _children_by_type(node, "identifier")
    if not idents:
        return None
    return _text(idents[-1], ctx.src)


def _handle_call_or_require(
    node: Node, ctx: _RubyContext, result: ParseResult, caller: str
) -> None:
    name = _call_method_name(node, ctx)
    if name is None:
        return
    if _handle_require(node, ctx, result, name):
        return
    result.relationships.append(
        Relationship(source_entity=caller, target_entity=name, relationship_type="CALLS", confidence=0.8)
    )


def _handle_class(node: Node, ctx: _RubyContext, result: ParseResult, parent: str | None) -> None:
    name_node = _child_by_type(node, "constant", "scope_resolution")
    if name_node is None:
        return
    name = _text(name_node, ctx.src)
    qualified = f"{parent}.{name}" if parent else f"{ctx.module_name}.{name}"

    bases: list[str] = []
    superclass = _child_by_type(node, "superclass")
    if superclass:
        base_node = _child_by_type(superclass, "constant", "scope_resolution")
        if base_node:
            bases.append(_text(base_node, ctx.src))

    result.entities.append(
        ParsedEntity(
            entity_type="class",
            name=name,
            qualified_name=qualified,
            source_location=_loc(node, ctx.file_path),
            extra={"bases": bases},
        )
    )
    if parent:
        result.relationships.append(
            Relationship(source_entity=parent, target_entity=qualified, relationship_type="CONTAINS")
        )
    for base in bases:
        result.relationships.append(
            Relationship(
                source_entity=qualified, target_entity=base,
                relationship_type="EXTENDS", confidence=0.9,
            )
        )

    body = _child_by_type(node, "body_statement")
    if body:
        for child in body.children:
            _visit_toplevel(child, ctx, result, parent=qualified)


def _handle_module(node: Node, ctx: _RubyContext, result: ParseResult, parent: str | None) -> None:
    name_node = _child_by_type(node, "constant", "scope_resolution")
    if name_node is None:
        return
    name = _text(name_node, ctx.src)
    qualified = f"{parent}.{name}" if parent else f"{ctx.module_name}.{name}"

    result.entities.append(
        ParsedEntity(
            entity_type="module",
            name=name,
            qualified_name=qualified,
            source_location=_loc(node, ctx.file_path),
        )
    )
    if parent:
        result.relationships.append(
            Relationship(source_entity=parent, target_entity=qualified, relationship_type="CONTAINS")
        )

    body = _child_by_type(node, "body_statement")
    if body:
        for child in body.children:
            _visit_toplevel(child, ctx, result, parent=qualified)


def _handle_method(
    node: Node, ctx: _RubyContext, result: ParseResult, parent: str | None, is_class_method: bool
) -> None:
    name_node = _child_by_type(node, "identifier")
    if name_node is None:
        return
    name = _text(name_node, ctx.src)
    scope = parent or ctx.module_name
    qualified = f"{scope}.{name}"

    params: list[str] = []
    params_node = _child_by_type(node, "method_parameters")
    if params_node:
        for p in params_node.children:
            if p.type in ("identifier", "optional_parameter", "keyword_parameter", "splat_parameter"):
                params.append(_text(p, ctx.src).split(":")[0].split("=")[0].strip().lstrip("*"))

    result.entities.append(
        ParsedEntity(
            entity_type="method",
            name=name,
            qualified_name=qualified,
            source_location=_loc(node, ctx.file_path),
            extra={"is_class_method": is_class_method, "parameters": params},
        )
    )
    result.relationships.append(
        Relationship(source_entity=scope, target_entity=qualified, relationship_type="DEFINES")
    )

    body = _child_by_type(node, "body_statement")
    if body:
        _extract_calls(body, ctx, result, caller=qualified)


def _extract_calls(node: Node, ctx: _RubyContext, result: ParseResult, caller: str) -> None:
    if node.type == "call":
        _handle_call_or_require(node, ctx, result, caller=caller)
    for child in node.children:
        _extract_calls(child, ctx, result, caller=caller)
