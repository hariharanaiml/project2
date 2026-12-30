"""Focused SQLite integrity tests for Skill Passport idempotency and stale guards.

SQLite runs single-process with an in-process lock fallback, so these tests check
service logic and idempotency rules. They do not prove PostgreSQL concurrency;
that is covered by tests/postgres/test_postgres_skill_passport_concurrency.py.
"""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.evidence_identity import (
    EvidenceReferenceTooLong,
    compute_evidence_idempotency_key,
    normalize_evidence_reference,
)
from app.models.assessment import (
    Assessment,
    AssessmentAnswer,
    AssessmentAttempt,
    AssessmentQuestion,
)
from app.models.career import CareerRole, Skill
from app.models.project import ProjectEvidenceSubmission, SkillEvidenceRecord, StudentProject
from app.models.student_skill import StudentSkill
from app.models.user import User
from app.schemas.project import EvidenceRejectRequest, EvidenceVerifyRequest
from app.services.skill_intelligence import update_student_skills_from_attempt
from app.services.skill_passport import (
    insert_or_get_student_skill,
    is_student_skill_unique_conflict,
    record_github_candidate_evidence,
    record_project_verified_evidence,
    record_skill_evidence,
    reject_candidate_evidence_record,
    sync_self_reported_passport_records,
    verify_candidate_evidence_record,
)


def _create_user(db: Session, email: str) -> UUID:
    user = User(email=email, hashed_password="test-hash", full_name="SQLite Passport User")
    db.add(user)
    db.commit()
    return user.id


def _skill(db: Session, slug: str) -> Skill:
    skill = db.scalar(select(Skill).where(Skill.slug == slug))
    assert skill is not None
    return skill


def _role(db: Session) -> CareerRole:
    role = db.scalar(select(CareerRole).where(CareerRole.slug == "backend-developer"))
    assert role is not None
    return role


def _create_project(db: Session, user_id: UUID, role_id: UUID, difficulty: int) -> UUID:
    now = datetime.now(timezone.utc)
    project = StudentProject(
        user_id=user_id,
        career_role_id=role_id,
        title="SQLite Project",
        description="Project used for Skill Passport integrity tests.",
        difficulty=difficulty,
        status="completed",
        progress_pct=100.0,
        completed_at=now,
    )
    db.add(project)
    db.flush()
    db.add(
        ProjectEvidenceSubmission(
            student_project_id=project.id,
            user_id=user_id,
            submission_type="completion",
            verification_status="verified",
            summary="Verified completion evidence.",
        )
    )
    db.commit()
    return project.id


def _create_attempt(
    db: Session,
    *,
    user_id: UUID,
    role_id: UUID,
    assessment_id: UUID,
    submitted_at: datetime,
) -> UUID:
    attempt = AssessmentAttempt(
        user_id=user_id,
        assessment_id=assessment_id,
        career_role_id=role_id,
        status="submitted",
        total_questions=1,
        submitted_at=submitted_at,
    )
    db.add(attempt)
    db.commit()
    return attempt.id


def _items(skill_id: UUID, *, correct_flags: list[bool]) -> list[tuple]:
    return [
        (
            SimpleNamespace(skill_id=skill_id, difficulty=2),
            SimpleNamespace(is_correct=flag),
        )
        for flag in correct_flags
    ]


def test_record_skill_evidence_deduplicates_same_source_event(
    seeded_db: Session,
) -> None:
    user_id = _create_user(seeded_db, "sqlite_3gg_dedupe@careeros.ai")
    py = _skill(seeded_db, "python")

    first = record_skill_evidence(
        seeded_db,
        user_id=user_id,
        skill_id=py.id,
        evidence_source="self_reported",
        verification_status="self_reported",
        proficiency_level=1.5,
        confidence=0.35,
        evidence_reference="profile:self_reported",
    )
    seeded_db.flush()
    replay = record_skill_evidence(
        seeded_db,
        user_id=user_id,
        skill_id=py.id,
        evidence_source="self_reported",
        verification_status="self_reported",
        proficiency_level=1.5,
        confidence=0.35,
        evidence_reference="profile:self_reported",
    )
    seeded_db.flush()
    assert replay.id == first.id

    # A different source event (new reference) must append a new audit record.
    different = record_skill_evidence(
        seeded_db,
        user_id=user_id,
        skill_id=py.id,
        evidence_source="project_verified",
        verification_status="verified",
        proficiency_level=3.0,
        confidence=0.78,
        evidence_reference="project:other",
    )
    seeded_db.flush()
    assert different.id != first.id
    assert seeded_db.scalar(
        select(func.count())
        .select_from(SkillEvidenceRecord)
        .where(SkillEvidenceRecord.user_id == user_id)
    ) == 2


