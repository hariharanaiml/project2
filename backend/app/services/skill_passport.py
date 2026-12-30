"""Evidence-Based Skill Passport Service.

Manages the auditable SkillEvidenceRecord ledger and integrates verified project
and assessment evidence into StudentSkill snapshots while strictly isolating
unverified candidate (GitHub-derived) and self-reported evidence.

Rules:
  - Missing evidence is NEVER converted into zero proficiency.
  - GitHub-derived evidence is stored with `verification_status="candidate"` and
    `evidence_source="github_candidate"` and NEVER automatically marks StudentSkill verified.
  - Project-verified proficiency never overwrites a higher assessment-verified proficiency.
  - Meaningful verified evidence changes emit lightweight RoadmapEvent hooks for Phase 5
    adaptation without regenerating entire roadmaps.
"""

from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
import logging
from threading import Lock, RLock
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import case, distinct, func, select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.evidence_identity import (
    build_promoted_evidence_reference,
    compute_evidence_idempotency_key,
    normalize_evidence_reference,
)
from app.models.assessment import AssessmentAnswer, AssessmentAttempt, AssessmentQuestion
from app.models.career import Skill
from app.models.project import SkillEvidenceRecord, StudentProject
from app.models.roadmap import Roadmap, RoadmapEvent
from app.models.student_skill import StudentSkill
from app.schemas.project import (
    EvidenceRejectRequest,
    EvidenceVerifyRequest,
    SkillEvidenceHistoryResponse,
    SkillEvidenceRecordPublic,
    SkillPassportSummary,
)

logger = logging.getLogger("careeros.skill_passport")

ALLOWED_EVIDENCE_SOURCES = {
    "self_reported",
    "assessment_verified",
    "project_verified",
    "github_candidate",
    "unverified",
}

ALLOWED_VERIFICATION_STATUSES = {
    "self_reported",
    "verified",
    "candidate",
    "unverified",
}

SKILL_EVIDENCE_LOCK_TIMEOUT_MS = 5000
SKILL_EVIDENCE_BUSY_DETAIL = "Skill evidence is busy. Retry the request."

_LOCAL_SKILL_LOCKS_GUARD = Lock()
_LOCAL_SKILL_LOCKS: dict[str, tuple[RLock, int]] = {}


def _pg_sqlstate(exc: OperationalError) -> str | None:
    orig = getattr(exc, "orig", None)
    return getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)


@contextmanager
def skill_evidence_lock(
    db: Session,
    *,
    user_id: UUID,
    skill_id: UUID,
    timeout_ms: int | None = None,
):
    """Serialize evidence and StudentSkill writes for one (user, skill) pair.

    On PostgreSQL this takes a transaction-scoped advisory lock keyed by user and
    skill, so separate workers cannot pass check-then-insert idempotency checks at
    the same time. The lock is released on commit or rollback. Different users or
    different skills use different keys and do not block each other.

    SQLite (isolated tests) uses an in-process reentrant lock with the same scope.
    """
    bind = db.get_bind()
    dialect_name = getattr(getattr(bind, "dialect", None), "name", "")
    key = f"skill_evidence:{user_id}:{skill_id}"
    if dialect_name == "postgresql":
        effective_timeout_ms = (
            SKILL_EVIDENCE_LOCK_TIMEOUT_MS if timeout_ms is None else timeout_ms
        )
        previous_timeout = db.execute(text("SELECT current_setting('lock_timeout')")).scalar_one()
        db.execute(
            text("SELECT set_config('lock_timeout', :timeout, true)"),
            {"timeout": f"{int(effective_timeout_ms)}ms"},
        )
        try:
            db.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:lock_key, 0))"),
                {"lock_key": key},
            )
        except OperationalError as exc:
            db.rollback()
            if _pg_sqlstate(exc) in ("55P03", "57014") or "lock timeout" in str(exc).lower():
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=SKILL_EVIDENCE_BUSY_DETAIL,
                ) from exc
            raise
        db.execute(
            text("SELECT set_config('lock_timeout', :previous, true)"),
            {"previous": str(previous_timeout)},
        )
        yield
        return

    with _LOCAL_SKILL_LOCKS_GUARD:
        entry = _LOCAL_SKILL_LOCKS.get(key)
        lock_obj = entry[0] if entry is not None else RLock()
        refs = (entry[1] if entry is not None else 0) + 1
        _LOCAL_SKILL_LOCKS[key] = (lock_obj, refs)
    lock_obj.acquire()
    try:
        yield
    finally:
        lock_obj.release()
        with _LOCAL_SKILL_LOCKS_GUARD:
            current = _LOCAL_SKILL_LOCKS.get(key)
            if current is not None:
                if current[1] <= 1:
                    _LOCAL_SKILL_LOCKS.pop(key, None)
                else:
                    _LOCAL_SKILL_LOCKS[key] = (current[0], current[1] - 1)


