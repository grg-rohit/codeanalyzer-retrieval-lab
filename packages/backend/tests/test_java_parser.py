"""Tests for the Java tree-sitter parser."""
from __future__ import annotations

from pathlib import Path

from codeanalyzer.parsers.java_parser import JavaParser

FIXTURE = Path(__file__).parent / "fixtures" / "java_repo" / "src"
parser = JavaParser()


def _parse(filename: str):
    path = FIXTURE / filename
    return parser.parse_file(path, path.read_text(encoding="utf-8"))


def _names(result, entity_type: str) -> list[str]:
    return [e.name for e in result.entities if e.entity_type == entity_type]


class TestCanParse:
    def test_java_extension(self):
        assert parser.can_parse(Path("Foo.java")) is True

    def test_py_extension_rejected(self):
        assert parser.can_parse(Path("foo.py")) is False


class TestUserFile:
    def setup_method(self):
        self.result = _parse("User.java")

    def test_extracts_at_least_three_entity_types(self):
        types = {e.entity_type for e in self.result.entities}
        assert len(types) >= 3, f"Expected >=3 entity types, got {types}"

    def test_class_found(self):
        assert "User" in _names(self.result, "class")

    def test_fields_extracted_as_variables(self):
        variables = _names(self.result, "variable")
        assert {"name", "email", "instanceCount"} <= set(variables)

    def test_methods_extracted(self):
        methods = _names(self.result, "method")
        assert {"User", "getName", "isValidEmail"} <= set(methods)

    def test_import_entity(self):
        assert "java.util.Objects" in _names(self.result, "import")

    def test_no_parse_errors(self):
        assert not self.result.has_errors()


class TestInterfaceFile:
    def setup_method(self):
        self.result = _parse("Speaker.java")

    def test_interface_extracted(self):
        assert "Speaker" in _names(self.result, "interface")

    def test_interface_method_extracted(self):
        assert "speak" in _names(self.result, "method")


class TestExtendsImplements:
    def setup_method(self):
        self.result = _parse("Animal.java")

    def test_extends_relationship(self):
        extends = [r for r in self.result.relationships if r.relationship_type == "EXTENDS"]
        assert any(r.target_entity == "Post" for r in extends)

    def test_implements_relationship(self):
        impls = [r for r in self.result.relationships if r.relationship_type == "IMPLEMENTS"]
        assert any(r.target_entity == "Speaker" for r in impls)

    def test_private_method_visibility(self):
        helper = next(e for e in self.result.entities if e.name == "helper")
        assert helper.extra["visibility"] == "private"
        assert helper.extra["is_static"] is True


class TestServiceFile:
    def setup_method(self):
        self.result = _parse("UserService.java")

    def test_multiple_imports(self):
        imports = _names(self.result, "import")
        assert "java.util.ArrayList" in imports
        assert "java.util.List" in imports

    def test_calls_extracted(self):
        calls = [r for r in self.result.relationships if r.relationship_type == "CALLS"]
        assert any(r.target_entity == "User" for r in calls)  # `new User(...)`


class TestFixtureRepoEntityDiversity:
    def test_extracts_at_least_three_entity_types_across_fixture(self):
        all_types: set[str] = set()
        for f in FIXTURE.glob("*.java"):
            result = _parse(f.name)
            all_types |= {e.entity_type for e in result.entities}
        assert len(all_types) >= 3, f"Expected >=3 entity types across fixture, got {all_types}"