def test_github_candidate_and_self_reported_sync_are_idempotent(
    seeded_db: Session,
) -> None:
    user_id = _create_user(seeded_db, "sqlite_3gg_sync@careeros.ai")
    py = _skill(seeded_db, "python")
    sql = _skill(seeded_db, "sql-databases")

    c1 = record_github_candidate_evidence(
        seeded_db, user_id=user_id, skill_ids=[py.id], repo_full_name="dev/same-repo"
    )[0]
    c2 = record_github_candidate_evidence(
        seeded_db, user_id=user_id, skill_ids=[py.id], repo_full_name="dev/same-repo"
    )[0]
    seeded_db.flush()
    assert c1.id == c2.id
    assert c2.verification_status == "candidate"

    assert sync_self_reported_passport_records(
        seeded_db, user_id=user_id, skill_ids={py.id, sql.id}
    ) == 2
    assert sync_self_reported_passport_records(
        seeded_db, user_id=user_id, skill_ids={py.id, sql.id}
    ) == 0
    seeded_db.flush()

    rows = list(
        seeded_db.scalars(
            select(SkillEvidenceRecord).where(
                SkillEvidenceRecord.user_id == user_id,
                SkillEvidenceRecord.evidence_source == "self_reported",
            )
        ).all()
    )
    assert {row.skill_id for row in rows} == {py.id, sql.id}
    assert len(rows) == 2


def test_project_verified_evidence_is_idempotent_and_never_downgrades_assessment(
    seeded_db: Session,
) -> None:
    user_id = _create_user(seeded_db, "sqlite_3gg_project@careeros.ai")
    role = _role(seeded_db)
    py = _skill(seeded_db, "python")
    sql = _skill(seeded_db, "sql-databases")
    project_id = _create_project(seeded_db, user_id, role.id, difficulty=4)

    seeded_db.add(
        StudentSkill(
            user_id=user_id,
            skill_id=py.id,
            proficiency_level=4.8,
            evidence_source="assessment",
            is_verified=True,
        )
    )
    seeded_db.add(
        StudentSkill(
            user_id=user_id,
            skill_id=sql.id,
            proficiency_level=1.5,
            evidence_source="self_reported",
            is_verified=False,
        )
    )
    seeded_db.commit()

    ref = f"project:{project_id}"
    recs_1, changed_1 = record_project_verified_evidence(
        seeded_db,
        user_id=user_id,
        skill_ids=[py.id, sql.id],
        project_id=project_id,
        project_title="SQLite Project",
        project_difficulty=4,
        evidence_reference=ref,
    )
    seeded_db.commit()
    recs_2, changed_2 = record_project_verified_evidence(
        seeded_db,
        user_id=user_id,
        skill_ids=[py.id, sql.id],
        project_id=project_id,
        project_title="SQLite Project",
        project_difficulty=4,
        evidence_reference=ref,
    )
    seeded_db.commit()
    assert {rec.id for rec in recs_1} == {rec.id for rec in recs_2}
    assert set(changed_1) == {sql.id}
    assert changed_2 == []

    py_snapshot = seeded_db.scalar(
        select(StudentSkill).where(
            StudentSkill.user_id == user_id, StudentSkill.skill_id == py.id
        )
    )
    sql_snapshot = seeded_db.scalar(
        select(StudentSkill).where(
            StudentSkill.user_id == user_id, StudentSkill.skill_id == sql.id
        )
    )
    assert py_snapshot is not None and py_snapshot.proficiency_level == 4.8
    assert py_snapshot.is_verified is True
    assert py_snapshot.evidence_source == "mixed"
    assert sql_snapshot is not None and sql_snapshot.proficiency_level == 3.5
    assert sql_snapshot.is_verified is True
    # Upgraded from self_reported to verified project evidence -> mixed.
    assert sql_snapshot.evidence_source == "mixed"

    assert seeded_db.scalar(
        select(func.count())
        .select_from(SkillEvidenceRecord)
        .where(
            SkillEvidenceRecord.user_id == user_id,
            SkillEvidenceRecord.evidence_source == "project_verified",
        )
    ) == 2