def lock_student_skill(
    db: Session,
    *,
    user_id: UUID,
    skill_id: UUID,
) -> StudentSkill | None:
    """Load the StudentSkill snapshot fresh, under a row lock on PostgreSQL."""
    stmt = (
        select(StudentSkill)
        .where(StudentSkill.user_id == user_id, StudentSkill.skill_id == skill_id)
        .execution_options(populate_existing=True)
    )
    if db.bind is not None and db.bind.dialect.name != "sqlite":
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def is_student_skill_unique_conflict(exc: IntegrityError) -> bool:
    """Return True only for the one-row-per-(user, skill) unique constraint."""
    orig = getattr(exc, "orig", None)
    diag = getattr(orig, "diag", None)
    if getattr(diag, "constraint_name", None) == "uq_student_skills_user_skill":
        return True
    message = str(orig or exc).lower()
    return (
        "unique" in message
        and "student_skills.user_id" in message
        and "student_skills.skill_id" in message
    )


def is_evidence_idempotency_unique_conflict(exc: IntegrityError) -> bool:
    """Return True only for the canonical skill-evidence uniqueness constraint."""
    orig = getattr(exc, "orig", None)
    diag = getattr(orig, "diag", None)
    if getattr(diag, "constraint_name", None) == "uq_skill_evidence_user_skill_idem":
        return True
    message = str(orig or exc).lower()
    return (
        "unique" in message
        and "skill_evidence_records" in message
        and "evidence_idempotency_key" in message
    )


def insert_or_get_student_skill(
    db: Session,
    *,
    user_id: UUID,
    skill_id: UUID,
    defaults: dict,
) -> tuple[StudentSkill, bool]:
    """Insert a StudentSkill row, or return the locked existing row on a unique conflict.

    Unrelated IntegrityErrors are re-raised.
    """
    savepoint = db.begin_nested()
    try:
        row = StudentSkill(user_id=user_id, skill_id=skill_id, **defaults)
        db.add(row)
        db.flush()
        savepoint.commit()
        return row, True
    except IntegrityError as exc:
        savepoint.rollback()
        if not is_student_skill_unique_conflict(exc):
            raise
        existing = lock_student_skill(db, user_id=user_id, skill_id=skill_id)
        if existing is None:
            raise
        return existing, False


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def sync_student_skill_from_attempt_evidence(
    db: Session,
    *,
    user_id: UUID,
    skill_id: UUID,
    attempt_prof: float,
    attempt_timestamp: datetime | None,
    accuracy_pct: float | None,
) -> bool:
    """Create or update a StudentSkill snapshot from promoted assessment evidence.

    The caller must hold ``skill_evidence_lock`` for (user_id, skill_id).
    Returns True only when the snapshot row was created or actually changed.
    """
    attempt_ts = _as_utc(attempt_timestamp) or datetime.now(timezone.utc)
    existing = lock_student_skill(db, user_id=user_id, skill_id=skill_id)
    if existing is None:
        existing, created = insert_or_get_student_skill(
            db,
            user_id=user_id,
            skill_id=skill_id,
            defaults={
                "proficiency_level": attempt_prof,
                "evidence_source": "assessment",
                "is_verified": True,
                "assessment_score_pct": accuracy_pct,
                "last_assessed_at": attempt_ts,
            },
        )
        if created:
            return True

    existing_ts = _as_utc(existing.last_assessed_at)
    # Stale assessment evidence never overwrites a newer verified snapshot.
    if existing.is_verified and existing_ts is not None and existing_ts > attempt_ts:
        return False

    # Preserve higher verified proficiency while accepting newer evidence metadata.
    if existing.is_verified and existing.proficiency_level is not None:
        new_prof = max(float(existing.proficiency_level), float(attempt_prof))
    else:
        new_prof = float(attempt_prof)
    new_prof = round(min(5.0, max(1.0, new_prof)), 2)

    # Replay/identical event: do not rewrite the existing snapshot.
    if (
        existing.is_verified
        and existing_ts is not None
        and existing_ts == attempt_ts
        and existing.proficiency_level == new_prof
        and existing.assessment_score_pct == accuracy_pct
        and existing.evidence_source in ("assessment", "mixed")
    ):
        return False

    existing.proficiency_level = new_prof
    existing.is_verified = True
    existing.evidence_source = (
        "mixed" if existing.evidence_source in ("project", "self_reported") else "assessment"
    )
    existing.assessment_score_pct = accuracy_pct
    existing.last_assessed_at = attempt_ts
    return True


