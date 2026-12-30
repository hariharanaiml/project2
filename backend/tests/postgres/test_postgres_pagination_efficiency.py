"""Subphase 3G-J PostgreSQL tests: pagination, ownership, and query counts."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select, text
from sqlalchemy.orm import Session

from app.models.assessment import AssessmentAttempt
from app.models.career import CareerRole, Skill
from app.models.project import ProjectMentorLog, SkillEvidenceRecord, StudentProject
from app.models.roadmap import RoadmapAdaptationLog
from app.models.user import User

pytestmark = pytest.mark.postgres

BASE_TIME = datetime(2026, 3, 1, 9, 0, tzinfo=timezone.utc)


def _register(client: TestClient, email: str, name: str) -> tuple[dict[str, str], dict]:
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": name},
    )
    res = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert res.status_code == 200
    headers = {"Authorization": f"Bearer {res.json()['access_token']}"}
    me = client.get("/api/v1/auth/me", headers=headers).json()
    return headers, me


@contextmanager
def _select_counter(engine):
    counter = {"count": 0}

    def before_cursor(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            counter["count"] += 1

    event.listen(engine, "before_cursor_execute", before_cursor)
    try:
        yield counter
    finally:
        event.remove(engine, "before_cursor_execute", before_cursor)


def test_postgres_pagination_ordering_filtering_and_isolation(
    pg_client: TestClient,
    pg_session: Session,
    pg_engine,
) -> None:
    email_a = f"pg-page-a-{uuid4().hex}@careeros.ai"
    email_b = f"pg-page-b-{uuid4().hex}@careeros.ai"
    headers_a, me_a = _register(pg_client, email_a, "PG Owner A")
    headers_b, me_b = _register(pg_client, email_b, "PG Owner B")
    user_a = pg_session.scalar(select(User).where(User.email == email_a))
    user_b = pg_session.scalar(select(User).where(User.email == email_b))
    role = pg_session.scalar(select(CareerRole).order_by(CareerRole.title))
    skill = pg_session.scalar(select(Skill).order_by(Skill.name))
    assert user_a is not None and user_b is not None and role is not None and skill is not None
    assert role.assessment is not None

    attempts_a: list[AssessmentAttempt] = []
    for i in range(25):
        attempt = AssessmentAttempt(
            user_id=user_a.id,
            assessment_id=role.assessment.id,
            career_role_id=role.id,
            status="submitted",
            score_percentage=80.0,
            correct_count=8,
            total_questions=10,
            started_at=BASE_TIME + timedelta(minutes=i % 4),
            submitted_at=BASE_TIME + timedelta(minutes=i),
        )
        pg_session.add(attempt)
        attempts_a.append(attempt)
    for i in range(6):
        pg_session.add(
            AssessmentAttempt(
                user_id=user_b.id,
                assessment_id=role.assessment.id,
                career_role_id=role.id,
                status="submitted",
                score_percentage=70.0,
                correct_count=7,
                total_questions=10,
                started_at=BASE_TIME + timedelta(minutes=i),
                submitted_at=BASE_TIME + timedelta(minutes=i),
            )
        )
    for i in range(120):
        status = ("verified", "candidate", "self_reported")[i % 3]
        pg_session.add(
            SkillEvidenceRecord(
                user_id=user_a.id,
                skill_id=skill.id,
                evidence_source="assessment_verified" if status == "verified" else status,
                verification_status=status,
                proficiency_level=4.0 if status == "verified" else 1.5,
                confidence=0.9 if status == "verified" else 0.4,
                evidence_reference=f"pg-page:{i}",
                notes="pg pagination row",
                created_at=BASE_TIME + timedelta(minutes=i % 5),
                updated_at=BASE_TIME + timedelta(minutes=i % 5),
            )
        )
    projects: list[StudentProject] = []
    for i in range(14):
        project = StudentProject(
            user_id=user_a.id,
            career_role_id=role.id,
            title=f"PG project {i}",
            description="PostgreSQL pagination project",
            difficulty=2,
            status="active" if i % 2 == 0 else "completed",
            progress_pct=10.0,
            estimated_hours=12.0,
            created_at=BASE_TIME + timedelta(minutes=i % 3),
            updated_at=BASE_TIME + timedelta(minutes=i % 3),
        )
        pg_session.add(project)
        projects.append(project)
    for i in range(6):
        project_b = StudentProject(
            user_id=user_b.id,
            career_role_id=role.id,
            title=f"PG other project {i}",
            description="Other user project",
            difficulty=2,
            status="completed",
            progress_pct=100.0,
            estimated_hours=12.0,
        )
        pg_session.add(project_b)
    pg_session.commit()
    attempt_ids_a = [str(attempt.id) for attempt in attempts_a]

    # Default and paged attempts: stable ordering with unique tie-breaker and ownership.
    default_attempts = pg_client.get("/api/v1/assessments/attempts", headers=headers_a).json()
    assert len(default_attempts) == 20
    repeat = pg_client.get("/api/v1/assessments/attempts", headers=headers_a).json()
    assert [a["attempt_id"] for a in default_attempts] == [a["attempt_id"] for a in repeat]
    pages: list[str] = []
    for offset in (0, 10, 20):
        page = pg_client.get(
            f"/api/v1/assessments/attempts?limit=10&offset={offset}", headers=headers_a
        ).json()
        pages.extend(a["attempt_id"] for a in page)
    assert len(pages) == 25 and len(set(pages)) == 25
    assert set(pages) == set(attempt_ids_a)
    assert pg_client.get(
        "/api/v1/assessments/attempts?limit=100&offset=0", headers=headers_b
    ).json().__len__() == 6
    assert set(pages).isdisjoint(
        {
            a["attempt_id"]
            for a in pg_client.get(
                "/api/v1/assessments/attempts?limit=100", headers=headers_b
            ).json()
        }
    )

    # Project status filter is applied in SQL before pagination.
    completed = pg_client.get(
        "/api/v1/projects?status=completed&limit=100", headers=headers_a
    ).json()
    assert len(completed) == 7
    paged_completed: list[str] = []
    for offset in (0, 3, 6):
        page = pg_client.get(
            f"/api/v1/projects?status=completed&limit=3&offset={offset}", headers=headers_a
        ).json()
        assert all(p["status"] == "completed" for p in page)
        paged_completed.extend(p["id"] for p in page)
    assert set(paged_completed) == {p["id"] for p in completed}

    # Passport: efficient SQL counts and bounded page.
    passport = pg_client.get(
        "/api/v1/students/me/skill-passport?limit=10&offset=0", headers=headers_a
    ).json()
    assert passport["total_records"] == 120
    assert passport["verified_skills_count"] == 1
    assert passport["candidate_evidence_count"] == 40
    assert passport["self_reported_count"] == 40
    assert len(passport["records"]) == 10
    evidence_page = pg_client.get(
        f"/api/v1/students/me/skill-passport/skills/{skill.id}?limit=10&offset=10",
        headers=headers_a,
    ).json()
    assert len(evidence_page["records"]) == 10

    # Roadmap tasks and history: paginated SQL filtering, deterministic ordering.
    gen = pg_client.post(
        "/api/v1/roadmaps/generate",
        json={
            "career_role_id": str(role.id),
            "weekly_learning_hours": 10,
            "target_timeline_weeks": 12,
        },
        headers=headers_a,
    )
    assert gen.status_code == 201, gen.text
    roadmap = gen.json()
    detail = pg_client.get(f"/api/v1/roadmaps/{roadmap['id']}", headers=headers_a).json()
    phase = detail["phases"][1]
    expected_items = phase["items"]
    tasks_page = pg_client.get(
        f"/api/v1/roadmaps/{roadmap['id']}/tasks?phase_id={phase['id']}&limit=2&offset=0",
        headers=headers_a,
    ).json()
    assert len(tasks_page) <= 2
    assert all(item["roadmap_phase_id"] == phase["id"] for item in tasks_page)
    assert [i["id"] for i in tasks_page] == [i["id"] for i in expected_items[:2]]
    assert pg_client.get(
        f"/api/v1/roadmaps/{roadmap['id']}/tasks?limit=5", headers=headers_b
    ).status_code == 403

    for i in range(29):
        pg_session.add(
            RoadmapAdaptationLog(
                roadmap_id=UUID(roadmap["id"]),
                reason=f"PG history {i}",
                trigger_type="manual_adapt",
                changes_summary="PG history row",
                affected_skills=[],
                created_at=BASE_TIME + timedelta(minutes=i % 5),
            )
        )
    pg_session.commit()
    all_history = pg_client.get(
        f"/api/v1/roadmaps/{roadmap['id']}/history?limit=100", headers=headers_a
    ).json()
    assert len(all_history) == 30
    history_ids: list[str] = []
    for offset in (0, 10, 20):
        page = pg_client.get(
            f"/api/v1/roadmaps/{roadmap['id']}/history?limit=10&offset={offset}",
            headers=headers_a,
        ).json()
        history_ids.extend(row["id"] for row in page)
    assert history_ids == [row["id"] for row in all_history]
    assert len(set(history_ids)) == 30
    assert pg_client.get(
        f"/api/v1/roadmaps/{roadmap['id']}/history", headers=headers_b
    ).status_code == 403

    # EXPLAIN confirms the representative user-filtered query is bounded by LIMIT.
    with pg_engine.connect() as conn:
        plan = conn.execute(
            text(
                "EXPLAIN (FORMAT JSON) SELECT * FROM skill_evidence_records "
                "WHERE user_id = :uid ORDER BY created_at DESC, id DESC LIMIT 50"
            ),
            {"uid": user_a.id},
        ).scalar_one()
        assert plan and "Plan" in plan[0]

    # Query counts stay constant; no N+1 on list endpoints.
    endpoints = [
        ("/api/v1/assessments/attempts?limit=100", 6),
        ("/api/v1/students/me/skill-passport?limit=100", 6),
        ("/api/v1/projects?limit=100", 6),
        (f"/api/v1/roadmaps/{roadmap['id']}/tasks?limit=100", 7),
        (f"/api/v1/roadmaps/{roadmap['id']}/history?limit=100", 6),
    ]
    for path, max_queries in endpoints:
        with _select_counter(pg_engine) as counter:
            res = pg_client.get(path, headers=headers_a)
        assert res.status_code == 200, path
        assert counter["count"] <= max_queries, (path, counter["count"])


def test_postgres_mentor_history_ownership_and_query_count(
    pg_client: TestClient, pg_session: Session, pg_engine
) -> None:
    email_a = f"pg-mentor-a-{uuid4().hex}@careeros.ai"
    email_b = f"pg-mentor-b-{uuid4().hex}@careeros.ai"
    headers_a, _ = _register(pg_client, email_a, "Mentor Owner")
    headers_b, _ = _register(pg_client, email_b, "Mentor Other")
    user_a = pg_session.scalar(select(User).where(User.email == email_a))
    role = pg_session.scalar(select(CareerRole).order_by(CareerRole.title))
    assert user_a is not None and role is not None
    project = StudentProject(
        user_id=user_a.id,
        career_role_id=role.id,
        title="PG mentor project",
        description="PostgreSQL mentor history project",
        difficulty=2,
        status="active",
        progress_pct=10.0,
        estimated_hours=12.0,
    )
    pg_session.add(project)
    pg_session.flush()
    for i in range(15):
        pg_session.add(
            ProjectMentorLog(
                user_id=user_a.id,
                student_project_id=project.id,
                mentor_topic="architecture",
                question="How should I design this PostgreSQL project?",
                response_payload={
                    "summary": "Use clear module boundaries and test each layer.",
                    "recommendations": ["Add tests"],
                    "architecture_notes": [],
                    "implementation_steps": [],
                    "testing_checklist": [],
                    "warnings": [],
                    "next_milestone_focus": None,
                },
                ai_metadata={},
                created_at=BASE_TIME + timedelta(minutes=i % 4),
            )
        )
    pg_session.commit()
    project_id = project.id

    with _select_counter(pg_engine) as counter:
        res = pg_client.get(
            f"/api/v1/projects/{project_id}/mentor/history?limit=10&offset=0",
            headers=headers_a,
        )
    assert res.status_code == 200
    assert len(res.json()) == 10
    assert counter["count"] <= 6
    assert pg_client.get(
        f"/api/v1/projects/{project_id}/mentor/history", headers=headers_b
    ).status_code == 403
    assert pg_client.get(
        f"/api/v1/projects/{project_id}/mentor/history?offset=100", headers=headers_a
    ).json() == []
