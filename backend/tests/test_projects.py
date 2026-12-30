from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.career import Skill
from app.models.portfolio import CareerPortfolio
from app.models.project import ProjectEvidenceSubmission, StudentProject
from app.models.roadmap import RoadmapEvent
from app.models.student_skill import StudentSkill
from app.services.skill_passport import record_github_candidate_evidence


@pytest.fixture()
def auth_headers(client: TestClient) -> dict[str, str]:
    payload = {
        "email": "proj_student@careeros.ai",
        "password": "Password123!",
        "full_name": "Project Student",
    }
    client.post("/api/v1/auth/register", json=payload)
    res = client.post(
        "/api/v1/auth/login",
        json={"email": payload["email"], "password": payload["password"]},
    )
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


@pytest.fixture()
def other_headers(client: TestClient) -> dict[str, str]:
    payload = {
        "email": "proj_other@careeros.ai",
        "password": "Password123!",
        "full_name": "Other Student",
    }
    client.post("/api/v1/auth/register", json=payload)
    res = client.post(
        "/api/v1/auth/login",
        json={"email": payload["email"], "password": payload["password"]},
    )
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_project_recommendations_grounded_and_ranked(
    client: TestClient, auth_headers: dict[str, str], seeded_db: Session
) -> None:
    careers = client.get("/api/v1/careers", headers=auth_headers).json()
    backend_role = next(c for c in careers if c["slug"] == "backend-developer")

    rec_res = client.get(
        f"/api/v1/projects/recommendations?career_role_id={backend_role['id']}",
        headers=auth_headers,
    )
    assert rec_res.status_code == 200
    data = rec_res.json()
    assert data["career_title"] == "Backend Developer"
    assert len(data["recommendations"]) == 3

    first = data["recommendations"][0]
    assert first["career_relevance_score"] >= data["recommendations"][1]["career_relevance_score"]
    assert first["explanation_source"] == "deterministic_fallback"
    assert len(first["milestones"]) >= 3
    assert len(first["skills_developed"]) >= 3

    # Template detail endpoint returns matching template
    tpl_res = client.get(f"/api/v1/projects/templates/{first['template_id']}", headers=auth_headers)
    assert tpl_res.status_code == 200
    assert tpl_res.json()["slug"] == first["slug"]


def test_create_project_idempotency_and_url_validation(
    client: TestClient, auth_headers: dict[str, str], seeded_db: Session
) -> None:
    rec_res = client.get("/api/v1/projects/recommendations", headers=auth_headers).json()
    tpl_id = rec_res["recommendations"][0]["template_id"]

    # Unsafe javascript: URL must be rejected
    bad_res = client.post(
        "/api/v1/projects",
        json={"project_template_id": tpl_id, "repository_url": "javascript:alert(1)"},
        headers=auth_headers,
    )
    assert bad_res.status_code == 422

    idem_headers = {**auth_headers, "Idempotency-Key": "create-proj-key-1"}
    r1 = client.post(
        "/api/v1/projects",
        json={"project_template_id": tpl_id},
        headers=idem_headers,
    )
    r2 = client.post(
        "/api/v1/projects",
        json={"project_template_id": tpl_id},
        headers=idem_headers,
    )
    assert r1.status_code == 201
    assert r2.status_code == 201
    assert r1.json()["id"] == r2.json()["id"]
    assert r1.json()["status"] == "active"
    assert len(r1.json()["milestones"]) >= 3