def test_stale_assessment_attempt_keeps_newer_snapshot_but_appends_evidence(
    seeded_db: Session,
) -> None:
    user_id = _create_user(seeded_db, "sqlite_3gg_stale@careeros.ai")
    role = _role(seeded_db)
    py = _skill(seeded_db, "python")
    assessment = seeded_db.scalar(
        select(Assessment).where(Assessment.career_role_id == role.id)
    )
    assert assessment is not None
    now = datetime.now(timezone.utc)
    old_id = _create_attempt(
        seeded_db,
        user_id=user_id,
        role_id=role.id,
        assessment_id=assessment.id,
        submitted_at=now - timedelta(hours=1),
    )
    new_id = _create_attempt(
        seeded_db,
        user_id=user_id,
        role_id=role.id,
        assessment_id=assessment.id,
        submitted_at=now,
    )

    new_attempt = seeded_db.get(AssessmentAttempt, new_id)
    assert new_attempt is not None
    update_student_skills_from_attempt(
        seeded_db, user_id, new_attempt, _items(py.id, correct_flags=[True])
    )
    seeded_db.commit()

    old_attempt = seeded_db.get(AssessmentAttempt, old_id)
    assert old_attempt is not None
    update_student_skills_from_attempt(
        seeded_db, user_id, old_attempt, _items(py.id, correct_flags=[False])
    )
    seeded_db.commit()

    rows = list(
        seeded_db.scalars(
            select(StudentSkill).where(
                StudentSkill.user_id == user_id, StudentSkill.skill_id == py.id
            )
        ).all()
    )
    assert len(rows) == 1
    assert rows[0].proficiency_level == 5.0
    assert rows[0].is_verified is True

    records = list(
        seeded_db.scalars(
            select(SkillEvidenceRecord).where(
                SkillEvidenceRecord.user_id == user_id,
                SkillEvidenceRecord.skill_id == py.id,
            )
        ).all()
    )
    assert len(records) == 2
    assert {r.related_assessment_attempt_id for r in records} == {old_id, new_id}


def test_newer_assessment_attempt_overwrites_older_snapshot(
    seeded_db: Session,
) -> None:
    user_id = _create_user(seeded_db, "sqlite_3gg_newer@careeros.ai")
    role = _role(seeded_db)
    py = _skill(seeded_db, "python")
    assessment = seeded_db.scalar(
        select(Assessment).where(Assessment.career_role_id == role.id)
    )
    assert assessment is not None
    now = datetime.now(timezone.utc)
    old_id = _create_attempt(
        seeded_db,
        user_id=user_id,
        role_id=role.id,
        assessment_id=assessment.id,
        submitted_at=now - timedelta(hours=1),
    )
    new_id = _create_attempt(
        seeded_db,
        user_id=user_id,
        role_id=role.id,
        assessment_id=assessment.id,
        submitted_at=now,
    )

    old_attempt = seeded_db.get(AssessmentAttempt, old_id)
    assert old_attempt is not None
    update_student_skills_from_attempt(
        seeded_db, user_id, old_attempt, _items(py.id, correct_flags=[True])
    )
    seeded_db.commit()

    new_attempt = seeded_db.get(AssessmentAttempt, new_id)
    assert new_attempt is not None
    update_student_skills_from_attempt(
        seeded_db, user_id, new_attempt, _items(py.id, correct_flags=[False])
    )
    seeded_db.commit()

    snapshot = seeded_db.scalar(
        select(StudentSkill).where(
            StudentSkill.user_id == user_id, StudentSkill.skill_id == py.id
        )
    )
    assert snapshot is not None
    assert snapshot.proficiency_level == 1.0
    assert snapshot.is_verified is True


