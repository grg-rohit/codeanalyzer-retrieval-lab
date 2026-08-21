"""Python language parser using tree-sitter.

Extracts:
  Entities  — class, function, method, variable, import, decorator
  Relationships — DEFINES, CONTAINS, IMPORTS, CALLS, EXTENDS, IMPLEMENTS

Source-location metadata (file, start_line, end_line, start_col, end_col)
is attached to every entity. Confidence is 1.0 for deterministic structural
facts and 0.8 for heuristic call detection.
"""

from __future__ import annotations

from pathlib import Path

import tree_sitter_python as tsp
from tree_sitter import Language, Node, Parser

from codeanalyzer.parsers.base import (
    LanguageParser,
    ParsedEntity,
    ParseResult,
    Relationship,
    SourceLocation,
)

_PYTHON_LANGUAGE = Language(tsp.language())

_PYTHON_EXTENSIONS: frozenset[str] = frozenset({".py", ".pyi"})


def _loc(node: Node, file_path: str) -> SourceLocation:
    sr, sc = node.start_point
    er, ec = node.end_point
    return SourceLocation(
        file_path=file_path,
        start_line=sr + 1,
        end_line=er + 1,
        start_col=sc,
        end_col=ec,
    )


def _text(node: Node, src: bytes) -> str:
    return src[node.start_byte : node.end_byte].decode("utf-8", errors="replace").strip()


def _child_by_type(node: Node, *types: str) -> Node | None:
    for child in node.children:
        if child.type in types:
            return child
    return None


def _children_by_type(node: Node, *types: str) -> list[Node]:
    return [c for c in node.children if c.type in types]


class PythonParser(LanguageParser):
    """Tree-sitter-based Python/PYI file parser."""

    language = "python"

    def __init__(self) -> None:
        self._parser = Parser(_PYTHON_LANGUAGE)

    def can_parse(self, file_path: Path) -> bool:
        return file_path.suffix.lower() in _PYTHON_EXTENSIONS

    def parse_file(self, file_path: Path, content: str) -> ParseResult:
        src = content.encode("utf-8")
        tree = self._parser.parse(src)
        fp = str(file_path)
        result = ParseResult(file_path=file_path, language="python")

        module_name = file_path.stem
        ctx = _ParseContext(src=src, file_path=fp, module_name=module_name)
        _visit_module(tree.root_node, ctx, result)

        return result


# ── Internal parse context ────────────────────────────────────────────────────


class _ParseContext:
    def __init__(self, src: bytes, file_path: str, module_name: str) -> None:
        self.src = src
        self.file_path = file_path
        self.module_name = module_name
        self.current_class: str | None = None


def _visit_module(node: Node, ctx: _ParseContext, result: ParseResult) -> None:
    """Walk the module top level."""
    for child in node.children:
        if child.type == "import_statement":
            _handle_import(child, ctx, result)
        elif child.type == "import_from_statement":
            _handle_import_from(child, ctx, result)
        elif child.type == "class_definition":
            _handle_class(child, ctx, result, parent=None)
        elif child.type == "function_definition":
            _handle_function(child, ctx, result, parent=None)
        elif child.type == "decorated_definition":
            _handle_decorated(child, ctx, result, parent=None)
        elif child.type in ("assignment", "augmented_assignment", "annotated_assignment"):
            _handle_module_var(child, ctx, result)
        elif child.type == "expression_statement":
            _handle_expr_statement(child, ctx, result, parent=None)


def _handle_import(node: Node, ctx: _ParseContext, result: ParseResult) -> None:
    for name_node in _children_by_type(node, "dotted_name", "aliased_import"):
        name = _text(name_node, ctx.src).split(" as ")[0].strip()
        ent = ParsedEntity(
            entity_type="import",
            name=name,
            source_location=_loc(node, ctx.file_path),
            extra={"kind": "import"},
        )
        result.entities.append(ent)
        result.relationships.append(
            Relationship(
                source_entity=ctx.module_name,
                target_entity=name,
                relationship_type="IMPORTS",
            )
        )


