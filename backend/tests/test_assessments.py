from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session


@pytest.fixture()
def auth_headers(client: TestClient) -> dict[str, str]:
    payload = {
        "email": "assessment_tester@careeros.ai",
        "password": "Password123!",
        "full_name": "Assessment Student",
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
        "email": "assessment_second@careeros.ai",
        "password": "Password123!",
        "full_name": "Second Assessment Student",
    }
    client.post("/api/v1/auth/register", json=payload)
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": payload["email"], "password": payload["password"]},
    )
    token = login_res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_get_assessment_questions_never_exposes_answers(
    client: TestClient, auth_headers: dict[str, str], seeded_db: Session
) -> None:
    careers = client.get("/api/v1/careers", headers=auth_headers).json()
    career_id = careers[0]["id"]

    res = client.get(f"/api/v1/careers/{career_id}/assessment", headers=auth_headers)
    assert res.status_code == 200
    data = res.json()
    assert data["question_count"] == 8
    assert len(data["questions"]) == 8

    for q in data["questions"]:
        assert "prompt" in q
        assert "options" in q
        assert len(q["options"]) == 4
        # Crucial security requirement: correct_option_index and explanation must NOT be present
        assert "correct_option_index" not in q
        assert "explanation" not in q


def test_start_and_submit_assessment(
    client: TestClient, auth_headers: dict[str, str], seeded_db: Session
) -> None:
    careers = client.get("/api/v1/careers", headers=auth_headers).json()
    career_id = careers[0]["id"]

    # 1. Fetch questions
    assessment = client.get(f"/api/v1/careers/{career_id}/assessment", headers=auth_headers).json()
    assessment_id = assessment["id"]

    # 2. Start attempt
    attempt_res = client.post(f"/api/v1/assessments/{assessment_id}/attempts", headers=auth_headers)
    assert attempt_res.status_code == 201
    attempt_data = attempt_res.json()
    attempt_id = attempt_data["attempt_id"]
    assert attempt_data["status"] == "in_progress"
    assert attempt_data["total_questions"] == 8

    # 3. Submit answers (choose option 0 for all, which matches our seed data's correct_option_index = 0)
    answers_payload = [
        {"question_id": q["id"], "selected_option_index": 0}
        for q in assessment["questions"]
    ]
    submit_res = client.post(
        f"/api/v1/assessments/attempts/{attempt_id}/submit",
        json={"answers": answers_payload},
        headers=auth_headers,
    )
    assert submit_res.status_code == 200
    result = submit_res.json()
    assert result["status"] == "submitted"
    assert result["score_percentage"] == 100.0
    assert result["correct_count"] == 8
    assert len(result["skill_breakdown"]) > 0
    assert len(result["answers"]) == 8

    # After submission, result includes explanations and verified answer keys
    for ans in result["answers"]:
        assert ans["is_correct"] is True
        assert ans["explanation"] != ""

    # 4. Attempt history should reflect submitted attempt
    history_res = client.get("/api/v1/assessments/attempts", headers=auth_headers)
    assert history_res.status_code == 200
    history = history_res.json()
    assert len(history) == 1
    assert history[0]["attempt_id"] == attempt_id
    assert history[0]["status"] == "submitted"
    assert history[0]["score_percentage"] == 100.0


def test_submit_partial_answers_rejected(
    client: TestClient, auth_headers: dict[str, str], seeded_db: Session
) -> None:
    careers = client.get("/api/v1/careers", headers=auth_headers).json()
    career_id = careers[0]["id"]
    assessment = client.get(f"/api/v1/careers/{career_id}/assessment", headers=auth_headers).json()

    attempt_res = client.post(f"/api/v1/assessments/{assessment['id']}/attempts", headers=auth_headers)
    attempt_id = attempt_res.json()["attempt_id"]

    # Only answer 1 question out of 8
    incomplete_answers = [{"question_id": assessment["questions"][0]["id"], "selected_option_index": 1}]
    submit_res = client.post(
        f"/api/v1/assessments/attempts/{attempt_id}/submit",
        json={"answers": incomplete_answers},
        headers=auth_headers,
    )
    assert submit_res.status_code == 422
    assert "All assessment questions must be answered" in submit_res.json()["detail"]


def test_cannot_submit_attempt_twice(
    client: TestClient, auth_headers: dict[str, str], seeded_db: Session
) -> None:
    careers = client.get("/api/v1/careers", headers=auth_headers).json()
    career_id = careers[0]["id"]
    assessment = client.get(f"/api/v1/careers/{career_id}/assessment", headers=auth_headers).json()

    attempt_res = client.post(f"/api/v1/assessments/{assessment['id']}/attempts", headers=auth_headers)
    attempt_id = attempt_res.json()["attempt_id"]

    answers_payload = [
        {"question_id": q["id"], "selected_option_index": 0}
        for q in assessment["questions"]
    ]
    # First submit succeeds
    client.post(
        f"/api/v1/assessments/attempts/{attempt_id}/submit",
        json={"answers": answers_payload},
        headers=auth_headers,
    )

    # Second submit must be rejected
    second_submit = client.post(
        f"/api/v1/assessments/attempts/{attempt_id}/submit",
        json={"answers": answers_payload},
        headers=auth_headers,
    )
    assert second_submit.status_code == 409
    assert "already been submitted" in second_submit.json()["detail"]


def test_cross_user_attempt_isolation(
    client: TestClient,
    auth_headers: dict[str, str],
    second_user_headers: dict[str, str],
    seeded_db: Session,
) -> None:
    careers = client.get("/api/v1/careers", headers=auth_headers).json()
    assessment = client.get(f"/api/v1/careers/{careers[0]['id']}/assessment", headers=auth_headers).json()

    # User A starts an attempt
    attempt_res = client.post(f"/api/v1/assessments/{assessment['id']}/attempts", headers=auth_headers)
    attempt_id = attempt_res.json()["attempt_id"]

    # User B attempts to access User A's attempt -> must be 403 Forbidden
    cross_get = client.get(f"/api/v1/assessments/attempts/{attempt_id}", headers=second_user_headers)
    assert cross_get.status_code == 403
    assert "Not authorized" in cross_get.json()["detail"]

    # User B attempts to submit User A's attempt -> must be 403 Forbidden
    cross_submit = client.post(
        f"/api/v1/assessments/attempts/{attempt_id}/submit",
        json={"answers": [{"question_id": assessment["questions"][0]["id"], "selected_option_index": 0}]},
        headers=second_user_headers,
    )
    assert cross_submit.status_code == 403
