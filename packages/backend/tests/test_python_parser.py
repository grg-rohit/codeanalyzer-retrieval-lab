"""Tests for the Python tree-sitter parser."""
from __future__ import annotations

from pathlib import Path

from codeanalyzer.parsers.python_parser import PythonParser

FIXTURE = Path(__file__).parent / "fixtures" / "py_repo" / "src"
parser = PythonParser()


def _parse(filename: str):
    path = FIXTURE / filename
    return parser.parse_file(path, path.read_text(encoding="utf-8"))


def _names(result, entity_type: str) -> list[str]:
    return [e.name for e in result.entities if e.entity_type == entity_type]


class TestCanParse:
    def test_py_extension(self):
        assert parser.can_parse(Path("foo.py")) is True

    def test_pyi_extension(self):
        assert parser.can_parse(Path("foo.pyi")) is True

    def test_ts_extension(self):
        assert parser.can_parse(Path("foo.ts")) is False

    def test_js_extension(self):
        assert parser.can_parse(Path("foo.js")) is False


class TestModelsFile:
    def setup_method(self):
        self.result = _parse("models.py")

    def test_extracts_at_least_three_classes(self):
        classes = _names(self.result, "class")
        assert len(classes) >= 3, f"Expected >=3 classes, got {classes}"

    def test_user_class_found(self):
        assert "User" in _names(self.result, "class")

    def test_post_class_found(self):
        assert "Post" in _names(self.result, "class")

    def test_comment_class_found(self):
        assert "Comment" in _names(self.result, "class")

    def test_methods_extracted(self):
        methods = _names(self.result, "method")
        assert len(methods) >= 4, f"Expected >=4 methods, got {methods}"

    def test_is_admin_method_found(self):
        assert "is_admin" in _names(self.result, "method")

    def test_word_count_method_found(self):
        assert "word_count" in _names(self.result, "method")

    def test_every_entity_has_source_file(self):
        for ent in self.result.entities:
            if ent.source_location:
                assert ent.source_location.file_path != ""

    def test_every_entity_has_line_numbers(self):
        structural = [e for e in self.result.entities
                      if e.entity_type in ("class", "function", "method")]
        for ent in structural:
            assert ent.source_location is not None
            assert ent.source_location.start_line >= 1

    def test_contains_relationships_for_class(self):
        rels = [r for r in self.result.relationships if r.relationship_type == "CONTAINS"]
        assert len(rels) >= 1


class TestUtilsFile:
    def setup_method(self):
        self.result = _parse("utils.py")

    def test_extracts_functions(self):
        fns = _names(self.result, "function")
        assert len(fns) >= 4, f"Expected >=4 functions, got {fns}"

    def test_slugify_found(self):
        assert "slugify" in _names(self.result, "function")

    def test_paginate_found(self):
        assert "paginate" in _names(self.result, "function")

    def test_qualified_names_set(self):
        for ent in self.result.entities:
            if ent.entity_type == "function":
                assert ent.qualified_name is not None
                assert "." in ent.qualified_name


class TestValidatorsFile:
    def setup_method(self):
        self.result = _parse("validators.py")

    def test_validation_error_class_found(self):
        assert "ValidationError" in _names(self.result, "class")

    def test_validate_functions_found(self):
        fns = _names(self.result, "function")
        assert "validate_email" in fns
        assert "validate_password" in fns

    def test_extends_relationship_for_validation_error(self):
        extends = [r for r in self.result.relationships
                   if r.relationship_type == "EXTENDS"
                   and r.source_entity.endswith("ValidationError")]
        assert len(extends) >= 1


class TestRepositoryFile:
    def setup_method(self):
        self.result = _parse("repository.py")

    def test_abstract_base_class_found(self):
        assert "BaseRepository" in _names(self.result, "class")

    def test_concrete_classes_found(self):
        classes = _names(self.result, "class")
        assert "UserRepository" in classes
        assert "PostRepository" in classes

    def test_imports_extracted(self):
        imports = _names(self.result, "import")
        assert len(imports) >= 2

    def test_imports_relationship_created(self):
        import_rels = [r for r in self.result.relationships
                       if r.relationship_type == "IMPORTS"]
        assert len(import_rels) >= 1


class TestEventsFile:
    def setup_method(self):
        self.result = _parse("events.py")

    def test_event_bus_class_found(self):
        assert "EventBus" in _names(self.result, "class")

    def test_publish_method_found(self):
        assert "publish" in _names(self.result, "method")

    def test_subscribe_method_found(self):
        assert "subscribe" in _names(self.result, "method")


class TestParserResultCounts:
    """Aggregate counts across all 10 fixture files."""

    def test_all_files_parse_without_errors(self):
        files = list(FIXTURE.glob("*.py"))
        assert len(files) >= 5
        for fp in files:
            result = parser.parse_file(fp, fp.read_text(encoding="utf-8"))
            assert not result.has_errors(), f"{fp.name} has parse errors: {result.errors}"

    def test_total_classes_across_fixture(self):
        total = sum(
            len([e for e in parser.parse_file(fp, fp.read_text()).entities
                 if e.entity_type == "class"])
            for fp in FIXTURE.glob("*.py")
        )
        assert total >= 5, f"Expected >=5 classes total, got {total}"

    def test_total_functions_across_fixture(self):
        total = sum(
            len([e for e in parser.parse_file(fp, fp.read_text()).entities
                 if e.entity_type == "function"])
            for fp in FIXTURE.glob("*.py")
        )
        assert total >= 10, f"Expected >=10 functions total, got {total}"
