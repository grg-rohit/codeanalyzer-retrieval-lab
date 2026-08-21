"""Rate limiting — slowapi, applied to every route via SlowAPIMiddleware.

Storage is in-memory per process. A Redis-backed store would let multiple
`cloud`/`hybrid` api replicas share one quota instead of each enforcing its
own independent limit, but that would make rate limiting — and therefore
every request, including auth — depend on Redis being reachable. Given
Phase 7 already chose to keep the auth control plane off Redis/Postgres for
exactly this reason (see auth/store.py), the same call applies here: a
per-replica limit that always works beats a shared one that adds a new
failure mode to every request.
"""

from __future__ import annotations

from functools import lru_cache

from slowapi import Limiter
from slowapi.util import get_remote_address


def build_limiter() -> Limiter:
    from codeanalyzer.config import get_settings

    settings = get_settings()
    return Limiter(
        key_func=get_remote_address,
        default_limits=[settings.rate_limit_default],
        storage_uri="memory://",
        # headers_enabled=False (default): slowapi's header injection requires
        # the endpoint to return a raw starlette.responses.Response, which
        # breaks every route here — they return Pydantic models / dicts and
        # let FastAPI serialize them. Rate limiting (429s) still works fully
        # without it; only the informational X-RateLimit-* response headers
        # are skipped.
    )


@lru_cache(maxsize=1)
def get_limiter() -> Limiter:
    """Process-wide Limiter singleton.

    Cached so route decorators elsewhere (e.g. api/auth.py's stricter
    per-route limits on /login and /register) share the exact same limiter
    instance — and therefore the same counters — as the one installed as
    SlowAPIMiddleware in main.py::create_app().
    """
    return build_limiter()


def reset_limiter() -> None:
    """Force a new Limiter (and fresh counters) on next use — used in tests."""
    get_limiter.cache_clear()
