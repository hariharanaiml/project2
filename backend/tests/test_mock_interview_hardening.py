"""Comprehensive hardening tests for Adaptive Mock Interview Engine (Subphase 3C)."""

import json
from typing import Callable
from unittest.mock import patch
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.rate_limit import reset_rate_limits
from app.models.interview import MockInterviewAnswer, MockInterviewQuestion, MockInterviewSession
from app.models.project import SkillEvidenceRecord
from app.models.roadmap import RoadmapAdaptationLog, RoadmapEvent
from app.models.student_skill import StudentSkill


_REAL_HTTPX_CLIENT = httpx.Client


def _install_llm_transport(handler: Callable[[httpx.Request], httpx.Response]):
    transport = httpx.MockTransport(handler)

    def _factory(*args, **kwargs):
        kwargs.pop("transport", None)
        return _REAL_HTTPX_CLIENT(transport=transport, **kwargs)

    return patch("app.services.ai_provider.httpx.Client", side_effect=_factory)


def _register_and_login(
    client: TestClient,
    email: str,
    full_name: str = "Interview Audit Student",
) -> tuple[dict[str, str], UUID]:
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": full_name},
    )
    res = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert res.status_code == 200
    headers = {"Authorization": f"Bearer {res.json()['access_token']}"}
    me = client.get("/api/v1/auth/me", headers=headers).json()
    return headers, UUID(me["id"])


def _enable_mock_llm_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_API_KEY", "sk-test-interview-DO-NOT-CALL-LIVE")
    monkeypatch.setenv("LLM_MAX_RETRIES", "1")
    get_settings.cache_clear()


def _create_backend_session(
    client: TestClient,
    headers: dict[str, str],
    *,
    difficulty: str = "standard",
    question_count: int = 4,
    project_id: str | None = None,
) -> tuple[str, dict]:
    careers = client.get("/api/v1/careers", headers=headers).json()
    backend_role = next(c for c in careers if c["slug"] == "backend-developer")
    payload: dict = {
        "career_role_id": backend_role["id"],
        "difficulty": difficulty,
        "question_count": question_count,
    }
    if project_id:
        payload["student_project_id"] = project_id
    res = client.post("/api/v1/interviews/sessions", json=payload, headers=headers)
    assert res.status_code == 201
    return backend_role["id"], res.json()