def test_insert_or_get_student_skill_returns_existing_on_unique_conflict_and_reraises_others(
    seeded_db: Session,
) -> None:
    user_id = _create_user(seeded_db, "sqlite_3gg_conflict@careeros.ai")
    py = _skill(seeded_db, "python")

    existing = StudentSkill(
        user_id=user_id,
        skill_id=py.id,
        proficiency_level=4.2,
        evidence_source="assessment",
        is_verified=True,
    )
    seeded_db.add(existing)
    seeded_db.commit()

    row, created = insert_or_get_student_skill(
        seeded_db,
        user_id=user_id,
        skill_id=py.id,
        defaults={
            "proficiency_level": 3.0,
            "evidence_source": "project",
            "is_verified": True,
        },
    )
    assert created is False
    assert row.id == existing.id
    assert row.proficiency_level == 4.2

    # A check-constraint violation is not a unique (user, skill) conflict and must raise.
    with pytest.raises(IntegrityError) as exc_info:
        insert_or_get_student_skill(
            seeded_db,
            user_id=user_id,
            skill_id=_skill(seeded_db, "sql-databases").id,
            defaults={
                "proficiency_level": 9.0,
                "evidence_source": "project",
                "is_verified": True,
            },
        )
    assert is_student_skill_unique_conflict(exc_info.value) is False
    seeded_db.rollback()


def test_database_rejects_direct_duplicate_evidence_row(
    seeded_db: Session,
) -> None:
    user_id = _create_user(seeded_db, "sqlite_3gl_direct_dup@careeros.ai")
    py = _skill(seeded_db, "python")
    kwargs = dict(
        user_id=user_id,
        skill_id=py.id,
        evidence_source="self_reported",
        verification_status="self_reported",
        proficiency_level=1.5,
        confidence=0.35,
        evidence_reference="direct:duplicate",
    )
    seeded_db.add(SkillEvidenceRecord(**kwargs))
    seeded_db.commit()

    with pytest.raises(IntegrityError):
        with seeded_db.begin_nested():
            seeded_db.add(SkillEvidenceRecord(**kwargs))
            seeded_db.flush()
    seeded_db.rollback()

    assert seeded_db.scalar(
        select(func.count())
        .select_from(SkillEvidenceRecord)
        .where(SkillEvidenceRecord.user_id == user_id)
    ) == 1


def test_canonical_key_distinguishes_none_empty_source_and_status() -> None:
    user_id = uuid4()
    skill_id = uuid4()
    base = dict(
        user_id=user_id,
        skill_id=skill_id,
        evidence_source="project_verified",
        verification_status="verified",
    )
    none_key = compute_evidence_idempotency_key(**base, evidence_reference=None)
    empty_key = compute_evidence_idempotency_key(**base, evidence_reference="")
    repeat_none = compute_evidence_idempotency_key(**base, evidence_reference=None)
    assert none_key == repeat_none
    assert none_key != empty_key

    same_ref = "shared:reference"
    self_reported_key = compute_evidence_idempotency_key(
        user_id=user_id,
        skill_id=skill_id,
        evidence_source="self_reported",
        verification_status="verified",
        evidence_reference=same_ref,
    )
    project_key = compute_evidence_idempotency_key(
        user_id=user_id,
        skill_id=skill_id,
        evidence_source="project_verified",
        verification_status="verified",
        evidence_reference=same_ref,
    )
    unverified_key = compute_evidence_idempotency_key(
        user_id=user_id,
        skill_id=skill_id,
        evidence_source="project_verified",
        verification_status="unverified",
        evidence_reference=same_ref,
    )
    assert len({self_reported_key, project_key, unverified_key}) == 3

    assert normalize_evidence_reference(None) is None
    assert normalize_evidence_reference("") == ""
    assert normalize_evidence_reference("x" * 500) == "x" * 500
    with pytest.raises(EvidenceReferenceTooLong):
        normalize_evidence_reference("x" * 501)



