"""Go language parser using tree-sitter.

Extracts:
  Entities      — class (structs — closest match to a normalized "class"
                  entity; Go has no class keyword), interface, function,
                  method (functions with a receiver), variable (package-level
                  var/const), import
  Relationships — DEFINES, CONTAINS, IMPORTS, CALLS

Go has no inheritance, so EXTENDS/IMPLEMENTS are not emitted — interface
satisfaction is structural (duck-typed) and not statically determinable
from syntax alone without full type-checking, which is out of scope here.
"""

from __future__ import annotations

from pathlib import Path

import tree_sitter_go as tsgo
from tree_sitter import Language, Node, Parser

from codeanalyzer.parsers.base import (
    LanguageParser,
    ParsedEntity,
    ParseResult,
    Relationship,
    SourceLocation,
)

_GO_LANGUAGE = Language(tsgo.language())

_GO_EXTENSIONS: frozenset[str] = frozenset({".go"})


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


class GoParser(LanguageParser):
    """Tree-sitter-based Go parser."""

    language = "go"

    def __init__(self) -> None:
        self._parser = Parser(_GO_LANGUAGE)

    def can_parse(self, file_path: Path) -> bool:
        return file_path.suffix.lower() in _GO_EXTENSIONS

    def parse_file(self, file_path: Path, content: str) -> ParseResult:
        src = content.encode("utf-8")
        tree = self._parser.parse(src)
        fp = str(file_path)
        result = ParseResult(file_path=file_path, language="go")
        ctx = _GoContext(src=src, file_path=fp, module_name=file_path.stem)
        _visit_source_file(tree.root_node, ctx, result)
        return result


class _GoContext:
    def __init__(self, src: bytes, file_path: str, module_name: str) -> None:
        self.src = src
        self.file_path = file_path
        self.module_name = module_name


def _visit_source_file(node: Node, ctx: _GoContext, result: ParseResult) -> None:
    for child in node.children:
        if child.type == "import_declaration":
            _handle_import(child, ctx, result)
        elif child.type == "type_declaration":
            _handle_type_decl(child, ctx, result)
        elif child.type == "function_declaration":
            _handle_function(child, ctx, result)
        elif child.type == "method_declaration":
            _handle_method(child, ctx, result)
        elif child.type in ("var_declaration", "const_declaration"):
            _handle_var_decl(child, ctx, result)


def _handle_import(node: Node, ctx: _GoContext, result: ParseResult) -> None:
    spec_list = _child_by_type(node, "import_spec_list")
    specs = _children_by_type(spec_list, "import_spec") if spec_list else _children_by_type(
        node, "import_spec"
    )
    for spec in specs:
        path_node = _child_by_type(spec, "interpreted_string_literal")
        if path_node is None:
            continue
        name = _text(path_node, ctx.src).strip('"')
        result.entities.append(
            ParsedEntity(
                entity_type="import",
                name=name,
                source_location=_loc(spec, ctx.file_path),
                extra={"kind": "import"},
            )
        )
        result.relationships.append(
            Relationship(source_entity=ctx.module_name, target_entity=name, relationship_type="IMPORTS")
        )


