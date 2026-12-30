"""Regression tests for roadmap workload reporting accuracy and adaptation budget enforcement."""

from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.roadmap import Roadmap, RoadmapItem, RoadmapPhase
from app.services.roadmap_progress import calculate_roadmap_progress_stats


def _auth_headers(client: TestClient, email: str, full_name: str = "Workload Student") -> dict[str, str]:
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


def test_workload_reporting_within_budget_and_unclamped_overload(
    client: TestClient,
    db_session: Session,
) -> None:
    """Verify normal budget reporting and unclamped transparent overload reporting from persisted DB."""
    headers = _auth_headers(client, "workload_report@careeros.ai")
    careers = client.get("/api/v1/careers", headers=headers).json()
    backend_role = next(c for c in careers if c["slug"] == "backend-developer")

    rm = client.post(
        "/api/v1/roadmaps/generate",
        json={
            "career_role_id": backend_role["id"],
            "weekly_learning_hours": 8,
            "target_timeline_weeks": 12,
        },
        headers=headers,
    ).json()

    # Normal workload is within the 8.0h/wk budget
    assert rm["stats"]["available_weekly_hours"] == 8.0
    assert rm["stats"]["weekly_workload_hours"] <= 8.0
    assert rm["stats"]["is_overloaded"] is False
    assert rm["stats"]["overload_hours_per_week"] == 0.0
    assert rm["stats"]["workload_status"] == "within_budget"

    # Persist an overloaded schedule in DB: 48.0h remaining across 4 weeks at 8h/wk = 12.0h/wk
    db_rm = db_session.scalar(
        select(Roadmap)
        .where(Roadmap.id == UUID(rm["id"]))
        .options(selectinload(Roadmap.phases).selectinload(RoadmapPhase.items))
    )
    assert db_rm is not None
    db_rm.duration_weeks = 4
    db_rm.weekly_learning_hours = 8
    all_items = [it for ph in db_rm.phases for it in ph.items]
    for idx, it in enumerate(all_items):
        if idx < 4:
            it.status = "pending"
            it.estimated_hours = 12.0
        else:
            it.status = "completed"
    db_session.commit()

    reloaded = client.get(f"/api/v1/roadmaps/{rm['id']}", headers=headers)
    assert reloaded.status_code == 200
    stats = reloaded.json()["stats"]
    assert stats["remaining_hours"] == 48.0
    assert stats["available_weekly_hours"] == 8.0
    # Crucial: NEVER silently clamped to 8.0
    assert stats["weekly_workload_hours"] == 12.0
    assert stats["is_overloaded"] is True
    assert stats["overload_hours_per_week"] == 4.0
    assert stats["workload_status"] == "overloaded"


def test_workload_zero_invalid_duration_and_missing_values_handled_safely() -> None:
    """Verify calculate_roadmap_progress_stats safely handles 0/negative/None duration and None hours."""
    zero_dur_positive_work = SimpleNamespace(
        duration_weeks=0,
        weekly_learning_hours=10,
        phases=[
            SimpleNamespace(
                items=[
                    SimpleNamespace(status="pending", estimated_hours=14.0),
                    SimpleNamespace(status="in_progress", estimated_hours=6.0),
                    SimpleNamespace(status="skipped", estimated_hours=5.0),
                ]
            )
        ],
    )
    stats_zero = calculate_roadmap_progress_stats(zero_dur_positive_work)  # type: ignore[arg-type]
    assert stats_zero.remaining_hours == 20.0
    assert stats_zero.weekly_workload_hours == 20.0
    assert stats_zero.available_weekly_hours == 10.0
    assert stats_zero.is_overloaded is True
    assert stats_zero.overload_hours_per_week == 10.0
    assert stats_zero.workload_status == "invalid_duration"

    neg_dur_missing_hours = SimpleNamespace(
        duration_weeks=-3,
        weekly_learning_hours=None,
        phases=[
            SimpleNamespace(
                items=[
                    SimpleNamespace(status="completed", estimated_hours=None),
                ]
            )
        ],
    )
    stats_neg = calculate_roadmap_progress_stats(neg_dur_missing_hours)  # type: ignore[arg-type]
    assert stats_neg.remaining_hours == 0.0
    assert stats_neg.weekly_workload_hours == 0.0
    assert stats_neg.available_weekly_hours == 0.0
    assert stats_neg.is_overloaded is False
    assert stats_neg.workload_status == "invalid_duration"


