"""Tests for application configuration (config.py)."""

from __future__ import annotations

import pytest


class TestSettings:
    """Validate that settings load correctly from environment variables."""

    def test_default_runtime_mode(self) -> None:
        from codeanalyzer.config import RuntimeMode, get_settings

        get_settings.cache_clear()  # type: ignore[attr-defined]
        settings = get_settings()
        assert settings.runtime_mode == RuntimeMode.LOCAL  # set in conftest.py

    def test_is_local_mode(self) -> None:
        from codeanalyzer.config import get_settings

        get_settings.cache_clear()  # type: ignore[attr-defined]
        settings = get_settings()
        assert settings.is_local_mode is True

    def test_hosted_llm_disabled_without_key(self) -> None:
        from codeanalyzer.config import get_settings

        get_settings.cache_clear()  # type: ignore[attr-defined]
        settings = get_settings()
        # OPENROUTER_API_KEY is not set in conftest env overrides
        assert settings.hosted_llm_enabled is False

    def test_scan_exclude_patterns_parsed(self) -> None:
        from codeanalyzer.config import get_settings

        get_settings.cache_clear()  # type: ignore[attr-defined]
        settings = get_settings()
        patterns = settings.scan_exclude_patterns
        assert isinstance(patterns, list)
        assert len(patterns) > 0
        assert ".git" in patterns

    def test_upload_policy_default(self) -> None:
        from codeanalyzer.config import UploadPolicy, get_settings

        get_settings.cache_clear()  # type: ignore[attr-defined]
        settings = get_settings()
        assert settings.upload_policy == UploadPolicy.NONE

    def test_telemetry_disabled_by_default(self) -> None:
        from codeanalyzer.config import get_settings

        get_settings.cache_clear()  # type: ignore[attr-defined]
        settings = get_settings()
        assert settings.telemetry_enabled is False

    def test_log_source_code_false_by_default(self) -> None:
        """Ensures source-code logging is never on by default."""
        from codeanalyzer.config import get_settings

        get_settings.cache_clear()  # type: ignore[attr-defined]
        settings = get_settings()
        assert settings.log_source_code is False

    def test_runtime_mode_enum_values(self) -> None:
        from codeanalyzer.config import RuntimeMode

        assert {m.value for m in RuntimeMode} == {"auto", "local", "cloud", "hybrid"}

    def test_get_settings_returns_same_instance(self) -> None:
        """lru_cache ensures a single shared settings instance."""
        from codeanalyzer.config import get_settings

        get_settings.cache_clear()  # type: ignore[attr-defined]
        a = get_settings()
        b = get_settings()
        assert a is b


class TestDockerSecrets:
    """docker-compose.prod.yml injects sensitive values via `<FIELD>_FILE`
    pointing at a Docker secrets mount, instead of plaintext env vars.
    """

    def test_secret_file_overrides_plain_env_var(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from codeanalyzer.config import get_settings

        secret_file = tmp_path / "secret_key"
        secret_file.write_text("secret-from-docker-secret-file-32chars\n")
        monkeypatch.setenv("SECRET_KEY_FILE", str(secret_file))

        get_settings.cache_clear()  # type: ignore[attr-defined]
        settings = get_settings()
        assert settings.secret_key == "secret-from-docker-secret-file-32chars"
        get_settings.cache_clear()  # type: ignore[attr-defined]

    def test_no_file_var_leaves_plain_env_var_untouched(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from codeanalyzer.config import get_settings

        monkeypatch.setenv("SECRET_KEY", "plain-env-var-secret-key-32-characters")
        monkeypatch.delenv("SECRET_KEY_FILE", raising=False)

        get_settings.cache_clear()  # type: ignore[attr-defined]
        settings = get_settings()
        assert settings.secret_key == "plain-env-var-secret-key-32-characters"
        get_settings.cache_clear()  # type: ignore[attr-defined]

    def test_missing_secret_file_raises(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from codeanalyzer.config import get_settings

        monkeypatch.setenv("SECRET_KEY_FILE", "/nonexistent/path/to/secret")
        get_settings.cache_clear()  # type: ignore[attr-defined]
        with pytest.raises(RuntimeError, match="Cannot read secret file"):
            get_settings()
        monkeypatch.delenv("SECRET_KEY_FILE", raising=False)
        get_settings.cache_clear()  # type: ignore[attr-defined]
