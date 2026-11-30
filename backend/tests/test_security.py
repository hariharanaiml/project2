from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.config import get_settings
from app.core.security import create_access_token, decode_access_token, hash_password, verify_password


def test_password_hash_roundtrip() -> None:
    password = "correct-horse-battery"
    hashed = hash_password(password)
    assert hashed != password
    assert hashed.startswith("$argon2")
    assert verify_password(password, hashed) is True
    assert verify_password("wrong-password", hashed) is False


def test_password_verify_malformed_hash() -> None:
    assert verify_password("password123", "not-a-valid-argon2-hash") is False
    assert verify_password("password123", "") is False


def test_jwt_roundtrip() -> None:
    token = create_access_token(subject="user-123", extra_claims={"role": "candidate"})
    payload = decode_access_token(token)
    assert payload["sub"] == "user-123"
    assert payload["role"] == "candidate"
    assert payload["iss"] == "CareerOS AI"
    assert "exp" in payload
    assert "iat" in payload


def test_jwt_expired_token() -> None:
    settings = get_settings()
    past = datetime.now(UTC) - timedelta(minutes=10)
    expired_payload = {
        "sub": "user-expired",
        "iat": past - timedelta(minutes=60),
        "exp": past,
        "iss": settings.app_name,
    }
    expired_token = jwt.encode(expired_payload, settings.secret_key, algorithm=settings.jwt_algorithm)

    with pytest.raises(jwt.ExpiredSignatureError):
        decode_access_token(expired_token)


def test_jwt_invalid_signature() -> None:
    settings = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": "user-tampered",
        "iat": now,
        "exp": now + timedelta(minutes=60),
        "iss": settings.app_name,
    }
    wrong_key_token = jwt.encode(payload, "wrong-secret-key-that-does-not-match", algorithm=settings.jwt_algorithm)

    with pytest.raises(jwt.InvalidSignatureError):
        decode_access_token(wrong_key_token)


def test_jwt_malformed_token() -> None:
    with pytest.raises(jwt.DecodeError):
        decode_access_token("this.is.not.a.valid.jwt")