def test_career_switch_with_constrained_budget_preserves_completed_and_skipped(
    client: TestClient,
) -> None:
    """Verify career switch + tight weekly/timeline constraint enforces budget and preserves history."""
    headers = _auth_headers(client, "workload_switch@careeros.ai")
    careers = client.get("/api/v1/careers", headers=headers).json()
    backend_role = next(c for c in careers if c["slug"] == "backend-developer")
    analyst_role = next(c for c in careers if c["slug"] == "data-analyst")

    rm = client.post(
        "/api/v1/roadmaps/generate",
        json={
            "career_role_id": backend_role["id"],
            "weekly_learning_hours": 15,
            "target_timeline_weeks": 12,
        },
        headers=headers,
    ).json()

    completed_item = rm["phases"][0]["items"][0]
    skipped_item = rm["phases"][0]["items"][1]
    comp_res = client.post(f"/api/v1/roadmap-items/{completed_item['id']}/complete", headers=headers)
    assert comp_res.status_code == 200
    original_completed_at = comp_res.json()["completed_at"]

    skip_res = client.patch(
        f"/api/v1/roadmap-items/{skipped_item['id']}/status",
        json={"status": "skipped", "skipped_reason": "Already proficient in syntax"},
        headers=headers,
    )
    assert skip_res.status_code == 200

    # Switch career and slash capacity from 180h (15h*12w) down to 24h (3h*8w)
    adapt_res = client.post(
        f"/api/v1/roadmaps/{rm['id']}/adapt",
        json={
            "reason": "Switching to Data Analyst with constrained 3h/wk over 8 weeks",
            "new_career_role_id": analyst_role["id"],
            "new_weekly_learning_hours": 3,
            "new_target_timeline_weeks": 8,
            "focus_skill_slugs": ["statistics-probability", "pandas-numpy"],
        },
        headers=headers,
    )
    assert adapt_res.status_code == 200
    adapted = adapt_res.json()

    assert adapted["career_role_id"] == analyst_role["id"]
    assert adapted["weekly_learning_hours"] == 3
    assert adapted["duration_weeks"] == 8
    assert adapted["stats"]["remaining_hours"] <= 24.0
    assert adapted["stats"]["weekly_workload_hours"] <= 3.0
    assert adapted["stats"]["is_overloaded"] is False

    # Completed and skipped tasks & timestamps/hours remain completely intact
    persisted = client.get(f"/api/v1/roadmaps/{rm['id']}", headers=headers).json()
    items_by_id = {it["id"]: it for ph in persisted["phases"] for it in ph["items"]}
    assert items_by_id[completed_item["id"]]["status"] == "completed"
    assert items_by_id[completed_item["id"]]["completed_at"] == original_completed_at
    assert items_by_id[completed_item["id"]]["estimated_hours"] == completed_item["estimated_hours"]
    assert items_by_id[skipped_item["id"]]["status"] == "skipped"
    assert items_by_id[skipped_item["id"]]["skipped_reason"] == "Already proficient in syntax"
    assert items_by_id[skipped_item["id"]]["estimated_hours"] == skipped_item["estimated_hours"]

    # Revision snapshot documents deferrals transparently (not silently)
    latest_snap = persisted["revisions"][0]["updated_snapshot"]
    assert len(latest_snap["deferred_tasks"]) >= 1
    assert latest_snap["scheduling_constraint"]["has_constraint"] is True


def test_remediation_insertion_with_constrained_budget_and_no_duplicates(
    client: TestClient,
    db_session: Session,
) -> None:
    """Verify meaningful remediation tasks are kept while deferring lower-priority backlog and preventing duplicates."""
    headers = _auth_headers(client, "workload_remediation@careeros.ai")
    careers = client.get("/api/v1/careers", headers=headers).json()
    analyst_role = next(c for c in careers if c["slug"] == "data-analyst")

    rm = client.post(
        "/api/v1/roadmaps/generate",
        json={
            "career_role_id": analyst_role["id"],
            "weekly_learning_hours": 5,
            "target_timeline_weeks": 5,
        },
        headers=headers,
    ).json()

    # Fill remaining hours right up to 24.5h of the 25.0h (5h * 5w) budget
    db_rm = db_session.scalar(
        select(Roadmap)
        .where(Roadmap.id == UUID(rm["id"]))
        .options(selectinload(Roadmap.phases).selectinload(RoadmapPhase.items))
    )
    assert db_rm is not None
    pending_items = [it for ph in db_rm.phases for it in ph.items if it.status == "pending"]
    for idx, it in enumerate(pending_items):
        it.estimated_hours = 24.5 if idx == 0 else 1.5
    db_session.commit()

    # Inject two meaningful remediation tasks for skills not yet in Data Analyst roadmap
    res1 = client.post(
        f"/api/v1/roadmaps/{rm['id']}/adapt",
        json={
            "reason": "Need Docker and Kubernetes remediation within existing 5h/wk budget",
            "focus_skill_slugs": ["docker-containers", "kubernetes"],
        },
        headers=headers,
    )
    assert res1.status_code == 200
    d1 = res1.json()
    titles_1 = [it["title"] for ph in d1["phases"] for it in ph["items"]]
    assert "Targeted Remediation: Docker & Containers" in titles_1
    assert "Targeted Remediation: Kubernetes & Orchestration" in titles_1
    assert d1["stats"]["remaining_hours"] <= 25.0
    assert d1["stats"]["weekly_workload_hours"] <= 5.0
    assert d1["stats"]["is_overloaded"] is False

    # Repeat same adaptation without Idempotency-Key -> no duplicates created
    res2 = client.post(
        f"/api/v1/roadmaps/{rm['id']}/adapt",
        json={
            "reason": "Repeated focus request",
            "focus_skill_slugs": ["docker-containers", "kubernetes"],
        },
        headers=headers,
    )
    assert res2.status_code == 200
    titles_2 = [it["title"] for ph in res2.json()["phases"] for it in ph["items"]]
    assert titles_2.count("Targeted Remediation: Docker & Containers") == 1
    assert titles_2.count("Targeted Remediation: Kubernetes & Orchestration") == 1


