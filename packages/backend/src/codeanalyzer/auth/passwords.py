"""Password hashing — bcrypt (direct, not via passlib).

passlib 1.7.4's bcrypt backend runs a self-test against a >72-byte probe
string on first use; bcrypt>=4.1 raises ValueError for inputs over 72 bytes
instead of silently truncating, which breaks passlib's own detection code
before any real password is ever hashed. Calling the bcrypt library
directly sidesteps that unmaintained compatibility shim entirely.

Passwords are truncated to 72 bytes before hashing — bcrypt's own hard
limit — matching passlib's traditional (non-strict) behavior.
Hashes/plaintext are never logged.
"""

from __future__ import annotations

import bcrypt

_MAX_PASSWORD_BYTES = 72


def _truncate(password: str) -> bytes:
    return password.encode("utf-8")[:_MAX_PASSWORD_BYTES]


def hash_password(password: str) -> str:
    hashed = bcrypt.hashpw(_truncate(password), bcrypt.gensalt())
    return hashed.decode("ascii")


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(_truncate(password), hashed.encode("ascii"))
    except ValueError:
        return False