def test_project_milestones_lifecycle_evidence_and_skill_passport(
    client: TestClient, auth_headers: dict[str, str], seeded_db: Session
) -> None:
    careers = client.get("/api/v1/careers", headers=auth_headers).json()
    backend_role = next(c for c in careers if c["slug"] == "backend-developer")

    # Create active roadmap first to verify Phase 5 evidence event integration hook
    rm_res = client.post(
        "/api/v1/roadmaps/generate",
        json={"career_role_id": backend_role["id"], "weekly_learning_hours": 10, "target_timeline_weeks": 12},
        headers=auth_headers,
    )
    assert rm_res.status_code == 201
    roadmap_id = rm_res.json()["id"]

    rec_res = client.get(
        f"/api/v1/projects/recommendations?career_role_id={backend_role['id']}",
        headers=auth_headers,
    ).json()
    tpl_id = rec_res["recommendations"][0]["template_id"]

    proj = client.post(
        "/api/v1/projects",
        json={"project_template_id": tpl_id},
        headers=auth_headers,
    ).json()
    proj_id = proj["id"]

    # Direct active -> completed is invalid lifecycle transition (409)
    comp_fail = client.patch(
        f"/api/v1/projects/{proj_id}/status",
        json={"status": "completed"},
        headers=auth_headers,
    )
    assert comp_fail.status_code == 409

    # Transition active -> submitted, then submitted -> completed without evidence fails (422)
    sub_state = client.patch(
        f"/api/v1/projects/{proj_id}/status",
        json={"status": "submitted"},
        headers=auth_headers,
    )
    assert sub_state.status_code == 200
    comp_no_ev = client.patch(
        f"/api/v1/projects/{proj_id}/status",
        json={"status": "completed"},
        headers=auth_headers,
    )
    assert comp_no_ev.status_code == 422

    # Cannot submit completion evidence before completing required milestones
    early_ev = client.post(
        f"/api/v1/projects/{proj_id}/evidence",
        json={
            "submission_type": "completion",
            "repository_url": "https://github.com/student/url-shortener",
            "summary": "Implemented initial project skeleton without finishing milestones yet.",
        },
        headers=auth_headers,
    )
    assert early_ev.status_code == 422

    # Complete all milestones -> progress becomes 100.0
    for ms in proj["milestones"]:
        ms_res = client.patch(
            f"/api/v1/project-milestones/{ms['id']}",
            json={"status": "completed", "completion_notes": "Implemented and tested."},
            headers=auth_headers,
        )
        assert ms_res.status_code == 200
        assert ms_res.json()["status"] == "completed"

    refreshed_proj = client.get(f"/api/v1/projects/{proj_id}", headers=auth_headers).json()
    assert refreshed_proj["progress_pct"] == 100.0

    # Submit completion evidence with idempotency
    ev_res = client.post(
        f"/api/v1/projects/{proj_id}/evidence",
        json={
            "submission_type": "completion",
            "repository_url": "https://github.com/student/url-shortener",
            "summary": "Completed indexed URL shortener with FastAPI, PostgreSQL migrations, and full Pytest coverage.",
            "artifacts": ["README.md", "tests/test_api.py"],
        },
        headers={**auth_headers, "Idempotency-Key": "ev-idem-1"},
    )
    assert ev_res.status_code == 201
    assert ev_res.json()["verification_status"] == "verified"

    # Same idempotency key replays safely
    ev_replay = client.post(
        f"/api/v1/projects/{proj_id}/evidence",
        json={
            "submission_type": "completion",
            "repository_url": "https://github.com/student/url-shortener",
            "summary": "Completed indexed URL shortener with FastAPI, PostgreSQL migrations, and full Pytest coverage.",
        },
        headers={**auth_headers, "Idempotency-Key": "ev-idem-1"},
    )
    assert ev_replay.status_code == 201
    assert ev_replay.json()["id"] == ev_res.json()["id"]

    # Different idempotency key triggers duplicate submission guard (409)
    dup_ev = client.post(
        f"/api/v1/projects/{proj_id}/evidence",
        json={
            "submission_type": "completion",
            "repository_url": "https://github.com/student/url-shortener",
            "summary": "Duplicate completion submission attempt should be rejected cleanly.",
        },
        headers={**auth_headers, "Idempotency-Key": "ev-idem-2"},
    )
    assert dup_ev.status_code == 409

    # Skill Passport reflects project_verified records
    passport = client.get("/api/v1/students/me/skill-passport", headers=auth_headers).json()
    assert passport["verified_skills_count"] >= 1
    assert any(r["evidence_source"] == "project_verified" for r in passport["records"])

    # Active roadmap received lightweight meaningful_evidence_recorded hook without regenerating roadmap
    events = list(
        seeded_db.scalars(
            select(RoadmapEvent).where(
                RoadmapEvent.roadmap_id == uuid4() if False else RoadmapEvent.event_type == "meaningful_evidence_recorded"
            )
        ).all()
    )
    assert any(str(ev.roadmap_id) == roadmap_id for ev in events)