def test_assessment_project_and_interview_adaptations_respect_weekly_budget(
    client: TestClient,
) -> None:
    """Verify automatic adaptations from project evidence, assessment, and interview respect budget."""
    headers = _auth_headers(client, "workload_triggers@careeros.ai")
    careers = client.get("/api/v1/careers", headers=headers).json()
    backend_role = next(c for c in careers if c["slug"] == "backend-developer")

    rm = client.post(
        "/api/v1/roadmaps/generate",
        json={
            "career_role_id": backend_role["id"],
            "weekly_learning_hours": 6,
            "target_timeline_weeks": 8,
        },
        headers=headers,
    ).json()
    completed_item = rm["phases"][0]["items"][0]
    skipped_item = rm["phases"][0]["items"][1]
    client.post(f"/api/v1/roadmap-items/{completed_item['id']}/complete", headers=headers)
    client.patch(
        f"/api/v1/roadmap-items/{skipped_item['id']}/status",
        json={"status": "skipped", "skipped_reason": "Known topic"},
        headers=headers,
    )

    # 1. Project evidence trigger (upgrades project-developed skills -> auto-adapts active roadmap)
    recs = client.get(
        f"/api/v1/projects/recommendations?career_role_id={backend_role['id']}",
        headers=headers,
    ).json()
    proj = client.post(
        "/api/v1/projects",
        json={"project_template_id": recs["recommendations"][0]["template_id"]},
        headers=headers,
    ).json()
    for ms in proj["milestones"]:
        assert (
            client.patch(
                f"/api/v1/project-milestones/{ms['id']}",
                json={"status": "completed"},
                headers=headers,
            ).status_code
            == 200
        )
    proj_ev = client.post(
        f"/api/v1/projects/{proj['id']}/evidence",
        json={
            "submission_type": "completion",
            "repository_url": "https://github.com/student-dev/backend-project",
            "summary": "Implemented full FastAPI backend with tests and database transactions.",
        },
        headers=headers,
    )
    assert proj_ev.status_code == 201
    after_proj = client.get(f"/api/v1/roadmaps/{rm['id']}", headers=headers).json()
    assert after_proj["stats"]["weekly_workload_hours"] <= 6.0
    assert after_proj["stats"]["is_overloaded"] is False
    assert any(h["trigger_type"] == "project_verified" for h in client.get(f"/api/v1/roadmaps/{rm['id']}/history", headers=headers).json())

    # 2. Assessment evidence trigger
    assmt = client.get(f"/api/v1/careers/{backend_role['id']}/assessment", headers=headers).json()
    attempt = client.post(f"/api/v1/assessments/{assmt['id']}/attempts", headers=headers).json()
    sub_assmt = client.post(
        f"/api/v1/assessments/attempts/{attempt['attempt_id']}/submit",
        json={
            "answers": [
                {"question_id": q["id"], "selected_option_index": 0}
                for q in assmt["questions"]
            ]
        },
        headers=headers,
    )
    assert sub_assmt.status_code == 200
    after_assmt = client.get(f"/api/v1/roadmaps/{rm['id']}", headers=headers).json()
    assert after_assmt["stats"]["weekly_workload_hours"] <= 6.0
    assert after_assmt["stats"]["is_overloaded"] is False
    assert any(h["trigger_type"] == "assessment_result" for h in client.get(f"/api/v1/roadmaps/{rm['id']}/history", headers=headers).json())

    # 3. Mock interview feedback trigger
    iv_session = client.post(
        "/api/v1/interviews/sessions",
        json={
            "career_role_id": backend_role["id"],
            "student_project_id": proj["id"],
            "difficulty": "standard",
            "question_count": 4,
        },
        headers=headers,
    ).json()
    iv_sub = client.post(
        f"/api/v1/interviews/sessions/{iv_session['id']}/submit",
        json={
            "answers": [
                {"question_id": q["id"], "answer_text": "I would add a quick endpoint."}
                for q in iv_session["questions"]
            ]
        },
        headers=headers,
    )
    assert iv_sub.status_code == 200

    after_iv = client.get(f"/api/v1/roadmaps/{rm['id']}", headers=headers).json()
    assert after_iv["latest_adaptation"]["trigger_type"] == "interview_feedback"
    assert after_iv["stats"]["weekly_workload_hours"] <= 6.0
    assert after_iv["stats"]["is_overloaded"] is False

    # Completed and skipped tasks preserved across all three triggers
    by_id = {it["id"]: it for ph in after_iv["phases"] for it in ph["items"]}
    assert by_id[completed_item["id"]]["status"] == "completed"
    assert by_id[skipped_item["id"]]["status"] == "skipped"


