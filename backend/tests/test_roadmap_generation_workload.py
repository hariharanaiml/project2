"""Regression tests for initial roadmap generation workload guardrails, prioritization, and constraints."""

from unittest.mock import patch
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.roadmap import Roadmap, RoadmapPhase
from app.services.roadmap_engine import calculate_skill_priority


def _auth_headers(client: TestClient, email: str, full_name: str = "Gen Workload Student") -> dict[str, str]:
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": full_name},
    )
    res = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _assert_realistic_minimums_and_db_sync(
    db_session: Session,
    roadmap_payload: dict,
) -> Roadmap:
    db_rm = db_session.scalar(
        select(Roadmap)
        .where(Roadmap.id == UUID(roadmap_payload["id"]))
        .options(selectinload(Roadmap.phases).selectinload(RoadmapPhase.items))
    )
    assert db_rm is not None

    persisted_items = [it for ph in db_rm.phases for it in ph.items]
    assert len(persisted_items) >= 1
    assert all(it.status == "pending" for it in persisted_items)
    assert roadmap_payload["stats"]["completed_items"] == 0
    assert roadmap_payload["stats"]["skipped_items"] == 0

    for it in persisted_items:
        if it.task_type == "project":
            assert it.estimated_hours >= 4.0
        elif it.task_type == "practice":
            assert it.estimated_hours >= 2.0
        elif it.task_type == "concept":
            assert it.estimated_hours >= 1.5
        elif it.task_type == "assessment":
            assert it.estimated_hours >= 1.5

    db_total_hours = round(sum(it.estimated_hours for it in persisted_items), 1)
    assert roadmap_payload["stats"]["total_estimated_hours"] == db_total_hours
    assert roadmap_payload["stats"]["remaining_hours"] == db_total_hours
    expected_weekly = round(db_total_hours / db_rm.duration_weeks, 1)
    assert roadmap_payload["stats"]["weekly_workload_hours"] == expected_weekly

    for ph in roadmap_payload["phases"]:
        assert 1 <= ph["start_week"] <= ph["end_week"] <= roadmap_payload["duration_weeks"]

    return db_rm


@pytest.mark.parametrize(
    ("weekly_hours", "timeline_weeks", "expect_deferrals"),
    [
        (2, 4, True),
        (3, 8, True),
        (5, 12, False),
        (10, 24, False),
    ],
)
def test_generation_respects_budget_across_ordinary_and_extreme_schedules(
    client: TestClient,
    db_session: Session,
    weekly_hours: int,
    timeline_weeks: int,
    expect_deferrals: bool,
) -> None:
    """Verify 2h/4w, 3h/8w, 5h/12w, and 10h/24w schedules fit weekly capacity with realistic hours."""
    headers = _auth_headers(client, f"gen_{weekly_hours}h_{timeline_weeks}w@careeros.ai")
    careers = client.get("/api/v1/careers", headers=headers).json()
    backend_role = next(c for c in careers if c["slug"] == "backend-developer")

    res = client.post(
        "/api/v1/roadmaps/generate",
        json={
            "career_role_id": backend_role["id"],
            "weekly_learning_hours": weekly_hours,
            "target_timeline_weeks": timeline_weeks,
        },
        headers=headers,
    )
    assert res.status_code == 201
    rm = res.json()

    assert rm["weekly_learning_hours"] == weekly_hours
    assert rm["duration_weeks"] == timeline_weeks
    assert rm["stats"]["available_weekly_hours"] == float(weekly_hours)
    assert rm["stats"]["remaining_hours"] <= float(weekly_hours * timeline_weeks)
    assert rm["stats"]["weekly_workload_hours"] <= float(weekly_hours)
    assert rm["stats"]["is_overloaded"] is False
    assert rm["stats"]["workload_status"] == "within_budget"

    _assert_realistic_minimums_and_db_sync(db_session, rm)

    # Capstone and milestones contribute accurately to total workload
    all_items = [it for ph in rm["phases"] for it in ph["items"]]
    capstone = next(it for it in all_items if it["task_type"] == "project")
    expected_capstone_floor = 8.0 if weekly_hours * timeline_weeks >= 36 else 4.0
    assert capstone["estimated_hours"] >= expected_capstone_floor

    milestone_hours = sum(it["estimated_hours"] for it in all_items if it["task_type"] == "assessment")
    assert milestone_hours >= 1.5

    snap = rm["revisions"][0]["updated_snapshot"]
    if expect_deferrals:
        assert len(snap["deferred_tasks"]) >= 1
        assert snap["scheduling_constraint"]["has_constraint"] is True
        assert any(ev["event_type"] == "tasks_deferred" for ev in rm["recent_events"])
        assert "Deferred" in rm["latest_adaptation"]["changes_summary"]
    else:
        assert snap["deferred_tasks"] == []
        assert snap["scheduling_constraint"]["has_constraint"] is False


