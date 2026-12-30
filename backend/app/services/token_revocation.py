"""Service-layer compatibility module for JWT revocation helpers."""

from app.core.token_revocation import (
    TokenRevocationError,
    is_access_token_revoked,
    is_token_revoked,
    prune_expired_revoked_tokens,
    revoke_access_token,
    revoke_token,
)

__all__ = [
    "TokenRevocationError",
    "is_access_token_revoked",
    "is_token_revoked",
    "prune_expired_revoked_tokens",
    "revoke_access_token",
    "revoke_token",
]
