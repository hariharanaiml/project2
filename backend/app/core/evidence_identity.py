"""Canonical identity for Skill Passport evidence records.

One canonical evidence event is identified by the tuple:
  (user_id, skill_id, evidence_source, verification_status, reference)

Canonicalization rules:
  - UUIDs use their lowercase canonical hyphenated string form.
  - evidence_source and verification_status use the exact validated values that
    ``record_skill_evidence`` stores (after its invariant normalization).
  - ``None`` (no reference supplied) and an empty string ``""`` are distinct
    canonical values and never collide.
  - References longer than the 500-character schema limit are rejected instead
    of being truncated, so distinct overlong references cannot collide.
  - Fields are serialized as a deterministic UTF-8 JSON array and hashed with
    SHA-256. JSON encoding keeps field boundaries unambiguous and encodes
    ``None`` as ``null`` versus ``""`` as an empty string.
"""

from __future__ import annotations

import hashlib
import json
from uuid import UUID

EVIDENCE_REFERENCE_MAX_LENGTH = 500
EVIDENCE_IDEMPOTENCY_KEY_LENGTH = 64


class EvidenceReferenceTooLong(ValueError):
    """Raised when an evidence reference exceeds the maximum stored length."""


def canonical_uuid(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, UUID):
        return str(value)
    try:
        return str(UUID(str(value)))
    except (TypeError, ValueError, AttributeError):
        return str(value)


def normalize_evidence_reference(value: object) -> str | None:
    """Validate and return the canonical reference, preserving ``None``.

    ``None`` stays ``None`` (not an empty string). Overlong values raise
    :class:`EvidenceReferenceTooLong` instead of being truncated.
    """
    if value is None:
        return None
    if not isinstance(value, str):
        value = str(value)
    if len(value) > EVIDENCE_REFERENCE_MAX_LENGTH:
        raise EvidenceReferenceTooLong(
            "evidence_reference must be at most "
            f"{EVIDENCE_REFERENCE_MAX_LENGTH} characters (got {len(value)})"
        )
    return value


def compute_evidence_idempotency_key(
    *,
    user_id: object,
    skill_id: object,
    evidence_source: object,
    verification_status: object,
    evidence_reference: object,
) -> str:
    reference = normalize_evidence_reference(evidence_reference)
    payload = [
        canonical_uuid(user_id),
        canonical_uuid(skill_id),
        str(evidence_source),
        str(verification_status),
        reference,
    ]
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def build_promoted_evidence_reference(
    *,
    base_reference: object,
    verified_by: str,
    target_id: object,
) -> str:
    """Build a deterministic reference for promoted evidence within the limit.

    The common short-reference format stays ``<base>|verified_by_<kind>:<id>``.
    If that would exceed the 500-character limit, the full base reference is
    represented by its SHA-256 digest instead of being truncated. This keeps
    distinct base references from collapsing into one promoted identity.
    """
    base = normalize_evidence_reference(base_reference)
    base_text = "" if base is None else base
    suffix = f"|verified_by_{verified_by}:{canonical_uuid(target_id)}"
    combined = f"{base_text}{suffix}"
    if len(combined) <= EVIDENCE_REFERENCE_MAX_LENGTH:
        return combined
    digest = hashlib.sha256(
        json.dumps(base, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    fallback = (
        f"verified_by_{verified_by}:{canonical_uuid(target_id)}"
        f"|evidence_ref_sha256:{digest}"
    )
    return fallback
