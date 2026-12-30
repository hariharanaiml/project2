"""Subphase 3G-J focused tests: pagination correctness and query efficiency."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from app.models.assessment import AssessmentAttempt
from app.models.career import CareerRole, Skill
from app.models.interview import MockInterviewSession
from app.models.portfolio import PortfolioShareLink
from app.models.project import ProjectMentorLog, SkillEvidenceRecord, StudentProject
from app.models.roadmap import RoadmapAdaptationLog
from app.models.user import User


BASE_TIME = datetime(2026, 2, 1, 12, 0, tzinfo=timezone.utc)


def _register_and_login(
    client: TestClient,
    email: str | None = None,
    full_name: str = "Pagination Student",
) -> tuple[dict[str, str], User]:
    email = email or f"page-{uuid4().hex}@careeros.ai"
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": full_name},
    )
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    me = client.get("/api/v1/auth/me", headers=headers).json()
    from app.core.database import SessionLocal  # noqa: F401  (kept for clarity)

    return headers, me


def _user(db: Session, me: dict) -> User:
    from sqlalchemy import select as sql_select

    user = db.scalar(sql_select(User).where(User.id == UUID(me["id"])))
    assert user is not None
    return user


@contextmanager
def _select_counter(db: Session):
    engine = db.get_bind()
    counter = {"count": 0}

    def before_cursor(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            counter["count"] += 1

    event.listen(engine, "before_cursor_execute", before_cursor)
    try:
        yield counter
    finally:
        event.remove(engine, "before_cursor_execute", before_cursor)


def _seed_attempts(db: Session, user: User, role: CareerRole, count: int) -> list[UUID]:
    attempts: list[AssessmentAttempt] = []
    for i in range(count):
        attempt = AssessmentAttempt(
            user_id=user.id,
            assessment_id=role.assessment.id,
            career_role_id=role.id,
            status="submitted",
            score_percentage=80.0,
            correct_count=8,
            total_questions=10,
            started_at=BASE_TIME + timedelta(minutes=i % 4),
            submitted_at=BASE_TIME + timedelta(minutes=i),
        )
        db.add(attempt)
        attempts.append(attempt)
    db.flush()
    ids = [attempt.id for attempt in attempts]
    db.commit()
    return ids


def _seed_evidence(
    db: Session, user: User, skill: Skill, count: int, *, statuses: tuple[str, ...] = ("verified", "candidate", "self_reported")
) -> None:
    for i in range(count):
        status = statuses[i % len(statuses)]
        db.add(
            SkillEvidenceRecord(
                user_id=user.id,
                skill_id=skill.id,
                evidence_source="assessment_verified" if status == "verified" else status,
                verification_status=status,
                proficiency_level=4.0 if status == "verified" else 1.5,
                confidence=0.9 if status == "verified" else 0.4,
                evidence_reference=f"page-test:{i}",
                notes="pagination evidence row",
                created_at=BASE_TIME + timedelta(minutes=i % 4),
                updated_at=BASE_TIME + timedelta(minutes=i % 4),
            )
        )
    db.commit()


def _seed_projects(db: Session, user: User, role: CareerRole, count: int) -> list[StudentProject]:
    projects: list[StudentProject] = []
    for i in range(count):
        project = StudentProject(
            user_id=user.id,
            career_role_id=role.id,
            title=f"Pagination project {i}",
            description="Pagination test project description",
            difficulty=2,
            status="active" if i % 2 == 0 else "completed",
            progress_pct=10.0,
            estimated_hours=12.0,
            created_at=BASE_TIME + timedelta(minutes=i % 3),
            updated_at=BASE_TIME + timedelta(minutes=i % 3),
        )
        db.add(project)
        projects.append(project)
    db.commit()
    return projects


def _generate_roadmap(client: TestClient, headers: dict[str, str], role: CareerRole) -> dict:
    res = client.post(
        "/api/v1/roadmaps/generate",
        json={
            "career_role_id": str(role.id),
            "weekly_learning_hours": 10,
            "target_timeline_weeks": 12,
        },
        headers=headers,
    )
    assert res.status_code == 201, res.text
    return res.json()


def test_default_pagination_behavior_and_response_compatibility(
    client: TestClient, seeded_db: Session
) -> None:
    headers, me = _register_and_login(client)
    user = _user(seeded_db, me)
    role = seeded_db.scalar(select(CareerRole).order_by(CareerRole.title))
    skill = seeded_db.scalar(select(Skill).order_by(Skill.name))
    assert role is not None and skill is not None

    _seed_attempts(seeded_db, user, role, 25)
    _seed_evidence(seeded_db, user, skill, 60)
    _seed_projects(seeded_db, user, role, 25)

    attempts = client.get("/api/v1/assessments/attempts", headers=headers)
    assert attempts.status_code == 200
    attempts_body = attempts.json()
    assert isinstance(attempts_body, list)
    assert len(attempts_body) == 20
    assert {
        "attempt_id",
        "assessment_id",
        "career_role_id",
        "career_title",
        "status",
        "score_percentage",
        "correct_count",
        "total_questions",
        "started_at",
        "submitted_at",
    } <= set(attempts_body[0])

    passport = client.get("/api/v1/students/me/skill-passport", headers=headers)
    assert passport.status_code == 200
    passport_body = passport.json()
    assert passport_body["total_records"] == 60
    assert len(passport_body["records"]) == 50
    assert {"id", "skill_id", "evidence_source", "verification_status"} <= set(
        passport_body["records"][0]
    )

    history = client.get(
        f"/api/v1/students/me/skill-passport/skills/{skill.id}", headers=headers
    )
    assert history.status_code == 200
    history_body = history.json()
    assert len(history_body["records"]) == 60
    assert "records" in history_body and "skill_name" in history_body

    projects = client.get("/api/v1/projects", headers=headers)
    assert projects.status_code == 200
    assert isinstance(projects.json(), list)
    assert len(projects.json()) == 20


def test_maximum_page_size_and_invalid_pagination_values(
    client: TestClient, seeded_db: Session
) -> None:
    headers, me = _register_and_login(client)
    user = _user(seeded_db, me)
    skill = seeded_db.scalar(select(Skill).order_by(Skill.name))
    assert skill is not None
    _seed_evidence(seeded_db, user, skill, 3)
    role = seeded_db.scalar(select(CareerRole).order_by(CareerRole.title))
    assert role is not None
    roadmap = _generate_roadmap(client, headers, role)

    paths = [
        "/api/v1/assessments/attempts",
        "/api/v1/students/me/skill-passport",
        f"/api/v1/students/me/skill-passport/skills/{skill.id}",
        "/api/v1/projects",
        "/api/v1/roadmaps",
        f"/api/v1/roadmaps/{roadmap['id']}/tasks",
        f"/api/v1/roadmaps/{roadmap['id']}/history",
        "/api/v1/interviews/sessions",
        "/api/v1/github/analyses",
        "/api/v1/portfolio/share-links",
        "/api/v1/simulator/scenarios",
    ]
    for path in paths:
        assert client.get(f"{path}?limit=0", headers=headers).status_code == 422, path
        assert client.get(f"{path}?limit=-1", headers=headers).status_code == 422, path
        assert client.get(f"{path}?limit=1000", headers=headers).status_code == 422, path
        assert client.get(f"{path}?offset=-1", headers=headers).status_code == 422, path
        assert client.get(f"{path}?limit=abc", headers=headers).status_code == 422, path
    # Specific upper bounds are enforced and valid maxima are accepted.
    assert client.get("/api/v1/assessments/attempts?limit=100", headers=headers).status_code == 200
    assert client.get("/api/v1/assessments/attempts?limit=101", headers=headers).status_code == 422
    assert client.get("/api/v1/students/me/skill-passport?limit=200", headers=headers).status_code == 200
    assert client.get("/api/v1/students/me/skill-passport?limit=201", headers=headers).status_code == 422
    assert client.get(
        f"/api/v1/students/me/skill-passport/skills/{skill.id}?limit=200", headers=headers
    ).status_code == 200
    assert client.get(
        f"/api/v1/students/me/skill-passport/skills/{skill.id}?limit=201", headers=headers
    ).status_code == 422
    assert client.get(
        f"/api/v1/roadmaps/{roadmap['id']}/tasks?limit=200", headers=headers
    ).status_code == 200
    assert client.get(
        f"/api/v1/roadmaps/{roadmap['id']}/tasks?limit=201", headers=headers
    ).status_code == 422


def test_stable_ordering_and_no_duplicates_across_pages(
    client: TestClient, seeded_db: Session
) -> None:
    headers, me = _register_and_login(client)
    user = _user(seeded_db, me)
    role = seeded_db.scalar(select(CareerRole).order_by(CareerRole.title))
    assert role is not None
    ids = _seed_attempts(seeded_db, user, role, 25)

    first = client.get("/api/v1/assessments/attempts?limit=25", headers=headers).json()
    second = client.get("/api/v1/assessments/attempts?limit=25", headers=headers).json()
    assert [a["attempt_id"] for a in first] == [a["attempt_id"] for a in second]

    seen: list[str] = []
    for offset in (0, 10, 20):
        page = client.get(
            f"/api/v1/assessments/attempts?limit=10&offset={offset}", headers=headers
        ).json()
        seen.extend(a["attempt_id"] for a in page)
    assert len(seen) == 25
    assert len(set(seen)) == 25
    assert set(seen) == {str(i) for i in ids}
    expected = sorted(first, key=lambda a: (a["started_at"], a["attempt_id"]), reverse=True)
    assert [a["attempt_id"] for a in first] == [a["attempt_id"] for a in expected]


def test_empty_and_out_of_range_pages(client: TestClient, seeded_db: Session) -> None:
    headers, me = _register_and_login(client)
    user = _user(seeded_db, me)
    role = seeded_db.scalar(select(CareerRole).order_by(CareerRole.title))
    skill = seeded_db.scalar(select(Skill).order_by(Skill.name))
    assert role is not None and skill is not None
    _seed_attempts(seeded_db, user, role, 5)
    _seed_evidence(seeded_db, user, skill, 5)
    roadmap = _generate_roadmap(client, headers, role)

    assert client.get("/api/v1/assessments/attempts?offset=100", headers=headers).json() == []
    assert client.get("/api/v1/projects?offset=100", headers=headers).json() == []
    evidence = client.get(
        f"/api/v1/students/me/skill-passport/skills/{skill.id}?offset=100", headers=headers
    ).json()
    assert evidence["records"] == []
    passport = client.get(
        "/api/v1/students/me/skill-passport?offset=100", headers=headers
    ).json()
    assert passport["records"] == []
    assert passport["total_records"] == 5
    assert client.get(
        f"/api/v1/roadmaps/{roadmap['id']}/tasks?offset=100", headers=headers
    ).json() == []
    assert client.get(
        f"/api/v1/roadmaps/{roadmap['id']}/history?offset=100", headers=headers
    ).json() == []

    other_headers, _ = _register_and_login(client)
    assert client.get("/api/v1/assessments/attempts", headers=other_headers).json() == []
    assert client.get("/api/v1/projects", headers=other_headers).json() == []


def test_filtering_and_sorting_combined_with_pagination(
    client: TestClient, seeded_db: Session
) -> None:
    headers, me = _register_and_login(client)
    user = _user(seeded_db, me)
    role = seeded_db.scalar(select(CareerRole).order_by(CareerRole.title))
    assert role is not None
    _seed_attempts(seeded_db, user, role, 25)
    _seed_projects(seeded_db, user, role, 14)

    all_projects = client.get("/api/v1/projects?limit=100", headers=headers).json()
    completed = [p for p in all_projects if p["status"] == "completed"]
    assert len(completed) == 7
    paged_completed: list[str] = []
    for offset in (0, 3, 6):
        res = client.get(
            f"/api/v1/projects?status=completed&limit=3&offset={offset}", headers=headers
        )
        assert res.status_code == 200
        assert all(p["status"] == "completed" for p in res.json())
        paged_completed.extend(p["id"] for p in res.json())
    assert len(paged_completed) == 7
    assert set(paged_completed) == {p["id"] for p in completed}

    roadmap = _generate_roadmap(client, headers, role)
    detail = client.get(f"/api/v1/roadmaps/{roadmap['id']}", headers=headers).json()
    all_tasks = [item for phase in detail["phases"] for item in phase["items"]]
    phase_id = detail["phases"][1]["id"]
    phase_expected = [
        item for phase in detail["phases"] if phase["id"] == phase_id for item in phase["items"]
    ]
    paged: list[str] = []
    for offset in range(0, len(phase_expected) + 4, 2):
        page = client.get(
            f"/api/v1/roadmaps/{roadmap['id']}/tasks?phase_id={phase_id}&limit=2&offset={offset}",
            headers=headers,
        ).json()
        assert all(item["roadmap_phase_id"] == phase_id for item in page)
        paged.extend(item["id"] for item in page)
    assert len(paged) == len(phase_expected)
    assert len(set(paged)) == len(phase_expected)
    assert set(paged) == {item["id"] for item in phase_expected}

    status_expected = [item for item in all_tasks if item["status"] == "pending"]
    paged_pending: list[str] = []
    for offset in range(0, max(len(status_expected), 1), 2):
        page = client.get(
            f"/api/v1/roadmaps/{roadmap['id']}/tasks?status=pending&limit=2&offset={offset}",
            headers=headers,
        ).json()
        assert all(item["status"] == "pending" for item in page)
        paged_pending.extend(item["id"] for item in page)
    assert set(paged_pending) == {item["id"] for item in status_expected}

    # Full sorted task order matches phase sequence then item sequence then id.
    expected_tasks = sorted(
        all_tasks,
        key=lambda i: (
            next(p["sequence_number"] for p in detail["phases"] if p["id"] == i["roadmap_phase_id"]),
            i["sequence_number"],
            i["id"],
        ),
    )
    assert [i["id"] for i in all_tasks] == [i["id"] for i in expected_tasks]


def test_roadmap_history_pagination_ordering_and_ownership(
    client: TestClient, seeded_db: Session
) -> None:
    headers, me = _register_and_login(client)
    user = _user(seeded_db, me)
    role = seeded_db.scalar(select(CareerRole).order_by(CareerRole.title))
    assert role is not None
    roadmap = _generate_roadmap(client, headers, role)
    for i in range(12):
        seeded_db.add(
            RoadmapAdaptationLog(
                roadmap_id=UUID(roadmap["id"]),
                reason=f"History row {i}",
                trigger_type="manual_adapt",
                changes_summary="History test",
                affected_skills=[],
                created_at=BASE_TIME + timedelta(minutes=i % 3),
            )
        )
    seeded_db.commit()

    first = client.get(
        f"/api/v1/roadmaps/{roadmap['id']}/history?limit=5&offset=0", headers=headers
    ).json()
    repeat = client.get(
        f"/api/v1/roadmaps/{roadmap['id']}/history?limit=5&offset=0", headers=headers
    ).json()
    assert [r["id"] for r in first] == [r["id"] for r in repeat]
    all_rows = client.get(
        f"/api/v1/roadmaps/{roadmap['id']}/history?limit=100", headers=headers
    ).json()
    assert len(all_rows) >= 12
    assert [r["id"] for r in all_rows] == [
        r["id"] for r in sorted(all_rows, key=lambda r: (r["created_at"], r["id"]), reverse=True)
    ]
    paged = []
    for offset in (0, 5, 10):
        paged.extend(
            r["id"]
            for r in client.get(
                f"/api/v1/roadmaps/{roadmap['id']}/history?limit=5&offset={offset}",
                headers=headers,
            ).json()
        )
    assert paged == [r["id"] for r in all_rows]

    other_headers, _ = _register_and_login(client)
    assert (
        client.get(f"/api/v1/roadmaps/{roadmap['id']}/history", headers=other_headers).status_code
        == 403
    )
    assert (
        client.get(f"/api/v1/roadmaps/{roadmap['id']}/tasks", headers=other_headers).status_code
        == 403
    )


def test_user_ownership_and_portfolio_privacy_with_pagination(
    client: TestClient, seeded_db: Session
) -> None:
    headers_a, me_a = _register_and_login(client, full_name="Owner A")
    headers_b, me_b = _register_and_login(client, full_name="Owner B")
    user_a = _user(seeded_db, me_a)
    user_b = _user(seeded_db, me_b)
    role = seeded_db.scalar(select(CareerRole).order_by(CareerRole.title))
    skill = seeded_db.scalar(select(Skill).order_by(Skill.name))
    assert role is not None and skill is not None
    _seed_attempts(seeded_db, user_a, role, 25)
    _seed_attempts(seeded_db, user_b, role, 25)
    _seed_evidence(seeded_db, user_a, skill, 8)
    _seed_evidence(seeded_db, user_b, skill, 8)
    _seed_projects(seeded_db, user_a, role, 6)
    _seed_projects(seeded_db, user_b, role, 6)

    a_attempts = client.get("/api/v1/assessments/attempts?limit=100", headers=headers_a).json()
    b_attempts = client.get("/api/v1/assessments/attempts?limit=100", headers=headers_b).json()
    assert len(a_attempts) == 25 and len(b_attempts) == 25
    assert {a["attempt_id"] for a in a_attempts}.isdisjoint({b["attempt_id"] for b in b_attempts})
    assert client.get("/api/v1/assessments/attempts?limit=10&offset=20", headers=headers_a).json()

    a_projects = client.get("/api/v1/projects?limit=100", headers=headers_a).json()
    b_projects = client.get("/api/v1/projects?limit=100", headers=headers_b).json()
    assert {p["id"] for p in a_projects}.isdisjoint({p["id"] for p in b_projects})
    assert all(p["title"].startswith("Pagination project") for p in a_projects)

    # Share links: each user only sees their own rows across pages.
    for i in range(5):
        res = client.post(
            "/api/v1/portfolio/share-links",
            json={"label": f"A link {i}"},
            headers=headers_a,
        )
        assert res.status_code == 201
    for i in range(5):
        res = client.post(
            "/api/v1/portfolio/share-links",
            json={"label": f"B link {i}"},
            headers=headers_b,
        )
        assert res.status_code == 201
    a_links = []
    for offset in (0, 2, 4):
        page = client.get(
            f"/api/v1/portfolio/share-links?limit=2&offset={offset}", headers=headers_a
        ).json()
        assert all(link["label"].startswith("A link") for link in page)
        a_links.extend(link["id"] for link in page)
    assert len(a_links) == 5 and len(set(a_links)) == 5
    b_links = client.get("/api/v1/portfolio/share-links?limit=100", headers=headers_b).json()
    assert all(link["label"].startswith("B link") for link in b_links)
    assert set(a_links).isdisjoint({link["id"] for link in b_links})

    # Public portfolio endpoint is opt-in and still resolves only the token owner.
    update = client.put("/api/v1/portfolio", json={"is_public": True}, headers=headers_a)
    assert update.status_code == 200, update.text
    token_a = client.post(
        "/api/v1/portfolio/share-links",
        json={"label": "A public"},
        headers=headers_a,
    ).json()["share_token"]
    public = client.get(f"/api/v1/public/portfolios/{token_a}")
    assert public.status_code == 200, public.text
    public_body = public.json()
    assert "B link" not in str(public_body)
    assert "@careeros.ai" not in str(public_body)
    assert public_body["student_display_name"] == "Owner A"


def test_large_result_sets_are_paginated_and_counts_are_efficient(
    client: TestClient, seeded_db: Session
) -> None:
    headers, me = _register_and_login(client)
    user = _user(seeded_db, me)
    skill = seeded_db.scalar(select(Skill).order_by(Skill.name))
    role = seeded_db.scalar(select(CareerRole).order_by(CareerRole.title))
    assert skill is not None and role is not None
    _seed_evidence(seeded_db, user, skill, 120)
    _seed_attempts(seeded_db, user, role, 40)

    with _select_counter(seeded_db) as counter:
        passport_res = client.get(
            "/api/v1/students/me/skill-passport?limit=10&offset=0", headers=headers
        )
    passport = passport_res.json()
    assert passport_res.status_code == 200
    assert passport["total_records"] == 120
    assert passport["verified_skills_count"] == 1
    assert passport["candidate_evidence_count"] == 40
    assert passport["self_reported_count"] == 40
    assert len(passport["records"]) == 10
    assert counter["count"] <= 4

    with _select_counter(seeded_db) as counter:
        evidence_res = client.get(
            f"/api/v1/students/me/skill-passport/skills/{skill.id}?limit=10&offset=10",
            headers=headers,
        )
    assert evidence_res.status_code == 200
    assert len(evidence_res.json()["records"]) == 10
    assert counter["count"] <= 5

    with _select_counter(seeded_db) as counter:
        attempts_res = client.get(
            "/api/v1/assessments/attempts?limit=10&offset=20", headers=headers
        )
    assert attempts_res.status_code == 200
    assert len(attempts_res.json()) == 10
    assert counter["count"] <= 3


def test_n_plus_one_query_counts_are_constant_for_list_endpoints(
    client: TestClient, seeded_db: Session
) -> None:
    headers, me = _register_and_login(client)
    user = _user(seeded_db, me)
    role = seeded_db.scalar(select(CareerRole).order_by(CareerRole.title))
    skill = seeded_db.scalar(select(Skill).order_by(Skill.name))
    assert role is not None and skill is not None
    _seed_attempts(seeded_db, user, role, 12)
    _seed_evidence(seeded_db, user, skill, 12)
    projects = _seed_projects(seeded_db, user, role, 12)
    for p in projects[:3]:
        for i in range(4):
            seeded_db.add(
                MockInterviewSession(
                    user_id=user.id,
                    career_role_id=role.id,
                    student_project_id=p.id,
                    difficulty="standard",
                    status="evaluated",
                    question_count=5,
                    overall_score=75.0,
                )
            )
    seeded_db.commit()
    for i in range(8):
        seeded_db.add(
            ProjectMentorLog(
                user_id=user.id,
                student_project_id=projects[0].id,
                mentor_topic="architecture",
                question="How should I test query counts?",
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
            )
        )
    seeded_db.commit()
    roadmap = _generate_roadmap(client, headers, role)

    endpoint_limits = [
        ("/api/v1/assessments/attempts?limit=100", 4),
        ("/api/v1/students/me/skill-passport?limit=100", 4),
        ("/api/v1/projects?limit=100", 4),
        ("/api/v1/interviews/sessions?limit=100", 4),
        (f"/api/v1/projects/{projects[0].id}/mentor/history?limit=100", 4),
        (f"/api/v1/roadmaps/{roadmap['id']}/tasks?limit=100", 4),
        (f"/api/v1/roadmaps/{roadmap['id']}/history?limit=100", 3),
    ]
    for path, max_queries in endpoint_limits:
        with _select_counter(seeded_db) as counter:
            res = client.get(path, headers=headers)
        assert res.status_code == 200, path
        assert counter["count"] <= max_queries, (path, counter["count"])