def project_has_verified_completion_evidence(project: StudentProject) -> bool:
    """Return True only when the project has verified completion evidence."""
    return any(
        submission.submission_type == "completion"
        and submission.verification_status == "verified"
        for submission in (project.evidence_submissions or [])
    )


def _proficiency_label(level: float | None) -> str:
    if level is None:
        return "Unknown"
    if level < 1.5:
        return "Beginner"
    if level < 2.5:
        return "Basic"
    if level < 3.5:
        return "Intermediate"
    if level < 4.5:
        return "Advanced"
    return "Expert"


def record_skill_evidence(
    db: Session,
    *,
    user_id: UUID,
    skill_id: UUID,
    evidence_source: str,
    verification_status: str,
    proficiency_level: float | None,
    confidence: float,
    evidence_reference: str | None,
    related_assessment_attempt_id: UUID | None = None,
    related_project_id: UUID | None = None,
    notes: str | None = None,
) -> SkillEvidenceRecord:
    """Append an auditable evidence entry to the student's Skill Passport."""
    if evidence_source not in ALLOWED_EVIDENCE_SOURCES:
        raise ValueError(f"Unsupported evidence_source: {evidence_source}")
    if verification_status not in ALLOWED_VERIFICATION_STATUSES:
        raise ValueError(f"Unsupported verification_status: {verification_status}")

    # Enforce strict invariant: GitHub candidate & unverified records are never marked verified
    if evidence_source == "github_candidate":
        verification_status = "candidate"
        proficiency_level = None
        confidence = min(confidence, 0.45)
    elif evidence_source in ("self_reported", "unverified"):
        if verification_status == "verified":
            verification_status = evidence_source

    clamped_prof = (
        round(min(5.0, max(1.0, float(proficiency_level))), 2)
        if proficiency_level is not None
        else None
    )
    clamped_conf = round(min(1.0, max(0.0, float(confidence))), 2)
    ref = normalize_evidence_reference(evidence_reference)
    idempotency_key = compute_evidence_idempotency_key(
        user_id=user_id,
        skill_id=skill_id,
        evidence_source=evidence_source,
        verification_status=verification_status,
        evidence_reference=ref,
    )

    with skill_evidence_lock(db, user_id=user_id, skill_id=skill_id):
        # Idempotency per canonical source event. The advisory lock serializes writers;
        # the database unique constraint is the independent final invariant.
        existing = db.scalar(
            select(SkillEvidenceRecord)
            .where(
                SkillEvidenceRecord.user_id == user_id,
                SkillEvidenceRecord.skill_id == skill_id,
                SkillEvidenceRecord.evidence_idempotency_key == idempotency_key,
            )
            .execution_options(populate_existing=True)
        )
        if existing is not None:
            return existing

        savepoint = db.begin_nested()
        try:
            rec = SkillEvidenceRecord(
                user_id=user_id,
                skill_id=skill_id,
                evidence_source=evidence_source,
                verification_status=verification_status,
                proficiency_level=clamped_prof,
                confidence=clamped_conf,
                related_assessment_attempt_id=related_assessment_attempt_id,
                related_project_id=related_project_id,
                evidence_reference=ref,
                evidence_idempotency_key=idempotency_key,
                notes=notes,
            )
            db.add(rec)
            db.flush()
            savepoint.commit()
            return rec
        except IntegrityError as exc:
            savepoint.rollback()
            if not is_evidence_idempotency_unique_conflict(exc):
                raise
            existing = db.scalar(
                select(SkillEvidenceRecord)
                .where(
                    SkillEvidenceRecord.user_id == user_id,
                    SkillEvidenceRecord.skill_id == skill_id,
                    SkillEvidenceRecord.evidence_idempotency_key == idempotency_key,
                )
                .execution_options(populate_existing=True)
            )
            if existing is None:
                raise
            return existing