def _handle_type_decl(node: Node, ctx: _GoContext, result: ParseResult) -> None:
    for spec in _children_by_type(node, "type_spec"):
        name_node = _child_by_type(spec, "type_identifier")
        if name_node is None:
            continue
        name = _text(name_node, ctx.src)
        qualified = f"{ctx.module_name}.{name}"

        struct_type = _child_by_type(spec, "struct_type")
        interface_type = _child_by_type(spec, "interface_type")

        if struct_type is not None:
            result.entities.append(
                ParsedEntity(
                    entity_type="class",
                    name=name,
                    qualified_name=qualified,
                    source_location=_loc(spec, ctx.file_path),
                    extra={"kind": "struct"},
                )
            )
            field_list = _child_by_type(struct_type, "field_declaration_list")
            if field_list:
                for field in _children_by_type(field_list, "field_declaration"):
                    fname_node = _child_by_type(field, "field_identifier")
                    if fname_node is None:
                        continue
                    fname = _text(fname_node, ctx.src)
                    result.relationships.append(
                        Relationship(
                            source_entity=qualified,
                            target_entity=f"{qualified}.{fname}",
                            relationship_type="CONTAINS",
                        )
                    )
        elif interface_type is not None:
            result.entities.append(
                ParsedEntity(
                    entity_type="interface",
                    name=name,
                    qualified_name=qualified,
                    source_location=_loc(spec, ctx.file_path),
                )
            )
        else:
            # Type alias to something else (e.g. `type ID int`) — record as a
            # variable-like entity so it isn't silently dropped.
            result.entities.append(
                ParsedEntity(
                    entity_type="variable",
                    name=name,
                    qualified_name=qualified,
                    source_location=_loc(spec, ctx.file_path),
                    extra={"scope": "type_alias"},
                )
            )


def _handle_function(node: Node, ctx: _GoContext, result: ParseResult) -> None:
    name_node = _child_by_type(node, "identifier")
    if name_node is None:
        return
    name = _text(name_node, ctx.src)
    qualified = f"{ctx.module_name}.{name}"

    result.entities.append(
        ParsedEntity(
            entity_type="function",
            name=name,
            qualified_name=qualified,
            source_location=_loc(node, ctx.file_path),
        )
    )
    body = _child_by_type(node, "block")
    if body:
        _extract_calls(body, ctx, result, caller=qualified)


def _handle_method(node: Node, ctx: _GoContext, result: ParseResult) -> None:
    name_node = _child_by_type(node, "field_identifier")
    if name_node is None:
        return
    name = _text(name_node, ctx.src)

    # Receiver type, e.g. `func (a *Animal) Speak()` -> receiver "Animal"
    receiver = "?"
    recv_list = _child_by_type(node, "parameter_list")
    if recv_list:
        recv_param = _child_by_type(recv_list, "parameter_declaration")
        if recv_param:
            type_node = _child_by_type(recv_param, "type_identifier", "pointer_type")
            if type_node:
                text = _text(type_node, ctx.src).lstrip("*")
                receiver = text

    qualified = f"{ctx.module_name}.{receiver}.{name}"
    result.entities.append(
        ParsedEntity(
            entity_type="method",
            name=name,
            qualified_name=qualified,
            source_location=_loc(node, ctx.file_path),
            extra={"receiver": receiver},
        )
    )
    result.relationships.append(
        Relationship(
            source_entity=f"{ctx.module_name}.{receiver}",
            target_entity=qualified,
            relationship_type="DEFINES",
        )
    )
    body = _child_by_type(node, "block")
    if body:
        _extract_calls(body, ctx, result, caller=qualified)


def _handle_var_decl(node: Node, ctx: _GoContext, result: ParseResult) -> None:
    for spec in _children_by_type(node, "var_spec", "const_spec"):
        name_node = _child_by_type(spec, "identifier")
        if name_node is None:
            continue
        name = _text(name_node, ctx.src)
        type_node = _child_by_type(spec, "type_identifier")
        result.entities.append(
            ParsedEntity(
                entity_type="variable",
                name=name,
                qualified_name=f"{ctx.module_name}.{name}",
                source_location=_loc(spec, ctx.file_path),
                extra={
                    "scope": "package",
                    "type_annotation": _text(type_node, ctx.src) if type_node else None,
                    "is_const": node.type == "const_declaration",
                },
            )
        )


def _extract_calls(node: Node, ctx: _GoContext, result: ParseResult, caller: str) -> None:
    if node.type == "call_expression":
        fn_node = node.children[0] if node.children else None
        if fn_node:
            callee = _text(fn_node, ctx.src)
            result.relationships.append(
                Relationship(
                    source_entity=caller, target_entity=callee,
                    relationship_type="CALLS", confidence=0.8,
                )
            )
    for child in node.children:
        _extract_calls(child, ctx, result, caller=caller)