def test_record_skill_evidence_distinguishes_none_and_empty_reference(
    seeded_db: Session,
) -> None:
    user_id = _create_user(seeded_db, "sqlite_3gl1_none_empty@careeros.ai")
    py = _skill(seeded_db, "python")
    common = dict(
        user_id=user_id,
        skill_id=py.id,
        evidence_source="self_reported",
        verification_status="self_reported",
        proficiency_level=1.5,
        confidence=0.35,
    )

    none_record = record_skill_evidence(seeded_db, evidence_reference=None, **common)
    seeded_db.flush()
    assert none_record.evidence_reference is None
    none_replay = record_skill_evidence(seeded_db, evidence_reference=None, **common)
    seeded_db.flush()
    assert none_replay.id == none_record.id

    empty_record = record_skill_evidence(seeded_db, evidence_reference="", **common)
    seeded_db.flush()
    assert empty_record.evidence_reference == ""
    assert empty_record.id != none_record.id
    empty_replay = record_skill_evidence(seeded_db, evidence_reference="", **common)
    seeded_db.flush()
    assert empty_replay.id == empty_record.id

    assert seeded_db.scalar(
        select(func.count())
        .select_from(SkillEvidenceRecord)
        .where(SkillEvidenceRecord.user_id == user_id)
    ) == 2


def test_record_skill_evidence_accepts_exact_max_length_reference(
    seeded_db: Session,
) -> None:
    user_id = _create_user(seeded_db, "sqlite_3gl1_max_length@careeros.ai")
    py = _skill(seeded_db, "python")
    common = dict(
        user_id=user_id,
        skill_id=py.id,
        evidence_source="project_verified",
        verification_status="verified",
        proficiency_level=3.0,
        confidence=0.78,
    )
    ref = "a" * 500

    first = record_skill_evidence(seeded_db, evidence_reference=ref, **common)
    seeded_db.flush()
    assert first.evidence_reference == ref
    replay = record_skill_evidence(seeded_db, evidence_reference=ref, **common)
    seeded_db.flush()
    assert replay.id == first.id

    # Same 499-character prefix, different final character -> distinct event.
    other = record_skill_evidence(
        seeded_db, evidence_reference=("a" * 499) + "b", **common
    )
    seeded_db.flush()
    assert other.id != first.id
    assert seeded_db.scalar(
        select(func.count())
        .select_from(SkillEvidenceRecord)
        .where(SkillEvidenceRecord.user_id == user_id)
    ) == 2


def test_overlong_references_sharing_first_500_chars_are_rejected(
    seeded_db: Session,
) -> None:
    user_id = _create_user(seeded_db, "sqlite_3gl1_overlong@careeros.ai")
    py = _skill(seeded_db, "python")
    common = dict(
        user_id=user_id,
        skill_id=py.id,
        evidence_source="project_verified",
        verification_status="verified",
        proficiency_level=3.0,
        confidence=0.78,
    )
    prefix = "a" * 500

    for tail in ("-tail-one", "-tail-two"):
        with pytest.raises(EvidenceReferenceTooLong):
            record_skill_evidence(
                seeded_db, evidence_reference=prefix + tail, **common
            )
    seeded_db.rollback()
    assert seeded_db.scalar(
        select(func.count())
        .select_from(SkillEvidenceRecord)
        .where(SkillEvidenceRecord.user_id == user_id)
    ) == 0

    with pytest.raises(EvidenceReferenceTooLong):
        compute_evidence_idempotency_key(
            user_id=user_id,
            skill_id=py.id,
            evidence_source="project_verified",
            verification_status="verified",
            evidence_reference=prefix + "-tail-one",
        )


def test_record_skill_evidence_distinguishes_source_and_status(
    seeded_db: Session,
) -> None:
    user_id = _create_user(seeded_db, "sqlite_3gl1_source_status@careeros.ai")
    py = _skill(seeded_db, "python")
    common = dict(
        user_id=user_id,
        skill_id=py.id,
        proficiency_level=3.0,
        confidence=0.6,
        evidence_reference="shared:reference",
    )

    first = record_skill_evidence(
        seeded_db,
        evidence_source="project_verified",
        verification_status="verified",
        **common,
    )
    seeded_db.flush()
    different_source = record_skill_evidence(
        seeded_db,
        evidence_source="assessment_verified",
        verification_status="verified",
        **common,
    )
    seeded_db.flush()
    different_status = record_skill_evidence(
        seeded_db,
        evidence_source="project_verified",
        verification_status="unverified",
        **common,
    )
    seeded_db.flush()
    assert len({first.id, different_source.id, different_status.id}) == 3


