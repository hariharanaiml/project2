from datetime import datetime, timedelta, timezone
import json
from uuid import UUID
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.portfolio import PortfolioShareLink


def _register_and_login(client: TestClient, email: str, full_name: str) -> dict[str, str]:
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": full_name},
    )
    res = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_mock_interview_lifecycle_rubric_anti_leak_and_roadmap_hook(
    client: TestClient, seeded_db: Session
) -> None:
    headers = _register_and_login(client, "p6_student@careeros.ai", "Interview Student")
    other = _register_and_login(client, "p6_other@careeros.ai", "Other Interview Student")

    careers = client.get("/api/v1/careers", headers=headers).json()
    backend_role = next(c for c in careers if c["slug"] == "backend-developer")

    # Generate active roadmap + create project so Flow E & project questions execute cleanly
    rm = client.post(
        "/api/v1/roadmaps/generate",
        json={"career_role_id": backend_role["id"], "weekly_learning_hours": 10, "target_timeline_weeks": 12},
        headers=headers,
    ).json()
    recs = client.get(
        f"/api/v1/projects/recommendations?career_role_id={backend_role['id']}",
        headers=headers,
    ).json()
    proj = client.post(
        "/api/v1/projects",
        json={"project_template_id": recs["recommendations"][0]["template_id"]},
        headers=headers,
    ).json()

    # Create mock interview with idempotency
    s1 = client.post(
        "/api/v1/interviews/sessions",
        json={
            "career_role_id": backend_role["id"],
            "student_project_id": proj["id"],
            "difficulty": "standard",
            "question_count": 4,
        },
        headers={**headers, "Idempotency-Key": "iv-create-1"},
    )
    s2 = client.post(
        "/api/v1/interviews/sessions",
        json={
            "career_role_id": backend_role["id"],
            "student_project_id": proj["id"],
            "difficulty": "standard",
            "question_count": 4,
        },
        headers={**headers, "Idempotency-Key": "iv-create-1"},
    )
    assert s1.status_code == 201
    assert s2.status_code == 201
    session = s1.json()
    assert session["id"] == s2.json()["id"]
    assert session["status"] == "in_progress"
    assert len(session["questions"]) == 4

    # Must NOT expose expected_key_points or evaluations before submission
    assert "expected_key_points" not in json.dumps(session["questions"])
    assert session["evaluations"] == []
    assert session["overall_score"] is None

    # Cross-user access strictly rejected
    assert client.get(f"/api/v1/interviews/sessions/{session['id']}", headers=other).status_code == 403

    # Submit answers (mix of strong detailed engineering answer and weak vague answer)
    answers = []
    for idx, q in enumerate(session["questions"]):
        if idx == 0:
            text = (
                f"In {proj['title']}, we designed clean architecture boundaries separating API validation from database "
                "transactions and failure rollback handling across endpoints."
            )
        else:
            text = "I would read the docs and implement a basic function to handle this."
        answers.append({"question_id": q["id"], "answer_text": text})

    eval_res = client.post(
        f"/api/v1/interviews/sessions/{session['id']}/submit",
        json={"answers": answers},
        headers=headers,
    )
    assert eval_res.status_code == 200
    ev = eval_res.json()
    assert ev["status"] == "evaluated"
    assert 1.0 <= ev["overall_score"] <= 5.0
    assert set(ev["rubric_summary"].keys()) == {
        "technical_correctness",
        "conceptual_understanding",
        "problem_solving",
        "practical_application",
        "communication_clarity",
        "project_understanding",
    }
    assert len(ev["evaluations"]) == 4
    assert len(ev["weak_competencies"]) >= 1
    assert ev["ai_metadata"]["fallback_used"] is True

    # Duplicate submission blocked (409)
    dup = client.post(
        f"/api/v1/interviews/sessions/{session['id']}/submit",
        json={"answers": answers},
        headers=headers,
    )
    assert dup.status_code == 409

    # Roadmap adapted from interview weak competencies
    rm_after = client.get(f"/api/v1/roadmaps/{rm['id']}", headers=headers).json()
    assert rm_after["latest_adaptation"] is not None
    assert rm_after["latest_adaptation"]["trigger_type"] == "interview_feedback"