def test_irreducible_active_workload_and_extreme_starvation_constraints(
    client: TestClient,
    db_session: Session,
) -> None:
    """Verify clear scheduling constraint reporting when active work cannot fit and starvation deferral works."""
    headers = _auth_headers(client, "workload_constraint@careeros.ai")
    careers = client.get("/api/v1/careers", headers=headers).json()
    backend_role = next(c for c in careers if c["slug"] == "backend-developer")

    rm = client.post(
        "/api/v1/roadmaps/generate",
        json={
            "career_role_id": backend_role["id"],
            "weekly_learning_hours": 10,
            "target_timeline_weeks": 12,
        },
        headers=headers,
    ).json()

    # Mark Phase 4 Capstone Project (large active task) as in_progress (16h)
    capstone = next(
        it
        for it in rm["phases"][3]["items"]
        if it["task_type"] == "project"
    )
    db_capstone = db_session.scalar(select(RoadmapItem).where(RoadmapItem.id == UUID(capstone["id"])))
    assert db_capstone is not None
    db_capstone.status = "in_progress"
    db_capstone.estimated_hours = 16.0
    db_session.commit()

    # User shrinks budget to 2h/wk * 4w = 8.0h total (impossible for active 16h in-progress item!)
    adapt_res = client.post(
        f"/api/v1/roadmaps/{rm['id']}/adapt",
        json={
            "reason": "Reduced availability while finishing capstone",
            "new_weekly_learning_hours": 2,
            "new_target_timeline_weeks": 4,
        },
        headers=headers,
    )
    assert adapt_res.status_code == 200
    body = adapt_res.json()

    # In-progress capstone must NOT be discarded; pending tasks deferred; constraint transparently reported
    items_by_id = {it["id"]: it for ph in body["phases"] for it in ph["items"]}
    assert items_by_id[capstone["id"]]["status"] == "in_progress"
    assert items_by_id[capstone["id"]]["estimated_hours"] == 16.0
    assert body["stats"]["remaining_hours"] == 16.0
    assert body["stats"]["weekly_workload_hours"] == 4.0
    assert body["stats"]["available_weekly_hours"] == 2.0
    assert body["stats"]["is_overloaded"] is True
    assert body["stats"]["overload_hours_per_week"] == 2.0
    assert body["stats"]["workload_status"] == "overloaded"

    snap = body["revisions"][0]["updated_snapshot"]
    assert snap["scheduling_constraint"]["has_constraint"] is True
    assert snap["scheduling_constraint"]["code"] == "irreducible_active_workload"
    assert any(ev["event_type"] == "workload_constraint_detected" for ev in body["recent_events"])

    # Case B: Cleanly complete capstone, then hit extreme starvation budget (1h/wk * 2w = 2.0h) with 3 skills
    assert client.post(f"/api/v1/roadmap-items/{capstone['id']}/complete", headers=headers).status_code == 200
    starve_res = client.post(
        f"/api/v1/roadmaps/{rm['id']}/adapt",
        json={
            "reason": "Extreme 2h total horizon with multiple remediation targets",
            "new_weekly_learning_hours": 1,
            "new_target_timeline_weeks": 2,
            "focus_skill_slugs": ["docker-containers", "kubernetes", "apache-spark"],
        },
        headers=headers,
    )
    assert starve_res.status_code == 200
    starved = starve_res.json()
    assert starved["stats"]["remaining_hours"] <= 2.0
    assert starved["stats"]["weekly_workload_hours"] <= 1.0
    assert starved["stats"]["is_overloaded"] is False
    assert any(ev["event_type"] == "tasks_deferred" for ev in starved["recent_events"])
