"""Java language parser using tree-sitter.

Extracts:
  Entities      — class, interface, method (incl. constructors), variable
                  (fields), import
  Relationships — DEFINES, CONTAINS, IMPORTS, CALLS, EXTENDS, IMPLEMENTS
"""

from __future__ import annotations

from pathlib import Path

import tree_sitter_java as tsjava
from tree_sitter import Language, Node, Parser

from codeanalyzer.parsers.base import (
    LanguageParser,
    ParsedEntity,
    ParseResult,
    Relationship,
    SourceLocation,
)

_JAVA_LANGUAGE = Language(tsjava.language())

_JAVA_EXTENSIONS: frozenset[str] = frozenset({".java"})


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


def _has_modifier(node: Node, keyword: str) -> bool:
    mods = _child_by_type(node, "modifiers")
    if mods is None:
        return False
    return any(c.type == keyword for c in mods.children)


class JavaParser(LanguageParser):
    """Tree-sitter-based Java parser."""

    language = "java"

    def __init__(self) -> None:
        self._parser = Parser(_JAVA_LANGUAGE)

    def can_parse(self, file_path: Path) -> bool:
        return file_path.suffix.lower() in _JAVA_EXTENSIONS

    def parse_file(self, file_path: Path, content: str) -> ParseResult:
        src = content.encode("utf-8")
        tree = self._parser.parse(src)
        fp = str(file_path)
        result = ParseResult(file_path=file_path, language="java")
        ctx = _JavaContext(src=src, file_path=fp, module_name=file_path.stem)
        _visit_program(tree.root_node, ctx, result)
        return result


class _JavaContext:
    def __init__(self, src: bytes, file_path: str, module_name: str) -> None:
        self.src = src
        self.file_path = file_path
        self.module_name = module_name


def _visit_program(node: Node, ctx: _JavaContext, result: ParseResult) -> None:
    for child in node.children:
        if child.type == "import_declaration":
            _handle_import(child, ctx, result)
        elif child.type in ("class_declaration", "record_declaration"):
            _handle_class(child, ctx, result)
        elif child.type == "interface_declaration":
            _handle_interface(child, ctx, result)
        elif child.type == "enum_declaration":
            _handle_class(child, ctx, result, entity_type="class")


def _handle_import(node: Node, ctx: _JavaContext, result: ParseResult) -> None:
    scoped = _child_by_type(node, "scoped_identifier", "identifier")
    if scoped is None:
        return
    name = _text(scoped, ctx.src)
    result.entities.append(
        ParsedEntity(
            entity_type="import",
            name=name,
            source_location=_loc(node, ctx.file_path),
            extra={"kind": "import"},
        )
    )
    result.relationships.append(
        Relationship(source_entity=ctx.module_name, target_entity=name, relationship_type="IMPORTS")
    )


def _handle_class(
    node: Node, ctx: _JavaContext, result: ParseResult, entity_type: str = "class"
) -> None:
    name_node = _child_by_type(node, "identifier")
    if name_node is None:
        return
    name = _text(name_node, ctx.src)
    qualified = f"{ctx.module_name}.{name}"

    bases: list[str] = []
    superclass = _child_by_type(node, "superclass")
    if superclass:
        type_node = _child_by_type(superclass, "type_identifier", "generic_type")
        if type_node:
            bases.append(_text(type_node, ctx.src))

    impls: list[str] = []
    super_interfaces = _child_by_type(node, "super_interfaces")
    if super_interfaces:
        type_list = _child_by_type(super_interfaces, "type_list")
        if type_list:
            for type_node in _children_by_type(type_list, "type_identifier", "generic_type"):
                impls.append(_text(type_node, ctx.src))

    result.entities.append(
        ParsedEntity(
            entity_type=entity_type,
            name=name,
            qualified_name=qualified,
            source_location=_loc(node, ctx.file_path),
            extra={
                "bases": bases,
                "implements": impls,
                "is_abstract": _has_modifier(node, "abstract"),
            },
        )
    )
    for base in bases:
        result.relationships.append(
            Relationship(
                source_entity=qualified, target_entity=base,
                relationship_type="EXTENDS", confidence=0.9,
            )
        )
    for impl in impls:
        result.relationships.append(
            Relationship(
                source_entity=qualified, target_entity=impl,
                relationship_type="IMPLEMENTS", confidence=0.9,
            )
        )

    body = _child_by_type(node, "class_body", "enum_body")
    if body:
        for child in body.children:
            if child.type == "field_declaration":
                _handle_field(child, ctx, result, class_qname=qualified)
            elif child.type in ("method_declaration", "constructor_declaration"):
                _handle_method(child, ctx, result, class_qname=qualified)