def record_github_candidate_evidence(
    db: Session,
    *,
    user_id: UUID,
    skill_ids: list[UUID],
    repo_full_name: str,
    related_project_id: UUID | None = None,
    confidence: float = 0.35,
    signals_summary: str = "",
) -> list[SkillEvidenceRecord]:
    """Record unverified GitHub-derived candidate evidence without promoting StudentSkill."""
    evidence_ref = f"github:{repo_full_name}"
    default_notes = (
        signals_summary
        or "Candidate skill signal detected from read-only repository analysis (requires assessment or project verification)."
    )
    records: list[SkillEvidenceRecord] = []
    seen: set[UUID] = set()
    with ExitStack() as stack:
        for skill_id in sorted(set(skill_ids), key=str):
            stack.enter_context(
                skill_evidence_lock(db, user_id=user_id, skill_id=skill_id)
            )
        for skill_id in skill_ids:
            if skill_id in seen:
                continue
            seen.add(skill_id)
            existing_candidate = db.scalar(
                select(SkillEvidenceRecord)
                .where(
                    SkillEvidenceRecord.user_id == user_id,
                    SkillEvidenceRecord.skill_id == skill_id,
                    SkillEvidenceRecord.evidence_source == "github_candidate",
                    SkillEvidenceRecord.verification_status == "candidate",
                    SkillEvidenceRecord.evidence_reference == evidence_ref,
                )
                .execution_options(populate_existing=True)
            )
            if existing_candidate is not None:
                existing_candidate.confidence = round(min(max(existing_candidate.confidence, confidence), 0.45), 2)
                if related_project_id is not None and existing_candidate.related_project_id is None:
                    existing_candidate.related_project_id = related_project_id
                if signals_summary:
                    existing_candidate.notes = signals_summary
                db.flush()
                records.append(existing_candidate)
                continue

            rec = record_skill_evidence(
                db,
                user_id=user_id,
                skill_id=skill_id,
                evidence_source="github_candidate",
                verification_status="candidate",
                proficiency_level=None,
                confidence=min(confidence, 0.45),
                related_project_id=related_project_id,
                evidence_reference=evidence_ref,
                notes=default_notes,
            )
            records.append(rec)
    return records


def record_project_verified_evidence(
    db: Session,
    *,
    user_id: UUID,
    skill_ids: list[UUID],
    project_id: UUID,
    project_title: str,
    project_difficulty: int,
    evidence_reference: str,
) -> tuple[list[SkillEvidenceRecord], list[UUID]]:
    """Persist verified project evidence and conservatively update StudentSkill snapshots.

    Returns (created_evidence_records, meaningful_changed_skill_ids).
    """
    # Conservative project proficiency cap based on difficulty (2.5 to 3.5)
    project_prof = round(min(3.5, max(2.2, 1.5 + project_difficulty * 0.5)), 2)
    created_records: list[SkillEvidenceRecord] = []
    meaningful_skill_ids: list[UUID] = []
    now = datetime.now(timezone.utc)

    with ExitStack() as stack:
        for skill_id in sorted(set(skill_ids), key=str):
            stack.enter_context(
                skill_evidence_lock(db, user_id=user_id, skill_id=skill_id)
            )
        for skill_id in dict.fromkeys(skill_ids):
            rec = record_skill_evidence(
                db,
                user_id=user_id,
                skill_id=skill_id,
                evidence_source="project_verified",
                verification_status="verified",
                proficiency_level=project_prof,
                confidence=0.78,
                related_project_id=project_id,
                evidence_reference=evidence_reference,
                notes=f"Verified project evidence from completed project '{project_title}'.",
            )
            created_records.append(rec)

            existing = lock_student_skill(db, user_id=user_id, skill_id=skill_id)
            if existing is None:
                existing, created = insert_or_get_student_skill(
                    db,
                    user_id=user_id,
                    skill_id=skill_id,
                    defaults={
                        "proficiency_level": project_prof,
                        "evidence_source": "project",
                        "is_verified": True,
                        "assessment_score_pct": None,
                        "last_assessed_at": now,
                    },
                )
                if created:
                    meaningful_skill_ids.append(skill_id)
                    continue

            # Never downgrade an existing higher verified assessment score
            if not existing.is_verified or (existing.proficiency_level or 0.0) < project_prof:
                existing.proficiency_level = project_prof
                existing.is_verified = True
                existing.evidence_source = (
                    "mixed" if existing.evidence_source in ("assessment", "mixed", "self_reported") else "project"
                )
                existing.last_assessed_at = existing.last_assessed_at or now
                meaningful_skill_ids.append(skill_id)
            elif existing.evidence_source == "assessment":
                existing.evidence_source = "mixed"

    db.flush()
    return created_records, meaningful_skill_ids