def test_github_candidate_evidence_never_auto_verified(
    client: TestClient, auth_headers: dict[str, str], seeded_db: Session
) -> None:
    me_res = client.get("/api/v1/auth/me", headers=auth_headers).json()
    user_id = me_res["id"]
    from uuid import UUID

    python_skill = seeded_db.scalar(select(Skill).where(Skill.slug == "python"))
    assert python_skill is not None

    record_github_candidate_evidence(
        seeded_db,
        user_id=UUID(user_id),
        skill_ids=[python_skill.id],
        repo_full_name="student/demo-repo",
    )
    seeded_db.commit()

    # Must NOT create a verified StudentSkill row
    ss = seeded_db.scalar(
        select(StudentSkill).where(
            StudentSkill.user_id == UUID(user_id),
            StudentSkill.skill_id == python_skill.id,
        )
    )
    assert ss is None

    passport = client.get("/api/v1/students/me/skill-passport", headers=auth_headers).json()
    assert passport["candidate_evidence_count"] == 1
    assert passport["verified_skills_count"] == 0
    rec = passport["records"][0]
    assert rec["verification_status"] == "candidate"
    assert rec["proficiency_level"] is None


def test_project_ownership_isolation_and_archived_lock(
    client: TestClient,
    auth_headers: dict[str, str],
    other_headers: dict[str, str],
    seeded_db: Session,
) -> None:
    rec_res = client.get("/api/v1/projects/recommendations", headers=auth_headers).json()
    tpl_id = rec_res["recommendations"][0]["template_id"]

    proj = client.post(
        "/api/v1/projects",
        json={"project_template_id": tpl_id},
        headers=auth_headers,
    ).json()
    proj_id = proj["id"]
    ms_id = proj["milestones"][0]["id"]

    # Other student cannot read, update status, update milestone, or submit evidence
    assert client.get(f"/api/v1/projects/{proj_id}", headers=other_headers).status_code == 403
    assert (
        client.patch(
            f"/api/v1/projects/{proj_id}/status",
            json={"status": "archived"},
            headers=other_headers,
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/project-milestones/{ms_id}",
            json={"status": "completed"},
            headers=other_headers,
        ).status_code
        == 403
    )

    # Owner archives project -> milestone updates rejected with 409
    arch = client.patch(
        f"/api/v1/projects/{proj_id}/status",
        json={"status": "archived"},
        headers=auth_headers,
    )
    assert arch.status_code == 200
    assert arch.json()["status"] == "archived"

    locked_ms = client.patch(
        f"/api/v1/project-milestones/{ms_id}",
        json={"status": "completed"},
        headers=auth_headers,
    )
    assert locked_ms.status_code == 409


def _create_custom_project_with_milestones(
    client: TestClient,
    headers: dict[str, str],
    *,
    career_role_id: str,
    title: str,
    milestone_count: int = 4,
    target_skill_slugs: list[str] | None = None,
) -> dict:
    payload = {
        "career_role_id": career_role_id,
        "title": title,
        "description": f"{title} description with concrete verifiable scope.",
        "start_immediately": True,
        "target_skill_slugs": target_skill_slugs or [],
        "milestones": [
            {
                "title": f"Milestone {i}",
                "description": f"Deliver milestone {i} with tests and notes.",
                "estimated_hours": 3.0,
            }
            for i in range(1, milestone_count + 1)
        ],
    }
    res = client.post("/api/v1/projects", json=payload, headers=headers)
    assert res.status_code == 201, res.text
    return res.json()


