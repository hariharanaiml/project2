"""Subphase 3G-G PostgreSQL concurrency and integrity tests for the Skill Passport.

These tests use independent PostgreSQL sessions and real concurrent transactions.
They exercise the transaction-scoped advisory lock per (user_id, skill_id),
row locks on StudentSkill, idempotency, stale assessment protection, and
atomic rollback on failure.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import app.services.portfolio_service as portfolio_service
from app.core.evidence_identity import compute_evidence_idempotency_key
from app.models.assessment import (
    Assessment,
    AssessmentAnswer,
    AssessmentAttempt,
    AssessmentQuestion,
)
from app.models.career import CareerRole, Skill
from app.models.project import (
    ProjectEvidenceSubmission,
    SkillEvidenceRecord,
    StudentProject,
)
from app.models.student_skill import StudentSkill
from app.models.user import User
from app.schemas.project import EvidenceRejectRequest, EvidenceVerifyRequest
from app.services.skill_intelligence import update_student_skills_from_attempt
from app.services.skill_passport import (
    insert_or_get_student_skill,
    record_github_candidate_evidence,
    record_project_verified_evidence,
    record_skill_evidence,
    reject_candidate_evidence_record,
    skill_evidence_lock,
    sync_self_reported_passport_records,
    verify_candidate_evidence_record,
)

pytestmark = pytest.mark.postgres


def _create_user(db: Session, email: str) -> UUID:
    user = User(email=email, hashed_password="test-hash", full_name="PG Passport User")
    db.add(user)
    db.commit()
    return user.id


def _seed_user_role_skills(db: Session, email: str) -> tuple[UUID, UUID, Skill, Skill]:
    role = db.scalar(select(CareerRole).where(CareerRole.slug == "backend-developer"))
    assert role is not None
    py = db.scalar(select(Skill).where(Skill.slug == "python"))
    sql = db.scalar(select(Skill).where(Skill.slug == "sql-databases"))
    assert py is not None and sql is not None
    return _create_user(db, email), role.id, py, sql


def _assessment_for_role(db: Session, role_id: UUID) -> Assessment:
    assessment = db.scalar(select(Assessment).where(Assessment.career_role_id == role_id))
    assert assessment is not None
    return assessment


def _create_completed_project(
    db: Session,
    user_id: UUID,
    role_id: UUID,
    *,
    difficulty: int,
    title: str,
) -> UUID:
    now = datetime.now(timezone.utc)
    project = StudentProject(
        user_id=user_id,
        career_role_id=role_id,
        title=title,
        description="Project used to test Skill Passport concurrency.",
        difficulty=difficulty,
        status="completed",
        progress_pct=100.0,
        estimated_hours=12.0,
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
            summary="Completed project with verified completion evidence.",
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
        score_percentage=100.0,
        correct_count=1,
        submitted_at=submitted_at,
    )
    db.add(attempt)
    db.commit()
    return attempt.id


def _skill_items(skill_id: UUID, *, correct_flags: list[bool]) -> list[tuple]:
    items = []
    for flag in correct_flags:
        question = SimpleNamespace(skill_id=skill_id, difficulty=2)
        answer = SimpleNamespace(is_correct=flag)
        items.append((question, answer))
    return items


def _run_concurrent(worker, count: int, timeout: int = 30) -> list:
    barrier = Barrier(count)

    def wrapped(index: int):
        barrier.wait(timeout=10)
        return worker(index)

    with ThreadPoolExecutor(max_workers=count) as pool:
        futures = [pool.submit(wrapped, index) for index in range(count)]
        return [future.result(timeout=timeout) for future in futures]


def test_concurrent_duplicate_github_candidate_same_repo_one_record(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, _role_id, py, _sql = _seed_user_role_skills(
        pg_seeded_session, "pg_3gg_github_dup@careeros.ai"
    )

    def worker(_: int) -> str:
        session = pg_session_factory()
        try:
            recs = record_github_candidate_evidence(
                session,
                user_id=user_id,
                skill_ids=[py.id],
                repo_full_name="student-dev/concurrent-repo",
                confidence=0.35,
            )
            session.commit()
            return str(recs[0].id)
        finally:
            session.close()

    ids = _run_concurrent(worker, 2)
    assert len(set(ids)) == 1

    verify = pg_session_factory()
    try:
        rows = list(
            verify.scalars(
                select(SkillEvidenceRecord).where(
                    SkillEvidenceRecord.user_id == user_id,
                    SkillEvidenceRecord.skill_id == py.id,
                )
            ).all()
        )
        assert len(rows) == 1
        assert rows[0].verification_status == "candidate"
        assert rows[0].evidence_source == "github_candidate"
        assert verify.scalar(
            select(func.count())
            .select_from(StudentSkill)
            .where(StudentSkill.user_id == user_id)
        ) == 0
    finally:
        verify.close()


def test_concurrent_self_reported_sync_creates_one_record_per_skill(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, _role_id, py, sql = _seed_user_role_skills(
        pg_seeded_session, "pg_3gg_self_report@careeros.ai"
    )
    skill_ids = {py.id, sql.id}

    def worker(_: int) -> int:
        session = pg_session_factory()
        try:
            created = sync_self_reported_passport_records(
                session, user_id=user_id, skill_ids=skill_ids
            )
            session.commit()
            return created
        finally:
            session.close()

    created_counts = _run_concurrent(worker, 2)
    assert sorted(created_counts) == [0, 2]

    verify = pg_session_factory()
    try:
        rows = list(
            verify.scalars(
                select(SkillEvidenceRecord).where(
                    SkillEvidenceRecord.user_id == user_id,
                    SkillEvidenceRecord.evidence_source == "self_reported",
                )
            ).all()
        )
        assert len(rows) == 2
        assert {row.skill_id for row in rows} == skill_ids
        assert all(row.verification_status == "self_reported" for row in rows)
        assert verify.scalar(
            select(func.count())
            .select_from(StudentSkill)
            .where(StudentSkill.user_id == user_id)
        ) == 0
    finally:
        verify.close()


def test_self_reported_sync_racing_project_verified_keeps_verified_state(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id, py, _sql = _seed_user_role_skills(
        pg_seeded_session, "pg_3gg_sr_vs_project@careeros.ai"
    )
    project_id = _create_completed_project(
        pg_seeded_session, user_id, role_id, difficulty=4, title="Verified Project"
    )

    def worker(index: int):
        session = pg_session_factory()
        try:
            if index == 0:
                sync_self_reported_passport_records(
                    session, user_id=user_id, skill_ids={py.id}
                )
            else:
                record_project_verified_evidence(
                    session,
                    user_id=user_id,
                    skill_ids=[py.id],
                    project_id=project_id,
                    project_title="Verified Project",
                    project_difficulty=4,
                    evidence_reference=f"project:{project_id}",
                )
            session.commit()
            return "ok"
        finally:
            session.close()

    assert _run_concurrent(worker, 2) == ["ok", "ok"]

    verify = pg_session_factory()
    try:
        snapshots = list(
            verify.scalars(
                select(StudentSkill).where(
                    StudentSkill.user_id == user_id, StudentSkill.skill_id == py.id
                )
            ).all()
        )
        assert len(snapshots) == 1
        assert snapshots[0].proficiency_level == 3.5
        assert snapshots[0].is_verified is True
        assert snapshots[0].evidence_source == "project"

        records = list(
            verify.scalars(
                select(SkillEvidenceRecord).where(
                    SkillEvidenceRecord.user_id == user_id,
                    SkillEvidenceRecord.skill_id == py.id,
                )
            ).all()
        )
        assert sorted(r.evidence_source for r in records) == [
            "project_verified",
            "self_reported",
        ]
    finally:
        verify.close()


def test_project_verified_and_assessment_race_keeps_higher_assessment(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id, py, _sql = _seed_user_role_skills(
        pg_seeded_session, "pg_3gg_project_vs_assess@careeros.ai"
    )
    assessment = _assessment_for_role(pg_seeded_session, role_id)
    attempt_id = _create_attempt(
        pg_seeded_session,
        user_id=user_id,
        role_id=role_id,
        assessment_id=assessment.id,
        submitted_at=datetime.now(timezone.utc),
    )
    project_id = _create_completed_project(
        pg_seeded_session, user_id, role_id, difficulty=4, title="Difficulty 4 Project"
    )

    def worker(index: int):
        session = pg_session_factory()
        try:
            if index == 0:
                attempt = session.get(AssessmentAttempt, attempt_id)
                assert attempt is not None
                update_student_skills_from_attempt(
                    session, user_id, attempt, _skill_items(py.id, correct_flags=[True])
                )
            else:
                record_project_verified_evidence(
                    session,
                    user_id=user_id,
                    skill_ids=[py.id],
                    project_id=project_id,
                    project_title="Difficulty 4 Project",
                    project_difficulty=4,
                    evidence_reference=f"project:{project_id}",
                )
            session.commit()
            return "ok"
        finally:
            session.close()

    assert _run_concurrent(worker, 2) == ["ok", "ok"]

    verify = pg_session_factory()
    try:
        snapshots = list(
            verify.scalars(
                select(StudentSkill).where(
                    StudentSkill.user_id == user_id, StudentSkill.skill_id == py.id
                )
            ).all()
        )
        assert len(snapshots) == 1
        assert snapshots[0].proficiency_level == 5.0
        assert snapshots[0].is_verified is True

        records = list(
            verify.scalars(
                select(SkillEvidenceRecord).where(
                    SkillEvidenceRecord.user_id == user_id,
                    SkillEvidenceRecord.skill_id == py.id,
                )
            ).all()
        )
        assert sorted(r.evidence_source for r in records) == [
            "assessment_verified",
            "project_verified",
        ]
    finally:
        verify.close()


def test_stale_older_assessment_attempt_does_not_overwrite_newer_state(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id, py, _sql = _seed_user_role_skills(
        pg_seeded_session, "pg_3gg_stale_attempt@careeros.ai"
    )
    assessment = _assessment_for_role(pg_seeded_session, role_id)
    now = datetime.now(timezone.utc)
    old_attempt_id = _create_attempt(
        pg_seeded_session,
        user_id=user_id,
        role_id=role_id,
        assessment_id=assessment.id,
        submitted_at=now - timedelta(hours=2),
    )
    new_attempt_id = _create_attempt(
        pg_seeded_session,
        user_id=user_id,
        role_id=role_id,
        assessment_id=assessment.id,
        submitted_at=now,
    )

    session = pg_session_factory()
    try:
        new_attempt = session.get(AssessmentAttempt, new_attempt_id)
        assert new_attempt is not None
        update_student_skills_from_attempt(
            session, user_id, new_attempt, _skill_items(py.id, correct_flags=[True])
        )
        session.commit()
    finally:
        session.close()

    # Older attempt arrives late with a lower result. It must append audit
    # evidence but must not overwrite the newer assessment snapshot.
    session = pg_session_factory()
    try:
        old_attempt = session.get(AssessmentAttempt, old_attempt_id)
        assert old_attempt is not None
        update_student_skills_from_attempt(
            session, user_id, old_attempt, _skill_items(py.id, correct_flags=[False])
        )
        session.commit()
    finally:
        session.close()

    verify = pg_session_factory()
    try:
        snapshot = verify.scalar(
            select(StudentSkill).where(
                StudentSkill.user_id == user_id, StudentSkill.skill_id == py.id
            )
        )
        assert snapshot is not None
        assert snapshot.proficiency_level == 5.0
        assert snapshot.is_verified is True
        assert snapshot.last_assessed_at == now

        records = list(
            verify.scalars(
                select(SkillEvidenceRecord)
                .where(
                    SkillEvidenceRecord.user_id == user_id,
                    SkillEvidenceRecord.skill_id == py.id,
                )
                .order_by(SkillEvidenceRecord.created_at)
            ).all()
        )
        assert len(records) == 2
        assert {r.related_assessment_attempt_id for r in records} == {
            old_attempt_id,
            new_attempt_id,
        }
    finally:
        verify.close()


def test_concurrent_three_assessment_attempts_latest_submitted_at_wins(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id, py, _sql = _seed_user_role_skills(
        pg_seeded_session, "pg_3gg_three_attempts@careeros.ai"
    )
    assessment = _assessment_for_role(pg_seeded_session, role_id)
    base = datetime.now(timezone.utc) - timedelta(minutes=10)
    times = [base, base + timedelta(minutes=1), base + timedelta(minutes=2)]
    # Oldest: 5.0, middle: 1.0, newest: 3.67 (two of three correct).
    flags = [[True], [False], [True, True, False]]
    attempt_ids = [
        _create_attempt(
            pg_seeded_session,
            user_id=user_id,
            role_id=role_id,
            assessment_id=assessment.id,
            submitted_at=times[i],
        )
        for i in range(3)
    ]

    def worker(index: int):
        session = pg_session_factory()
        try:
            attempt = session.get(AssessmentAttempt, attempt_ids[index])
            assert attempt is not None
            update_student_skills_from_attempt(
                session, user_id, attempt, _skill_items(py.id, correct_flags=flags[index])
            )
            session.commit()
            return "ok"
        finally:
            session.close()

    assert _run_concurrent(worker, 3) == ["ok", "ok", "ok"]

    verify = pg_session_factory()
    try:
        snapshots = list(
            verify.scalars(
                select(StudentSkill).where(
                    StudentSkill.user_id == user_id, StudentSkill.skill_id == py.id
                )
            ).all()
        )
        assert len(snapshots) == 1
        assert snapshots[0].proficiency_level == pytest.approx(3.67, abs=0.01)
        assert snapshots[0].is_verified is True
        assert snapshots[0].last_assessed_at == times[2]

        records = list(
            verify.scalars(
                select(SkillEvidenceRecord).where(
                    SkillEvidenceRecord.user_id == user_id,
                    SkillEvidenceRecord.skill_id == py.id,
                )
            ).all()
        )
        assert len(records) == 3
        assert {r.related_assessment_attempt_id for r in records} == set(attempt_ids)
    finally:
        verify.close()


def test_concurrent_two_project_verified_events_keep_highest_proficiency(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id, py, _sql = _seed_user_role_skills(
        pg_seeded_session, "pg_3gg_two_projects@careeros.ai"
    )
    low_project = _create_completed_project(
        pg_seeded_session, user_id, role_id, difficulty=2, title="Low Project"
    )
    high_project = _create_completed_project(
        pg_seeded_session, user_id, role_id, difficulty=4, title="High Project"
    )
    projects = [
        (low_project, 2, "Low Project", 2.5),
        (high_project, 4, "High Project", 3.5),
    ]

    def worker(index: int):
        session = pg_session_factory()
        try:
            project_id, difficulty, title, _prof = projects[index]
            record_project_verified_evidence(
                session,
                user_id=user_id,
                skill_ids=[py.id],
                project_id=project_id,
                project_title=title,
                project_difficulty=difficulty,
                evidence_reference=f"project:{project_id}",
            )
            session.commit()
            return "ok"
        finally:
            session.close()

    assert _run_concurrent(worker, 2) == ["ok", "ok"]

    verify = pg_session_factory()
    try:
        snapshots = list(
            verify.scalars(
                select(StudentSkill).where(
                    StudentSkill.user_id == user_id, StudentSkill.skill_id == py.id
                )
            ).all()
        )
        assert len(snapshots) == 1
        assert snapshots[0].proficiency_level == 3.5
        assert snapshots[0].is_verified is True
        assert snapshots[0].evidence_source == "project"

        records = list(
            verify.scalars(
                select(SkillEvidenceRecord).where(
                    SkillEvidenceRecord.user_id == user_id,
                    SkillEvidenceRecord.skill_id == py.id,
                    SkillEvidenceRecord.evidence_source == "project_verified",
                )
            ).all()
        )
        assert len(records) == 2
        assert {r.related_project_id for r in records} == {low_project, high_project}
    finally:
        verify.close()


def _seed_candidate(
    db: Session,
    *,
    user_id: UUID,
    skill_id: UUID,
    repo: str,
) -> UUID:
    rec = record_github_candidate_evidence(
        db,
        user_id=user_id,
        skill_ids=[skill_id],
        repo_full_name=repo,
    )[0]
    db.commit()
    return rec.id


def test_concurrent_verify_same_candidate_promotes_once(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id, py, _sql = _seed_user_role_skills(
        pg_seeded_session, "pg_3gg_verify_race@careeros.ai"
    )
    project_id = _create_completed_project(
        pg_seeded_session, user_id, role_id, difficulty=3, title="Verify Project"
    )
    candidate_id = _seed_candidate(
        pg_seeded_session, user_id=user_id, skill_id=py.id, repo="student-dev/verify-me"
    )
    payload = EvidenceVerifyRequest(
        related_project_id=project_id,
        verification_notes="Corroborated by completed project with verified evidence.",
    )

    def worker(_: int) -> str:
        session = pg_session_factory()
        try:
            result = verify_candidate_evidence_record(
                session, record_id=candidate_id, user_id=user_id, payload=payload
            )
            return result.verification_status
        finally:
            session.close()

    assert _run_concurrent(worker, 2) == ["verified", "verified"]

    verify = pg_session_factory()
    try:
        candidate = verify.get(SkillEvidenceRecord, candidate_id)
        assert candidate is not None
        # Original candidate stays candidate-origin evidence and links to promotion.
        assert candidate.verification_status == "candidate"
        assert candidate.evidence_source == "github_candidate"
        assert candidate.proficiency_level is None
        assert candidate.promoted_to_record_id is not None
        promoted = verify.get(SkillEvidenceRecord, candidate.promoted_to_record_id)
        assert promoted is not None
        assert promoted.verification_status == "verified"
        assert promoted.evidence_source == "project_verified"

        all_records = list(
            verify.scalars(
                select(SkillEvidenceRecord).where(
                    SkillEvidenceRecord.user_id == user_id,
                    SkillEvidenceRecord.skill_id == py.id,
                )
            ).all()
        )
        assert len(all_records) == 2
        promotions = [
            r
            for r in all_records
            if r.evidence_source == "project_verified"
            and "verified_by_project" in r.evidence_reference
        ]
        assert len(promotions) == 1
        assert promotions[0].id == candidate.promoted_to_record_id

        snapshot = verify.scalar(
            select(StudentSkill).where(
                StudentSkill.user_id == user_id, StudentSkill.skill_id == py.id
            )
        )
        assert snapshot is not None
        assert snapshot.proficiency_level == 3.0
        assert snapshot.is_verified is True
    finally:
        verify.close()


def test_verify_and_reject_race_ends_verified_with_one_promotion(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id, py, _sql = _seed_user_role_skills(
        pg_seeded_session, "pg_3gg_verify_reject@careeros.ai"
    )
    project_id = _create_completed_project(
        pg_seeded_session, user_id, role_id, difficulty=2, title="Race Project"
    )
    candidate_id = _seed_candidate(
        pg_seeded_session, user_id=user_id, skill_id=py.id, repo="student-dev/race-me"
    )
    verify_payload = EvidenceVerifyRequest(
        related_project_id=project_id,
        verification_notes="Corroborated by completed project with verified evidence.",
    )
    reject_payload = EvidenceRejectRequest(reason="Insufficient evidence during race.")

    def worker(index: int):
        session = pg_session_factory()
        try:
            if index == 0:
                try:
                    result = verify_candidate_evidence_record(
                        session,
                        record_id=candidate_id,
                        user_id=user_id,
                        payload=verify_payload,
                    )
                    return ("verify-ok", result.verification_status)
                except HTTPException as exc:
                    return ("verify-http", exc.status_code)
            try:
                result = reject_candidate_evidence_record(
                    session,
                    record_id=candidate_id,
                    user_id=user_id,
                    payload=reject_payload,
                )
                return ("reject-ok", result.verification_status)
            except HTTPException as exc:
                return ("reject-http", exc.status_code)
        finally:
            session.close()

    results = _run_concurrent(worker, 2)
    verify_outcomes = [item for item in results if item[0].startswith("verify")]
    reject_outcomes = [item for item in results if item[0].startswith("reject")]
    assert len(verify_outcomes) == 1
    assert len(reject_outcomes) == 1

    verify = pg_session_factory()
    try:
        candidate = verify.get(SkillEvidenceRecord, candidate_id)
        assert candidate is not None

        promotions = list(
            verify.scalars(
                select(SkillEvidenceRecord).where(
                    SkillEvidenceRecord.user_id == user_id,
                    SkillEvidenceRecord.skill_id == py.id,
                    SkillEvidenceRecord.evidence_source == "project_verified",
                )
            ).all()
        )
        if verify_outcomes[0] == ("verify-ok", "verified"):
            assert reject_outcomes[0] in (
                ("reject-ok", "unverified"),
                ("reject-http", 409),
            )
            assert candidate.verification_status == "candidate"
            assert candidate.promoted_to_record_id is not None
            assert len(promotions) == 1
            assert promotions[0].id == candidate.promoted_to_record_id
            assert verify.scalar(
                select(func.count())
                .select_from(SkillEvidenceRecord)
                .where(SkillEvidenceRecord.user_id == user_id)
            ) == 2
        else:
            # A rejected/dismissed candidate must never be promoted.
            assert verify_outcomes[0] == ("verify-http", 409)
            assert reject_outcomes[0] == ("reject-ok", "unverified")
            assert candidate.verification_status == "unverified"
            assert candidate.promoted_to_record_id is None
            assert promotions == []
            assert verify.scalar(
                select(func.count())
                .select_from(SkillEvidenceRecord)
                .where(SkillEvidenceRecord.user_id == user_id)
            ) == 1
    finally:
        verify.close()


def test_verify_rolls_back_fully_when_portfolio_sync_fails(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, role_id, py, _sql = _seed_user_role_skills(
        pg_seeded_session, "pg_3gg_rollback@careeros.ai"
    )
    project_id = _create_completed_project(
        pg_seeded_session, user_id, role_id, difficulty=3, title="Rollback Project"
    )
    candidate_id = _seed_candidate(
        pg_seeded_session, user_id=user_id, skill_id=py.id, repo="student-dev/rollback-me"
    )
    payload = EvidenceVerifyRequest(
        related_project_id=project_id,
        verification_notes="Corroborated by completed project with verified evidence.",
    )

    def broken_sync(db, *, user_id):
        raise RuntimeError("Simulated portfolio sync failure")

    monkeypatch.setattr(portfolio_service, "sync_portfolio_if_exists", broken_sync)

    worker_session = pg_session_factory()
    try:
        with pytest.raises(RuntimeError):
            verify_candidate_evidence_record(
                worker_session,
                record_id=candidate_id,
                user_id=user_id,
                payload=payload,
            )
        # Session must stay usable after the failed transaction.
        assert worker_session.execute(text("SELECT 1")).scalar_one() == 1
    finally:
        worker_session.close()

    verify = pg_session_factory()
    try:
        candidate = verify.get(SkillEvidenceRecord, candidate_id)
        assert candidate is not None
        assert candidate.verification_status == "candidate"
        assert candidate.promoted_to_record_id is None
        assert "[Promoted" not in (candidate.notes or "")
        assert verify.scalar(
            select(func.count())
            .select_from(SkillEvidenceRecord)
            .where(SkillEvidenceRecord.user_id == user_id)
        ) == 1
        assert verify.scalar(
            select(func.count())
            .select_from(StudentSkill)
            .where(StudentSkill.user_id == user_id)
        ) == 0
    finally:
        verify.close()


def test_repeated_project_source_event_is_idempotent(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id, py, _sql = _seed_user_role_skills(
        pg_seeded_session, "pg_3gg_project_idem@careeros.ai"
    )
    project_id = _create_completed_project(
        pg_seeded_session, user_id, role_id, difficulty=4, title="Idempotent Project"
    )
    ref = f"project:{project_id}"

    session = pg_session_factory()
    try:
        recs_1, changed_1 = record_project_verified_evidence(
            session,
            user_id=user_id,
            skill_ids=[py.id],
            project_id=project_id,
            project_title="Idempotent Project",
            project_difficulty=4,
            evidence_reference=ref,
        )
        session.commit()
        recs_2, changed_2 = record_project_verified_evidence(
            session,
            user_id=user_id,
            skill_ids=[py.id],
            project_id=project_id,
            project_title="Idempotent Project",
            project_difficulty=4,
            evidence_reference=ref,
        )
        session.commit()
        assert recs_1[0].id == recs_2[0].id
        assert changed_1 == [py.id]
        assert changed_2 == []
    finally:
        session.close()

    verify = pg_session_factory()
    try:
        assert verify.scalar(
            select(func.count())
            .select_from(SkillEvidenceRecord)
            .where(
                SkillEvidenceRecord.user_id == user_id,
                SkillEvidenceRecord.skill_id == py.id,
                SkillEvidenceRecord.evidence_source == "project_verified",
            )
        ) == 1
        assert verify.scalar(
            select(func.count())
            .select_from(StudentSkill)
            .where(
                StudentSkill.user_id == user_id, StudentSkill.skill_id == py.id
            )
        ) == 1
    finally:
        verify.close()


def test_insert_or_get_student_skill_reraises_unrelated_integrity_error(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, _role_id, py, _sql = _seed_user_role_skills(
        pg_seeded_session, "pg_3gg_integrity@careeros.ai"
    )

    session = pg_session_factory()
    try:
        # Foreign-key violation: skill does not exist.
        with pytest.raises(IntegrityError):
            insert_or_get_student_skill(
                session,
                user_id=user_id,
                skill_id=uuid4(),
                defaults={
                    "proficiency_level": 3.0,
                    "evidence_source": "project",
                    "is_verified": True,
                },
            )
        session.rollback()

        # Check-constraint violation: proficiency above the allowed range.
        with pytest.raises(IntegrityError):
            insert_or_get_student_skill(
                session,
                user_id=user_id,
                skill_id=py.id,
                defaults={
                    "proficiency_level": 9.0,
                    "evidence_source": "project",
                    "is_verified": True,
                },
            )
        session.rollback()
    finally:
        session.close()

    verify = pg_session_factory()
    try:
        assert verify.scalar(
            select(func.count())
            .select_from(StudentSkill)
            .where(StudentSkill.user_id == user_id)
        ) == 0
    finally:
        verify.close()


def test_skill_evidence_lock_scopes_by_user_and_skill_and_times_out_same_key(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user1, _role_id, py, sql = _seed_user_role_skills(
        pg_seeded_session, "pg_3gg_lock1@careeros.ai"
    )
    user2 = _create_user(pg_seeded_session, "pg_3gg_lock2@careeros.ai")

    holder = pg_session_factory()
    holder_ctx = skill_evidence_lock(holder, user_id=user1, skill_id=py.id)
    holder_ctx.__enter__()
    try:
        # Different user and different skill must not block.
        other = pg_session_factory()
        try:
            start = datetime.now(timezone.utc)
            record_skill_evidence(
                other,
                user_id=user2,
                skill_id=py.id,
                evidence_source="self_reported",
                verification_status="self_reported",
                proficiency_level=1.5,
                confidence=0.35,
                evidence_reference="profile:self_reported",
            )
            record_skill_evidence(
                other,
                user_id=user1,
                skill_id=sql.id,
                evidence_source="self_reported",
                verification_status="self_reported",
                proficiency_level=1.5,
                confidence=0.35,
                evidence_reference="profile:self_reported",
            )
            other.commit()
            elapsed = (datetime.now(timezone.utc) - start).total_seconds()
            assert elapsed < 3.0
        finally:
            other.close()

        # Same (user, skill) key must wait and return 503 on lock timeout.
        blocked = pg_session_factory()
        try:
            with pytest.raises(HTTPException) as exc_info:
                with skill_evidence_lock(
                    blocked, user_id=user1, skill_id=py.id, timeout_ms=300
                ):
                    pass
            assert exc_info.value.status_code == 503
        finally:
            blocked.close()
    finally:
        holder_ctx.__exit__(None, None, None)
        holder.rollback()
        holder.close()


def test_direct_duplicate_evidence_insert_rejected_by_database(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, _role_id, py, _sql = _seed_user_role_skills(
        pg_seeded_session, "pg_3gl_direct_dup@careeros.ai"
    )
    key = compute_evidence_idempotency_key(
        user_id=user_id,
        skill_id=py.id,
        evidence_source="self_reported",
        verification_status="self_reported",
        evidence_reference="direct:duplicate",
    )

    first = pg_session_factory()
    try:
        first.add(
            SkillEvidenceRecord(
                user_id=user_id,
                skill_id=py.id,
                evidence_source="self_reported",
                verification_status="self_reported",
                proficiency_level=1.5,
                confidence=0.35,
                evidence_reference="direct:duplicate",
                evidence_idempotency_key=key,
            )
        )
        first.commit()
    finally:
        first.close()

    second = pg_session_factory()
    try:
        second.add(
            SkillEvidenceRecord(
                user_id=user_id,
                skill_id=py.id,
                evidence_source="self_reported",
                verification_status="self_reported",
                proficiency_level=1.5,
                confidence=0.35,
                evidence_reference="direct:duplicate",
                evidence_idempotency_key=key,
            )
        )
        with pytest.raises(IntegrityError):
            second.commit()
        second.rollback()
    finally:
        second.close()

    verify = pg_session_factory()
    try:
        assert verify.scalar(
            select(func.count())
            .select_from(SkillEvidenceRecord)
            .where(SkillEvidenceRecord.user_id == user_id)
        ) == 1
    finally:
        verify.close()


def test_concurrent_record_skill_evidence_same_event_creates_one_row(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, _role_id, py, _sql = _seed_user_role_skills(
        pg_seeded_session, "pg_3gl_same_event@careeros.ai"
    )

    def worker(_: int) -> str:
        session = pg_session_factory()
        try:
            rec = record_skill_evidence(
                session,
                user_id=user_id,
                skill_id=py.id,
                evidence_source="project_verified",
                verification_status="verified",
                proficiency_level=3.0,
                confidence=0.78,
                evidence_reference="concurrent:same-event",
            )
            session.commit()
            return str(rec.id)
        finally:
            session.close()

    ids = _run_concurrent(worker, 2)
    assert len(set(ids)) == 1

    verify = pg_session_factory()
    try:
        assert verify.scalar(
            select(func.count())
            .select_from(SkillEvidenceRecord)
            .where(SkillEvidenceRecord.user_id == user_id)
        ) == 1
    finally:
        verify.close()


def test_concurrent_assessment_promotion_creates_one_promotion_and_snapshot(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id, py, _sql = _seed_user_role_skills(
        pg_seeded_session, "pg_3gl_assessment_promotion@careeros.ai"
    )
    assessment = _assessment_for_role(pg_seeded_session, role_id)
    question = pg_seeded_session.scalar(
        select(AssessmentQuestion).where(
            AssessmentQuestion.assessment_id == assessment.id,
            AssessmentQuestion.skill_id == py.id,
        )
    )
    assert question is not None
    attempt = AssessmentAttempt(
        user_id=user_id,
        assessment_id=assessment.id,
        career_role_id=role_id,
        status="submitted",
        total_questions=1,
        score_percentage=100.0,
        correct_count=1,
        submitted_at=datetime.now(timezone.utc),
    )
    pg_seeded_session.add(attempt)
    pg_seeded_session.flush()
    pg_seeded_session.add(
        AssessmentAnswer(
            attempt_id=attempt.id,
            question_id=question.id,
            selected_option_index=question.correct_option_index,
            is_correct=True,
        )
    )
    pg_seeded_session.commit()
    attempt_id = attempt.id

    assert pg_seeded_session.scalar(
        select(func.count())
        .select_from(StudentSkill)
        .where(StudentSkill.user_id == user_id, StudentSkill.skill_id == py.id)
    ) == 0

    candidate_id = _seed_candidate(
        pg_seeded_session,
        user_id=user_id,
        skill_id=py.id,
        repo="student-dev/concurrent-assessment-promotion",
    )
    payload = EvidenceVerifyRequest(
        related_assessment_attempt_id=attempt_id,
        verification_notes="Corroborated by passing assessment performance.",
    )

    def worker(_: int) -> tuple[str, str]:
        session = pg_session_factory()
        try:
            result = verify_candidate_evidence_record(
                session, record_id=candidate_id, user_id=user_id, payload=payload
            )
            return (str(result.id), result.evidence_source)
        finally:
            session.close()

    results = _run_concurrent(worker, 2)
    assert len(set(results)) == 1
    promoted_id, source = results[0]
    assert source == "assessment_verified"

    verify = pg_session_factory()
    try:
        candidate = verify.get(SkillEvidenceRecord, candidate_id)
        assert candidate is not None
        assert candidate.verification_status == "candidate"
        assert candidate.evidence_source == "github_candidate"
        assert candidate.proficiency_level is None
        assert str(candidate.promoted_to_record_id) == promoted_id

        assessment_records = list(
            verify.scalars(
                select(SkillEvidenceRecord).where(
                    SkillEvidenceRecord.user_id == user_id,
                    SkillEvidenceRecord.skill_id == py.id,
                    SkillEvidenceRecord.evidence_source == "assessment_verified",
                )
            ).all()
        )
        assert len(assessment_records) == 1
        assert str(assessment_records[0].id) == promoted_id
        assert assessment_records[0].verification_status == "verified"

        snapshots = list(
            verify.scalars(
                select(StudentSkill).where(
                    StudentSkill.user_id == user_id, StudentSkill.skill_id == py.id
                )
            ).all()
        )
        assert len(snapshots) == 1
        assert snapshots[0].is_verified is True
        assert snapshots[0].evidence_source == "assessment"
        assert snapshots[0].proficiency_level == 5.0
    finally:
        verify.close()


def test_postgres_rejects_invalid_promoted_to_record_id_reference(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, _role_id, py, _sql = _seed_user_role_skills(
        pg_seeded_session, "pg_3gl1_invalid_promoted_fk@careeros.ai"
    )
    session = pg_session_factory()
    try:
        session.add(
            SkillEvidenceRecord(
                user_id=user_id,
                skill_id=py.id,
                evidence_source="github_candidate",
                verification_status="candidate",
                proficiency_level=None,
                confidence=0.3,
                evidence_reference="github:student-dev/missing-promotion-target",
                promoted_to_record_id=uuid4(),
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
    finally:
        session.close()

    verify = pg_session_factory()
    try:
        assert verify.scalar(
            select(func.count())
            .select_from(SkillEvidenceRecord)
            .where(SkillEvidenceRecord.user_id == user_id)
        ) == 0
    finally:
        verify.close()
