"""Tests for the Go tree-sitter parser."""
from __future__ import annotations

from pathlib import Path

from codeanalyzer.parsers.go_parser import GoParser

FIXTURE = Path(__file__).parent / "fixtures" / "go_repo" / "src"
parser = GoParser()


def _parse(filename: str):
    path = FIXTURE / filename
    return parser.parse_file(path, path.read_text(encoding="utf-8"))


def _names(result, entity_type: str) -> list[str]:
    return [e.name for e in result.entities if e.entity_type == entity_type]


class TestCanParse:
    def test_go_extension(self):
        assert parser.can_parse(Path("foo.go")) is True

    def test_py_extension_rejected(self):
        assert parser.can_parse(Path("foo.py")) is False


class TestModelsFile:
    def setup_method(self):
        self.result = _parse("models.go")

    def test_structs_extracted_as_class(self):
        assert set(_names(self.result, "class")) == {"User", "Post"}

    def test_methods_with_receiver_extracted(self):
        methods = _names(self.result, "method")
        assert {"IsValidEmail", "Summary"} <= set(methods)

    def test_method_receiver_recorded(self):
        method = next(e for e in self.result.entities if e.name == "IsValidEmail")
        assert method.extra["receiver"] == "User"

    def test_no_parse_errors(self):
        assert not self.result.has_errors()


class TestInterfacesFile:
    def setup_method(self):
        self.result = _parse("interfaces.go")

    def test_interfaces_extracted(self):
        assert set(_names(self.result, "interface")) == {"Speaker", "Validator"}


class TestServiceFile:
    def setup_method(self):
        self.result = _parse("service.go")

    def test_functions_extracted(self):
        assert {"CreateUser", "LogEvent"} <= set(_names(self.result, "function"))

    def test_import_extracted(self):
        assert "fmt" in _names(self.result, "import")

    def test_calls_extracted(self):
        calls = [r for r in self.result.relationships if r.relationship_type == "CALLS"]
        assert any(r.target_entity == "LogEvent" for r in calls)


class TestUtilsFile:
    def setup_method(self):
        self.result = _parse("utils.go")

    def test_package_level_var_and_const(self):
        variables = _names(self.result, "variable")
        assert "DefaultTimeout" in variables
        assert "MaxUsers" in variables

    def test_const_flag_set(self):
        const_var = next(e for e in self.result.entities if e.name == "MaxUsers")
        assert const_var.extra["is_const"] is True


class TestFixtureRepoEntityDiversity:
    def test_extracts_at_least_three_entity_types_across_fixture(self):
        all_types: set[str] = set()
        for f in FIXTURE.glob("*.go"):
            result = _parse(f.name)
            all_types |= {e.entity_type for e in result.entities}
        assert len(all_types) >= 3, f"Expected >=3 entity types across fixture, got {all_types}"
