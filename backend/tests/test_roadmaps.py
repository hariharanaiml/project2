from unittest.mock import patch
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import app.api.v1.roadmaps as roadmaps_api
import app.services.roadmap_engine as roadmap_engine
from app.core.config import get_settings
from app.models.roadmap import (
    Roadmap,
    RoadmapAdaptationLog,
    RoadmapEvent,
    RoadmapItem,
    RoadmapPhase,
    RoadmapResource,
    RoadmapRevision,
)
from app.models.user import User
from app.services.roadmap_engine import (
    calculate_skill_priority,
    is_active_roadmap_role_conflict,
)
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


def _roadmap_counts(db: Session) -> dict[str, int]:
    return {
        model.__name__: int(db.scalar(select(func.count()).select_from(model)) or 0)
        for model in (
            Roadmap,
            RoadmapPhase,
            RoadmapItem,
            RoadmapResource,
            RoadmapRevision,
            RoadmapEvent,
            RoadmapAdaptationLog,
        )
    }


def test_failed_generation_rolls_back_archive_and_retry_reuses_key(
    client: TestClient,
    auth_headers: dict[str, str],
    seeded_db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    careers = client.get("/api/v1/careers", headers=auth_headers).json()
    role_id = careers[0]["id"]
    baseline = client.post(
        "/api/v1/roadmaps/generate",
        json={"career_role_id": role_id, "weekly_learning_hours": 10, "target_timeline_weeks": 12},
        headers=auth_headers,
    ).json()
    before = _roadmap_counts(seeded_db)

    real_budget = roadmap_engine.enforce_roadmap_workload_budget

    def fail_budget(*args, **kwargs):
        raise RuntimeError("simulated persistence failure")

    monkeypatch.setattr(roadmap_engine, "enforce_roadmap_workload_budget", fail_budget)
    with pytest.raises(RuntimeError):
        client.post(
            "/api/v1/roadmaps/generate",
            json={"career_role_id": role_id, "weekly_learning_hours": 12, "target_timeline_weeks": 12},
            headers={**auth_headers, "Idempotency-Key": "retry-after-failure-sqlite"},
        )

    assert _roadmap_counts(seeded_db) == before
    baseline_row = seeded_db.get(Roadmap, UUID(baseline["id"]))
    assert baseline_row is not None and baseline_row.status == "active"
    assert (
        seeded_db.scalar(
            select(func.count())
            .select_from(RoadmapEvent)
            .where(
                RoadmapEvent.roadmap_id == baseline_row.id,
                RoadmapEvent.event_type == "roadmap_archived",
            )
        )
        == 0
    )
    assert (
        seeded_db.scalar(
            select(Roadmap).where(
                Roadmap.user_id == baseline_row.user_id,
                Roadmap.idempotency_key == "retry-after-failure-sqlite",
            )
        )
        is None
    )

    monkeypatch.setattr(roadmap_engine, "enforce_roadmap_workload_budget", real_budget)
    retried = client.post(
        "/api/v1/roadmaps/generate",
        json={"career_role_id": role_id, "weekly_learning_hours": 12, "target_timeline_weeks": 12},
        headers={**auth_headers, "Idempotency-Key": "retry-after-failure-sqlite"},
    )
    assert retried.status_code == 201
    assert retried.json()["id"] != baseline["id"]
    assert retried.json()["status"] == "active"

    seeded_db.expire_all()
    baseline_row = seeded_db.get(Roadmap, UUID(baseline["id"]))
    assert baseline_row is not None and baseline_row.status == "archived"
    new_row = seeded_db.scalar(
        select(Roadmap).where(Roadmap.idempotency_key == "retry-after-failure-sqlite")
    )
    assert new_row is not None and new_row.status == "active"


def test_ai_personalization_failure_uses_deterministic_fallback(
    client: TestClient,
    auth_headers: dict[str, str],
    seeded_db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_API_KEY", "sk-test-roadmap-fallback-DO-NOT-LEAK")
    monkeypatch.setenv("LLM_MAX_RETRIES", "0")
    get_settings.cache_clear()
    try:
        def failure_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(503, json={"error": "provider unavailable"})

        transport = httpx.MockTransport(failure_handler)
        real_client = httpx.Client

        def transport_factory(*args, **kwargs):
            kwargs.pop("transport", None)
            return real_client(transport=transport, **kwargs)

        with patch("app.services.ai_provider.httpx.Client", side_effect=transport_factory):
            careers = client.get("/api/v1/careers", headers=auth_headers).json()
            role_id = careers[0]["id"]
            res = client.post(
                "/api/v1/roadmaps/generate",
                json={"career_role_id": role_id, "weekly_learning_hours": 8, "target_timeline_weeks": 12},
                headers=auth_headers,
            )
        assert res.status_code == 201
        body = res.json()
        assert body["generation_method"] == "deterministic"
        assert body["ai_metadata"]["fallback_used"] is True
        assert len(body["phases"]) == 4
        assert body["stats"]["weekly_workload_hours"] <= 8.0
        assert body["stats"]["is_overloaded"] is False
        all_items = [it for ph in body["phases"] for it in ph["items"]]
        assert any(it["task_type"] == "project" for it in all_items)
        assert any(it["task_type"] == "assessment" for it in all_items)
    finally:
        get_settings.cache_clear()


def test_ai_personalization_exception_rolls_back_and_key_can_retry(
    client: TestClient,
    auth_headers: dict[str, str],
    seeded_db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    careers = client.get("/api/v1/careers", headers=auth_headers).json()
    role_id = careers[0]["id"]
    baseline = client.post(
        "/api/v1/roadmaps/generate",
        json={"career_role_id": role_id, "weekly_learning_hours": 10, "target_timeline_weeks": 12},
        headers=auth_headers,
    ).json()
    before = _roadmap_counts(seeded_db)

    real_personalise = roadmap_engine.personalise_roadmap_content

    def fail_personalise(**kwargs):
        raise RuntimeError("simulated AI personalization failure")

    monkeypatch.setattr(roadmap_engine, "personalise_roadmap_content", fail_personalise)
    with pytest.raises(RuntimeError):
        client.post(
            "/api/v1/roadmaps/generate",
            json={"career_role_id": role_id, "weekly_learning_hours": 12, "target_timeline_weeks": 12},
            headers={**auth_headers, "Idempotency-Key": "ai-failure-sqlite"},
        )

    assert _roadmap_counts(seeded_db) == before
    baseline_row = seeded_db.get(Roadmap, UUID(baseline["id"]))
    assert baseline_row is not None and baseline_row.status == "active"
    assert (
        seeded_db.scalar(
            select(func.count())
            .select_from(RoadmapEvent)
            .where(
                RoadmapEvent.roadmap_id == baseline_row.id,
                RoadmapEvent.event_type == "roadmap_archived",
            )
        )
        == 0
    )

    monkeypatch.setattr(roadmap_engine, "personalise_roadmap_content", real_personalise)
    retried = client.post(
        "/api/v1/roadmaps/generate",
        json={"career_role_id": role_id, "weekly_learning_hours": 12, "target_timeline_weeks": 12},
        headers={**auth_headers, "Idempotency-Key": "ai-failure-sqlite"},
    )
    assert retried.status_code == 201
    assert retried.json()["id"] != baseline["id"]


def test_activation_conflicts_with_same_role_active_and_allows_after_archive(
    client: TestClient, auth_headers: dict[str, str], seeded_db: Session
) -> None:
    careers = client.get("/api/v1/careers", headers=auth_headers).json()
    role_id = careers[0]["id"]

    first = client.post(
        "/api/v1/roadmaps/generate",
        json={"career_role_id": role_id, "weekly_learning_hours": 10, "target_timeline_weeks": 12},
        headers=auth_headers,
    ).json()
    assert client.post(f"/api/v1/roadmaps/{first['id']}/archive", headers=auth_headers).status_code == 200
    second = client.post(
        "/api/v1/roadmaps/generate",
        json={"career_role_id": role_id, "weekly_learning_hours": 10, "target_timeline_weeks": 12},
        headers=auth_headers,
    ).json()
    assert second["status"] == "active"

    conflict = client.patch(
        f"/api/v1/roadmaps/{first['id']}/status",
        json={"status": "active"},
        headers=auth_headers,
    )
    assert conflict.status_code == 409

    seeded_db.expire_all()
    first_row = seeded_db.get(Roadmap, UUID(first["id"]))
    assert first_row is not None and first_row.status == "archived"
    assert (
        seeded_db.scalar(
            select(func.count())
            .select_from(RoadmapEvent)
            .where(
                RoadmapEvent.roadmap_id == first_row.id,
                RoadmapEvent.event_type == "roadmap_status_changed",
            )
        )
        == 1
    )

    assert client.post(f"/api/v1/roadmaps/{second['id']}/archive", headers=auth_headers).status_code == 200
    reactivated = client.patch(
        f"/api/v1/roadmaps/{first['id']}/status",
        json={"status": "active"},
        headers=auth_headers,
    )
    assert reactivated.status_code == 200
    assert reactivated.json()["status"] == "active"
    seeded_db.expire_all()
    first_row = seeded_db.get(Roadmap, UUID(first["id"]))
    assert first_row is not None and first_row.status == "active"


def test_failed_activation_rolls_back_status_and_events(
    client: TestClient,
    auth_headers: dict[str, str],
    seeded_db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    careers = client.get("/api/v1/careers", headers=auth_headers).json()
    role_id = careers[0]["id"]
    rm = client.post(
        "/api/v1/roadmaps/generate",
        json={"career_role_id": role_id, "weekly_learning_hours": 10, "target_timeline_weeks": 12},
        headers=auth_headers,
    ).json()
    assert client.post(f"/api/v1/roadmaps/{rm['id']}/archive", headers=auth_headers).status_code == 200

    seeded_db.expire_all()
    before = seeded_db.get(Roadmap, UUID(rm["id"]))
    assert before is not None
    before_updated_at = before.updated_at
    before_events = int(
        seeded_db.scalar(
            select(func.count())
            .select_from(RoadmapEvent)
            .where(RoadmapEvent.roadmap_id == before.id)
        )
        or 0
    )

    real_event = roadmaps_api.RoadmapEvent

    class FailingEvent:
        def __init__(self, *args, **kwargs):
            raise RuntimeError("simulated lifecycle event failure")

    monkeypatch.setattr(roadmaps_api, "RoadmapEvent", FailingEvent)
    with pytest.raises(RuntimeError):
        client.patch(
            f"/api/v1/roadmaps/{rm['id']}/status",
            json={"status": "active"},
            headers=auth_headers,
        )

    seeded_db.expire_all()
    after = seeded_db.get(Roadmap, UUID(rm["id"]))
    assert after is not None and after.status == "archived"
    assert after.updated_at == before_updated_at
    after_events = int(
        seeded_db.scalar(
            select(func.count())
            .select_from(RoadmapEvent)
            .where(RoadmapEvent.roadmap_id == after.id)
        )
        or 0
    )
    assert after_events == before_events

    monkeypatch.setattr(roadmaps_api, "RoadmapEvent", real_event)
    retried = client.patch(
        f"/api/v1/roadmaps/{rm['id']}/status",
        json={"status": "active"},
        headers=auth_headers,
    )
    assert retried.status_code == 200
    assert retried.json()["status"] == "active"


def test_adapt_role_switch_conflicts_with_active_target_then_allows_after_archive(
    client: TestClient,
    auth_headers: dict[str, str],
    seeded_db: Session,
) -> None:
    careers = client.get("/api/v1/careers", headers=auth_headers).json()
    backend_role = next(c for c in careers if c["slug"] == "backend-developer")
    analyst_role = next(c for c in careers if c["slug"] == "data-analyst")

    backend_rm = client.post(
        "/api/v1/roadmaps/generate",
        json={
            "career_role_id": backend_role["id"],
            "weekly_learning_hours": 10,
            "target_timeline_weeks": 12,
        },
        headers=auth_headers,
    ).json()
    analyst_rm = client.post(
        "/api/v1/roadmaps/generate",
        json={
            "career_role_id": analyst_role["id"],
            "weekly_learning_hours": 10,
            "target_timeline_weeks": 12,
        },
        headers=auth_headers,
    ).json()
    first_item = backend_rm["phases"][0]["items"][0]
    assert (
        client.post(
            f"/api/v1/roadmap-items/{first_item['id']}/complete",
            headers=auth_headers,
        ).status_code
        == 200
    )
    before_revisions = len(backend_rm["revisions"])

    conflict = client.post(
        f"/api/v1/roadmaps/{backend_rm['id']}/adapt",
        json={"new_career_role_id": analyst_role["id"]},
        headers=auth_headers,
    )
    assert conflict.status_code == 409
    assert "already active" in conflict.json()["detail"]
    unchanged = client.get(
        f"/api/v1/roadmaps/{backend_rm['id']}", headers=auth_headers
    ).json()
    assert unchanged["career_role_id"] == backend_role["id"]
    assert len(unchanged["revisions"]) == before_revisions

    assert (
        client.post(
            f"/api/v1/roadmaps/{analyst_rm['id']}/archive", headers=auth_headers
        ).status_code
        == 200
    )
    switched = client.post(
        f"/api/v1/roadmaps/{backend_rm['id']}/adapt",
        json={"new_career_role_id": analyst_role["id"]},
        headers=auth_headers,
    )
    assert switched.status_code == 200
    adapted = switched.json()
    assert adapted["career_role_id"] == analyst_role["id"]
    adapted_items = {
        item["id"]: item
        for phase in adapted["phases"]
        for item in phase["items"]
    }
    assert adapted_items[first_item["id"]]["status"] == "completed"


def test_failed_role_adaptation_rolls_back_role_revisions_and_events(
    client: TestClient,
    auth_headers: dict[str, str],
    seeded_db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.services.roadmap_adapt as roadmap_adapt_module

    careers = client.get("/api/v1/careers", headers=auth_headers).json()
    backend_role = next(c for c in careers if c["slug"] == "backend-developer")
    analyst_role = next(c for c in careers if c["slug"] == "data-analyst")
    rm = client.post(
        "/api/v1/roadmaps/generate",
        json={
            "career_role_id": backend_role["id"],
            "weekly_learning_hours": 10,
            "target_timeline_weeks": 12,
        },
        headers=auth_headers,
    ).json()
    rm_id = UUID(rm["id"])

    seeded_db.expire_all()
    before = seeded_db.get(Roadmap, rm_id)
    assert before is not None
    before_title = before.title
    before_version = before.generation_version
    before_updated_at = before.updated_at
    before_logs = int(
        seeded_db.scalar(
            select(func.count())
            .select_from(RoadmapAdaptationLog)
            .where(RoadmapAdaptationLog.roadmap_id == rm_id)
        )
        or 0
    )
    before_revisions = int(
        seeded_db.scalar(
            select(func.count())
            .select_from(RoadmapRevision)
            .where(RoadmapRevision.roadmap_id == rm_id)
        )
        or 0
    )
    before_events = int(
        seeded_db.scalar(
            select(func.count())
            .select_from(RoadmapEvent)
            .where(RoadmapEvent.roadmap_id == rm_id)
        )
        or 0
    )

    real_event = roadmap_adapt_module.RoadmapEvent

    class FailingEvent:
        def __init__(self, *args, **kwargs):
            raise RuntimeError("simulated adaptation event failure")

    monkeypatch.setattr(roadmap_adapt_module, "RoadmapEvent", FailingEvent)
    with pytest.raises(RuntimeError):
        client.post(
            f"/api/v1/roadmaps/{rm['id']}/adapt",
            json={"new_career_role_id": analyst_role["id"]},
            headers=auth_headers,
        )

    seeded_db.expire_all()
    after = seeded_db.get(Roadmap, rm_id)
    assert after is not None
    assert after.career_role_id == UUID(backend_role["id"])
    assert after.title == before_title
    assert after.generation_version == before_version
    assert after.updated_at == before_updated_at
    assert (
        int(
            seeded_db.scalar(
                select(func.count())
                .select_from(RoadmapAdaptationLog)
                .where(RoadmapAdaptationLog.roadmap_id == rm_id)
            )
            or 0
        )
        == before_logs
    )
    assert (
        int(
            seeded_db.scalar(
                select(func.count())
                .select_from(RoadmapRevision)
                .where(RoadmapRevision.roadmap_id == rm_id)
            )
            or 0
        )
        == before_revisions
    )
    assert (
        int(
            seeded_db.scalar(
                select(func.count())
                .select_from(RoadmapEvent)
                .where(RoadmapEvent.roadmap_id == rm_id)
            )
            or 0
        )
        == before_events
    )

    monkeypatch.setattr(roadmap_adapt_module, "RoadmapEvent", real_event)
    retried = client.post(
        f"/api/v1/roadmaps/{rm['id']}/adapt",
        json={"new_career_role_id": analyst_role["id"]},
        headers=auth_headers,
    )
    assert retried.status_code == 200
    assert retried.json()["career_role_id"] == analyst_role["id"]


def test_sqlite_partial_unique_index_blocks_duplicate_active_and_allows_others(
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
            "weekly_learning_hours": 10,
            "target_timeline_weeks": 12,
        },
        headers=auth_headers,
    ).json()
    user = seeded_db.scalar(select(User).where(User.email == "roadmap_student@careeros.ai"))
    assert user is not None

    def _roadmap(role_id: str, *, key: str | None = None) -> Roadmap:
        return Roadmap(
            user_id=user.id,
            career_role_id=UUID(role_id),
            title="SQLite invariant roadmap",
            description="Partial unique index test.",
            duration_weeks=12,
            weekly_learning_hours=10,
            status="active",
            generation_version=1,
            idempotency_key=key,
        )

    # Duplicate active roadmap for the same user and role is rejected by SQLite.
    seeded_db.add(_roadmap(backend_role["id"]))
    with pytest.raises(IntegrityError) as exc_info:
        seeded_db.flush()
    assert is_active_roadmap_role_conflict(exc_info.value)
    seeded_db.rollback()

    # An unrelated unique constraint (idempotency key) is not misclassified.
    existing = seeded_db.get(Roadmap, UUID(rm["id"]))
    assert existing is not None
    duplicate_key = existing.idempotency_key
    if duplicate_key:
        seeded_db.add(_roadmap(analyst_role["id"], key=duplicate_key))
        with pytest.raises(IntegrityError) as exc_info_idem:
            seeded_db.flush()
        assert not is_active_roadmap_role_conflict(exc_info_idem.value)
        seeded_db.rollback()

    # A different career role for the same user is allowed.
    seeded_db.add(_roadmap(analyst_role["id"]))
    seeded_db.commit()

    # A different user with an active roadmap for the same role is allowed.
    other_user = User(
        email="roadmap_invariant_other@careeros.ai",
        hashed_password="test-hash",
        full_name="Other Invariant User",
    )
    seeded_db.add(other_user)
    seeded_db.flush()
    seeded_db.add(
        Roadmap(
            user_id=other_user.id,
            career_role_id=UUID(backend_role["id"]),
            title="Other user roadmap",
            description="Different user active roadmap.",
            duration_weeks=12,
            weekly_learning_hours=10,
            status="active",
            generation_version=1,
        )
    )
    seeded_db.commit()
