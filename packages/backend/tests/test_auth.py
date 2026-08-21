"""Tests for Phase 7 auth: JWT issuing/verification, password hashing,
device flow, tenant middleware, and the /auth + protected /api/v1 endpoints.
"""

from __future__ import annotations

import time

import pytest
from httpx import AsyncClient

from codeanalyzer.auth import device_flow
from codeanalyzer.auth.jwt import (
    TokenError,
    create_access_token,
    create_refresh_token,
    decode_token,
)
from codeanalyzer.auth.passwords import hash_password, verify_password


class TestPasswords:
    def test_hash_and_verify_roundtrip(self) -> None:
        hashed = hash_password("correct-horse-battery-staple")
        assert verify_password("correct-horse-battery-staple", hashed)

    def test_verify_rejects_wrong_password(self) -> None:
        hashed = hash_password("correct-horse-battery-staple")
        assert not verify_password("wrong-password", hashed)

    def test_hash_is_not_plaintext(self) -> None:
        hashed = hash_password("secret123")
        assert hashed != "secret123"


class TestJWT:
    def test_access_token_roundtrip(self) -> None:
        token = create_access_token(user_id="u1", tenant_id="t1", username="alice")
        payload = decode_token(token, expected_type="access")
        assert payload.sub == "u1"
        assert payload.tenant_id == "t1"
        assert payload.username == "alice"
        assert payload.type == "access"

    def test_refresh_token_roundtrip(self) -> None:
        token = create_refresh_token(user_id="u1", tenant_id="t1", username="alice")
        payload = decode_token(token, expected_type="refresh")
        assert payload.type == "refresh"

    def test_wrong_expected_type_raises(self) -> None:
        token = create_refresh_token(user_id="u1", tenant_id="t1", username="alice")
        with pytest.raises(TokenError):
            decode_token(token, expected_type="access")

    def test_garbage_token_raises(self) -> None:
        with pytest.raises(TokenError):
            decode_token("not-a-real-token")

    def test_tampered_token_raises(self) -> None:
        token = create_access_token(user_id="u1", tenant_id="t1", username="alice")
        with pytest.raises(TokenError):
            decode_token(token[:-2] + "xx")


class TestDeviceFlow:
    def test_create_device_code_has_distinct_codes(self) -> None:
        rec1 = device_flow.create_device_code()
        rec2 = device_flow.create_device_code()
        assert rec1.device_code != rec2.device_code
        assert rec1.user_code != rec2.user_code
        assert rec1.status == "pending"

    def test_poll_before_approval_is_pending(self) -> None:
        rec = device_flow.create_device_code()
        fetched = device_flow.get_device_code(rec.device_code)
        assert fetched is not None
        assert fetched.status == "pending"

    def test_approve_flips_status_and_records_identity(self) -> None:
        rec = device_flow.create_device_code()
        approved = device_flow.approve_user_code(
            rec.user_code, tenant_id="tenant-1", user_id="user-1", username="bob"
        )
        assert approved is True
        fetched = device_flow.get_device_code(rec.device_code)
        assert fetched is not None
        assert fetched.status == "approved"
        assert fetched.tenant_id == "tenant-1"
        assert fetched.user_id == "user-1"

    def test_approve_unknown_user_code_returns_false(self) -> None:
        assert device_flow.approve_user_code(
            "ZZZZ-ZZZZ", tenant_id="t", user_id="u", username="x"
        ) is False

    def test_expired_device_code_is_purged(self) -> None:
        rec = device_flow.create_device_code()
        rec.expires_at = time.time() - 1  # force expiry
        assert device_flow.get_device_code(rec.device_code) is None


@pytest.mark.asyncio
class TestAuthEndpointsLocalMode:
    """In local/auto RUNTIME_MODE, /api/v1 routes require no token at all."""

    async def test_repositories_accessible_without_token(self, client: AsyncClient) -> None:
        resp = await client.get("/api/v1/repositories")
        assert resp.status_code == 200

    async def test_status_accessible_without_token(self, client: AsyncClient) -> None:
        resp = await client.get("/api/v1/status")
        assert resp.status_code == 200