def _python_question(seeded_db: Session, assessment_id: UUID):
    question = seeded_db.scalar(
        select(AssessmentQuestion).where(
            AssessmentQuestion.assessment_id == assessment_id,
            AssessmentQuestion.skill_id == _skill(seeded_db, "python").id,
        )
    )
    assert question is not None
    return question


def _create_attempt_with_answers(
    seeded_db: Session,
    *,
    user_id: UUID,
    role_id: UUID,
    assessment_id: UUID,
    submitted_at: datetime,
    questions_and_correctness: list[tuple[AssessmentQuestion, bool]],
) -> UUID:
    attempt = AssessmentAttempt(
        user_id=user_id,
        assessment_id=assessment_id,
        career_role_id=role_id,
        status="submitted",
        total_questions=len(questions_and_correctness),
        submitted_at=submitted_at,
    )
    seeded_db.add(attempt)
    seeded_db.flush()
    for question, is_correct in questions_and_correctness:
        seeded_db.add(
            AssessmentAnswer(
                attempt_id=attempt.id,
                question_id=question.id,
                selected_option_index=(
                    question.correct_option_index if is_correct else (question.correct_option_index + 1) % 4
                ),
                is_correct=is_correct,
            )
        )
    seeded_db.commit()
    return attempt.id


def test_candidate_promotion_keeps_candidate_and_replay_returns_same_promoted_record(
    seeded_db: Session,
) -> None:
    user_id = _create_user(seeded_db, "sqlite_3gl_promote_project@careeros.ai")
    role = _role(seeded_db)
    py = _skill(seeded_db, "python")
    project_id = _create_project(seeded_db, user_id, role.id, difficulty=4)
    candidate = record_github_candidate_evidence(
        seeded_db,
        user_id=user_id,
        skill_ids=[py.id],
        repo_full_name="student-dev/sqlite-project-promote",
    )[0]
    seeded_db.commit()
    payload = EvidenceVerifyRequest(
        related_project_id=project_id,
        verification_notes="Corroborated by completed project with verified completion evidence.",
    )

    first = verify_candidate_evidence_record(
        seeded_db, record_id=candidate.id, user_id=user_id, payload=payload
    )
    assert first.verification_status == "verified"
    assert first.evidence_source == "project_verified"
    assert first.proficiency_level is not None

    seeded_db.expire_all()
    original = seeded_db.get(SkillEvidenceRecord, candidate.id)
    assert original is not None
    assert original.verification_status == "candidate"
    assert original.evidence_source == "github_candidate"
    assert original.proficiency_level is None
    assert original.promoted_to_record_id == first.id

    replay = verify_candidate_evidence_record(
        seeded_db, record_id=candidate.id, user_id=user_id, payload=payload
    )
    assert replay.id == first.id
    assert replay.evidence_source == "project_verified"

    assert seeded_db.scalar(
        select(func.count())
        .select_from(SkillEvidenceRecord)
        .where(
            SkillEvidenceRecord.user_id == user_id,
            SkillEvidenceRecord.evidence_source == "project_verified",
        )
    ) == 1

    with pytest.raises(Exception) as exc_info:
        reject_candidate_evidence_record(
            seeded_db,
            record_id=candidate.id,
            user_id=user_id,
            payload=EvidenceRejectRequest(reason="Cannot reject promoted evidence."),
        )
    assert getattr(exc_info.value, "status_code", None) == 409


