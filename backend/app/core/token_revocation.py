"""Bounded JWT access-token revocation storage.

Revoked token IDs are stored only until their original expiry time. Expired rows
are pruned opportunistically so the table cannot grow indefinitely.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.revoked_token import RevokedAccessToken

MAX_JTI_LENGTH = 64


class TokenRevocationError(RuntimeError):
    """Raised when revocation storage cannot be read or written safely."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _coerce_expiry(value: Any) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value), tz=timezone.utc)
    raise TokenRevocationError("Token expiry is missing or invalid.")


def prune_expired_revoked_tokens(db: Session) -> int:
    """Delete expired revocation rows and return the number removed."""
    now = _utc_now()
    try:
        rows = list(
            db.scalars(
                select(RevokedAccessToken).where(RevokedAccessToken.expires_at <= now)
            ).all()
        )
        for row in rows:
            db.delete(row)
        if rows:
            db.commit()
        return len(rows)
    except Exception as exc:
        try:
            db.rollback()
        except Exception:
            pass
        raise TokenRevocationError("Revocation storage is unavailable.") from exc


def revoke_token(
    db: Session,
    *,
    jti: str | None,
    expires_at: Any = None,
    user_id: Any = None,
) -> None:
    """Record a token ID as revoked until its original expiry time."""
    if not jti:
        return
    jti = str(jti).strip()
    if not jti or len(jti) > MAX_JTI_LENGTH:
        raise TokenRevocationError("Token ID is missing or invalid.")

    expiry = _coerce_expiry(expires_at)
    now = _utc_now()
    if expiry <= now:
        # An expired token needs no revocation record.
        return

    try:
        prune_expired_revoked_tokens(db)
    except TokenRevocationError:
        # Pruning is best-effort; revocation itself still must be attempted.
        try:
            db.rollback()
        except Exception:
            pass

    try:
        db.add(
            RevokedAccessToken(
                jti=jti,
                user_id=user_id,
                expires_at=expiry,
            )
        )
        db.commit()
    except IntegrityError:
        # Already revoked, including concurrent logout of the same token.
        try:
            db.rollback()
        except Exception:
            pass
    except Exception as exc:
        try:
            db.rollback()
        except Exception:
            pass
        raise TokenRevocationError("Revocation storage is unavailable.") from exc


def is_token_revoked(db: Session, jti: str | None) -> bool:
    """Return True when a non-expired revocation record exists for jti."""
    if not jti:
        return False
    jti = str(jti).strip()
    if not jti or len(jti) > MAX_JTI_LENGTH:
        return False

    try:
        row = db.get(RevokedAccessToken, jti)
        if row is None:
            return False
        if row.expires_at <= _utc_now():
            db.delete(row)
            try:
                db.commit()
            except Exception:
                db.rollback()
            return False
        return True
    except Exception as exc:
        try:
            db.rollback()
        except Exception:
            pass
        raise TokenRevocationError("Revocation storage is unavailable.") from exc


# Compatibility aliases for callers and tests.
revoke_access_token = revoke_token
is_access_token_revoked = is_token_revoked
check_token_revoked = is_token_revoked
