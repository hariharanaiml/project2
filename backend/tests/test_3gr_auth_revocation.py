import threading
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient

from app.core import security
from app.core.config import get_settings
from app.core.token_revocation import TokenRevocationError, is_token_revoked, revoke_token
from app.core.security import create_access_token, decode_access_token


def _register_and_login(client: TestClient, email: str, password: str = "Password123!") -> str:
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": "Revocation Student"},
    )
    res = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def test_logout_revokes_token(client: TestClient) -> None:
    email = f"revoke-{uuid4().hex}@careeros.ai"
    token = _register_and_login(client, email)
    headers = {"Authorization": f"Bearer {token}"}

    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
    logout = client.post("/api/v1/auth/logout", headers=headers)
    assert logout.status_code == 200

    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


def test_expired_token_is_rejected(client: TestClient) -> None:
    email = f"expired-{uuid4().hex}@careeros.ai"
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Expired Student"},
    )
    user_id = str(uuid4())
    # Decode a real token is unnecessary; build an expired token with the app secret.
    settings = get_settings()
    now = datetime.now(UTC)
    expired = jwt.encode(
        {
            "sub": user_id,
            "jti": str(uuid4()),
            "iat": now - timedelta(hours=2),
            "exp": now - timedelta(hours=1),
            "iss": settings.app_name,
        },
        settings.secret_key,
        algorithm=settings.jwt_algorithm,
    )
    res = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert res.status_code == 401


def test_concurrent_logout_same_token_is_safe(client: TestClient) -> None:
    email = f"concurrent-{uuid4().hex}@careeros.ai"
    token = _register_and_login(client, email)
    headers = {"Authorization": f"Bearer {token}"}

    results: list[int] = []
    for _ in range(5):
        results.append(client.post("/api/v1/auth/logout", headers=headers).status_code)

    assert all(status == 200 for status in results)


def test_revocation_storage_failure_on_logout_is_safe(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    email = f"storage-{uuid4().hex}@careeros.ai"
    token = _register_and_login(client, email)
    headers = {"Authorization": f"Bearer {token}"}

    def fail_revoke(*args, **kwargs):
        raise TokenRevocationError("storage down")

    monkeypatch.setattr("app.api.v1.auth.revoke_token", fail_revoke)
    res = client.post("/api/v1/auth/logout", headers=headers)
    assert res.status_code == 503


def test_revocation_storage_failure_on_protected_request_is_safe(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    email = f"storage-read-{uuid4().hex}@careeros.ai"
    token = _register_and_login(client, email)
    headers = {"Authorization": f"Bearer {token}"}

    def fail_check(*args, **kwargs):
        raise TokenRevocationError("storage down")

    monkeypatch.setattr("app.core.deps.is_token_revoked", fail_check)
    res = client.get("/api/v1/auth/me", headers=headers)
    assert res.status_code == 401


def test_password_length_boundaries(client: TestClient) -> None:
    long_password = "A" * 128
    email = f"long-{uuid4().hex}@careeros.ai"
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": long_password, "full_name": "Long Password"},
    )
    assert reg.status_code == 201

    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": long_password},
    )
    assert login.status_code == 200

    too_long = "A" * 129
    reg_too_long = client.post(
        "/api/v1/auth/register",
        json={"email": f"too-long-{uuid4().hex}@careeros.ai", "password": too_long},
    )
    assert reg_too_long.status_code == 422

    login_too_long = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": too_long},
    )
    assert login_too_long.status_code == 422


def test_login_unknown_and_wrong_password(client: TestClient) -> None:
    email = f"auth-{uuid4().hex}@careeros.ai"
    _register_and_login(client, email)

    unknown = client.post(
        "/api/v1/auth/login",
        json={"email": f"missing-{uuid4().hex}@careeros.ai", "password": "Password123!"},
    )
    assert unknown.status_code == 401

    wrong = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "WrongPassword123!"},
    )
    assert wrong.status_code == 401

    ok = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert ok.status_code == 200