def test_assessment_promotion_creates_missing_snapshot_and_replay_is_stable(
    seeded_db: Session,
) -> None:
    user_id = _create_user(seeded_db, "sqlite_3gl_promote_assessment@careeros.ai")
    role = _role(seeded_db)
    py = _skill(seeded_db, "python")
    assessment = seeded_db.scalar(
        select(Assessment).where(Assessment.career_role_id == role.id)
    )
    assert assessment is not None
    question = _python_question(seeded_db, assessment.id)
    attempt_id = _create_attempt_with_answers(
        seeded_db,
        user_id=user_id,
        role_id=role.id,
        assessment_id=assessment.id,
        submitted_at=datetime.now(timezone.utc),
        questions_and_correctness=[(question, True)],
    )
    candidate = record_github_candidate_evidence(
        seeded_db,
        user_id=user_id,
        skill_ids=[py.id],
        repo_full_name="student-dev/sqlite-assessment-promote",
    )[0]
    seeded_db.commit()

    assert seeded_db.scalar(
        select(func.count())
        .select_from(StudentSkill)
        .where(StudentSkill.user_id == user_id, StudentSkill.skill_id == py.id)
    ) == 0

    payload = EvidenceVerifyRequest(
        related_assessment_attempt_id=attempt_id,
        verification_notes="Corroborated by passing assessment performance.",
    )
    first = verify_candidate_evidence_record(
        seeded_db, record_id=candidate.id, user_id=user_id, payload=payload
    )
    assert first.evidence_source == "assessment_verified"
    assert first.verification_status == "verified"

    seeded_db.expire_all()
    original = seeded_db.get(SkillEvidenceRecord, candidate.id)
    assert original is not None
    assert original.verification_status == "candidate"
    assert original.promoted_to_record_id == first.id

    snapshots = list(
        seeded_db.scalars(
            select(StudentSkill).where(
                StudentSkill.user_id == user_id, StudentSkill.skill_id == py.id
            )
        ).all()
    )
    assert len(snapshots) == 1
    snapshot = snapshots[0]
    assert snapshot.is_verified is True
    assert snapshot.evidence_source == "assessment"
    assert snapshot.proficiency_level == first.proficiency_level
    snapshot_id = snapshot.id
    snapshot_updated_at = snapshot.updated_at

    replay = verify_candidate_evidence_record(
        seeded_db, record_id=candidate.id, user_id=user_id, payload=payload
    )
    assert replay.id == first.id
    seeded_db.expire_all()
    snapshot_after = seeded_db.get(StudentSkill, snapshot_id)
    assert snapshot_after is not None
    assert snapshot_after.updated_at == snapshot_updated_at
    assert seeded_db.scalar(
        select(func.count())
        .select_from(StudentSkill)
        .where(StudentSkill.user_id == user_id, StudentSkill.skill_id == py.id)
    ) == 1


def test_stale_assessment_promotion_does_not_overwrite_newer_snapshot(
    seeded_db: Session,
) -> None:
    user_id = _create_user(seeded_db, "sqlite_3gl_stale_promote@careeros.ai")
    role = _role(seeded_db)
    py = _skill(seeded_db, "python")
    assessment = seeded_db.scalar(
        select(Assessment).where(Assessment.career_role_id == role.id)
    )
    assert assessment is not None
    question = _python_question(seeded_db, assessment.id)
    now = datetime.now(timezone.utc)
    attempt_id = _create_attempt_with_answers(
        seeded_db,
        user_id=user_id,
        role_id=role.id,
        assessment_id=assessment.id,
        submitted_at=now - timedelta(hours=3),
        questions_and_correctness=[(question, True)],
    )
    seeded_db.add(
        StudentSkill(
            user_id=user_id,
            skill_id=py.id,
            proficiency_level=4.0,
            evidence_source="assessment",
            is_verified=True,
            last_assessed_at=now,
        )
    )
    candidate = record_github_candidate_evidence(
        seeded_db,
        user_id=user_id,
        skill_ids=[py.id],
        repo_full_name="student-dev/sqlite-stale-promotion",
    )[0]
    seeded_db.commit()

    verify_candidate_evidence_record(
        seeded_db,
        record_id=candidate.id,
        user_id=user_id,
        payload=EvidenceVerifyRequest(
            related_assessment_attempt_id=attempt_id,
            verification_notes="Corroborated by an older assessment attempt.",
        ),
    )

    snapshot = seeded_db.scalar(
        select(StudentSkill).where(
            StudentSkill.user_id == user_id, StudentSkill.skill_id == py.id
        )
    )
    assert snapshot is not None
    assert snapshot.proficiency_level == 4.0
    assert snapshot.last_assessed_at is not None
    stored_ts = snapshot.last_assessed_at
    if stored_ts.tzinfo is None:
        stored_ts = stored_ts.replace(tzinfo=timezone.utc)
    assert stored_ts == now


