from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.services.roadmap_engine import calculate_skill_priority
from app.services.roadmap_resources import validate_resource_url


@pytest.fixture()
def auth_headers(client: TestClient) -> dict[str, str]:
    payload = {
        "email": "roadmap_student@careeros.ai",
        "password": "Password123!",
        "full_name": "Roadmap Student",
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
        "email": "roadmap_other@careeros.ai",
        "password": "Password123!",
        "full_name": "Other Student",
    }
    client.post("/api/v1/auth/register", json=payload)
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": payload["email"], "password": payload["password"]},
    )
    token = login_res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_generate_roadmap_unauthenticated(client: TestClient, seeded_db: Session) -> None:
    res = client.post(
        "/api/v1/roadmaps/generate",
        json={"career_role_id": str(uuid4())},
    )
    assert res.status_code == 401


def test_generate_roadmap_invalid_career(
    client: TestClient, auth_headers: dict[str, str], seeded_db: Session
) -> None:
    res = client.post(
        "/api/v1/roadmaps/generate",
        json={"career_role_id": str(uuid4()), "weekly_learning_hours": 10, "target_timeline_weeks": 12},
        headers=auth_headers,
    )
    assert res.status_code == 404


def test_generate_and_retrieve_roadmap_with_constraints(
    client: TestClient, auth_headers: dict[str, str], seeded_db: Session
) -> None:
    careers = client.get("/api/v1/careers", headers=auth_headers).json()
    backend_role = next(c for c in careers if c["slug"] == "backend-developer")

    res = client.post(
        "/api/v1/roadmaps/generate",
        json={
            "career_role_id": backend_role["id"],
            "weekly_learning_hours": 8,
            "target_timeline_weeks": 12,
        },
        headers=auth_headers,
    )
    assert res.status_code == 201
    roadmap = res.json()
    assert roadmap["career_title"] == "Backend Developer"
    assert roadmap["weekly_learning_hours"] == 8
    assert roadmap["duration_weeks"] == 12
    assert roadmap["status"] == "active"
    assert len(roadmap["phases"]) == 4

    # Verify practical project milestone exists in Phase 4
    phase4_items = roadmap["phases"][3]["items"]
    assert any(item["task_type"] == "project" for item in phase4_items)

    # Verify weekly workload does not exceed weekly_learning_hours
    assert roadmap["stats"]["weekly_workload_hours"] <= 8.0

    # Verify active endpoint returns same roadmap
    active_res = client.get("/api/v1/roadmaps/active", headers=auth_headers)
    assert active_res.status_code == 200
    assert active_res.json()["id"] == roadmap["id"]


def test_duplicate_generation_archives_previous_active_roadmap(
    client: TestClient, auth_headers: dict[str, str], seeded_db: Session
) -> None:
    careers = client.get("/api/v1/careers", headers=auth_headers).json()
    role_id = careers[0]["id"]

    r1 = client.post(
        "/api/v1/roadmaps/generate",
        json={"career_role_id": role_id, "weekly_learning_hours": 10, "target_timeline_weeks": 8},
        headers=auth_headers,
    ).json()
    r2 = client.post(
        "/api/v1/roadmaps/generate",
        json={"career_role_id": role_id, "weekly_learning_hours": 12, "target_timeline_weeks": 12},
        headers=auth_headers,
    ).json()

    assert r1["id"] != r2["id"]
    old_detail = client.get(f"/api/v1/roadmaps/{r1['id']}", headers=auth_headers).json()
    assert old_detail["status"] == "archived"

    all_roadmaps = client.get("/api/v1/roadmaps", headers=auth_headers).json()
    active_count = sum(1 for r in all_roadmaps if r["status"] == "active")
    assert active_count == 1