def _handle_import_from(node: Node, ctx: _ParseContext, result: ParseResult) -> None:
    module_node = _child_by_type(node, "dotted_name", "relative_import")
    module_name = _text(module_node, ctx.src) if module_node else "?"

    imported: list[str] = []
    for child in node.children:
        if child.type in ("dotted_name", "aliased_import") and child != module_node:
            imported.append(_text(child, ctx.src).split(" as ")[0].strip())
        elif child.type == "wildcard_import":
            imported.append("*")

    for name in imported:
        full = f"{module_name}.{name}" if name != "*" else module_name
        ent = ParsedEntity(
            entity_type="import",
            name=full,
            source_location=_loc(node, ctx.file_path),
            extra={"kind": "from_import", "module": module_name},
        )
        result.entities.append(ent)
        result.relationships.append(
            Relationship(
                source_entity=ctx.module_name,
                target_entity=full,
                relationship_type="IMPORTS",
            )
        )


def _handle_class(node: Node, ctx: _ParseContext, result: ParseResult, parent: str | None) -> None:
    name_node = _child_by_type(node, "identifier")
    if name_node is None:
        return
    name = _text(name_node, ctx.src)
    qualified = f"{ctx.module_name}.{name}"

    # Base classes
    bases: list[str] = []
    arg_list = _child_by_type(node, "argument_list")
    if arg_list:
        for arg in _children_by_type(arg_list, "identifier", "attribute"):
            bases.append(_text(arg, ctx.src))

    decorators = _collect_decorators(node, ctx)

    ent = ParsedEntity(
        entity_type="class",
        name=name,
        qualified_name=qualified,
        source_location=_loc(node, ctx.file_path),
        extra={
            "bases": bases,
            "decorators": decorators,
            "is_abstract": "ABC" in bases or "ABCMeta" in bases,
        },
    )
    result.entities.append(ent)

    # The module always CONTAINS this class
    result.relationships.append(
        Relationship(source_entity=ctx.module_name, target_entity=qualified, relationship_type="CONTAINS")
    )
    if parent:
        result.relationships.append(
            Relationship(
                source_entity=parent, target_entity=qualified, relationship_type="CONTAINS"
            )
        )
    for base in bases:
        result.relationships.append(
            Relationship(
                source_entity=qualified,
                target_entity=base,
                relationship_type="EXTENDS",
                confidence=0.9,
            )
        )

    # Walk class body
    prev_class = ctx.current_class
    ctx.current_class = name
    body = _child_by_type(node, "block")
    if body:
        for child in body.children:
            if child.type == "function_definition":
                _handle_function(child, ctx, result, parent=qualified)
            elif child.type == "decorated_definition":
                _handle_decorated(child, ctx, result, parent=qualified)
            elif child.type in ("assignment", "annotated_assignment"):
                _handle_class_var(child, ctx, result, class_qname=qualified)
            elif child.type == "class_definition":
                _handle_class(child, ctx, result, parent=qualified)
    ctx.current_class = prev_class


def _collect_decorators(node: Node, ctx: _ParseContext) -> list[str]:
    decorators: list[str] = []
    for sibling in node.parent.children if node.parent else []:
        if sibling == node:
            break
        if sibling.type == "decorator":
            decorators.append(_text(sibling, ctx.src).lstrip("@"))
    return decorators


def _handle_decorated(
    node: Node, ctx: _ParseContext, result: ParseResult, parent: str | None
) -> None:
    # Decorated definitions wrap either a function or class definition
    for child in node.children:
        if child.type == "function_definition":
            _handle_function(child, ctx, result, parent=parent)
        elif child.type == "class_definition":
            _handle_class(child, ctx, result, parent=parent)
        elif child.type == "async_function_definition":
            _handle_function(child, ctx, result, parent=parent, is_async=True)


