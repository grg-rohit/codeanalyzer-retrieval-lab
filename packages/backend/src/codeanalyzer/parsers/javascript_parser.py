"""JavaScript / JSX language parser using tree-sitter.

Extracts:
  Entities      — class, function, method, variable, import, component
                  (React, same uppercase-name heuristic as the TS parser),
                  hook (custom useXxx)
  Relationships — DEFINES, CONTAINS, IMPORTS, CALLS, EXTENDS

Deliberately a trimmed-down sibling of typescript_parser.py: no interfaces,
no type annotations, no Next.js route-handler detection — those are
TypeScript/Next.js-specific and plain JS files don't carry the type
information needed to detect them reliably.
"""

from __future__ import annotations

from pathlib import Path

import tree_sitter_javascript as tsjs
from tree_sitter import Language, Node, Parser

from codeanalyzer.parsers.base import (
    LanguageParser,
    ParsedEntity,
    ParseResult,
    Relationship,
    SourceLocation,
)

_JS_LANGUAGE = Language(tsjs.language())

_JS_EXTENSIONS: frozenset[str] = frozenset({".js", ".jsx", ".mjs", ".cjs"})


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


def _is_component_name(name: str) -> bool:
    return bool(name) and name[0].isupper()


def _is_hook_name(name: str) -> bool:
    return name.startswith("use") and len(name) > 3 and name[3].isupper()


class JavaScriptParser(LanguageParser):
    """Tree-sitter-based JavaScript / JSX parser."""

    language = "javascript"

    def __init__(self) -> None:
        self._parser = Parser(_JS_LANGUAGE)

    def can_parse(self, file_path: Path) -> bool:
        return file_path.suffix.lower() in _JS_EXTENSIONS

    def parse_file(self, file_path: Path, content: str) -> ParseResult:
        src = content.encode("utf-8")
        tree = self._parser.parse(src)
        fp = str(file_path)
        result = ParseResult(file_path=file_path, language="javascript")
        ctx = _JSContext(src=src, file_path=fp, module_name=file_path.stem)
        _visit_program(tree.root_node, ctx, result)
        return result


class _JSContext:
    def __init__(self, src: bytes, file_path: str, module_name: str) -> None:
        self.src = src
        self.file_path = file_path
        self.module_name = module_name
        self.current_class: str | None = None


def _visit_program(node: Node, ctx: _JSContext, result: ParseResult) -> None:
    for child in node.children:
        _visit_statement(child, ctx, result, parent=None)


def _visit_statement(node: Node, ctx: _JSContext, result: ParseResult, parent: str | None) -> None:
    t = node.type
    if t == "import_statement":
        _handle_import(node, ctx, result)
    elif t == "export_statement":
        for child in node.children:
            _visit_statement(child, ctx, result, parent)
    elif t == "class_declaration":
        _handle_class(node, ctx, result, parent)
    elif t in ("function_declaration", "generator_function_declaration"):
        _handle_function(node, ctx, result, parent)
    elif t in ("lexical_declaration", "variable_declaration"):
        _handle_lex_decl(node, ctx, result, parent)
    elif t == "expression_statement":
        _handle_expr_stmt(node, ctx, result, parent)


def _handle_import(node: Node, ctx: _JSContext, result: ParseResult) -> None:
    spec = _child_by_type(node, "string")
    module = _text(spec, ctx.src).strip("'\"`") if spec else "?"

    imported: list[str] = []
    clause = _child_by_type(node, "import_clause")
    if clause:
        ns = _child_by_type(clause, "namespace_import")
        if ns:
            imported.append("*")
        named = _child_by_type(clause, "named_imports")
        if named:
            for spec_node in _children_by_type(named, "import_specifier"):
                n = _child_by_type(spec_node, "identifier")
                if n:
                    imported.append(_text(n, ctx.src))
        default = _child_by_type(clause, "identifier")
        if default:
            imported.append(_text(default, ctx.src))

    if not imported:
        imported = [module]

    for name in imported:
        full = f"{module}.{name}" if name not in ("*", module) else module
        result.entities.append(
            ParsedEntity(
                entity_type="import",
                name=full,
                source_location=_loc(node, ctx.file_path),
                extra={"module": module, "kind": "import"},
            )
        )
        result.relationships.append(
            Relationship(
                source_entity=ctx.module_name, target_entity=full, relationship_type="IMPORTS"
            )
        )


