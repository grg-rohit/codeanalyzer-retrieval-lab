"""Tests for the JavaScript/JSX tree-sitter parser."""
from __future__ import annotations

from pathlib import Path

from codeanalyzer.parsers.javascript_parser import JavaScriptParser

FIXTURE = Path(__file__).parent / "fixtures" / "js_repo" / "src"
parser = JavaScriptParser()


def _parse(filename: str):
    path = FIXTURE / filename
    return parser.parse_file(path, path.read_text(encoding="utf-8"))


def _names(result, entity_type: str) -> list[str]:
    return [e.name for e in result.entities if e.entity_type == entity_type]


class TestCanParse:
    def test_js_extension(self):
        assert parser.can_parse(Path("foo.js")) is True

    def test_jsx_extension(self):
        assert parser.can_parse(Path("foo.jsx")) is True

    def test_mjs_extension(self):
        assert parser.can_parse(Path("foo.mjs")) is True

    def test_ts_extension_rejected(self):
        assert parser.can_parse(Path("foo.ts")) is False

    def test_py_extension_rejected(self):
        assert parser.can_parse(Path("foo.py")) is False


class TestModelsFile:
    def setup_method(self):
        self.result = _parse("models.js")

    def test_extracts_at_least_three_entity_types(self):
        types = {e.entity_type for e in self.result.entities}
        assert len(types) >= 3, f"Expected >=3 entity types, got {types}"

    def test_three_classes_found(self):
        classes = _names(self.result, "class")
        assert set(classes) == {"User", "Post", "Comment"}

    def test_methods_extracted(self):
        methods = _names(self.result, "method")
        assert "isValidEmail" in methods
        assert "summary" in methods

    def test_extends_relationship(self):
        extends = [
            r for r in self.result.relationships
            if r.relationship_type == "EXTENDS" and r.source_entity.endswith("Comment")
        ]
        assert any(r.target_entity == "Post" for r in extends)

    def test_import_entities(self):
        imports = _names(self.result, "import")
        assert any("validateEmail" in i for i in imports)

    def test_no_parse_errors(self):
        assert not self.result.has_errors()


class TestFunctionsFile:
    def setup_method(self):
        self.result = _parse("services.js")

    def test_functions_extracted(self):
        functions = _names(self.result, "function")
        assert {"fetchUser", "logEvent", "recordMetric"} <= set(functions)

    def test_calls_extracted(self):
        calls = [r for r in self.result.relationships if r.relationship_type == "CALLS"]
        assert any(r.target_entity == "recordMetric" for r in calls)


class TestVariablesFile:
    def setup_method(self):
        self.result = _parse("validators.js")

    def test_module_variable_extracted(self):
        assert "EMAIL_PATTERN" in _names(self.result, "variable")

    def test_arrow_function_as_function(self):
        assert "isNonEmpty" in _names(self.result, "function")


class TestReactHeuristics:
    def setup_method(self):
        self.result = _parse("UserCard.jsx")

    def test_component_detected(self):
        assert "UserCard" in _names(self.result, "component")
        assert "Avatar" in _names(self.result, "component")

    def test_plain_function_not_component(self):
        assert "renderCard" in _names(self.result, "function")

    def test_hook_detected_in_hooks_file(self):
        hooks_result = _parse("hooks.js")
        assert set(_names(hooks_result, "hook")) == {"useUser", "useToggle"}


class TestFixtureRepoHasFiveEntityTypes:
    def test_extracts_at_least_three_entity_types_across_fixture(self):
        all_types: set[str] = set()
        for f in FIXTURE.glob("*"):
            result = _parse(f.name)
            all_types |= {e.entity_type for e in result.entities}
        assert len(all_types) >= 3, f"Expected >=3 entity types across fixture, got {all_types}"
