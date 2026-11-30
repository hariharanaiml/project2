from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import create_access_token, hash_password
from app.models.user import User


def test_register_user_success(client: TestClient) -> None:
    payload = {
        "email": "student@careeros.ai",
        "password": "super-secure-password",
        "full_name": "Test Student",
    }
    response = client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 201

    data = response.json()
    assert data["email"] == "student@careeros.ai"
    assert data["full_name"] == "Test Student"
    assert data["is_active"] is True
    assert "id" in data
    assert "created_at" in data
    # Ensure raw or hashed password is never returned
    assert "password" not in data
    assert "hashed_password" not in data


def test_register_duplicate_email_fails(client: TestClient) -> None:
    payload = {
        "email": "duplicate@careeros.ai",
        "password": "secure-password-123",
        "full_name": "Duplicate User",
    }
    first_res = client.post("/api/v1/auth/register", json=payload)
    assert first_res.status_code == 201

    # Attempting to register again with same email
    dup_res = client.post("/api/v1/auth/register", json=payload)
    assert dup_res.status_code == 409
    assert dup_res.json()["detail"] == "Email already registered"

    # Attempting to register with case variations (e.g. UPPERCASE)
    upper_payload = {
        "email": "DUPLICATE@careeros.ai",
        "password": "secure-password-456",
    }
    case_res = client.post("/api/v1/auth/register", json=upper_payload)
    assert case_res.status_code == 409
    assert case_res.json()["detail"] == "Email already registered"


def test_register_validation_errors(client: TestClient) -> None:
    # Invalid email
    bad_email = client.post(
        "/api/v1/auth/register",
        json={"email": "not-an-email", "password": "validpassword123"},
    )
    assert bad_email.status_code == 422

    # Password too short (< 8 chars)
    short_pw = client.post(
        "/api/v1/auth/register",
        json={"email": "short@careeros.ai", "password": "short"},
    )
    assert short_pw.status_code == 422


def test_login_success(client: TestClient) -> None:
    # Register first
    client.post(
        "/api/v1/auth/register",
        json={"email": "login@careeros.ai", "password": "correct-password"},
    )

    # Login
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "login@careeros.ai", "password": "correct-password"},
    )
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"
    assert len(data["access_token"]) > 20


def test_login_invalid_password(client: TestClient) -> None:
    client.post(
        "/api/v1/auth/register",
        json={"email": "wrongpw@careeros.ai", "password": "correct-password"},
    )

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "wrongpw@careeros.ai", "password": "wrong-password"},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid credentials"


def test_login_nonexistent_email(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "nonexistent@careeros.ai", "password": "any-password"},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid credentials"


def test_login_inactive_user(client: TestClient, db_session: Session) -> None:
    # Create an inactive user directly in DB
    user = User(
        email="inactive@careeros.ai",
        hashed_password=hash_password("password123"),
        full_name="Inactive User",
        is_active=False,
    )
    db_session.add(user)
    db_session.commit()

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "inactive@careeros.ai", "password": "password123"},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "Account is inactive"


def test_me_endpoint_success(client: TestClient) -> None:
    # Register and login
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "me@careeros.ai",
            "password": "password12345",
            "full_name": "Authenticated User",
        },
    )
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": "me@careeros.ai", "password": "password12345"},
    )
    token = login_res.json()["access_token"]

    # Call /me with Bearer token
    me_res = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_res.status_code == 200
    data = me_res.json()
    assert data["email"] == "me@careeros.ai"
    assert data["full_name"] == "Authenticated User"
    assert data["is_active"] is True


def test_me_endpoint_unauthenticated(client: TestClient) -> None:
    # No auth header
    res = client.get("/api/v1/auth/me")
    assert res.status_code == 401
    assert res.json()["detail"] == "Not authenticated"

    # Invalid scheme
    res_scheme = client.get("/api/v1/auth/me", headers={"Authorization": "Basic 12345"})
    assert res_scheme.status_code == 401
    assert res_scheme.json()["detail"] == "Not authenticated"


def test_me_endpoint_invalid_token(client: TestClient) -> None:
    res = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer invalid.token.payload"})
    assert res.status_code == 401
    assert res.json()["detail"] == "Invalid token"


def test_me_endpoint_expired_token(client: TestClient) -> None:
    settings = get_settings()
    past = datetime.now(UTC) - timedelta(minutes=10)
    expired_payload = {
        "sub": str(uuid4()),
        "iat": past - timedelta(minutes=60),
        "exp": past,
        "iss": settings.app_name,
    }
    token = jwt.encode(expired_payload, settings.secret_key, algorithm=settings.jwt_algorithm)

    res = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 401
    assert res.json()["detail"] == "Invalid token"


def test_me_endpoint_user_not_found(client: TestClient) -> None:
    # Token with valid format and signature but non-existent user UUID
    random_user_id = uuid4()
    token = create_access_token(subject=random_user_id)

    res = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 401
    assert res.json()["detail"] == "User not found"


def test_me_endpoint_user_deactivated(client: TestClient, db_session: Session) -> None:
    # User was active when token was issued, then deactivated
    user = User(
        email="deactivated@careeros.ai",
        hashed_password=hash_password("password123"),
        is_active=True,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    token = create_access_token(subject=user.id)

    # Deactivate user
    user.is_active = False
    db_session.commit()

    res = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 401
    assert res.json()["detail"] == "User not found"
