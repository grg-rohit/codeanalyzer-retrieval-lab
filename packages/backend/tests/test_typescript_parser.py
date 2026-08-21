"""Tests for the TypeScript / TSX tree-sitter parser."""
from __future__ import annotations

from pathlib import Path

from codeanalyzer.parsers.typescript_parser import TypeScriptParser

FIXTURE = Path(__file__).parent / "fixtures" / "ts_repo" / "src"
parser = TypeScriptParser()


def _parse(relative: str):
    path = FIXTURE / relative
    return parser.parse_file(path, path.read_text(encoding="utf-8"))


def _names(result, entity_type: str) -> list[str]:
    return [e.name for e in result.entities if e.entity_type == entity_type]


class TestCanParse:
    def test_ts_extension(self):
        assert parser.can_parse(Path("foo.ts")) is True

    def test_tsx_extension(self):
        assert parser.can_parse(Path("foo.tsx")) is True

    def test_py_extension(self):
        assert parser.can_parse(Path("foo.py")) is False

    def test_js_extension(self):
        assert parser.can_parse(Path("foo.js")) is False


class TestModelsFile:
    def setup_method(self):
        self.result = _parse("models.ts")

    def test_extracts_classes(self):
        classes = _names(self.result, "class")
        assert len(classes) >= 2, f"Got {classes}"

    def test_user_entity_class_found(self):
        assert "UserEntity" in _names(self.result, "class")

    def test_post_entity_class_found(self):
        assert "PostEntity" in _names(self.result, "class")

    def test_interfaces_extracted(self):
        ifaces = _names(self.result, "interface")
        assert len(ifaces) >= 3, f"Got {ifaces}"

    def test_user_interface_found(self):
        assert "User" in _names(self.result, "interface")

    def test_post_interface_found(self):
        assert "Post" in _names(self.result, "interface")

    def test_methods_extracted(self):
        methods = _names(self.result, "method")
        assert len(methods) >= 2, f"Got {methods}"

    def test_all_entities_have_source_location(self):
        structural = [e for e in self.result.entities
                      if e.entity_type in ("class", "interface", "method")]
        for ent in structural:
            assert ent.source_location is not None
            assert ent.source_location.start_line >= 1


class TestHooksFiles:
    def test_usedebounce_hook_detected(self):
        result = _parse("hooks/useDebounce.ts")
        hooks = _names(result, "hook")
        assert len(hooks) >= 1, f"Expected hooks, got entities: {[e.entity_type+':'+e.name for e in result.entities]}"

    def test_usedebounce_name_found(self):
        result = _parse("hooks/useDebounce.ts")
        hooks = _names(result, "hook")
        assert "useDebounce" in hooks

    def test_uselocalstorage_hook_found(self):
        result = _parse("hooks/useDebounce.ts")
        assert "useLocalStorage" in _names(result, "hook")

    def test_useusers_hook_found(self):
        result = _parse("hooks/useUsers.ts")
        assert "useUsers" in _names(result, "hook")

    def test_useposts_hook_found(self):
        result = _parse("hooks/usePosts.ts")
        assert "usePosts" in _names(result, "hook")

    def test_usepostdetail_hook_found(self):
        result = _parse("hooks/usePosts.ts")
        assert "usePostDetail" in _names(result, "hook")


class TestComponentFiles:
    def test_usercard_component_detected(self):
        result = _parse("components/UserCard.tsx")
        components = _names(result, "component")
        assert "UserCard" in components, f"Got {components}"

    def test_postlist_component_detected(self):
        result = _parse("components/PostList.tsx")
        components = _names(result, "component")
        assert "PostList" in components, f"Got {components}"

    def test_postitem_subcomponent_detected(self):
        result = _parse("components/PostList.tsx")
        components = _names(result, "component")
        assert "PostItem" in components, f"Got {components}"


class TestServicesFile:
    def setup_method(self):
        self.result = _parse("services.ts")

    def test_classes_extracted(self):
        assert len(_names(self.result, "class")) >= 2

    def test_user_service_found(self):
        assert "UserService" in _names(self.result, "class")

    def test_post_service_found(self):
        assert "PostService" in _names(self.result, "class")

    def test_methods_extracted(self):
        assert len(_names(self.result, "method")) >= 4

    def test_imports_extracted(self):
        assert len(_names(self.result, "import")) >= 1


class TestValidatorsFile:
    def setup_method(self):
        self.result = _parse("validators.ts")

    def test_validation_error_class_found(self):
        assert "ValidationError" in _names(self.result, "class")

    def test_validate_functions_found(self):
        fns = _names(self.result, "function")
        assert "validateEmail" in fns
        assert "validatePassword" in fns


class TestAggregateParserCounts:
    """Verify aggregate counts across all TS/TSX fixtures meet thresholds."""

    def test_all_ts_files_parse_without_errors(self):
        files = list(FIXTURE.rglob("*.ts")) + list(FIXTURE.rglob("*.tsx"))
        assert len(files) >= 8
        for fp in files:
            result = parser.parse_file(fp, fp.read_text(encoding="utf-8"))
            assert not result.has_errors(), f"{fp.name}: {result.errors}"

    def test_total_hooks_across_fixture(self):
        total = 0
        for fp in FIXTURE.rglob("*.ts"):
            result = parser.parse_file(fp, fp.read_text())
            total += len([e for e in result.entities if e.entity_type == "hook"])
        assert total >= 3, f"Expected >=3 hooks, got {total}"

    def test_total_components_across_fixture(self):
        total = 0
        for fp in list(FIXTURE.rglob("*.ts")) + list(FIXTURE.rglob("*.tsx")):
            result = parser.parse_file(fp, fp.read_text())
            total += len([e for e in result.entities if e.entity_type == "component"])
        assert total >= 3, f"Expected >=3 components, got {total}"
