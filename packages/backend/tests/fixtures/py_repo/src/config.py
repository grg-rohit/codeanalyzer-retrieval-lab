"""Configuration loader for the fixture Python repo."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass
class AppConfig:
    debug: bool
    port: int
    db_url: str
    secret_key: str
    max_connections: int


def load_config() -> AppConfig:
    return AppConfig(
        debug=os.getenv("DEBUG", "false").lower() == "true",
        port=int(os.getenv("PORT", "8080")),
        db_url=os.getenv("DATABASE_URL", "sqlite:///app.db"),
        secret_key=os.getenv("SECRET_KEY", "dev-only"),
        max_connections=int(os.getenv("MAX_CONNECTIONS", "10")),
    )


APP_CONFIG = load_config()
