import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def auth_headers(client: TestClient) -> dict[str, str]:
    payload = {
        "email": "student_test@careeros.ai",
        "password": "Password123!",
        "full_name": "Initial Student",
    }
    client.post("/api/v1/auth/register", json=payload)
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": payload["email"], "password": payload["password"]},
    )
    token = login_res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def second_user_headers(client: TestClient) -> dict[str, str]:
    payload = {
        "email": "second_user@careeros.ai",
        "password": "Password123!",
        "full_name": "Second User",
    }
    client.post("/api/v1/auth/register", json=payload)
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": payload["email"], "password": payload["password"]},
    )
    token = login_res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_get_my_profile_success(client: TestClient, auth_headers: dict[str, str]) -> None:
    res = client.get("/api/v1/students/me", headers=auth_headers)
    assert res.status_code == 200
    data = res.json()
    assert data["full_name"] == "Initial Student"
    assert data["onboarding_completed"] is False
    assert "interests" in data
    assert "self_reported_skills" in data


def test_get_my_profile_unauthenticated(client: TestClient) -> None:
    res = client.get("/api/v1/students/me")
    assert res.status_code == 401
    assert res.json()["detail"] == "Not authenticated"


def test_update_my_profile(client: TestClient, auth_headers: dict[str, str]) -> None:
    update_data = {
        "full_name": "Updated Name",
        "education_level": "Undergraduate",
        "degree": "B.Tech",
        "specialization": "Computer Science",
        "institution": "National Institute of Tech",
        "graduation_year": 2026,
        "current_year_of_study": 3,
        "interests": ["Web Development", "Artificial Intelligence"],
        "self_reported_skills": ["Python", "React", "TypeScript"],
        "preferred_career": "Full Stack Engineer",
        "weekly_learning_hours": 15,
        "target_timeline": "6 months",
    }
    res = client.put("/api/v1/students/me", headers=auth_headers, json=update_data)
    assert res.status_code == 200
    data = res.json()
    assert data["full_name"] == "Updated Name"
    assert data["education_level"] == "Undergraduate"
    assert data["degree"] == "B.Tech"
    assert data["interests"] == ["Web Development", "Artificial Intelligence"]
    assert data["self_reported_skills"] == ["Python", "React", "TypeScript"]
    assert data["weekly_learning_hours"] == 15

    # Verify that get_my_profile returns updated values
    check_res = client.get("/api/v1/students/me", headers=auth_headers)
    assert check_res.status_code == 200
    assert check_res.json()["institution"] == "National Institute of Tech"


def test_cross_user_profile_isolation(
    client: TestClient,
    auth_headers: dict[str, str],
    second_user_headers: dict[str, str],
) -> None:
    # User 1 sets their profile
    client.put(
        "/api/v1/students/me",
        headers=auth_headers,
        json={"preferred_career": "AI Engineer", "institution": "College A"},
    )

    # User 2 sets their profile
    client.put(
        "/api/v1/students/me",
        headers=second_user_headers,
        json={"preferred_career": "Security Analyst", "institution": "College B"},
    )

    # User 1 profile check
    res1 = client.get("/api/v1/students/me", headers=auth_headers)
    assert res1.json()["preferred_career"] == "AI Engineer"
    assert res1.json()["institution"] == "College A"

    # User 2 profile check
    res2 = client.get("/api/v1/students/me", headers=second_user_headers)
    assert res2.json()["preferred_career"] == "Security Analyst"
    assert res2.json()["institution"] == "College B"

    # User 1 ID is distinct from User 2 ID
    assert res1.json()["user_id"] != res2.json()["user_id"]
    assert res1.json()["id"] != res2.json()["id"]


def test_onboarding_status_flow(client: TestClient, auth_headers: dict[str, str]) -> None:
    # Initially incomplete
    status_res = client.get("/api/v1/students/me/onboarding-status", headers=auth_headers)
    assert status_res.status_code == 200
    assert status_res.json()["has_profile"] is True
    assert status_res.json()["onboarding_completed"] is False


def test_complete_onboarding_success(client: TestClient, auth_headers: dict[str, str]) -> None:
    onboarding_payload = {
        "full_name": "Graduating Senior",
        "education_level": "Undergraduate",
        "degree": "B.S. Software Engineering",
        "specialization": "Distributed Systems",
        "institution": "State University",
        "graduation_year": 2026,
        "current_year_of_study": 4,
        "interests": ["Cloud Computing", "Backend Development"],
        "self_reported_skills": ["Python", "Docker", "SQL"],
        "preferred_career": "Cloud Solutions Architect",
        "weekly_learning_hours": 20,
        "target_timeline": "3 months",
    }
    complete_res = client.post(
        "/api/v1/students/me/complete-onboarding",
        headers=auth_headers,
        json=onboarding_payload,
    )
    assert complete_res.status_code == 200
    data = complete_res.json()
    assert data["onboarding_completed"] is True
    assert data["preferred_career"] == "Cloud Solutions Architect"

    # Check status endpoint now reports completed
    status_res = client.get("/api/v1/students/me/onboarding-status", headers=auth_headers)
    assert status_res.status_code == 200
    assert status_res.json()["onboarding_completed"] is True

    # Check /auth/me also reflects onboarding completion
    me_res = client.get("/api/v1/auth/me", headers=auth_headers)
    assert me_res.status_code == 200
    assert me_res.json()["onboarding_completed"] is True


def test_complete_onboarding_validation_failure(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    # Missing required field 'interests' and invalid graduation_year
    invalid_payload = {
        "full_name": "A",  # too short
        "education_level": "Undergraduate",
        "degree": "B.S.",
        "institution": "University",
        "graduation_year": 1800,  # invalid year
        "current_year_of_study": 12,  # out of bounds
        "interests": [],  # requires at least 1
        "preferred_career": "DevOps",
        "weekly_learning_hours": 150,  # over max 80
        "target_timeline": "1 year",
    }
    res = client.post(
        "/api/v1/students/me/complete-onboarding",
        headers=auth_headers,
        json=invalid_payload,
    )
    assert res.status_code == 422

    # Status must still be incomplete
    status_res = client.get("/api/v1/students/me/onboarding-status", headers=auth_headers)
    assert status_res.json()["onboarding_completed"] is False


def test_logout_endpoint(client: TestClient) -> None:
    res = client.post("/api/v1/auth/logout")
    assert res.status_code == 200
    assert "message" in res.json()