def _handle_interface(node: Node, ctx: _JavaContext, result: ParseResult) -> None:
    name_node = _child_by_type(node, "identifier")
    if name_node is None:
        return
    name = _text(name_node, ctx.src)
    qualified = f"{ctx.module_name}.{name}"

    extends: list[str] = []
    ext_list = _child_by_type(node, "extends_interfaces")
    if ext_list:
        type_list = _child_by_type(ext_list, "type_list")
        if type_list:
            for type_node in _children_by_type(type_list, "type_identifier"):
                extends.append(_text(type_node, ctx.src))

    result.entities.append(
        ParsedEntity(
            entity_type="interface",
            name=name,
            qualified_name=qualified,
            source_location=_loc(node, ctx.file_path),
        )
    )
    for base in extends:
        result.relationships.append(
            Relationship(
                source_entity=qualified, target_entity=base,
                relationship_type="EXTENDS", confidence=0.9,
            )
        )

    body = _child_by_type(node, "interface_body")
    if body:
        for child in body.children:
            if child.type == "method_declaration":
                _handle_method(child, ctx, result, class_qname=qualified)


def _handle_field(node: Node, ctx: _JavaContext, result: ParseResult, class_qname: str) -> None:
    type_node = _child_by_type(
        node, "type_identifier", "generic_type", "integral_type", "boolean_type",
        "floating_point_type", "array_type",
    )
    type_name = _text(type_node, ctx.src) if type_node else None

    for declarator in _children_by_type(node, "variable_declarator"):
        name_node = _child_by_type(declarator, "identifier")
        if name_node is None:
            continue
        name = _text(name_node, ctx.src)
        qualified = f"{class_qname}.{name}"
        result.entities.append(
            ParsedEntity(
                entity_type="variable",
                name=name,
                qualified_name=qualified,
                source_location=_loc(node, ctx.file_path),
                extra={
                    "scope": "class",
                    "type_annotation": type_name,
                    "is_static": _has_modifier(node, "static"),
                },
            )
        )
        result.relationships.append(
            Relationship(source_entity=class_qname, target_entity=qualified, relationship_type="CONTAINS")
        )


def _handle_method(node: Node, ctx: _JavaContext, result: ParseResult, class_qname: str) -> None:
    name_node = _child_by_type(node, "identifier")
    if name_node is None:
        return
    name = _text(name_node, ctx.src)
    qualified = f"{class_qname}.{name}"

    params: list[str] = []
    params_node = _child_by_type(node, "formal_parameters")
    if params_node:
        for p in _children_by_type(params_node, "formal_parameter", "spread_parameter"):
            pname = _child_by_type(p, "identifier")
            if pname:
                params.append(_text(pname, ctx.src))

    result.entities.append(
        ParsedEntity(
            entity_type="method",
            name=name,
            qualified_name=qualified,
            source_location=_loc(node, ctx.file_path),
            extra={
                "parameters": params,
                "is_static": _has_modifier(node, "static"),
                "is_abstract": _has_modifier(node, "abstract"),
                "visibility": (
                    "public" if _has_modifier(node, "public")
                    else "private" if _has_modifier(node, "private")
                    else "protected" if _has_modifier(node, "protected")
                    else "package"
                ),
            },
        )
    )
    result.relationships.append(
        Relationship(source_entity=class_qname, target_entity=qualified, relationship_type="DEFINES")
    )

    body = _child_by_type(node, "block", "constructor_body")
    if body:
        _extract_calls(body, ctx, result, caller=qualified)


def _extract_calls(node: Node, ctx: _JavaContext, result: ParseResult, caller: str) -> None:
    if node.type in ("method_invocation", "object_creation_expression"):
        name_node = _child_by_type(node, "identifier", "type_identifier")
        if name_node:
            callee = _text(name_node, ctx.src)
            result.relationships.append(
                Relationship(
                    source_entity=caller, target_entity=callee,
                    relationship_type="CALLS", confidence=0.8,
                )
            )
    for child in node.children:
        _extract_calls(child, ctx, result, caller=caller)
