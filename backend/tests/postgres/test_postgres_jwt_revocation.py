"""PostgreSQL independent-session verification for JWT revocation."""

from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.core.security import create_access_token, decode_access_token, hash_password
from app.core.token_revocation import (
    TokenRevocationError,
    is_token_revoked,
    prune_expired_revoked_tokens,
    revoke_token,
)
from app.main import app
from app.models.revoked_token import RevokedAccessToken
from app.models.user import User

pytestmark = pytest.mark.postgres


def _register_and_login(client: TestClient, email: str) -> str:
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Revocation Student"},
    )
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def test_pg_logout_revokes_presented_jwt(pg_client, pg_session_factory):
    email = f"pg-revoke-{uuid4().hex}@careeros.ai"
    token = _register_and_login(pg_client, email)
    headers = {"Authorization": f"Bearer {token}"}

    assert pg_client.get("/api/v1/auth/me", headers=headers).status_code == 200
    assert pg_client.post("/api/v1/auth/logout", headers=headers).status_code == 200
    assert pg_client.get("/api/v1/auth/me", headers=headers).status_code == 401

    payload = decode_access_token(token)
    with pg_session_factory() as db:
        row = db.get(RevokedAccessToken, payload["jti"])
        assert row is not None
        assert row.user_id == UUID(payload["sub"])
        assert row.expires_at > datetime.now(UTC)


def test_pg_second_request_session_rejects_revoked_jwt(pg_client, pg_session_factory):
    email = f"pg-second-{uuid4().hex}@careeros.ai"
    token = _register_and_login(pg_client, email)
    headers = {"Authorization": f"Bearer {token}"}

    assert pg_client.post("/api/v1/auth/logout", headers=headers).status_code == 200
    assert pg_client.get("/api/v1/auth/me", headers=headers).status_code == 401

    payload = decode_access_token(token)
    with pg_session_factory() as db:
        assert db.get(RevokedAccessToken, payload["jti"]) is not None