def emit_meaningful_evidence_signal(
    db: Session,
    *,
    user_id: UUID,
    skill_ids: list[UUID],
    trigger_source: str,
    reference_id: str,
) -> int:
    """Notify active roadmaps of meaningful verified evidence changes without regenerating them.

    Provides the clean integration point for Phase 5 self-adaptive roadmap logic.
    """
    if not skill_ids:
        return 0

    active_roadmaps = list(
        db.scalars(
            select(Roadmap).where(
                Roadmap.user_id == user_id,
                Roadmap.status == "active",
            )
        ).all()
    )
    for rm in active_roadmaps:
        db.add(
            RoadmapEvent(
                roadmap_id=rm.id,
                event_type="meaningful_evidence_recorded",
                event_metadata={
                    "trigger_source": trigger_source,
                    "reference_id": reference_id,
                    "skill_ids": [str(sid) for sid in skill_ids],
                },
            )
        )
    if active_roadmaps:
        logger.info(
            "Emitted meaningful_evidence_recorded signal user_id=%s roadmaps=%d source=%s",
            user_id,
            len(active_roadmaps),
            trigger_source,
        )
    return len(active_roadmaps)


def get_student_skill_passport(
    db: Session,
    user_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> SkillPassportSummary:
    """Return the student's auditable Skill Passport summary and bounded evidence page."""
    counts = db.execute(
        select(
            func.count(SkillEvidenceRecord.id),
            func.count(
                distinct(
                    case(
                        (SkillEvidenceRecord.verification_status == "verified", SkillEvidenceRecord.skill_id),
                        else_=None,
                    )
                )
            ),
            func.coalesce(
                func.sum(case((SkillEvidenceRecord.verification_status == "candidate", 1), else_=0)),
                0,
            ),
            func.coalesce(
                func.sum(case((SkillEvidenceRecord.verification_status == "self_reported", 1), else_=0)),
                0,
            ),
        ).where(SkillEvidenceRecord.user_id == user_id)
    ).one()
    total_records, verified_skills_count, candidate_records, self_reported_records = counts

    paged = list(
        db.scalars(
            select(SkillEvidenceRecord)
            .where(SkillEvidenceRecord.user_id == user_id)
            .options(joinedload(SkillEvidenceRecord.skill))
            .order_by(SkillEvidenceRecord.created_at.desc(), SkillEvidenceRecord.id.desc())
            .offset(offset)
            .limit(limit)
        ).all()
    )
    items = [
        SkillEvidenceRecordPublic(
            id=r.id,
            user_id=r.user_id,
            skill_id=r.skill_id,
            skill_slug=r.skill.slug if r.skill else "",
            skill_name=r.skill.name if r.skill else "Unknown Skill",
            skill_category=r.skill.category if r.skill else "General",
            evidence_source=r.evidence_source,
            verification_status=r.verification_status,
            proficiency_level=r.proficiency_level,
            proficiency_label=_proficiency_label(r.proficiency_level),
            confidence=r.confidence,
            related_assessment_attempt_id=r.related_assessment_attempt_id,
            related_project_id=r.related_project_id,
            evidence_reference=r.evidence_reference,
            notes=r.notes,
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in paged
    ]

    return SkillPassportSummary(
        total_records=int(total_records or 0),
        verified_skills_count=int(verified_skills_count or 0),
        candidate_evidence_count=int(candidate_records or 0),
        self_reported_count=int(self_reported_records or 0),
        records=items,
    )


def _to_evidence_public(r: SkillEvidenceRecord) -> SkillEvidenceRecordPublic:
    return SkillEvidenceRecordPublic(
        id=r.id,
        user_id=r.user_id,
        skill_id=r.skill_id,
        skill_slug=r.skill.slug if r.skill else "",
        skill_name=r.skill.name if r.skill else "Unknown Skill",
        skill_category=r.skill.category if r.skill else "General",
        evidence_source=r.evidence_source,
        verification_status=r.verification_status,
        proficiency_level=r.proficiency_level,
        proficiency_label=_proficiency_label(r.proficiency_level),
        confidence=r.confidence,
        related_assessment_attempt_id=r.related_assessment_attempt_id,
        related_project_id=r.related_project_id,
        evidence_reference=r.evidence_reference,
        notes=r.notes,
        created_at=r.created_at,
        updated_at=r.updated_at,
    )


def sync_self_reported_passport_records(
    db: Session,
    *,
    user_id: UUID,
    skill_ids: set[UUID],
) -> int:
    """Ensure declared self-reported skills appear in SkillEvidenceRecord without duplicates."""
    if not skill_ids:
        return 0
    created = 0
    with ExitStack() as stack:
        for sid in sorted(skill_ids, key=str):
            stack.enter_context(
                skill_evidence_lock(db, user_id=user_id, skill_id=sid)
            )
        existing_ids = set(
            db.scalars(
                select(SkillEvidenceRecord.skill_id)
                .where(
                    SkillEvidenceRecord.user_id == user_id,
                    SkillEvidenceRecord.evidence_source == "self_reported",
                )
                .execution_options(populate_existing=True)
            ).all()
        )
        for sid in skill_ids:
            if sid in existing_ids:
                continue
            record_skill_evidence(
                db,
                user_id=user_id,
                skill_id=sid,
                evidence_source="self_reported",
                verification_status="self_reported",
                proficiency_level=1.5,
                confidence=0.35,
                evidence_reference="student_profile:self_reported",
                notes="Declared by student in profile/onboarding (conservative 1.5 baseline until verified).",
            )
            created += 1
    return created


def get_skill_evidence_history(
    db: Session,
    *,
    user_id: UUID,
    skill_id: UUID,
    limit: int = 100,
    offset: int = 0,
) -> SkillEvidenceHistoryResponse:
    """Return a bounded auditable evidence page and current snapshot state for one skill."""
    skill = db.scalar(select(Skill).where(Skill.id == skill_id))
    if skill is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Skill not found")

    ss = db.scalar(
        select(StudentSkill).where(
            StudentSkill.user_id == user_id,
            StudentSkill.skill_id == skill_id,
        )
    )
    self_reported_exists = False
    if ss is None:
        self_reported_exists = (
            db.scalar(
                select(SkillEvidenceRecord.id)
                .where(
                    SkillEvidenceRecord.user_id == user_id,
                    SkillEvidenceRecord.skill_id == skill_id,
                    SkillEvidenceRecord.evidence_source == "self_reported",
                    SkillEvidenceRecord.verification_status == "self_reported",
                )
                .limit(1)
            )
            is not None
        )
    rows = list(
        db.scalars(
            select(SkillEvidenceRecord)
            .where(
                SkillEvidenceRecord.user_id == user_id,
                SkillEvidenceRecord.skill_id == skill_id,
            )
            .options(joinedload(SkillEvidenceRecord.skill))
            .order_by(SkillEvidenceRecord.created_at.desc(), SkillEvidenceRecord.id.desc())
            .offset(offset)
            .limit(limit)
        ).all()
    )
    if ss is not None:
        prof = ss.proficiency_level
        is_verified = ss.is_verified
        ev_source = ss.evidence_source
    elif self_reported_exists:
        prof = 1.5
        is_verified = False
        ev_source = "self_reported"
    else:
        prof = None
        is_verified = False
        ev_source = "unknown"

    return SkillEvidenceHistoryResponse(
        skill_id=skill.id,
        skill_slug=skill.slug,
        skill_name=skill.name,
        skill_category=skill.category,
        current_proficiency=prof,
        proficiency_label=_proficiency_label(prof),
        is_verified=is_verified,
        evidence_source=ev_source,
        records=[_to_evidence_public(r) for r in rows],
    )


def verify_candidate_evidence_record(
    db: Session,
    *,
    record_id: UUID,
    user_id: UUID,
    payload: EvidenceVerifyRequest,
) -> SkillEvidenceRecordPublic:
    """Verify a candidate/unverified evidence record only when corroborated by a completed project or assessment."""
    initial = db.scalar(
        select(SkillEvidenceRecord).where(SkillEvidenceRecord.id == record_id)
    )
    if initial is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence record not found")
    if initial.user_id != user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to review this evidence")
    skill_id = initial.skill_id

    with skill_evidence_lock(db, user_id=user_id, skill_id=skill_id):
        # Re-read fresh after acquiring the lock so a competing verify/reject cannot race.
        record = db.scalar(
            select(SkillEvidenceRecord)
            .where(SkillEvidenceRecord.id == record_id)
            .options(selectinload(SkillEvidenceRecord.skill))
            .execution_options(populate_existing=True)
        )
        if record is None:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence record not found")
        if record.user_id != user_id:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to review this evidence")
        if record.promoted_to_record_id is not None:
            # Replay: return the same promoted verified evidence record, never the
            # original candidate record.
            promoted = db.scalar(
                select(SkillEvidenceRecord)
                .where(SkillEvidenceRecord.id == record.promoted_to_record_id)
                .options(selectinload(SkillEvidenceRecord.skill))
                .execution_options(populate_existing=True)
            )
            if promoted is None:
                db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Promoted evidence record is no longer available",
                )
            public = _to_evidence_public(promoted)
            db.rollback()
            return public
        if record.verification_status == "verified":
            public = _to_evidence_public(record)
            db.rollback()
            return public
        if "[Dismissed:" in (record.notes or ""):
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot verify rejected evidence record",
            )

        project_id = payload.related_project_id or record.related_project_id
        attempt_id = payload.related_assessment_attempt_id or record.related_assessment_attempt_id

        if project_id is None and attempt_id is None:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Verification requires corroboration by a completed owned project or submitted assessment attempt.",
            )

        try:
            created_record: SkillEvidenceRecord | None = None
            changed_skill_ids: list[UUID] = []

            if project_id is not None:
                project = db.scalar(
                    select(StudentProject)
                    .where(StudentProject.id == project_id)
                    .options(selectinload(StudentProject.milestones), selectinload(StudentProject.evidence_submissions))
                )
                if project is None:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Corroborating project not found")
                if project.user_id != user_id:
                    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to use this project")
                if project.status != "completed" or not project_has_verified_completion_evidence(project):
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail="Corroborating project must be completed with verified completion evidence",
                    )
                recs, changed_ids = record_project_verified_evidence(
                    db,
                    user_id=user_id,
                    skill_ids=[record.skill_id],
                    project_id=project.id,
                    project_title=project.title,
                    project_difficulty=project.difficulty,
                    evidence_reference=build_promoted_evidence_reference(
                        base_reference=record.evidence_reference,
                        verified_by="project",
                        target_id=project.id,
                    ),
                )
                created_record = recs[0]
                changed_skill_ids.extend(changed_ids)
                record.notes = (
                    f"{record.notes or ''} [Promoted via completed project {project.id}: {payload.verification_notes}]"
                ).strip()
                # Keep the candidate as candidate-origin evidence. Link it to the
                # separate verified project evidence record for auditability.
                record.promoted_to_record_id = created_record.id

            elif attempt_id is not None:
                attempt = db.scalar(
                    select(AssessmentAttempt)
                    .where(AssessmentAttempt.id == attempt_id)
                    .options(
                        selectinload(AssessmentAttempt.answers).selectinload(AssessmentAnswer.question)
                    )
                )
                if attempt is None:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Corroborating assessment attempt not found")
                if attempt.user_id != user_id:
                    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to use this assessment attempt")
                if attempt.status != "submitted":
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail="Corroborating assessment attempt must be submitted",
                    )
                skill_answers = [
                    (ans.question, ans)
                    for ans in (attempt.answers or [])
                    if ans.question and ans.question.skill_id == record.skill_id
                ]
                if not skill_answers:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail="Assessment attempt did not evaluate this skill",
                    )
                total_w = sum(q.difficulty for q, _ in skill_answers)
                correct_w = sum(q.difficulty for q, ans in skill_answers if ans.is_correct)
                correct_q = sum(1 for _, ans in skill_answers if ans.is_correct)
                attempt_prof = round(
                    min(5.0, max(1.0, 1.0 + 4.0 * (correct_w / total_w if total_w > 0 else 0.0))),
                    2,
                )
                if correct_q == 0 or attempt_prof < 2.0:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail="Corroborating assessment attempt has insufficient accuracy for this skill",
                    )
                ss = lock_student_skill(db, user_id=user_id, skill_id=record.skill_id)
                prof = max(ss.proficiency_level, attempt_prof) if ss and ss.proficiency_level is not None else attempt_prof
                accuracy_pct = round(correct_q / len(skill_answers) * 100.0, 1)
                created_record = record_skill_evidence(
                    db,
                    user_id=user_id,
                    skill_id=record.skill_id,
                    evidence_source="assessment_verified",
                    verification_status="verified",
                    proficiency_level=prof,
                    confidence=0.88,
                    related_assessment_attempt_id=attempt.id,
                    evidence_reference=build_promoted_evidence_reference(
                        base_reference=record.evidence_reference,
                        verified_by="assessment",
                        target_id=attempt.id,
                    ),
                    notes=payload.verification_notes,
                )
                changed = sync_student_skill_from_attempt_evidence(
                    db,
                    user_id=user_id,
                    skill_id=record.skill_id,
                    attempt_prof=attempt_prof,
                    attempt_timestamp=attempt.submitted_at,
                    accuracy_pct=accuracy_pct,
                )
                record.notes = (
                    f"{record.notes or ''} [Promoted via assessment attempt {attempt.id}: {payload.verification_notes}]"
                ).strip()
                # Keep the candidate as candidate-origin evidence and link the
                # promoted verified assessment evidence record.
                record.promoted_to_record_id = created_record.id
                if changed:
                    changed_skill_ids.append(record.skill_id)

            emit_meaningful_evidence_signal(
                db,
                user_id=user_id,
                skill_ids=changed_skill_ids,
                trigger_source="skill_passport_verified",
                reference_id=str(record.id),
            )
            if changed_skill_ids:
                from app.services.roadmap_adapt import adapt_active_roadmaps_for_user

                adapt_active_roadmaps_for_user(
                    db,
                    user_id=user_id,
                    reason="Verified Skill Passport evidence updated",
                    trigger_type="skill_update",
                    commit=False,
                )
            from app.services.portfolio_service import sync_portfolio_if_exists

            sync_portfolio_if_exists(db, user_id=user_id)
            db.commit()
        except HTTPException:
            db.rollback()
            raise
        except Exception:
            db.rollback()
            raise
        target = created_record or record
        loaded = db.scalar(
            select(SkillEvidenceRecord)
            .where(SkillEvidenceRecord.id == target.id)
            .options(selectinload(SkillEvidenceRecord.skill))
        )
        assert loaded is not None
        public = _to_evidence_public(loaded)
    return public