def test_completion_requires_verified_completion_evidence_for_status_and_passport(
    client: TestClient, auth_headers: dict[str, str], seeded_db: Session
) -> None:
    me = client.get("/api/v1/auth/me", headers=auth_headers).json()
    user_id = UUID(me["id"])
    careers = client.get("/api/v1/careers", headers=auth_headers).json()
    career_id = careers[0]["id"]

    python_skill = seeded_db.scalar(select(Skill).where(Skill.slug == "python"))
    assert python_skill is not None
    record_github_candidate_evidence(
        seeded_db,
        user_id=user_id,
        skill_ids=[python_skill.id],
        repo_full_name="student/completion-check",
    )
    seeded_db.commit()
    passport = client.get("/api/v1/students/me/skill-passport", headers=auth_headers).json()
    candidate_record = next(
        r for r in passport["records"] if r["verification_status"] == "candidate"
    )

    project = _create_custom_project_with_milestones(
        client, auth_headers, career_role_id=career_id, title="D5 Evidence Project"
    )
    pid = project["id"]
    for ms in project["milestones"][:2]:
        r = client.patch(
            f"/api/v1/project-milestones/{ms['id']}",
            json={"status": "completed", "completion_notes": "Done."},
            headers=auth_headers,
        )
        assert r.status_code == 200

    sub = client.patch(
        f"/api/v1/projects/{pid}/status",
        json={"status": "submitted"},
        headers=auth_headers,
    )
    assert sub.status_code == 200

    # Pending milestone evidence must not authorize marking the project completed.
    ms_ev = client.post(
        f"/api/v1/projects/{pid}/evidence",
        json={
            "submission_type": "milestone",
            "summary": "Recorded milestone evidence snapshot for review only.",
        },
        headers=auth_headers,
    )
    assert ms_ev.status_code == 201
    assert ms_ev.json()["verification_status"] == "pending"

    no_ev_complete = client.patch(
        f"/api/v1/projects/{pid}/status",
        json={"status": "completed"},
        headers=auth_headers,
    )
    assert no_ev_complete.status_code == 422

    # Passport promotion cannot use a non-completed project.
    promote_submitted = client.post(
        f"/api/v1/students/me/skill-passport/records/{candidate_record['id']}/verify",
        json={"related_project_id": pid},
        headers=auth_headers,
    )
    assert promote_submitted.status_code == 422

    # A legacy completed project without verified completion evidence is rejected.
    legacy = _create_custom_project_with_milestones(
        client, auth_headers, career_role_id=career_id, title="D5 Legacy Project"
    )
    legacy_row = seeded_db.get(StudentProject, UUID(legacy["id"]))
    assert legacy_row is not None
    now = datetime.now(timezone.utc)
    legacy_row.status = "completed"
    legacy_row.completed_at = now
    legacy_row.submitted_at = now
    seeded_db.add(
        ProjectEvidenceSubmission(
            student_project_id=legacy_row.id,
            user_id=user_id,
            submission_type="completion",
            summary="Pending completion submission must not corroborate verification.",
            verification_status="pending",
            submitted_at=now,
        )
    )
    seeded_db.commit()

    promote_legacy = client.post(
        f"/api/v1/students/me/skill-passport/records/{candidate_record['id']}/verify",
        json={"related_project_id": legacy["id"]},
        headers=auth_headers,
    )
    assert promote_legacy.status_code == 422
    assert "verified completion evidence" in promote_legacy.json()["detail"]


