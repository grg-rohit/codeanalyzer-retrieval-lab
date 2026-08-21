"""Validation helpers for the fixture Python repo."""
from __future__ import annotations

import re
from typing import Any


class ValidationError(Exception):
    def __init__(self, field: str, message: str) -> None:
        self.field = field
        self.message = message
        super().__init__(f"{field}: {message}")


def validate_email(email: str) -> str:
    pattern = r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$"
    if not re.match(pattern, email):
        raise ValidationError("email", f"Invalid email: {email!r}")
    return email.lower()


def validate_password(password: str, min_length: int = 8) -> str:
    if len(password) < min_length:
        raise ValidationError("password", f"Must be at least {min_length} characters")
    return password


def validate_required(value: Any, field: str) -> Any:
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ValidationError(field, "This field is required")
    return value


def validate_range(value: int, lo: int, hi: int, field: str) -> int:
    if not lo <= value <= hi:
        raise ValidationError(field, f"Must be between {lo} and {hi}")
    return value