def _handle_function(
    node: Node,
    ctx: _ParseContext,
    result: ParseResult,
    parent: str | None,
    is_async: bool = False,
) -> None:
    is_async = is_async or node.type == "async_function_definition"
    name_node = _child_by_type(node, "identifier")
    if name_node is None:
        return
    name = _text(name_node, ctx.src)

    if ctx.current_class:
        entity_type = "method"
        qualified = f"{ctx.module_name}.{ctx.current_class}.{name}"
    else:
        entity_type = "function"
        qualified = f"{ctx.module_name}.{name}"

    # Parameters
    params: list[str] = []
    params_node = _child_by_type(node, "parameters")
    if params_node:
        for p in params_node.children:
            if p.type in (
                "identifier",
                "typed_parameter",
                "default_parameter",
                "typed_default_parameter",
                "list_splat_pattern",
                "dictionary_splat_pattern",
            ):
                params.append(_text(p, ctx.src).split(":")[0].split("=")[0].strip().lstrip("*"))

    # Return type
    return_type: str | None = None
    ret_node = _child_by_type(node, "type")
    if ret_node:
        return_type = _text(ret_node, ctx.src)

    # Decorators — check parent for decorator siblings
    decorators = _collect_decorators(node, ctx)

    ent = ParsedEntity(
        entity_type=entity_type,
        name=name,
        qualified_name=qualified,
        source_location=_loc(node, ctx.file_path),
        extra={
            "is_async": is_async,
            "parameters": params,
            "return_type": return_type,
            "decorators": decorators,
            "is_static": "staticmethod" in decorators,
            "is_classmethod": "classmethod" in decorators,
        },
    )
    result.entities.append(ent)

    if parent:
        result.relationships.append(
            Relationship(source_entity=parent, target_entity=qualified, relationship_type="DEFINES")
        )

    # Heuristic call extraction from function body
    body = _child_by_type(node, "block")
    if body:
        _extract_calls(body, ctx, result, caller=qualified)


def _extract_calls(node: Node, ctx: _ParseContext, result: ParseResult, caller: str) -> None:
    """Walk the AST subtree and collect CALLS relationships."""
    if node.type == "call":
        fn_node = node.children[0] if node.children else None
        if fn_node:
            callee = _text(fn_node, ctx.src).split("(")[0].strip()
            if callee and not callee.startswith(('"', "'", "0", "1", "2")):
                result.relationships.append(
                    Relationship(
                        source_entity=caller,
                        target_entity=callee,
                        relationship_type="CALLS",
                        confidence=0.8,
                    )
                )
    for child in node.children:
        _extract_calls(child, ctx, result, caller=caller)


def _handle_module_var(node: Node, ctx: _ParseContext, result: ParseResult) -> None:
    lhs = node.children[0] if node.children else None
    if lhs is None or lhs.type not in ("identifier",):
        return
    name = _text(lhs, ctx.src)
    if not name or name.startswith("_"):
        return

    type_ann: str | None = None
    ann_node = _child_by_type(node, "type")
    if ann_node:
        type_ann = _text(ann_node, ctx.src)

    ent = ParsedEntity(
        entity_type="variable",
        name=name,
        qualified_name=f"{ctx.module_name}.{name}",
        source_location=_loc(node, ctx.file_path),
        extra={"scope": "module", "type_annotation": type_ann},
    )
    result.entities.append(ent)


def _handle_class_var(
    node: Node, ctx: _ParseContext, result: ParseResult, class_qname: str
) -> None:
    lhs = node.children[0] if node.children else None
    if lhs is None or lhs.type not in ("identifier",):
        return
    name = _text(lhs, ctx.src)
    if not name:
        return

    type_ann: str | None = None
    ann_node = _child_by_type(node, "type")
    if ann_node:
        type_ann = _text(ann_node, ctx.src)

    ent = ParsedEntity(
        entity_type="variable",
        name=name,
        qualified_name=f"{class_qname}.{name}",
        source_location=_loc(node, ctx.file_path),
        extra={"scope": "class", "type_annotation": type_ann},
    )
    result.entities.append(ent)
    result.relationships.append(
        Relationship(
            source_entity=class_qname,
            target_entity=ent.qualified_name or name,
            relationship_type="CONTAINS",
        )
    )


def _handle_expr_statement(
    node: Node, ctx: _ParseContext, result: ParseResult, parent: str | None
) -> None:
    """Handle expression statements — mostly ignoring them but extracting calls."""
    caller = parent or ctx.module_name
    _extract_calls(node, ctx, result, caller=caller)
