import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.rate_limit import reset_rate_limits
from app.models.student_skill import StudentSkill


@pytest.fixture(autouse=True)
def _clean_limits():
    reset_rate_limits()
    yield
    reset_rate_limits()


@pytest.fixture()
def auth_headers(client: TestClient) -> dict[str, str]:
    payload = {
        "email": "p5_student@careeros.ai",
        "password": "Password123!",
        "full_name": "Phase 5 Student",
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
        "email": "p5_other@careeros.ai",
        "password": "Password123!",
        "full_name": "Other Phase 5 Student",
    }
    client.post("/api/v1/auth/register", json=payload)
    res = client.post(
        "/api/v1/auth/login",
        json={"email": payload["email"], "password": payload["password"]},
    )
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_roadmap_adaptation_preserves_progress_deduplicates_and_is_idempotent(
    client: TestClient,
    auth_headers: dict[str, str],
    seeded_db: Session,
) -> None:
    careers = client.get("/api/v1/careers", headers=auth_headers).json()
    backend_role = next(c for c in careers if c["slug"] == "backend-developer")
    analyst_role = next(c for c in careers if c["slug"] == "data-analyst")

    rm = client.post(
        "/api/v1/roadmaps/generate",
        json={
            "career_role_id": backend_role["id"],
            "weekly_learning_hours": 12,
            "target_timeline_weeks": 12,
        },
        headers=auth_headers,
    ).json()
    rm_id = rm["id"]

    # Complete task 1 and skip task 2 -> must never be touched by adaptations
    t1 = rm["phases"][0]["items"][0]
    t2 = rm["phases"][0]["items"][1]
    assert client.post(f"/api/v1/roadmap-items/{t1['id']}/complete", headers=auth_headers).status_code == 200
    assert (
        client.patch(
            f"/api/v1/roadmap-items/{t2['id']}/status",
            json={"status": "skipped", "skipped_reason": "Already familiar"},
            headers=auth_headers,
        ).status_code
        == 200
    )

    # Adapt with schedule change + career switch + focus skill + idempotency key
    adapt_payload = {
        "reason": "Switching goal to Data Analyst with reduced 8h/wk capacity",
        "new_weekly_learning_hours": 8,
        "new_target_timeline_weeks": 16,
        "new_career_role_id": analyst_role["id"],
        "focus_skill_slugs": ["statistics-probability", "pandas-numpy"],
    }
    r1 = client.post(
        f"/api/v1/roadmaps/{rm_id}/adapt",
        json=adapt_payload,
        headers={**auth_headers, "Idempotency-Key": "adapt-idem-1"},
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["weekly_learning_hours"] == 8
    assert d1["duration_weeks"] == 16
    assert d1["career_role_id"] == analyst_role["id"]
    assert d1["phases"][0]["items"][0]["status"] == "completed"
    assert d1["phases"][0]["items"][1]["status"] == "skipped"
    rev_count_1 = len(d1["revisions"])

    # Replay same idempotency key -> no duplicate revision/adaptation log
    r2 = client.post(
        f"/api/v1/roadmaps/{rm_id}/adapt",
        json=adapt_payload,
        headers={**auth_headers, "Idempotency-Key": "adapt-idem-1"},
    )
    assert r2.status_code == 200
    assert len(r2.json()["revisions"]) == rev_count_1

    # Re-adapting same focus skills without idempotency key does NOT create duplicate remediation tasks
    r3 = client.post(
        f"/api/v1/roadmaps/{rm_id}/adapt",
        json={"focus_skill_slugs": ["statistics-probability", "pandas-numpy"]},
        headers=auth_headers,
    )
    assert r3.status_code == 200
    titles = [item["title"] for ph in r3.json()["phases"] for item in ph["items"]]
    assert titles.count("Targeted Remediation: Statistics & Probability") <= 1


def test_readiness_simulator_pure_deterministic_and_isolated(
    client: TestClient,
    auth_headers: dict[str, str],
    other_headers: dict[str, str],
    seeded_db: Session,
) -> None:
    careers = client.get("/api/v1/careers", headers=auth_headers).json()
    backend_role = next(c for c in careers if c["slug"] == "backend-developer")
    recs = client.get(
        f"/api/v1/projects/recommendations?career_role_id={backend_role['id']}",
        headers=auth_headers,
    ).json()
    tpl_id = recs["recommendations"][0]["template_id"]

    # Confirm user initially has 0 StudentSkill rows
    assert len(seeded_db.scalars(select(StudentSkill)).all()) == 0

    sim_res = client.post(
        "/api/v1/simulator/readiness",
        json={
            "career_role_id": backend_role["id"],
            "scenario_title": "Pass Python Assessment + First Backend Project",
            "skill_adjustments": [
                {"skill_slug": "python", "target_proficiency": 4.5, "simulated_evidence_source": "assessment"}
            ],
            "simulated_project_template_ids": [tpl_id],
            "save_scenario": True,
        },
        headers=auth_headers,
    )
    assert sim_res.status_code == 200
    sim = sim_res.json()
    assert sim["mutates_real_evidence"] is False
    assert "NOT employment probability" in sim["disclaimer"]
    assert sim["projected_readiness_pct"] > sim["current_readiness_pct"]
    assert sim["projected_evidence_coverage_pct"] > sim["current_evidence_coverage_pct"]
    assert sim["scenario_id"] is not None

    # Critical invariant: simulation NEVER mutates real StudentSkill or CareerMatches!
    assert len(seeded_db.scalars(select(StudentSkill)).all()) == 0
    real_skills = client.get("/api/v1/students/me/skills", headers=auth_headers).json()
    assert real_skills == []

    # Compare two alternative scenarios
    comp_res = client.post(
        "/api/v1/simulator/compare",
        json={
            "career_role_id": backend_role["id"],
            "scenarios": [
                {
                    "career_role_id": backend_role["id"],
                    "scenario_title": "Option A: Python only",
                    "skill_adjustments": [{"skill_slug": "python", "target_proficiency": 4.0}],
                },
                {
                    "career_role_id": backend_role["id"],
                    "scenario_title": "Option B: Python + SQL + REST",
                    "skill_adjustments": [
                        {"skill_slug": "python", "target_proficiency": 4.0},
                        {"skill_slug": "sql-databases", "target_proficiency": 4.0},
                        {"skill_slug": "rest-apis", "target_proficiency": 4.0},
                    ],
                },
            ],
        },
        headers=auth_headers,
    )
    assert comp_res.status_code == 200
    results = comp_res.json()["results"]
    assert results[1]["projected_readiness_pct"] > results[0]["projected_readiness_pct"]

    # Ownership protection on saved scenarios
    saved = client.get("/api/v1/simulator/scenarios", headers=auth_headers).json()
    assert len(saved) == 1
    assert (
        client.delete(f"/api/v1/simulator/scenarios/{saved[0]['id']}", headers=other_headers).status_code
        == 403
    )
    assert (
        client.delete(f"/api/v1/simulator/scenarios/{saved[0]['id']}", headers=auth_headers).status_code
        == 204
    )