def test_task_completion_progress_and_no_auto_verified_skill(
    client: TestClient, auth_headers: dict[str, str], seeded_db: Session
) -> None:
    careers = client.get("/api/v1/careers", headers=auth_headers).json()
    role_id = careers[0]["id"]

    roadmap = client.post(
        "/api/v1/roadmaps/generate",
        json={"career_role_id": role_id, "weekly_learning_hours": 10, "target_timeline_weeks": 12},
        headers=auth_headers,
    ).json()

    first_item = roadmap["phases"][0]["items"][0]
    second_item = roadmap["phases"][0]["items"][1]

    # Mark first item in_progress, then complete
    in_prog_res = client.patch(
        f"/api/v1/roadmap-items/{first_item['id']}/status",
        json={"status": "in_progress"},
        headers=auth_headers,
    )
    assert in_prog_res.status_code == 200
    assert in_prog_res.json()["status"] == "in_progress"

    comp_res = client.post(
        f"/api/v1/roadmap-items/{first_item['id']}/complete",
        headers=auth_headers,
    )
    assert comp_res.status_code == 200
    assert comp_res.json()["status"] == "completed"
    assert comp_res.json()["completed_at"] is not None

    # Skip second item -> must NOT count as completed
    skip_res = client.patch(
        f"/api/v1/roadmap-items/{second_item['id']}/status",
        json={"status": "skipped", "skipped_reason": "Already familiar"},
        headers=auth_headers,
    )
    assert skip_res.status_code == 200
    assert skip_res.json()["status"] == "skipped"

    updated_rm = client.get(f"/api/v1/roadmaps/{roadmap['id']}", headers=auth_headers).json()
    assert updated_rm["stats"]["completed_items"] == 1
    assert updated_rm["stats"]["skipped_items"] == 1
    assert updated_rm["stats"]["completed_hours"] == first_item["estimated_hours"]

    # Crucial rule: completing a task does NOT award verified skill proficiency
    skills = client.get("/api/v1/students/me/skills", headers=auth_headers).json()
    assert all(not s["is_verified"] for s in skills)


def test_roadmap_adaptation_preserves_completed_tasks_and_logs_history(
    client: TestClient, auth_headers: dict[str, str], seeded_db: Session
) -> None:
    careers = client.get("/api/v1/careers", headers=auth_headers).json()
    fs_role = next(c for c in careers if c["slug"] == "full-stack-developer")

    roadmap = client.post(
        "/api/v1/roadmaps/generate",
        json={"career_role_id": fs_role["id"], "weekly_learning_hours": 12, "target_timeline_weeks": 12},
        headers=auth_headers,
    ).json()

    # Complete first task
    first_item = roadmap["phases"][0]["items"][0]
    client.post(f"/api/v1/roadmap-items/{first_item['id']}/complete", headers=auth_headers)

    # Submit assessment with 100% score (auto-triggers adaptation + explicit adapt check)
    assessment = client.get(f"/api/v1/careers/{fs_role['id']}/assessment", headers=auth_headers).json()
    attempt = client.post(f"/api/v1/assessments/{assessment['id']}/attempts", headers=auth_headers).json()
    answers = [{"question_id": q["id"], "selected_option_index": 0} for q in assessment["questions"]]
    sub_res = client.post(
        f"/api/v1/assessments/attempts/{attempt['attempt_id']}/submit",
        json={"answers": answers},
        headers=auth_headers,
    )
    assert sub_res.status_code == 200

    # Check roadmap still preserves completed task and logged adaptation history
    adapted_rm = client.get(f"/api/v1/roadmaps/{roadmap['id']}", headers=auth_headers).json()
    reloaded_first = adapted_rm["phases"][0]["items"][0]
    assert reloaded_first["id"] == first_item["id"]
    assert reloaded_first["status"] == "completed"

    history = client.get(f"/api/v1/roadmaps/{roadmap['id']}/history", headers=auth_headers).json()
    assert len(history) >= 2
    assert any(h["trigger_type"] == "assessment_result" for h in history)


def test_cross_user_roadmap_isolation(
    client: TestClient,
    auth_headers: dict[str, str],
    second_user_headers: dict[str, str],
    seeded_db: Session,
) -> None:
    careers = client.get("/api/v1/careers", headers=auth_headers).json()
    roadmap = client.post(
        "/api/v1/roadmaps/generate",
        json={"career_role_id": careers[0]["id"], "weekly_learning_hours": 10, "target_timeline_weeks": 12},
        headers=auth_headers,
    ).json()

    first_item_id = roadmap["phases"][0]["items"][0]["id"]

    # User B cannot view, archive, adapt, or complete User A's roadmap/items
    assert client.get(f"/api/v1/roadmaps/{roadmap['id']}", headers=second_user_headers).status_code == 403
    assert client.post(f"/api/v1/roadmaps/{roadmap['id']}/archive", headers=second_user_headers).status_code == 403
    assert (
        client.post(f"/api/v1/roadmap-items/{first_item_id}/complete", headers=second_user_headers).status_code
        == 403
    )