def _handle_class(node: Node, ctx: _JSContext, result: ParseResult, parent: str | None) -> None:
    name_node = _child_by_type(node, "identifier")
    if name_node is None:
        return
    name = _text(name_node, ctx.src)
    qualified = f"{ctx.module_name}.{name}"

    bases: list[str] = []
    heritage = _child_by_type(node, "class_heritage")
    if heritage:
        for ext in _children_by_type(heritage, "extends_clause"):
            for type_node in _children_by_type(ext, "identifier", "member_expression"):
                bases.append(_text(type_node, ctx.src))
        # Older grammar versions attach the base directly under class_heritage
        for type_node in _children_by_type(heritage, "identifier", "member_expression"):
            if _text(type_node, ctx.src) not in bases:
                bases.append(_text(type_node, ctx.src))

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

    prev = ctx.current_class
    ctx.current_class = name
    body = _child_by_type(node, "class_body")
    if body:
        for child in body.children:
            if child.type == "method_definition":
                _handle_method(child, ctx, result, parent_class=qualified)
    ctx.current_class = prev


def _handle_method(node: Node, ctx: _JSContext, result: ParseResult, parent_class: str) -> None:
    name_node = _child_by_type(node, "property_identifier")
    if name_node is None:
        return
    name = _text(name_node, ctx.src)
    qualified = f"{parent_class}.{name}"
    is_async = any(c.type == "async" for c in node.children)
    is_static = any(c.type == "static" for c in node.children)

    result.entities.append(
        ParsedEntity(
            entity_type="method",
            name=name,
            qualified_name=qualified,
            source_location=_loc(node, ctx.file_path),
            extra={"is_async": is_async, "is_static": is_static},
        )
    )
    result.relationships.append(
        Relationship(source_entity=parent_class, target_entity=qualified, relationship_type="DEFINES")
    )
    body = _child_by_type(node, "statement_block")
    if body:
        _extract_calls(body, ctx, result, caller=qualified)


def _handle_function(
    node: Node, ctx: _JSContext, result: ParseResult, parent: str | None
) -> None:
    is_async = any(c.type == "async" for c in node.children)
    name_node = _child_by_type(node, "identifier")
    if name_node is None:
        return
    name = _text(name_node, ctx.src)
    qualified = f"{ctx.module_name}.{name}"

    entity_type = "function"
    if _is_component_name(name):
        entity_type = "component"
    elif _is_hook_name(name):
        entity_type = "hook"

    result.entities.append(
        ParsedEntity(
            entity_type=entity_type,
            name=name,
            qualified_name=qualified,
            source_location=_loc(node, ctx.file_path),
            extra={"is_async": is_async},
        )
    )
    if parent:
        result.relationships.append(
            Relationship(source_entity=parent, target_entity=qualified, relationship_type="DEFINES")
        )
    body = _child_by_type(node, "statement_block")
    if body:
        _extract_calls(body, ctx, result, caller=qualified)


def _handle_lex_decl(node: Node, ctx: _JSContext, result: ParseResult, parent: str | None) -> None:
    for decl in _children_by_type(node, "variable_declarator"):
        name_node = _child_by_type(decl, "identifier")
        if name_node is None:
            continue
        name = _text(name_node, ctx.src)
        qualified = f"{ctx.module_name}.{name}"

        val = _child_by_type(decl, "arrow_function", "function")
        if val is not None:
            is_async = any(c.type == "async" for c in val.children)
            entity_type = "function"
            if _is_component_name(name):
                entity_type = "component"
            elif _is_hook_name(name):
                entity_type = "hook"

            result.entities.append(
                ParsedEntity(
                    entity_type=entity_type,
                    name=name,
                    qualified_name=qualified,
                    source_location=_loc(decl, ctx.file_path),
                    extra={"is_async": is_async, "style": "arrow"},
                )
            )
            if parent:
                result.relationships.append(
                    Relationship(
                        source_entity=parent, target_entity=qualified, relationship_type="DEFINES"
                    )
                )
            body = _child_by_type(val, "statement_block")
            if body:
                _extract_calls(body, ctx, result, caller=qualified)
        else:
            result.entities.append(
                ParsedEntity(
                    entity_type="variable",
                    name=name,
                    qualified_name=qualified,
                    source_location=_loc(decl, ctx.file_path),
                    extra={"scope": "module"},
                )
            )


def _handle_expr_stmt(node: Node, ctx: _JSContext, result: ParseResult, parent: str | None) -> None:
    caller = parent or ctx.module_name
    _extract_calls(node, ctx, result, caller=caller)


def _extract_calls(node: Node, ctx: _JSContext, result: ParseResult, caller: str) -> None:
    if node.type == "call_expression":
        fn = node.children[0] if node.children else None
        if fn:
            callee = _text(fn, ctx.src).split("(")[0].strip()
            if callee and not callee.startswith(('"', "'", "`")):
                result.relationships.append(
                    Relationship(
                        source_entity=caller, target_entity=callee,
                        relationship_type="CALLS", confidence=0.8,
                    )
                )
    for child in node.children:
        _extract_calls(child, ctx, result, caller=caller)
