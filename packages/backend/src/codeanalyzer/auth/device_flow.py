"""Device authorization flow for headless CLI login (RFC 8628, simplified).

Flow:
  1. CLI calls POST /auth/device/code -> {device_code, user_code, ...}
  2. CLI shows the user_code and prompts the user to approve it (here, via
     a `codeanalyzer login` interactive prompt or a companion web page)
     calling POST /auth/device/verify with their tenant/username/password.
  3. CLI polls POST /auth/device/token with device_code until the status
     flips to "approved" and receives access + refresh tokens.

State is held in-process (a single dict keyed by device_code). This is
sufficient for a single-instance deployment; a multi-worker deployment
would need this shared via Redis (Phase 8 adds the Redis-backed queue —
the same mechanism could back this store then).
"""

from __future__ import annotations

import secrets
import string
import time
from dataclasses import dataclass, field

from codeanalyzer.config import get_settings

_ALPHABET = string.ascii_uppercase + string.digits
# Characters that are easy to confuse when hand-typed are excluded.
_ALPHABET = "".join(c for c in _ALPHABET if c not in "0O1IL")


def _generate_user_code() -> str:
    chars = [secrets.choice(_ALPHABET) for _ in range(8)]
    return "".join(chars[:4]) + "-" + "".join(chars[4:])


@dataclass
class DeviceCodeRecord:
    device_code: str
    user_code: str
    created_at: float
    expires_at: float
    status: str = "pending"  # pending | approved | denied
    tenant_id: str | None = None
    user_id: str | None = None
    username: str | None = None

    def is_expired(self) -> bool:
        return time.time() > self.expires_at


@dataclass
class _DeviceCodeStore:
    _by_device_code: dict[str, DeviceCodeRecord] = field(default_factory=dict)
    _by_user_code: dict[str, str] = field(default_factory=dict)  # user_code -> device_code

    def _purge_expired(self) -> None:
        expired = [dc for dc, rec in self._by_device_code.items() if rec.is_expired()]
        for dc in expired:
            rec = self._by_device_code.pop(dc)
            self._by_user_code.pop(rec.user_code, None)

    def create(self) -> DeviceCodeRecord:
        self._purge_expired()
        settings = get_settings()
        now = time.time()
        device_code = secrets.token_urlsafe(32)
        user_code = _generate_user_code()
        record = DeviceCodeRecord(
            device_code=device_code,
            user_code=user_code,
            created_at=now,
            expires_at=now + settings.device_code_expire_seconds,
        )
        self._by_device_code[device_code] = record
        self._by_user_code[user_code] = device_code
        return record

    def get_by_device_code(self, device_code: str) -> DeviceCodeRecord | None:
        self._purge_expired()
        return self._by_device_code.get(device_code)

    def approve(self, user_code: str, *, tenant_id: str, user_id: str, username: str) -> bool:
        self._purge_expired()
        device_code = self._by_user_code.get(user_code)
        if device_code is None:
            return False
        record = self._by_device_code.get(device_code)
        if record is None or record.is_expired():
            return False
        record.status = "approved"
        record.tenant_id = tenant_id
        record.user_id = user_id
        record.username = username
        return True


# Module-level singleton — one process, one in-memory device-code table.
_store = _DeviceCodeStore()


def create_device_code() -> DeviceCodeRecord:
    return _store.create()


def get_device_code(device_code: str) -> DeviceCodeRecord | None:
    return _store.get_by_device_code(device_code)


def approve_user_code(user_code: str, *, tenant_id: str, user_id: str, username: str) -> bool:
    return _store.approve(user_code, tenant_id=tenant_id, user_id=user_id, username=username)