def test_portfolio_privacy_share_links_revocation_expiration_and_sync(
    client: TestClient, seeded_db: Session
) -> None:
    headers = _register_and_login(client, "p7_student@careeros.ai", "Portfolio Student")
    other = _register_and_login(client, "p7_other@careeros.ai", "Other Portfolio Student")

    # Portfolio exists privately by default
    p_res = client.get("/api/v1/portfolio", headers=headers)
    assert p_res.status_code == 200
    assert p_res.json()["is_public"] is False

    # Create share link while private -> public endpoint MUST refuse (404)
    link_res = client.post(
        "/api/v1/portfolio/share-links",
        json={"label": "Hiring Committee", "expires_in_days": 14},
        headers=headers,
    )
    assert link_res.status_code == 201
    share_token = link_res.json()["share_token"]
    link_id = link_res.json()["id"]
    assert client.get(f"/api/v1/public/portfolios/{share_token}").status_code == 404

    # List share links never leaks raw share_token
    links_list = client.get("/api/v1/portfolio/share-links", headers=headers).json()
    assert len(links_list) == 1
    assert share_token not in json.dumps(links_list)

    # Complete an assessment so verified skills + assessments appear in synced portfolio (Flow F)
    careers = client.get("/api/v1/careers", headers=headers).json()
    backend_role = next(c for c in careers if c["slug"] == "backend-developer")
    assmt = client.get(f"/api/v1/careers/{backend_role['id']}/assessment", headers=headers).json()
    attempt = client.post(f"/api/v1/assessments/{assmt['id']}/attempts", headers=headers).json()
    sub = client.post(
        f"/api/v1/assessments/attempts/{attempt['attempt_id']}/submit",
        json={
            "answers": [
                {"question_id": q["id"], "selected_option_index": 0}
                for q in assmt["questions"]
            ]
        },
        headers=headers,
    )
    assert sub.status_code == 200

    # Enable public visibility + inspect privacy-filtered public output
    upd = client.put(
        "/api/v1/portfolio",
        json={
            "headline": "Backend Engineering Evidence Portfolio",
            "bio": "Focused on reliable PostgreSQL + FastAPI systems.",
            "target_career_id": backend_role["id"],
            "is_public": True,
        },
        headers=headers,
    )
    assert upd.status_code == 200
    assert len(upd.json()["contents"]["verified_skills"]) >= 1

    pub = client.get(f"/api/v1/public/portfolios/{share_token}")
    assert pub.status_code == 200
    pub_data = pub.json()
    assert pub_data["student_display_name"] == "Portfolio Student"
    assert len(pub_data["verified_skills"]) >= 1
    assert len(pub_data["assessments"]) == 1
    assert pub_data["readiness_summary"]["career_title"] == "Backend Developer"
    assert "NOT employment probability" in pub_data["readiness_summary"]["disclaimer"]

    # CRITICAL PRIVACY CHECK: public output must NEVER contain student email, user_id, or internal tokens
    pub_dump = json.dumps(pub_data)
    assert "p7_student@careeros.ai" not in pub_dump
    assert upd.json()["user_id"] not in pub_dump
    assert upd.json()["id"] not in pub_dump

    # Expired link rejected
    link_row = seeded_db.scalar(select(PortfolioShareLink).where(PortfolioShareLink.id == UUID(link_id)))
    assert link_row is not None
    link_row.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
    seeded_db.commit()
    assert client.get(f"/api/v1/public/portfolios/{share_token}").status_code == 404

    # Reset expiry, test cross-user revocation block & owner revocation
    link_row.expires_at = datetime.now(timezone.utc) + timedelta(days=7)
    seeded_db.commit()
    assert client.delete(f"/api/v1/portfolio/share-links/{link_id}", headers=other).status_code == 403

    rev = client.delete(f"/api/v1/portfolio/share-links/{link_id}", headers=headers)
    assert rev.status_code == 200
    assert rev.json()["is_revoked"] is True
    assert client.get(f"/api/v1/public/portfolios/{share_token}").status_code == 404