def reject_candidate_evidence_record(
    db: Session,
    *,
    record_id: UUID,
    user_id: UUID,
    payload: EvidenceRejectRequest,
) -> SkillEvidenceRecordPublic:
    """Mark an unverified or candidate evidence record as rejected/unverified cleanly."""
    initial = db.scalar(
        select(SkillEvidenceRecord).where(SkillEvidenceRecord.id == record_id)
    )
    if initial is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence record not found")
    if initial.user_id != user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to modify this evidence")
    skill_id = initial.skill_id

    with skill_evidence_lock(db, user_id=user_id, skill_id=skill_id):
        # Re-read fresh after acquiring the lock so verification/rejection cannot race.
        record = db.scalar(
            select(SkillEvidenceRecord)
            .where(SkillEvidenceRecord.id == record_id)
            .options(selectinload(SkillEvidenceRecord.skill))
            .execution_options(populate_existing=True)
        )
        if record is None:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence record not found")
        if record.user_id != user_id:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to modify this evidence")
        if record.promoted_to_record_id is not None or record.verification_status == "verified":
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot reject already verified evidence record",
            )
        if record.verification_status == "unverified" and "[Dismissed:" in (record.notes or ""):
            public = _to_evidence_public(record)
            db.rollback()
            return public
        try:
            record.verification_status = "unverified"
            record.confidence = 0.0
            record.proficiency_level = None
            record.notes = f"{record.notes or ''} [Dismissed: {payload.reason}]".strip()
            db.commit()
        except Exception:
            db.rollback()
            raise
        db.refresh(record)
        public = _to_evidence_public(record)
    return public