def test_minimum_bounds_one_hour_two_weeks_reports_essential_scope_constraint(
    client: TestClient,
    db_session: Session,
) -> None:
    """Verify 1h/wk x 2w honors bounds, refuses fake 0.1h estimates, and flags essential-scope deferral."""
    headers = _auth_headers(client, "gen_min_bounds@careeros.ai")
    careers = client.get("/api/v1/careers", headers=headers).json()
    backend_role = next(c for c in careers if c["slug"] == "backend-developer")

    res = client.post(
        "/api/v1/roadmaps/generate",
        json={
            "career_role_id": backend_role["id"],
            "weekly_learning_hours": 1,
            "target_timeline_weeks": 2,
        },
        headers=headers,
    )
    assert res.status_code == 201
    rm = res.json()

    assert rm["weekly_learning_hours"] == 1
    assert rm["duration_weeks"] == 2
    assert rm["stats"]["remaining_hours"] <= 2.0
    assert rm["stats"]["weekly_workload_hours"] <= 1.0
    assert rm["stats"]["is_overloaded"] is False
    _assert_realistic_minimums_and_db_sync(db_session, rm)

    snap = rm["revisions"][0]["updated_snapshot"]
    assert snap["scheduling_constraint"]["has_constraint"] is True
    assert snap["scheduling_constraint"]["code"] == "insufficient_capacity_for_essential_scope"
    assert any(d["task_type"] == "project" for d in snap["deferred_tasks"])
    assert any(ev["event_type"] == "workload_constraint_detected" for ev in rm["recent_events"])


def test_large_skill_gaps_short_timeline_prioritizes_higher_priority_gaps_without_silent_drops(
    client: TestClient,
    db_session: Session,
) -> None:
    """Verify short-timeline prioritization keeps higher-importance gaps and accounts for every omitted skill."""
    headers = _auth_headers(client, "gen_priority_gaps@careeros.ai")
    careers = client.get("/api/v1/careers", headers=headers).json()
    fs_role = next(c for c in careers if c["slug"] == "full-stack-developer")
    skills = client.get(f"/api/v1/careers/{fs_role['id']}/skills", headers=headers).json()

    res = client.post(
        "/api/v1/roadmaps/generate",
        json={
            "career_role_id": fs_role["id"],
            "weekly_learning_hours": 4,
            "target_timeline_weeks": 6,
        },
        headers=headers,
    )
    assert res.status_code == 201
    rm = res.json()
    assert rm["stats"]["remaining_hours"] <= 24.0
    assert rm["stats"]["weekly_workload_hours"] <= 4.0

    _assert_realistic_minimums_and_db_sync(db_session, rm)

    scheduled_skill_names = {
        it["related_skill_name"]
        for ph in rm["phases"]
        for it in ph["items"]
        if it["related_skill_name"]
    }
    deferred_skill_names = {
        d["skill_name"]
        for d in rm["revisions"][0]["updated_snapshot"]["deferred_tasks"]
        if d.get("skill_name")
    }
    all_role_skill_names = {s["skill_name"] for s in skills}

    # Every role skill gap must appear either in scheduled tasks or deferred_tasks — never silently dropped
    assert all_role_skill_names.issubset(scheduled_skill_names | deferred_skill_names)

    # Top priority unknown skill must be scheduled ahead of lowest priority skill
    ranked_skills = sorted(
        skills,
        key=lambda s: calculate_skill_priority(
            s["required_proficiency"], None, s["importance_weight"], False, "unknown"
        ),
        reverse=True,
    )
    assert ranked_skills[0]["skill_name"] in scheduled_skill_names


def test_deterministic_generation_and_ai_isolation(
    client: TestClient,
) -> None:
    """Verify identical inputs produce identical workloads/deferrals and AI copy never alters hour estimates."""
    h1 = _auth_headers(client, "gen_det_1@careeros.ai", "Deterministic User 1")
    h2 = _auth_headers(client, "gen_det_2@careeros.ai", "Deterministic User 2")
    careers = client.get("/api/v1/careers", headers=h1).json()
    de_role = next(c for c in careers if c["slug"] == "data-engineer")

    r1 = client.post(
        "/api/v1/roadmaps/generate",
        json={
            "career_role_id": de_role["id"],
            "weekly_learning_hours": 3,
            "target_timeline_weeks": 8,
        },
        headers=h1,
    ).json()

    # Patch AI personalisation layer to return non-fallback custom copy -> workload math must stay identical
    with patch(
        "app.services.roadmap_engine.personalise_roadmap_content",
        return_value=(
            "Custom AI Motivation Copy",
            {"Phase 1: Foundations & Core Competencies": "Custom Phase 1 Desc"},
            {"Master Python Fundamentals": "Custom AI Objective"},
            {"provider": "mock-llm", "fallback_used": False},
        ),
    ):
        r2 = client.post(
            "/api/v1/roadmaps/generate",
            json={
                "career_role_id": de_role["id"],
                "weekly_learning_hours": 3,
                "target_timeline_weeks": 8,
            },
            headers=h2,
        ).json()

    assert r2["generation_method"] == "deterministic+ai"
    assert r2["description"] == "Custom AI Motivation Copy"
    assert r1["stats"] == r2["stats"]
    assert [
        [(it["title"], it["estimated_hours"], it["task_type"]) for it in ph["items"]]
        for ph in r1["phases"]
    ] == [
        [(it["title"], it["estimated_hours"], it["task_type"]) for it in ph["items"]]
        for ph in r2["phases"]
    ]
    assert (
        r1["revisions"][0]["updated_snapshot"]["deferred_tasks"]
        == r2["revisions"][0]["updated_snapshot"]["deferred_tasks"]
    )
