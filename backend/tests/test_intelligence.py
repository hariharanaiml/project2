import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session


@pytest.fixture()
def auth_headers(client: TestClient) -> dict[str, str]:
    payload = {
        "email": "intelligence_student@careeros.ai",
        "password": "Password123!",
        "full_name": "Intelligence Student",
    }
    client.post("/api/v1/auth/register", json=payload)
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": payload["email"], "password": payload["password"]},
    )
    token = login_res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_empty_student_skills_before_evidence(
    client: TestClient, auth_headers: dict[str, str], seeded_db: Session
) -> None:
    res = client.get("/api/v1/students/me/skills", headers=auth_headers)
    assert res.status_code == 200
    assert res.json() == []


def test_self_reported_skills_from_onboarding_appear_unverified(
    client: TestClient, auth_headers: dict[str, str], seeded_db: Session
) -> None:
    # 1. Complete onboarding with self-reported skills
    onboarding_payload = {
        "full_name": "Intelligence Student",
        "education_level": "Undergraduate",
        "degree": "B.S. CS",
        "specialization": "Data Science",
        "institution": "University Tech",
        "graduation_year": 2025,
        "current_year_of_study": 3,
        "interests": ["Data Science", "Machine Learning"],
        "self_reported_skills": ["Python", "SQL", "Pandas"],
        "preferred_career": "Data Analyst",
        "weekly_learning_hours": 12,
        "target_timeline": "6 months",
    }
    onb_res = client.post("/api/v1/students/me/complete-onboarding", json=onboarding_payload, headers=auth_headers)
    assert onb_res.status_code == 200

    # 2. GET /me/skills should show self-reported unverified baseline
    skills_res = client.get("/api/v1/students/me/skills", headers=auth_headers)
    assert skills_res.status_code == 200
    skills = skills_res.json()
    assert len(skills) >= 2

    for s in skills:
        assert s["is_verified"] is False
        assert s["evidence_source"] == "self_reported"
        assert s["proficiency_level"] == 1.5


def test_career_matching_and_skill_gaps_e2e(
    client: TestClient, auth_headers: dict[str, str], seeded_db: Session
) -> None:
    # 1. Onboard student targeting Data Analyst
    onboarding_payload = {
        "full_name": "Data Aspirant",
        "education_level": "B.Tech",
        "degree": "Computer Science",
        "specialization": "Analytics",
        "institution": "Tech Institute",
        "graduation_year": 2026,
        "current_year_of_study": 2,
        "interests": ["Data Analytics", "SQL", "Visualization"],
        "self_reported_skills": ["SQL", "Pandas"],
        "preferred_career": "Data Analyst",
        "weekly_learning_hours": 15,
        "target_timeline": "3 months",
    }
    client.post("/api/v1/students/me/complete-onboarding", json=onboarding_payload, headers=auth_headers)

    # 2. Get initial career matches
    matches_res = client.get("/api/v1/students/me/career-matches", headers=auth_headers)
    assert matches_res.status_code == 200
    matches_data = matches_res.json()
    assert "disclaimer" in matches_data
    matches = matches_data["matches"]
    assert len(matches) == 6

    # Top match should be Data Analyst due to matching title, preferred career bonus, and skills
    top_match = matches[0]
    assert top_match["title"] == "Data Analyst"
    assert top_match["score_breakdown"]["preferred_career_bonus"] == 100.0

    # 3. Check skill gaps for Data Analyst before assessment
    data_analyst_id = top_match["career_role_id"]
    gap_res = client.get(f"/api/v1/students/me/career-matches/{data_analyst_id}/skill-gaps", headers=auth_headers)
    assert gap_res.status_code == 200
    gap_data = gap_res.json()
    assert gap_data["career_title"] == "Data Analyst"
    assert len(gap_data["skills"]) > 0
    assert gap_data["insights"]["source"] in ["llm", "deterministic_fallback"]

    # 4. Take Data Analyst Assessment and achieve high score
    assessment = client.get(f"/api/v1/careers/{data_analyst_id}/assessment", headers=auth_headers).json()
    attempt = client.post(f"/api/v1/assessments/{assessment['id']}/attempts", headers=auth_headers).json()

    answers_payload = [
        {"question_id": q["id"], "selected_option_index": 0}
        for q in assessment["questions"]
    ]
    submit_res = client.post(
        f"/api/v1/assessments/attempts/{attempt['attempt_id']}/submit",
        json={"answers": answers_payload},
        headers=auth_headers,
    )
    assert submit_res.status_code == 200

    # 5. Check that skills are now updated to verified
    updated_skills_res = client.get("/api/v1/students/me/skills", headers=auth_headers)
    verified_skills = [s for s in updated_skills_res.json() if s["is_verified"]]
    assert len(verified_skills) > 0
    for vs in verified_skills:
        assert vs["proficiency_level"] >= 3.0
        assert vs["evidence_source"] in ["assessment", "mixed"]

    # 6. Check updated skill gap: readiness should increase and gaps shrink
    updated_gap_res = client.get(
        f"/api/v1/students/me/career-matches/{data_analyst_id}/skill-gaps",
        headers=auth_headers,
    )
    assert updated_gap_res.status_code == 200
    updated_gap = updated_gap_res.json()
    assert updated_gap["readiness_alignment_pct"] > gap_data["readiness_alignment_pct"]
    assert updated_gap["overall_gap_score"] < gap_data["overall_gap_score"]