def test_promotion_preserves_higher_verified_proficiency_and_rejected_cannot_promote(
    seeded_db: Session,
) -> None:
    user_id = _create_user(seeded_db, "sqlite_3gl_higher_promote@careeros.ai")
    role = _role(seeded_db)
    py = _skill(seeded_db, "python")
    sql = _skill(seeded_db, "sql-databases")
    assessment = seeded_db.scalar(
        select(Assessment).where(Assessment.career_role_id == role.id)
    )
    assert assessment is not None
    question = _python_question(seeded_db, assessment.id)
    second_question = AssessmentQuestion(
        assessment_id=assessment.id,
        skill_id=py.id,
        prompt="Mixed-accuracy promotion check question.",
        options=["A", "B", "C", "D"],
        correct_option_index=0,
        difficulty=1,
        explanation="Used to compute a lower weighted accuracy.",
        order_index=99,
    )
    seeded_db.add(second_question)
    seeded_db.flush()
    now = datetime.now(timezone.utc)
    attempt_id = _create_attempt_with_answers(
        seeded_db,
        user_id=user_id,
        role_id=role.id,
        assessment_id=assessment.id,
        submitted_at=now,
        questions_and_correctness=[(question, True), (second_question, False)],
    )
    seeded_db.add(
        StudentSkill(
            user_id=user_id,
            skill_id=py.id,
            proficiency_level=5.0,
            evidence_source="project",
            is_verified=True,
            last_assessed_at=now - timedelta(hours=1),
        )
    )
    candidate = record_github_candidate_evidence(
        seeded_db,
        user_id=user_id,
        skill_ids=[py.id],
        repo_full_name="student-dev/sqlite-higher-promotion",
    )[0]
    rejected_candidate = record_github_candidate_evidence(
        seeded_db,
        user_id=user_id,
        skill_ids=[sql.id],
        repo_full_name="student-dev/sqlite-rejected-promotion",
    )[0]
    seeded_db.commit()

    reject_candidate_evidence_record(
        seeded_db,
        record_id=rejected_candidate.id,
        user_id=user_id,
        payload=EvidenceRejectRequest(reason="Insufficient evidence for promotion."),
    )
    with pytest.raises(Exception) as exc_info:
        verify_candidate_evidence_record(
            seeded_db,
            record_id=rejected_candidate.id,
            user_id=user_id,
            payload=EvidenceVerifyRequest(
                related_assessment_attempt_id=attempt_id,
                verification_notes="Trying to promote a rejected candidate record.",
            ),
        )
    assert getattr(exc_info.value, "status_code", None) == 409

    # The attempt may not evaluate SQL, so the rejected SQL candidate stays unpromoted.
    assert seeded_db.scalar(
        select(func.count())
        .select_from(SkillEvidenceRecord)
        .where(
            SkillEvidenceRecord.user_id == user_id,
            SkillEvidenceRecord.skill_id == sql.id,
            SkillEvidenceRecord.evidence_source == "assessment_verified",
        )
    ) == 0

    # Valid Python promotion keeps the higher 5.0 verified proficiency.
    verify_candidate_evidence_record(
        seeded_db,
        record_id=candidate.id,
        user_id=user_id,
        payload=EvidenceVerifyRequest(
            related_assessment_attempt_id=attempt_id,
            verification_notes="Mixed accuracy attempt promotion check.",
        ),
    )
    snapshot = seeded_db.scalar(
        select(StudentSkill).where(
            StudentSkill.user_id == user_id, StudentSkill.skill_id == py.id
        )
    )
    assert snapshot is not None
    assert snapshot.proficiency_level == 5.0
    assert snapshot.is_verified is True
    assert snapshot.evidence_source == "mixed"