def test_ai_evaluation_valid_response_preserves_deterministic_rubric(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valid structured AI response supplies coaching text while deterministic rubric bounds hold."""
    _enable_mock_llm_env(monkeypatch)
    try:
        headers, user_id = _register_and_login(client, "iv_ai_valid@careeros.ai")
        _, session = _create_backend_session(client, headers, question_count=3)

        # Even if LLM attempts to inject numeric score overrides inside JSON, deterministic rubric ignores them
        ai_payload = {
            "overall_feedback": "Solid conceptual structure; deepen database transaction and rollback explanations.",
            "overall_score": 5.0,
            "per_question_feedback": [
                {"sequence_number": 1, "feedback": "Good clarity; mention isolation levels explicitly."},
                {"sequence_number": 2, "feedback": "Solid REST overview; include idempotency key semantics."},
                {"sequence_number": True, "feedback": "MUST NOT OVERWRITE Q1 FEEDBACK WITH BOOL"},
                {"sequence_number": 3, "feedback": "   "},
            ],
        }

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": json.dumps(ai_payload)}}],
                    "usage": {"prompt_tokens": 110, "completion_tokens": 85, "total_tokens": 195},
                },
            )

        answers = [
            {
                "question_id": q["id"],
                "answer_text": "I would add a basic check and query database indexes carefully.",
            }
            for q in session["questions"]
        ]
        with _install_llm_transport(handler):
            res = client.post(
                f"/api/v1/interviews/sessions/{session['id']}/submit",
                json={"answers": answers},
                headers=headers,
            )

        assert res.status_code == 200
        ev = res.json()
        assert ev["status"] == "evaluated"
        assert ev["ai_metadata"]["fallback_used"] is False
        assert ev["ai_metadata"]["token_usage"]["total_tokens"] == 195
        # Deterministic rubric score reflects partial answer, NOT injected 5.0
        assert 1.0 <= ev["overall_score"] < 4.5
        assert ev["overall_feedback"] == ai_payload["overall_feedback"]
        evals_by_seq = {e["sequence_number"]: e for e in ev["evaluations"]}
        assert evals_by_seq[1]["feedback"] == "Good clarity; mention isolation levels explicitly."
        assert evals_by_seq[2]["feedback"] == "Solid REST overview; include idempotency key semantics."
        assert "Scored " in evals_by_seq[3]["feedback"]  # Blank AI feedback fell back to deterministic text
        assert "MUST NOT OVERWRITE" not in evals_by_seq[1]["feedback"]

        # Verify persisted DB answers & session match response
        persisted = db_session.get(MockInterviewSession, UUID(ev["id"]))
        assert persisted is not None
        assert persisted.status == "evaluated"
        assert persisted.overall_score == ev["overall_score"]
        assert len(persisted.answers) == 3
        assert len(db_session.scalars(select(SkillEvidenceRecord).where(SkillEvidenceRecord.user_id == user_id)).all()) == 0
    finally:
        get_settings.cache_clear()


@pytest.mark.parametrize(
    "case_name",
    [
        "malformed_json",
        "missing_required_fields",
        "invalid_out_of_bounds_scores_and_types",
        "empty_choices_array",
        "non_dict_root_json",
        "timeout",
        "rate_limit_429",
        "provider_500_error",
    ],
)
def test_ai_evaluation_provider_failures_trigger_safe_deterministic_fallback(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    case_name: str,
) -> None:
    """Every AI failure mode degrades cleanly to deterministic fallback without 500 or arbitrary scores."""
    _enable_mock_llm_env(monkeypatch)
    try:
        headers, user_id = _register_and_login(client, f"iv_ai_err_{case_name}@careeros.ai")
        _, session = _create_backend_session(client, headers, question_count=3)

        def handler(request: httpx.Request) -> httpx.Response:
            if case_name == "malformed_json":
                return httpx.Response(200, json={"choices": [{"message": {"content": "{bad-json"}}]})
            if case_name == "missing_required_fields":
                return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({"per_question_feedback": []})}}]})
            if case_name == "invalid_out_of_bounds_scores_and_types":
                bad_obj = {
                    "overall_feedback": "short",  # violates min_length=10 + weird score types
                    "rubric_scores": {"technical_correctness": 999.0},
                }
                return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(bad_obj)}}]})
            if case_name == "empty_choices_array":
                return httpx.Response(200, json={"choices": [], "usage": {"prompt_tokens": "bad-int"}})
            if case_name == "non_dict_root_json":
                return httpx.Response(200, json=["unexpected", "list"])
            if case_name == "timeout":
                raise httpx.ReadTimeout("LLM request timed out", request=request)
            if case_name == "rate_limit_429":
                return httpx.Response(429, headers={"Retry-After": "10"}, json={"error": {"message": "rate limit"}})
            return httpx.Response(503, json={"error": "upstream unavailable"})

        answers = [
            {
                "question_id": q["id"],
                "answer_text": "I would design idempotent endpoints, database validation, and clear transaction boundaries.",
            }
            for q in session["questions"]
        ]
        with _install_llm_transport(handler):
            res = client.post(
                f"/api/v1/interviews/sessions/{session['id']}/submit",
                json={"answers": answers},
                headers=headers,
            )

        assert res.status_code == 200
        ev = res.json()
        assert ev["status"] == "evaluated"
        assert ev["ai_metadata"]["fallback_used"] is True
        assert 1.0 <= ev["overall_score"] <= 5.0
        for item in ev["evaluations"]:
            assert 1.0 <= item["question_score"] <= 5.0
            for score_val in item["rubric_scores"].values():
                assert 1.0 <= score_val <= 5.0
            assert "Scored " in item["feedback"]

        assert len(db_session.scalars(select(SkillEvidenceRecord).where(SkillEvidenceRecord.user_id == user_id)).all()) == 0
        assert len(db_session.scalars(select(StudentSkill).where(StudentSkill.user_id == user_id)).all()) == 0
    finally:
        get_settings.cache_clear()


def test_interview_lifecycle_validation_partial_duplicate_and_state_transitions(
    client: TestClient,
    db_session: Session,
) -> None:
    """Verify full lifecycle, anti-leak, partial/duplicate/invalid question checks, and abandoned state blocking."""
    headers, user_id = _register_and_login(client, "iv_lifecycle@careeros.ai")
    careers = client.get("/api/v1/careers", headers=headers).json()
    backend_role = next(c for c in careers if c["slug"] == "backend-developer")

    # Mark SQL & REST weak via failing assessment + create project so questions reflect gaps & project
    recs = client.get(f"/api/v1/projects/recommendations?career_role_id={backend_role['id']}", headers=headers).json()
    proj = client.post(
        "/api/v1/projects",
        json={"project_template_id": recs["recommendations"][0]["template_id"]},
        headers=headers,
    ).json()

    # Invalid career role -> 404
    assert (
        client.post(
            "/api/v1/interviews/sessions",
            json={"career_role_id": str(uuid4()), "difficulty": "standard", "question_count": 4},
            headers=headers,
        ).status_code
        == 404
    )

    _, session = _create_backend_session(
        client, headers, difficulty="advanced", question_count=4, project_id=proj["id"]
    )
    sid = session["id"]
    assert session["status"] == "in_progress"
    assert len(session["questions"]) == 4
    assert session["questions"][0]["question_type"] == "project_architecture"
    assert proj["title"] in session["questions"][0]["prompt"]
    assert any(q["question_type"] in ("technical_gap", "problem_solving") for q in session["questions"])

    # Pre-submit anti-leak check on both create and GET detail
    detail_before = client.get(f"/api/v1/interviews/sessions/{sid}", headers=headers)
    assert detail_before.status_code == 200
    assert "expected_key_points" not in json.dumps(detail_before.json())
    assert detail_before.json()["evaluations"] == []
    assert detail_before.json()["overall_feedback"] is None
    assert detail_before.json()["weak_competencies"] == []

    qs = session["questions"]

    # 1. Partial submission (3 of 4 questions) -> 422
    partial = client.post(
        f"/api/v1/interviews/sessions/{sid}/submit",
        json={"answers": [{"question_id": q["id"], "answer_text": "Detailed partial response for question."} for q in qs[:3]]},
        headers=headers,
    )
    assert partial.status_code == 422

    # 2. Duplicate question_id in payload -> 422
    dup_q = client.post(
        f"/api/v1/interviews/sessions/{sid}/submit",
        json={
            "answers": [
                {"question_id": qs[0]["id"], "answer_text": "First answer entry for question one."},
                {"question_id": qs[0]["id"], "answer_text": "Duplicate answer entry for question one."},
            ]
        },
        headers=headers,
    )
    assert dup_q.status_code == 422

    # 3. Foreign / nonexistent question_id -> 422
    foreign_q = client.post(
        f"/api/v1/interviews/sessions/{sid}/submit",
        json={"answers": [{"question_id": str(uuid4()), "answer_text": "Answer targeting nonexistent question ID."}]},
        headers=headers,
    )
    assert foreign_q.status_code == 422

    # Confirm failed validation attempts did NOT mutate session status or persist partial MockInterviewAnswer rows
    assert len(db_session.scalars(select(MockInterviewAnswer).where(MockInterviewAnswer.session_id == UUID(sid))).all()) == 0
    assert db_session.get(MockInterviewSession, UUID(sid)).status == "in_progress"  # type: ignore[union-attr]

    # 4. Valid complete submission -> evaluated & linked 1-to-1 per question
    valid_answers = []
    for idx, q in enumerate(qs):
        if idx == 0:
            txt = (
                f"In {proj['title']}, architecture boundaries validate schema inputs, handle transaction rollback "
                "and database failure modes because idempotency prevents duplicate writes."
            )
        else:
            txt = f"Generic answer number {idx} that misses deep rubric criteria."
        valid_answers.append({"question_id": q["id"], "answer_text": txt})

    ok_eval = client.post(
        f"/api/v1/interviews/sessions/{sid}/submit",
        json={"answers": valid_answers},
        headers=headers,
    )
    assert ok_eval.status_code == 200
    ev = ok_eval.json()
    assert ev["status"] == "evaluated"
    assert len(ev["evaluations"]) == 4
    # Each evaluation links to exact question_id and answer_text
    for q, ans, item in zip(qs, valid_answers, ev["evaluations"]):
        assert item["question_id"] == q["id"]
        assert item["answer_text"] == ans["answer_text"]
        assert len(item["expected_key_points"]) > 0
    # Strong Q1 scores strictly higher than generic answers
    assert ev["evaluations"][0]["question_score"] > ev["evaluations"][1]["question_score"]

    # Retrieve persisted evaluated detail
    reloaded = client.get(f"/api/v1/interviews/sessions/{sid}", headers=headers)
    assert reloaded.status_code == 200
    assert reloaded.json()["overall_score"] == ev["overall_score"]
    assert len(reloaded.json()["evaluations"]) == 4

    # 5. Post-completion resubmit -> 409 Conflict
    resub = client.post(
        f"/api/v1/interviews/sessions/{sid}/submit",
        json={"answers": valid_answers},
        headers=headers,
    )
    assert resub.status_code == 409

    # 6. Abandoned session rejects submission with 409 Conflict
    _, abandoned_sess = _create_backend_session(client, headers, question_count=3)
    db_abandoned = db_session.get(MockInterviewSession, UUID(abandoned_sess["id"]))
    assert db_abandoned is not None
    db_abandoned.status = "abandoned"
    db_session.commit()
    abandoned_sub = client.post(
        f"/api/v1/interviews/sessions/{abandoned_sess['id']}/submit",
        json={
            "answers": [
                {"question_id": q["id"], "answer_text": "Attempt to submit to abandoned session."}
                for q in abandoned_sess["questions"]
            ]
        },
        headers=headers,
    )
    assert abandoned_sub.status_code == 409


def test_interview_pagination_cross_user_isolation_and_missing_ids(
    client: TestClient,
) -> None:
    """Verify pagination parameters, invalid limits/offsets, cross-user 403, and 404 boundaries."""
    headers_a, _ = _register_and_login(client, "iv_pag_owner@careeros.ai", "Owner A")
    headers_b, _ = _register_and_login(client, "iv_pag_other@careeros.ai", "Other B")

    created_ids = []
    for _ in range(3):
        _, s = _create_backend_session(client, headers_a, question_count=3)
        created_ids.append(s["id"])

    # Valid pagination
    page_1 = client.get("/api/v1/interviews/sessions?limit=2&offset=0", headers=headers_a)
    page_2 = client.get("/api/v1/interviews/sessions?limit=2&offset=2", headers=headers_a)
    assert page_1.status_code == 200 and len(page_1.json()) == 2
    assert page_2.status_code == 200 and len(page_2.json()) == 1
    assert {s["id"] for s in page_1.json()} | {s["id"] for s in page_2.json()} == set(created_ids)

    # Invalid pagination parameters -> 422
    assert client.get("/api/v1/interviews/sessions?limit=0", headers=headers_a).status_code == 422
    assert client.get("/api/v1/interviews/sessions?limit=101", headers=headers_a).status_code == 422
    assert client.get("/api/v1/interviews/sessions?offset=-1", headers=headers_a).status_code == 422

    # Cross-user access: User B cannot list, view, create with User A's project, or submit User A's session
    assert client.get("/api/v1/interviews/sessions", headers=headers_b).json() == []
    target_id = created_ids[0]
    detail_a = client.get(f"/api/v1/interviews/sessions/{target_id}", headers=headers_a).json()
    assert client.get(f"/api/v1/interviews/sessions/{target_id}", headers=headers_b).status_code == 403
    assert (
        client.post(
            f"/api/v1/interviews/sessions/{target_id}/submit",
            json={
                "answers": [
                    {"question_id": q["id"], "answer_text": "Cross-user submit attempt should fail."}
                    for q in detail_a["questions"]
                ]
            },
            headers=headers_b,
        ).status_code
        == 403
    )

    # Missing session identifier -> 404
    missing_sid = str(uuid4())
    assert client.get(f"/api/v1/interviews/sessions/{missing_sid}", headers=headers_a).status_code == 404
    assert (
        client.post(
            f"/api/v1/interviews/sessions/{missing_sid}/submit",
            json={"answers": [{"question_id": str(uuid4()), "answer_text": "Missing session attempt."}]},
            headers=headers_a,
        ).status_code
        == 404
    )

    # Cross-user project ID in session creation -> 403
    careers = client.get("/api/v1/careers", headers=headers_a).json()
    recs = client.get(f"/api/v1/projects/recommendations?career_role_id={careers[0]['id']}", headers=headers_a).json()
    proj_a = client.post(
        "/api/v1/projects",
        json={"project_template_id": recs["recommendations"][0]["template_id"]},
        headers=headers_a,
    ).json()
    assert (
        client.post(
            "/api/v1/interviews/sessions",
            json={"career_role_id": careers[0]["id"], "student_project_id": proj_a["id"], "question_count": 3},
            headers=headers_b,
        ).status_code
        == 403
    )


def test_interview_roadmap_adaptation_failure_isolation_and_no_duplicate_evidence(
    client: TestClient,
    db_session: Session,
) -> None:
    """Verify adaptation failure never rolls back evaluated interview results and duplicate calls add no events."""
    headers, user_id = _register_and_login(client, "iv_adapt_resilience@careeros.ai")
    careers = client.get("/api/v1/careers", headers=headers).json()
    backend_role = next(c for c in careers if c["slug"] == "backend-developer")

    rm = client.post(
        "/api/v1/roadmaps/generate",
        json={"career_role_id": backend_role["id"], "weekly_learning_hours": 10, "target_timeline_weeks": 12},
        headers=headers,
    ).json()

    # Session 1: Failure inside adapt_active_roadmaps_for_user MUST NOT lose evaluated session/answers
    _, s1 = _create_backend_session(client, headers, question_count=3)
    answers_1 = [
        {"question_id": q["id"], "answer_text": "I would quickly skim docs and try code."}
        for q in s1["questions"]
    ]
    with patch(
        "app.services.roadmap_adapt.adapt_active_roadmaps_for_user",
        side_effect=RuntimeError("Simulated roadmap lock timeout"),
    ):
        res_1 = client.post(
            f"/api/v1/interviews/sessions/{s1['id']}/submit",
            json={"answers": answers_1},
            headers=headers,
        )
    assert res_1.status_code == 200
    assert res_1.json()["status"] == "evaluated"
    persisted_s1 = db_session.get(MockInterviewSession, UUID(s1["id"]))
    assert persisted_s1 is not None and persisted_s1.status == "evaluated"
    assert len(persisted_s1.answers) == 3

    # Session 2: Normal evaluation triggers Flow E adaptation + 409 resubmit adds zero duplicate events/evidence
    _, s2 = _create_backend_session(client, headers, question_count=3)
    answers_2 = [
        {"question_id": q["id"], "answer_text": "I would quickly skim docs and try code."}
        for q in s2["questions"]
    ]
    res_2 = client.post(
        f"/api/v1/interviews/sessions/{s2['id']}/submit",
        json={"answers": answers_2},
        headers=headers,
    )
    assert res_2.status_code == 200

    logs_after = list(
        db_session.scalars(
            select(RoadmapAdaptationLog).where(RoadmapAdaptationLog.roadmap_id == UUID(rm["id"]))
        ).all()
    )
    events_after = list(
        db_session.scalars(
            select(RoadmapEvent).where(
                RoadmapEvent.roadmap_id == UUID(rm["id"]),
                RoadmapEvent.event_type == "roadmap_adapted",
            )
        ).all()
    )
    iv_logs_before_dup = [l for l in logs_after if l.trigger_type == "interview_feedback"]
    assert len(iv_logs_before_dup) == 1

    # Resubmit same session -> 409 and no new adaptation logs, events, or skill evidence
    assert (
        client.post(
            f"/api/v1/interviews/sessions/{s2['id']}/submit",
            json={"answers": answers_2},
            headers=headers,
        ).status_code
        == 409
    )
    assert (
        len(
            db_session.scalars(
                select(RoadmapAdaptationLog).where(RoadmapAdaptationLog.roadmap_id == UUID(rm["id"]))
            ).all()
        )
        == len(logs_after)
    )
    assert (
        len(
            db_session.scalars(
                select(RoadmapEvent).where(
                    RoadmapEvent.roadmap_id == UUID(rm["id"]),
                    RoadmapEvent.event_type == "roadmap_adapted",
                )
            ).all()
        )
        == len(events_after)
    )
    assert len(db_session.scalars(select(SkillEvidenceRecord).where(SkillEvidenceRecord.user_id == user_id)).all()) == 0
    assert len(db_session.scalars(select(StudentSkill).where(StudentSkill.user_id == user_id)).all()) == 0