def test_pg_concurrent_revocation_same_jti_is_idempotent(pg_session_factory):
    with pg_session_factory() as setup_db:
        user = User(
            email=f"pg-concurrent-{uuid4().hex}@careeros.ai",
            hashed_password=hash_password("Password123!"),
            full_name="Concurrent Revocation Student",
            is_active=True,
            is_verified=False,
        )
        setup_db.add(user)
        setup_db.commit()
        setup_db.refresh(user)

    token = create_access_token(subject=user.id)
    payload = decode_access_token(token)

    errors = []
    barrier = threading.Barrier(5)

    def worker():
        barrier.wait()
        db = pg_session_factory()
        try:
            revoke_token(
                db,
                jti=payload["jti"],
                expires_at=payload["exp"],
                user_id=user.id,
            )
        except Exception as exc:
            errors.append(repr(exc))
        finally:
            db.close()

    threads = [threading.Thread(target=worker) for _ in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == [], errors
    with pg_session_factory() as db:
        assert db.get(RevokedAccessToken, payload["jti"]) is not None


def test_pg_repeated_logout_same_token_is_idempotent(pg_client):
    email = f"pg-repeated-{uuid4().hex}@careeros.ai"
    token = _register_and_login(pg_client, email)
    headers = {"Authorization": f"Bearer {token}"}

    statuses = [
        pg_client.post("/api/v1/auth/logout", headers=headers).status_code
        for _ in range(5)
    ]
    assert statuses == [200, 200, 200, 200, 200]


def test_pg_revocation_retained_until_expiry_and_pruned(pg_session_factory):
    future_jti = str(uuid4())
    future_expiry = datetime.now(UTC) + timedelta(hours=1)
    expired_jti = str(uuid4())
    expired_expiry = datetime.now(UTC) - timedelta(minutes=1)

    with pg_session_factory() as db:
        revoke_token(db, jti=future_jti, expires_at=future_expiry, user_id=None)
        assert db.get(RevokedAccessToken, future_jti) is not None

        db.add(RevokedAccessToken(jti=expired_jti, expires_at=expired_expiry))
        db.commit()

        pruned = prune_expired_revoked_tokens(db)
        assert pruned >= 1
        assert db.get(RevokedAccessToken, expired_jti) is None
        assert db.get(RevokedAccessToken, future_jti) is not None

        assert is_token_revoked(db, expired_jti) is False
        assert db.get(RevokedAccessToken, expired_jti) is None


def test_pg_protected_validation_fails_closed_on_database_error(pg_client, monkeypatch):
    email = f"pg-failclosed-{uuid4().hex}@careeros.ai"
    token = _register_and_login(pg_client, email)
    headers = {"Authorization": f"Bearer {token}"}

    def fail_is_revoked(*args, **kwargs):
        raise TokenRevocationError("revocation storage is unavailable")

    monkeypatch.setattr("app.core.deps.is_token_revoked", fail_is_revoked)
    assert pg_client.get("/api/v1/auth/me", headers=headers).status_code == 401


def test_pg_logout_database_failure_returns_503(pg_client, monkeypatch):
    email = f"pg-logout-failure-{uuid4().hex}@careeros.ai"
    token = _register_and_login(pg_client, email)
    headers = {"Authorization": f"Bearer {token}"}

    def fail_revoke(*args, **kwargs):
        raise TokenRevocationError("revocation storage is unavailable")

    monkeypatch.setattr("app.api.v1.auth.revoke_token", fail_revoke)
    assert pg_client.post("/api/v1/auth/logout", headers=headers).status_code == 503


def test_pg_distinct_jtis_do_not_interfere(pg_client):
    email = f"pg-distinct-{uuid4().hex}@careeros.ai"
    _register_and_login(pg_client, email)
    login_one = pg_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    login_two = pg_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login_one.status_code == 200
    assert login_two.status_code == 200
    token_one = login_one.json()["access_token"]
    token_two = login_two.json()["access_token"]
    assert token_one != token_two

    headers_one = {"Authorization": f"Bearer {token_one}"}
    headers_two = {"Authorization": f"Bearer {token_two}"}
    assert pg_client.get("/api/v1/auth/me", headers=headers_one).status_code == 200
    assert pg_client.get("/api/v1/auth/me", headers=headers_two).status_code == 200

    assert pg_client.post("/api/v1/auth/logout", headers=headers_one).status_code == 200
    assert pg_client.get("/api/v1/auth/me", headers=headers_one).status_code == 401
    assert pg_client.get("/api/v1/auth/me", headers=headers_two).status_code == 200


def test_pg_normal_authentication_continues(pg_client):
    email = f"pg-normal-{uuid4().hex}@careeros.ai"
    token = _register_and_login(pg_client, email)
    headers = {"Authorization": f"Bearer {token}"}

    assert pg_client.get("/api/v1/auth/me", headers=headers).status_code == 200
    assert pg_client.post("/api/v1/auth/logout").status_code == 200
    assert pg_client.get("/api/v1/auth/me", headers=headers).status_code == 200


def test_pg_tokens_without_jti_remain_compatible(pg_client, pg_session_factory):
    email = f"pg-oldtoken-{uuid4().hex}@careeros.ai"
    _register_and_login(pg_client, email)

    with pg_session_factory() as db:
        user = db.scalar(select(User).where(User.email == email))
        assert user is not None
        user_id = user.id

    settings = get_settings()
    now = datetime.now(UTC)
    old_token = jwt.encode(
        {
            "sub": str(user_id),
            "iat": now,
            "exp": now + timedelta(minutes=settings.access_token_expire_minutes),
            "iss": settings.app_name,
        },
        settings.secret_key,
        algorithm=settings.jwt_algorithm,
    )
    headers = {"Authorization": f"Bearer {old_token}"}

    assert pg_client.get("/api/v1/auth/me", headers=headers).status_code == 200
    assert pg_client.post("/api/v1/auth/logout", headers=headers).status_code == 200
    assert pg_client.get("/api/v1/auth/me", headers=headers).status_code == 200
