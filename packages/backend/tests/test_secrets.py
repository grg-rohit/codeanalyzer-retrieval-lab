"""Tests for the secret detection module (scanner/secrets.py)."""

from __future__ import annotations

from pathlib import Path

from codeanalyzer.scanner.secrets import (
    contains_secrets,
    is_secret_file,
    is_secret_filename,
)


class TestIsSecretFilename:
    def test_dotenv_is_secret(self) -> None:
        assert is_secret_filename(Path(".env")) is True

    def test_dotenv_local_is_secret(self) -> None:
        assert is_secret_filename(Path(".env.local")) is True

    def test_pem_is_secret(self) -> None:
        assert is_secret_filename(Path("server.pem")) is True

    def test_key_is_secret(self) -> None:
        assert is_secret_filename(Path("private.key")) is True

    def test_id_rsa_is_secret(self) -> None:
        assert is_secret_filename(Path("id_rsa")) is True

    def test_regular_python_file_is_not_secret(self) -> None:
        assert is_secret_filename(Path("utils.py")) is False

    def test_readme_is_not_secret(self) -> None:
        assert is_secret_filename(Path("README.md")) is False

    def test_credentials_json_is_secret(self) -> None:
        assert is_secret_filename(Path("credentials.json")) is True

    def test_service_account_is_secret(self) -> None:
        assert is_secret_filename(Path("service_account_prod.json")) is True


class TestContainsSecrets:
    def test_aws_access_key_detected(self) -> None:
        content = "export AWS_ACCESS_KEY_ID=AKIAIOSFODNN7EXAMPLE"
        found = contains_secrets(content)
        assert "aws_access_key" in found

    def test_private_key_header_detected(self) -> None:
        content = "-----BEGIN RSA PRIVATE KEY-----\nMIIE..."
        found = contains_secrets(content)
        assert "private_key_header" in found

    def test_jwt_detected(self) -> None:
        content = "token = eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIiwibmFtZSI6IkpvaG4gRG9lIiwiaWF0IjoxNTE2MjM5MDIyfQ.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"
        found = contains_secrets(content)
        assert "jwt_token" in found

    def test_clean_python_code_no_secrets(self) -> None:
        content = "def add(a, b):\n    return a + b\n"
        found = contains_secrets(content)
        assert found == []

    def test_github_token_detected(self) -> None:
        content = "GITHUB_TOKEN=ghp_aBcDeFgHiJkLmNoPqRsTuVwXyZ1234567890abcdef"
        found = contains_secrets(content)
        assert "github_token" in found

    def test_password_assignment_detected(self) -> None:
        content = 'DB_PASSWORD="supersecretpassword123"'
        found = contains_secrets(content)
        assert "password_assignment" in found

    def test_does_not_return_values(self) -> None:
        """Ensure the actual secret value is never in the return value."""
        content = "AKIA1234567890ABCDEF secret_data_here"
        found = contains_secrets(content)
        # found contains pattern names only, not matched text
        for item in found:
            assert "AKIA" not in item
            assert "secret_data" not in item


class TestIsSecretFile:
    def test_secret_filename_flagged(self) -> None:
        is_sec, reasons = is_secret_file(Path(".env"))
        assert is_sec is True
        assert "secret_filename" in reasons

    def test_secret_content_flagged(self) -> None:
        is_sec, reasons = is_secret_file(
            Path("config.py"),
            content="AWS_SECRET=AKIAIOSFODNN7EXAMPLE",
        )
        assert is_sec is True
        assert len(reasons) > 0

    def test_clean_file_not_flagged(self) -> None:
        is_sec, reasons = is_secret_file(
            Path("utils.py"),
            content="def add(a, b):\n    return a + b\n",
        )
        assert is_sec is False
        assert reasons == []

    def test_no_content_scan_when_filename_secret(self) -> None:
        """Content is not scanned when filename already triggers detection."""
        is_sec, reasons = is_secret_file(Path(".env"), content="clean content here")
        assert is_sec is True
        assert reasons == ["secret_filename"]