def test_verified_completion_normalizes_milestones_progress_portfolio_and_passport(
    client: TestClient, auth_headers: dict[str, str], seeded_db: Session
) -> None:
    me = client.get("/api/v1/auth/me", headers=auth_headers).json()
    user_id = UUID(me["id"])
    careers = client.get("/api/v1/careers", headers=auth_headers).json()
    career_id = careers[0]["id"]

    # Create the portfolio first so completion syncs its cached snapshot automatically.
    portfolio_res = client.get("/api/v1/portfolio", headers=auth_headers)
    assert portfolio_res.status_code == 200

    project = _create_custom_project_with_milestones(
        client,
        auth_headers,
        career_role_id=career_id,
        title="D7 Completion Project",
        target_skill_slugs=["python"],
    )
    pid = project["id"]
    for ms in project["milestones"][:2]:
        r = client.patch(
            f"/api/v1/project-milestones/{ms['id']}",
            json={"status": "completed", "completion_notes": "Done."},
            headers=auth_headers,
        )
        assert r.status_code == 200

    before = client.get(f"/api/v1/projects/{pid}", headers=auth_headers).json()
    assert before["progress_pct"] == 50.0
    assert sum(1 for m in before["milestones"] if m["status"] == "completed") == 2

    ev = client.post(
        f"/api/v1/projects/{pid}/evidence",
        json={
            "submission_type": "completion",
            "repository_url": "https://github.com/student/d7-completion",
            "summary": "Completed project with verified artifacts and tests for D7 check.",
        },
        headers=auth_headers,
    )
    assert ev.status_code == 201
    assert ev.json()["verification_status"] == "verified"

    after = client.get(f"/api/v1/projects/{pid}", headers=auth_headers).json()
    assert after["status"] == "completed"
    assert after["progress_pct"] == 100.0
    assert after["completed_at"] is not None
    assert after["submitted_at"] is not None
    assert all(m["status"] == "completed" for m in after["milestones"])
    assert all(m["completed_at"] is not None for m in after["milestones"])
    assert all(m["completion_notes"] for m in after["milestones"])

    passport = client.get("/api/v1/students/me/skill-passport", headers=auth_headers).json()
    assert any(
        r["evidence_source"] == "project_verified" and r["related_project_id"] == pid
        for r in passport["records"]
    )

    # Cached portfolio snapshot was synced during completion with normalized state.
    seeded_db.expire_all()
    portfolio = seeded_db.scalar(
        select(CareerPortfolio).where(CareerPortfolio.user_id == user_id)
    )
    assert portfolio is not None
    snapshot = portfolio.cached_snapshot or {}
    entry = next(
        p
        for p in snapshot.get("completed_projects", [])
        if p["title"] == "D7 Completion Project"
    )
    assert entry["completed_milestones"] == 4
    assert entry["total_milestones"] == 4
    assert entry["verified_evidence_submitted"] is True

    # update_project_status path also normalizes remaining milestones on completion.
    second = _create_custom_project_with_milestones(
        client, auth_headers, career_role_id=career_id, title="D7 Status Path Project"
    )
    pid2 = second["id"]
    for ms in second["milestones"][:2]:
        r = client.patch(
            f"/api/v1/project-milestones/{ms['id']}",
            json={"status": "completed", "completion_notes": "Done."},
            headers=auth_headers,
        )
        assert r.status_code == 200
    submitted = client.patch(
        f"/api/v1/projects/{pid2}/status",
        json={"status": "submitted"},
        headers=auth_headers,
    )
    assert submitted.status_code == 200
    now = datetime.now(timezone.utc)
    seeded_db.add(
        ProjectEvidenceSubmission(
            student_project_id=UUID(pid2),
            user_id=user_id,
            submission_type="completion",
            summary="Pre-existing verified completion evidence for status transition test.",
            verification_status="verified",
            submitted_at=now,
            verified_at=now,
        )
    )
    seeded_db.commit()

    completed = client.patch(
        f"/api/v1/projects/{pid2}/status",
        json={"status": "completed"},
        headers=auth_headers,
    )
    assert completed.status_code == 200
    body = completed.json()
    assert body["status"] == "completed"
    assert body["progress_pct"] == 100.0
    assert all(m["status"] == "completed" for m in body["milestones"])
    assert all(m["completed_at"] is not None for m in body["milestones"])