def test_skill_priority_unit_and_resource_url_validation() -> None:
    # Unknown proficiency has higher confidence multiplier than verified equal gap
    prio_unknown = calculate_skill_priority(4, None, 1.0, False, "unknown")
    prio_verified = calculate_skill_priority(4, 1.0, 1.0, True, "assessment")
    assert prio_unknown > prio_verified

    # Trusted HTTPS domain -> verified
    url, is_ver, status_str = validate_resource_url("https://react.dev/learn")
    assert url == "https://react.dev/learn"
    assert is_ver is True
    assert status_str == "verified"

    # Untrusted HTTPS domain -> unverified
    url2, is_ver2, status_str2 = validate_resource_url("https://untrusted-blog.example.com/post")
    assert is_ver2 is False
    assert status_str2 == "unverified"

    # Unsafe scheme -> stripped
    url3, is_ver3, status_str3 = validate_resource_url("javascript:alert(1)")
    assert url3 is None
    assert is_ver3 is False


def test_missing_inputs_rejected_and_idempotency_key_reuses_roadmap(
    client: TestClient, auth_headers: dict[str, str], seeded_db: Session
) -> None:
    careers = client.get("/api/v1/careers", headers=auth_headers).json()
    role_id = careers[0]["id"]

    # Profile has no weekly_learning_hours or target_timeline yet -> 422 explaining missing fields
    missing_res = client.post(
        "/api/v1/roadmaps/generate",
        json={"career_role_id": role_id},
        headers=auth_headers,
    )
    assert missing_res.status_code == 422
    assert "weekly_learning_hours" in missing_res.json()["detail"]["missing_fields"]

    # Idempotent generation returns the exact same roadmap on retry
    headers_with_idem = {**auth_headers, "Idempotency-Key": "idem-key-123"}
    r1 = client.post(
        "/api/v1/roadmaps/generate",
        json={"career_role_id": role_id, "weekly_learning_hours": 10, "target_timeline_weeks": 12},
        headers=headers_with_idem,
    )
    r2 = client.post(
        "/api/v1/roadmaps/generate",
        json={"career_role_id": role_id, "weekly_learning_hours": 10, "target_timeline_weeks": 12},
        headers=headers_with_idem,
    )
    assert r1.status_code == 201 and r2.status_code == 201
    assert r1.json()["id"] == r2.json()["id"]


def test_phases_endpoint_reopen_archive_guard_and_revisions(
    client: TestClient, auth_headers: dict[str, str], seeded_db: Session
) -> None:
    careers = client.get("/api/v1/careers", headers=auth_headers).json()
    role_id = careers[0]["id"]

    rm = client.post(
        "/api/v1/roadmaps/generate",
        json={"career_role_id": role_id, "weekly_learning_hours": 10, "target_timeline_weeks": 12},
        headers=auth_headers,
    ).json()
    rm_id = rm["id"]
    first_item_id = rm["phases"][0]["items"][0]["id"]

    # Phases endpoint
    phases_res = client.get(f"/api/v1/roadmaps/{rm_id}/phases", headers=auth_headers)
    assert phases_res.status_code == 200
    assert len(phases_res.json()) == 4

    # Complete then reopen task
    client.post(f"/api/v1/roadmap-items/{first_item_id}/complete", headers=auth_headers)
    reopen_res = client.patch(
        f"/api/v1/roadmap-items/{first_item_id}/status",
        json={"status": "pending"},
        headers=auth_headers,
    )
    assert reopen_res.status_code == 200
    assert reopen_res.json()["status"] == "pending"

    # Explicit adapt creates revision #2
    adapt_res = client.post(
        f"/api/v1/roadmaps/{rm_id}/adapt",
        json={"reason": "Manual review"},
        headers=auth_headers,
    )
    assert adapt_res.status_code == 200
    assert len(adapt_res.json()["revisions"]) == 2
    assert adapt_res.json()["revisions"][0]["revision_number"] == 2

    # Archive blocks further task modifications (409 Conflict)
    arch_res = client.post(f"/api/v1/roadmaps/{rm_id}/archive", headers=auth_headers)
    assert arch_res.status_code == 200
    assert arch_res.json()["status"] == "archived"

    blocked_res = client.post(f"/api/v1/roadmap-items/{first_item_id}/complete", headers=auth_headers)
    assert blocked_res.status_code == 409
