"""Cryptographic helpers for credential encryption, key rotation, OAuth state signing, and tokens."""

import base64
import hashlib
import hmac
import json
import secrets
import time
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from app.core.config import get_settings


def _derive_fernet_key(raw_secret: str) -> bytes:
    """Derive a deterministic 32-byte URL-safe base64 Fernet key from arbitrary config secret."""
    digest = hashlib.sha256(f"careeros-fernet-v1:{raw_secret}".encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def _get_multi_fernet() -> MultiFernet:
    settings = get_settings()
    primary_secret = settings.encryption_key or settings.secret_key
    fernets = [Fernet(_derive_fernet_key(primary_secret))]
    if settings.encryption_previous_key:
        fernets.append(Fernet(_derive_fernet_key(settings.encryption_previous_key)))
    return MultiFernet(fernets)


def encrypt_secret(plaintext: str) -> str:
    """Encrypt a sensitive credential (e.g. GitHub OAuth token) with authenticated encryption."""
    if not plaintext:
        raise ValueError("Cannot encrypt empty secret")
    return _get_multi_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    """Decrypt a stored credential, supporting transparent decryption under rotated keys."""
    if not ciphertext:
        raise ValueError("Cannot decrypt empty ciphertext")
    try:
        return _get_multi_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Unable to decrypt stored credential") from exc


def rotate_encrypted_secret(ciphertext: str) -> str:
    """Re-encrypt ciphertext under the current primary key without revealing plaintext to callers."""
    try:
        return _get_multi_fernet().rotate(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Unable to rotate encrypted credential") from exc


def hash_share_token(raw_token: str) -> str:
    """Return deterministic SHA-256 hex digest for unguessable public portfolio share tokens."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_share_token() -> tuple[str, str, str]:
    """Return (raw_token, token_hash, short_preview) for share links."""
    raw = secrets.token_urlsafe(32)
    return raw, hash_share_token(raw), f"...{raw[-6:]}"


def sign_oauth_state(
    *,
    user_id: UUID,
    include_private_repos: bool,
    ttl_seconds: int = 600,
) -> str:
    """Create a short-lived HMAC-SHA256 signed OAuth CSRF state parameter."""
    settings = get_settings()
    payload = {
        "uid": str(user_id),
        "priv": bool(include_private_repos),
        "exp": int(time.time()) + ttl_seconds,
        "nonce": secrets.token_urlsafe(12),
    }
    body_b64 = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    ).decode("ascii")
    sig = hmac.new(
        settings.secret_key.encode("utf-8"),
        body_b64.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    return f"{body_b64}.{sig}"


def verify_oauth_state(state: str, *, expected_user_id: UUID) -> dict:
    """Verify HMAC signature, expiration, and binding to the authenticated student."""
    settings = get_settings()
    if "." not in state:
        raise ValueError("Malformed OAuth state parameter")
    body_b64, sig = state.split(".", 1)
    expected_sig = hmac.new(
        settings.secret_key.encode("utf-8"),
        body_b64.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        raise ValueError("Invalid OAuth state signature")

    try:
        payload = json.loads(base64.urlsafe_b64decode(body_b64.encode("ascii")).decode("utf-8"))
    except Exception as exc:
        raise ValueError("Corrupted OAuth state payload") from exc

    if payload.get("uid") != str(expected_user_id):
        raise ValueError("OAuth state does not belong to authenticated user")
    if int(payload.get("exp", 0)) < int(time.time()):
        raise ValueError("OAuth state expired")
    return payload