@pytest.mark.asyncio
class TestAuthEndpointsCloudMode:
    """In cloud/hybrid RUNTIME_MODE, /api/v1 routes require a valid Bearer token."""

    @pytest.fixture()
    def cloud_app(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setenv("RUNTIME_MODE", "cloud")
        from codeanalyzer.config import get_settings

        get_settings.cache_clear()  # type: ignore[attr-defined]
        from codeanalyzer.middleware.rate_limit import reset_limiter

        reset_limiter()  # process-wide singleton — see conftest.py::app for why
        from codeanalyzer.main import create_app

        app = create_app()
        yield app
        get_settings.cache_clear()  # type: ignore[attr-defined]

    @pytest.fixture()
    async def cloud_client(self, cloud_app):
        from httpx import ASGITransport

        async with AsyncClient(
            transport=ASGITransport(app=cloud_app), base_url="http://test"
        ) as ac:
            yield ac

    async def test_unauthenticated_request_returns_401(self, cloud_client: AsyncClient) -> None:
        resp = await cloud_client.get("/api/v1/repositories")
        assert resp.status_code == 401

    async def test_invalid_token_returns_401(self, cloud_client: AsyncClient) -> None:
        resp = await cloud_client.get(
            "/api/v1/repositories", headers={"Authorization": "Bearer not-a-real-token"}
        )
        assert resp.status_code == 401

    async def test_health_and_auth_routes_do_not_require_token(
        self, cloud_client: AsyncClient
    ) -> None:
        import tempfile

        from codeanalyzer.db.session import reset_engine

        resp = await cloud_client.get("/health")
        assert resp.status_code == 200

        tmp_db = tempfile.mktemp(suffix=".db")
        reset_engine(tmp_db)
        try:
            resp = await cloud_client.post(
                "/auth/register",
                json={"tenant_name": "acme", "username": "alice", "password": "hunter22"},
            )
            assert resp.status_code == 200
        finally:
            reset_engine()

    async def test_register_then_access_with_token(
        self, cloud_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import tempfile
        from unittest.mock import AsyncMock, patch

        from codeanalyzer.db.session import reset_engine

        tmp_db = tempfile.mktemp(suffix=".db")
        reset_engine(tmp_db)
        try:
            resp = await cloud_client.post(
                "/auth/register",
                json={"tenant_name": "acme2", "username": "bob", "password": "hunter22"},
            )
            assert resp.status_code == 200
            token = resp.json()["access_token"]

            # RUNTIME_MODE=cloud routes /api/v1/repositories to PostgresMetadataStore;
            # no live PostgreSQL is available in this test environment, so the store
            # methods are mocked here — this test only verifies that a valid token
            # passes the auth gate and reaches the handler (not Postgres connectivity,
            # which would be an @pytest.mark.integration concern).
            with (
                patch(
                    "codeanalyzer.metadata.postgres_store.PostgresMetadataStore.initialize",
                    new_callable=AsyncMock,
                ),
                patch(
                    "codeanalyzer.metadata.postgres_store.PostgresMetadataStore.list_entities",
                    new_callable=AsyncMock,
                    return_value=[],
                ),
            ):
                resp2 = await cloud_client.get(
                    "/api/v1/repositories", headers={"Authorization": f"Bearer {token}"}
                )
            assert resp2.status_code == 200
        finally:
            reset_engine()

    async def test_login_wrong_password_returns_401(self, cloud_client: AsyncClient) -> None:
        import tempfile

        from codeanalyzer.db.session import reset_engine

        tmp_db = tempfile.mktemp(suffix=".db")
        reset_engine(tmp_db)
        try:
            await cloud_client.post(
                "/auth/register",
                json={"tenant_name": "acme3", "username": "carol", "password": "correct-pw"},
            )
            resp = await cloud_client.post(
                "/auth/login",
                json={"tenant_name": "acme3", "username": "carol", "password": "wrong-pw"},
            )
            assert resp.status_code == 401
        finally:
            reset_engine()

    async def test_device_flow_end_to_end(self, cloud_client: AsyncClient) -> None:
        import tempfile

        from codeanalyzer.db.session import reset_engine

        tmp_db = tempfile.mktemp(suffix=".db")
        reset_engine(tmp_db)
        try:
            await cloud_client.post(
                "/auth/register",
                json={"tenant_name": "acme4", "username": "dave", "password": "hunter22"},
            )

            code_resp = await cloud_client.post("/auth/device/code")
            assert code_resp.status_code == 200
            device = code_resp.json()

            # Poll before approval -> pending
            pending = await cloud_client.post(
                "/auth/device/token", json={"device_code": device["device_code"]}
            )
            assert pending.status_code == 400
            assert pending.json()["detail"] == "authorization_pending"

            verify_resp = await cloud_client.post(
                "/auth/device/verify",
                json={
                    "user_code": device["user_code"],
                    "tenant_name": "acme4",
                    "username": "dave",
                    "password": "hunter22",
                },
            )
            assert verify_resp.status_code == 200

            token_resp = await cloud_client.post(
                "/auth/device/token", json={"device_code": device["device_code"]}
            )
            assert token_resp.status_code == 200
            assert "access_token" in token_resp.json()
        finally:
            reset_engine()

    async def test_refresh_token_flow(self, cloud_client: AsyncClient) -> None:
        import tempfile

        from codeanalyzer.db.session import reset_engine

        tmp_db = tempfile.mktemp(suffix=".db")
        reset_engine(tmp_db)
        try:
            resp = await cloud_client.post(
                "/auth/register",
                json={"tenant_name": "acme5", "username": "erin", "password": "hunter22"},
            )
            refresh_token = resp.json()["refresh_token"]

            refreshed = await cloud_client.post(
                "/auth/token/refresh", json={"refresh_token": refresh_token}
            )
            assert refreshed.status_code == 200
            assert "access_token" in refreshed.json()

            # A refresh token must not work as an access token on protected routes
            bad = await cloud_client.get(
                "/api/v1/repositories", headers={"Authorization": f"Bearer {refresh_token}"}
            )
            assert bad.status_code == 401
        finally:
            reset_engine()
