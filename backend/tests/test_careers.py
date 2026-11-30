from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session


@pytest.fixture()
def auth_headers(client: TestClient) -> dict[str, str]:
    payload = {
        "email": "career_tester@careeros.ai",
        "password": "Password123!",
        "full_name": "Career Tester",
    }
    client.post("/api/v1/auth/register", json=payload)
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": payload["email"], "password": payload["password"]},
    )
    token = login_res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_list_careers_unauthenticated(client: TestClient) -> None:
    res = client.get("/api/v1/careers")
    assert res.status_code == 401
    assert res.json()["detail"] == "Not authenticated"


def test_list_careers_seeded(client: TestClient, auth_headers: dict[str, str], seeded_db: Session) -> None:
    res = client.get("/api/v1/careers", headers=auth_headers)
    assert res.status_code == 200
    careers = res.json()
    assert len(careers) == 6

    titles = {c["title"] for c in careers}
    assert "Full Stack Developer" in titles
    assert "Backend Developer" in titles
    assert "Data Analyst" in titles
    assert "Data Engineer" in titles
    assert "AI/ML Engineer" in titles
    assert "Cloud Engineer" in titles

    for c in careers:
        assert c["has_assessment"] is True
        assert len(c["top_skills"]) > 0
        assert len(c["typical_tools"]) > 0


def test_filter_careers_by_category(client: TestClient, auth_headers: dict[str, str], seeded_db: Session) -> None:
    res = client.get("/api/v1/careers?category=Software Engineering", headers=auth_headers)
    assert res.status_code == 200
    careers = res.json()
    assert len(careers) == 2
    for c in careers:
        assert c["category"] == "Software Engineering"


def test_search_careers_by_keyword(client: TestClient, auth_headers: dict[str, str], seeded_db: Session) -> None:
    res = client.get("/api/v1/careers?search=cloud", headers=auth_headers)
    assert res.status_code == 200
    careers = res.json()
    assert len(careers) >= 1
    titles = [c["title"] for c in careers]
    assert "Cloud Engineer" in titles


def test_get_career_detail_success(client: TestClient, auth_headers: dict[str, str], seeded_db: Session) -> None:
    list_res = client.get("/api/v1/careers", headers=auth_headers)
    careers = list_res.json()
    career_id = careers[0]["id"]

    res = client.get(f"/api/v1/careers/{career_id}", headers=auth_headers)
    assert res.status_code == 200
    detail = res.json()
    assert detail["id"] == career_id
    assert len(detail["responsibilities"]) > 0
    assert len(detail["recommended_beginner_knowledge"]) > 0
    assert len(detail["example_projects"]) > 0
    assert len(detail["required_skills"]) > 0
    assert detail["question_count"] == 8
    assert detail["assessment_id"] is not None


def test_get_career_detail_not_found(client: TestClient, auth_headers: dict[str, str], seeded_db: Session) -> None:
    res = client.get(f"/api/v1/careers/{uuid4()}", headers=auth_headers)
    assert res.status_code == 404
    assert res.json()["detail"] == "Career role not found"


def test_get_career_skills(client: TestClient, auth_headers: dict[str, str], seeded_db: Session) -> None:
    list_res = client.get("/api/v1/careers", headers=auth_headers)
    career_id = list_res.json()[0]["id"]

    res = client.get(f"/api/v1/careers/{career_id}/skills", headers=auth_headers)
    assert res.status_code == 200
    skills = res.json()
    assert len(skills) >= 6
    for s in skills:
        assert 1 <= s["required_proficiency"] <= 5
        assert 0 < s["importance_weight"] <= 1.0
        assert s["importance_label"] in ["Critical", "High", "Moderate", "Supporting"]


def test_list_all_skills(client: TestClient, auth_headers: dict[str, str], seeded_db: Session) -> None:
    res = client.get("/api/v1/skills", headers=auth_headers)
    assert res.status_code == 200
    skills = res.json()
    assert len(skills) == 25
    slugs = {s["slug"] for s in skills}
    assert "python" in slugs
    assert "react" in slugs
    assert "sql-databases" in slugs
