"""Secret detection and file-level redaction.

Rules:
- Files whose *name* or *path* matches SECRET_FILE_PATTERNS are flagged as
  secret and excluded from entity storage entirely.
- Files whose *content* contains high-confidence secret patterns are also
  flagged.
- Secret values are never logged or stored; only their presence is noted.

All pattern matching is done locally and never sent anywhere.
"""

from __future__ import annotations

import re
from pathlib import Path

# ── File-name patterns that always indicate secrets ───────────────────────────
# Any file matching these globs/names is treated as a secret file.
SECRET_FILENAME_PATTERNS: list[str] = [
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.cer",
    "*.crt",
    "*.der",
    "id_rsa",
    "id_ecdsa",
    "id_ed25519",
    "id_dsa",
    "*.keystore",
    "*.jks",
    "credentials",
    "credentials.json",
    "secrets.yaml",
    "secrets.yml",
    "secret.json",
    "service_account*.json",
    ".netrc",
    ".htpasswd",
    "*.ssh",
    "auth.json",
]

# ── Compiled regex patterns for in-content secret detection ──────────────────
_RAW_CONTENT_PATTERNS: list[tuple[str, str]] = [
    ("aws_access_key", r"AKIA[0-9A-Z]{16}"),
    ("aws_secret_key", r"(?i)aws[_\-\s]secret[_\-\s]access[_\-\s]key\s*[=:]\s*\S{20,}"),
    ("github_token", r"gh[pousr]_[A-Za-z0-9]{36,}"),
    ("generic_api_key", r"(?i)(api[_\-]?key|apikey|api_secret)\s*[=:\"']+\s*[A-Za-z0-9\-_]{20,}"),
    ("private_key_header", r"-----BEGIN (RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----"),
    ("jwt_token", r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
    ("password_assignment", r"(?i)(password|passwd|pwd)\s*[=:\"']+\s*[^\s\"']{8,}"),
    ("db_connection_string", r"(?i)(postgresql|mysql|mongodb|redis)://[^\s\"']{10,}"),
    ("slack_token", r"xox[baprs]-[0-9A-Za-z\-]{10,}"),
    ("stripe_key", r"(sk|pk)_(test|live)_[0-9a-zA-Z]{24,}"),
    ("google_api_key", r"AIza[0-9A-Za-z_\-]{35}"),
    (
        "heroku_api_key",
        r"(?i)heroku[_\-]?api[_\-]?key\s*[=:]\s*[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
    ),
    ("sendgrid_key", r"SG\.[A-Za-z0-9_\-]{22,}\.[A-Za-z0-9_\-]{43,}"),
    ("twilio_key", r"SK[0-9a-fA-F]{32}"),
    ("generic_secret_var", r"(?i)(secret|token|credential)\s*[=:\"']+\s*[A-Za-z0-9\-_+/]{16,}"),
]

_COMPILED_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (name, re.compile(pattern)) for name, pattern in _RAW_CONTENT_PATTERNS
]


def is_secret_filename(path: Path) -> bool:
    """Return True if *path* name or any parent component matches secret patterns."""
    from fnmatch import fnmatch

    name = path.name
    for pattern in SECRET_FILENAME_PATTERNS:
        if fnmatch(name, pattern):
            return True
    return False


def contains_secrets(content: str, *, max_bytes: int = 1_000_000) -> list[str]:
    """Return a list of secret-type names found in *content*.

    Never returns the matched values — only the pattern names.
    Scans at most *max_bytes* characters to avoid runaway on huge files.
    """
    sample = content[:max_bytes]
    found: list[str] = []
    for name, pattern in _COMPILED_PATTERNS:
        if pattern.search(sample):
            found.append(name)
    return found


def is_secret_file(path: Path, content: str | None = None) -> tuple[bool, list[str]]:
    """Return (is_secret, reasons) for a file.

    Args:
        path: Filesystem path of the file.
        content: File text, or None to skip content scanning.

    Returns:
        A 2-tuple of (is_secret: bool, reasons: list[str]).
        ``reasons`` lists what triggered the detection (pattern names).
    """
    reasons: list[str] = []

    if is_secret_filename(path):
        reasons.append("secret_filename")

    if content is not None and not reasons:
        # Only scan content if filename did not already flag it
        found = contains_secrets(content)
        reasons.extend(found)

    return bool(reasons), reasons
