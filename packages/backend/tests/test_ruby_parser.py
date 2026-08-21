"""Tests for the Ruby tree-sitter parser."""
from __future__ import annotations

from pathlib import Path

from codeanalyzer.parsers.ruby_parser import RubyParser

FIXTURE = Path(__file__).parent / "fixtures" / "ruby_repo" / "src"
parser = RubyParser()


def _parse(filename: str):
    path = FIXTURE / filename
    return parser.parse_file(path, path.read_text(encoding="utf-8"))


def _names(result, entity_type: str) -> list[str]:
    return [e.name for e in result.entities if e.entity_type == entity_type]


class TestCanParse:
    def test_rb_extension(self):
        assert parser.can_parse(Path("foo.rb")) is True

    def test_py_extension_rejected(self):
        assert parser.can_parse(Path("foo.py")) is False


class TestModelsFile:
    def setup_method(self):
        self.result = _parse("models.rb")

    def test_extracts_at_least_three_entity_types(self):
        types = {e.entity_type for e in self.result.entities}
        assert len(types) >= 3, f"Expected >=3 entity types, got {types}"

    def test_three_classes_found(self):
        assert set(_names(self.result, "class")) == {"User", "Post", "Comment"}

    def test_methods_extracted(self):
        methods = _names(self.result, "method")
        assert "valid_email?" in methods
        assert "summary" in methods

    def test_class_method_flagged(self):
        count_method = next(e for e in self.result.entities if e.name == "count")
        assert count_method.extra["is_class_method"] is True

    def test_instance_method_not_flagged(self):
        init_methods = [e for e in self.result.entities if e.name == "initialize"]
        assert all(not m.extra["is_class_method"] for m in init_methods)

    def test_extends_relationship(self):
        extends = [
            r for r in self.result.relationships
            if r.relationship_type == "EXTENDS" and r.source_entity.endswith("Comment")
        ]
        assert any(r.target_entity == "Post" for r in extends)

    def test_require_relative_recorded_as_import(self):
        assert "./validators" in _names(self.result, "import")

    def test_no_parse_errors(self):
        assert not self.result.has_errors()


class TestModuleFile:
    def setup_method(self):
        self.result = _parse("validators.rb")

    def test_module_extracted(self):
        assert "Validators" in _names(self.result, "module")

    def test_module_methods_extracted(self):
        methods = _names(self.result, "method")
        assert {"validate_email", "validate_length"} <= set(methods)


class TestRequireHandling:
    def setup_method(self):
        self.result = _parse("services.rb")

    def test_require_and_require_relative_both_captured(self):
        imports = _names(self.result, "import")
        assert "json" in imports
        assert "./models" in imports

    def test_calls_extracted(self):
        calls = [r for r in self.result.relationships if r.relationship_type == "CALLS"]
        assert any(r.target_entity == "push" for r in calls)


class TestFixtureRepoEntityDiversity:
    def test_extracts_at_least_three_entity_types_across_fixture(self):
        all_types: set[str] = set()
        for f in FIXTURE.glob("*.rb"):
            result = _parse(f.name)
            all_types |= {e.entity_type for e in result.entities}
        assert len(all_types) >= 3, f"Expected >=3 entity types across fixture, got {all_types}"
