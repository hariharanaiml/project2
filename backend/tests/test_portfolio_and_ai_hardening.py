"""Subphase 3D hardening & cross-module regression tests for Portfolio, AI Recommender, and AI limits."""

import base64
import json
import logging
from datetime import datetime, timedelta, timezone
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
from app.models.interview import MockInterviewAnswer, MockInterviewSession
from app.models.portfolio import CareerPortfolio, PortfolioShareLink
from app.models.project import ProjectAnalysis, ProjectMentorLog, SkillEvidenceRecord
from app.models.student_skill import StudentSkill


_REAL_HTTPX_CLIENT = httpx.Client


def _install_ai_transport(handler: Callable[[httpx.Request], httpx.Response]):
    transport = httpx.MockTransport(handler)

    def _factory(*args, **kwargs):
        kwargs.pop("transport", None)
        return _REAL_HTTPX_CLIENT(transport=transport, **kwargs)

    return patch("app.services.ai_provider.httpx.Client", side_effect=_factory)


def _install_github_transport(handler: Callable[[httpx.Request], httpx.Response]):
    transport = httpx.MockTransport(handler)

    def _factory(*args, **kwargs):
        kwargs.pop("transport", None)
        return _REAL_HTTPX_CLIENT(transport=transport, **kwargs)

    return patch("app.services.github_intelligence.httpx.Client", side_effect=_factory)


def _register_and_login(
    client: TestClient,
    email: str,
    full_name: str = "Subphase 3D Student",
) -> tuple[dict[str, str], UUID]:
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": full_name},
    )
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    me = client.get("/api/v1/auth/me", headers=headers).json()
    return headers, UUID(me["id"])


def test_portfolio_explicit_sync_visibility_toggles_failure_isolation_and_privacy(
    client: TestClient,
    db_session: Session,
) -> None:
    """Verify explicit POST /portfolio/sync, toggle filters, failure preservation, and zero PII leakage."""
    headers, user_id = _register_and_login(client, "pf_hardening@careeros.ai", "Portfolio Privacy User")
    other_headers, _ = _register_and_login(client, "pf_other@careeros.ai", "Other Portfolio User")

    # Onboard with self-reported skill so unverified_skills has Python before verification
    assert (
        client.post(
            "/api/v1/students/me/complete-onboarding",
            json={
                "full_name": "Portfolio Privacy User",
                "education_level": "Undergraduate",
                "degree": "B.S. CS",
                "specialization": "Backend",
                "institution": "State University",
                "graduation_year": 2026,
                "current_year_of_study": 3,
                "interests": ["Backend", "Databases"],
                "self_reported_skills": ["Kubernetes"],
                "preferred_career": "Backend Developer",
                "weekly_learning_hours": 10,
                "target_timeline": "3 months",
            },
            headers=headers,
        ).status_code
        == 200
    )

    careers = client.get("/api/v1/careers", headers=headers).json()
    backend_role = next(c for c in careers if c["slug"] == "backend-developer")

    # Complete assessment (verified skills + assessment record), roadmap, and project
    assmt = client.get(f"/api/v1/careers/{backend_role['id']}/assessment", headers=headers).json()
    att = client.post(f"/api/v1/assessments/{assmt['id']}/attempts", headers=headers).json()
    assert (
        client.post(
            f"/api/v1/assessments/attempts/{att['attempt_id']}/submit",
            json={"answers": [{"question_id": q["id"], "selected_option_index": 0} for q in assmt["questions"]]},
            headers=headers,
        ).status_code
        == 200
    )

    client.post(
        "/api/v1/roadmaps/generate",
        json={"career_role_id": backend_role["id"], "weekly_learning_hours": 10, "target_timeline_weeks": 12},
        headers=headers,
    )

    recs = client.get(f"/api/v1/projects/recommendations?career_role_id={backend_role['id']}", headers=headers).json()
    proj = client.post(
        "/api/v1/projects",
        json={"project_template_id": recs["recommendations"][0]["template_id"]},
        headers=headers,
    ).json()
    for ms in proj["milestones"]:
        client.patch(f"/api/v1/project-milestones/{ms['id']}", json={"status": "completed"}, headers=headers)
    assert (
        client.post(
            f"/api/v1/projects/{proj['id']}/evidence",
            json={
                "submission_type": "completion",
                "repository_url": "https://github.com/privacy-user/be-service",
                "summary": "Completed FastAPI service with passing automated tests and migrations.",
            },
            headers=headers,
        ).status_code
        == 201
    )

    # Create portfolio privately first
    priv = client.get("/api/v1/portfolio", headers=headers)
    assert priv.status_code == 200
    assert priv.json()["is_public"] is False

    # Explicit POST /api/v1/portfolio/sync & repeated sync idempotency
    sync_1 = client.post("/api/v1/portfolio/sync", headers=headers)
    sync_2 = client.post("/api/v1/portfolio/sync", headers=headers)
    assert sync_1.status_code == 200 and sync_2.status_code == 200
    s2_body = sync_2.json()
    assert len(s2_body["contents"]["verified_skills"]) >= 1
    assert len(s2_body["contents"]["unverified_skills"]) >= 1
    assert len(s2_body["contents"]["assessments"]) == 1
    assert len(s2_body["contents"]["completed_projects"]) == 1
    assert len(s2_body["contents"]["roadmap_progress"]) == 1
    assert s2_body["contents"]["readiness_summary"] is not None
    # Repeated sync does not duplicate portfolio records
    assert len(db_session.scalars(select(CareerPortfolio).where(CareerPortfolio.user_id == user_id)).all()) == 1

    # Sync failure leaves existing persisted cached_snapshot and verified evidence completely intact
    with patch("app.services.portfolio_service._build_portfolio_snapshot", side_effect=RuntimeError("Sync failure")):
        with pytest.raises(RuntimeError, match="Sync failure"):
            client.post("/api/v1/portfolio/sync", headers=headers)

    db_pf = db_session.scalar(select(CareerPortfolio).where(CareerPortfolio.user_id == user_id))
    assert db_pf is not None
    assert len(db_pf.cached_snapshot["verified_skills"]) == len(s2_body["contents"]["verified_skills"])
    assert len(db_pf.cached_snapshot["completed_projects"]) == 1

    # Make public & issue share token
    assert (
        client.put(
            "/api/v1/portfolio",
            json={
                "is_public": True,
                "visibility_settings": {
                    "show_verified_skills": True,
                    "show_self_reported_skills": False,
                    "show_assessments": False,
                    "show_completed_projects": True,
                    "show_github_evidence": False,
                    "show_roadmap_progress": False,
                    "show_readiness_summary": False,
                },
            },
            headers=headers,
        ).status_code
        == 200
    )
    share_token = client.post(
        "/api/v1/portfolio/share-links",
        json={"label": "Toggle Verification", "expires_in_days": 7},
        headers=headers,
    ).json()["share_token"]

    pub_filtered = client.get(f"/api/v1/public/portfolios/{share_token}").json()
    assert len(pub_filtered["verified_skills"]) >= 1
    assert pub_filtered["unverified_skills"] == []
    assert pub_filtered["assessments"] == []
    assert len(pub_filtered["completed_projects"]) == 1
    assert pub_filtered["roadmap_progress"] == []
    assert pub_filtered["readiness_summary"] is None

    # Flip toggles to show assessments, self-reported, roadmap progress, and readiness summary while hiding verified skills & projects
    assert (
        client.put(
            "/api/v1/portfolio",
            json={
                "visibility_settings": {
                    "show_verified_skills": False,
                    "show_self_reported_skills": True,
                    "show_assessments": True,
                    "show_completed_projects": False,
                    "show_github_evidence": True,
                    "show_roadmap_progress": True,
                    "show_readiness_summary": True,
                }
            },
            headers=headers,
        ).status_code
        == 200
    )
    pub_flipped = client.get(f"/api/v1/public/portfolios/{share_token}").json()
    assert pub_flipped["verified_skills"] == []
    assert len(pub_flipped["unverified_skills"]) >= 1
    assert len(pub_flipped["assessments"]) == 1
    assert pub_flipped["completed_projects"] == []
    assert len(pub_flipped["roadmap_progress"]) == 1
    assert pub_flipped["readiness_summary"] is not None

    # Invalid target career on update returns 404; other user gets isolated empty portfolio, cannot see/revoke owner's links
    assert (
        client.put(
            "/api/v1/portfolio",
            json={"target_career_id": str(uuid4())},
            headers=headers,
        ).status_code
        == 404
    )
    other_pf = client.get("/api/v1/portfolio", headers=other_headers).json()
    assert other_pf["share_links"] == []
    assert other_pf["contents"]["completed_projects"] == []

    dumped = json.dumps(pub_flipped)
    assert "pf_hardening@careeros.ai" not in dumped
    assert str(user_id) not in dumped
    assert str(db_pf.id) not in dumped


def test_project_recommender_uses_shared_ai_provider_with_valid_and_failure_fallbacks(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify Project Recommender routes through shared ai_provider and preserves deterministic scoring."""
    caplog.set_level(logging.INFO)
    headers, _ = _register_and_login(client, "rec_ai@careeros.ai")
    careers = client.get("/api/v1/careers", headers=headers).json()
    backend_role = next(c for c in careers if c["slug"] == "backend-developer")

    # Baseline deterministic scores without LLM configured
    det_res = client.get(
        f"/api/v1/projects/recommendations?career_role_id={backend_role['id']}&limit=2",
        headers=headers,
    )
    assert det_res.status_code == 200
    det_items = det_res.json()["recommendations"]
    assert len(det_items) == 2
    assert all(it["explanation_source"] == "deterministic_fallback" for it in det_items)

    secret_key = "sk-test-recommender-DO-NOT-LEAK"
    monkeypatch.setenv("LLM_API_KEY", secret_key)
    monkeypatch.setenv("LLM_MAX_RETRIES", "0")
    get_settings.cache_clear()
    try:
        # 1. Valid LLM response through ai_provider -> explanation_source == "llm", scores UNCHANGED
        call_urls: list[str] = []

        def valid_handler(request: httpx.Request) -> httpx.Response:
            call_urls.append(str(request.url))
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "why_recommended": "Closes core FastAPI and PostgreSQL skill gaps cleanly.",
                                        "career_relevance_score": 99.9,  # Must NEVER overwrite deterministic score
                                    }
                                )
                            }
                        }
                    ],
                    "usage": {"prompt_tokens": 25, "completion_tokens": 15, "total_tokens": 40},
                },
            )

        import app.services.ai_insights as ai_insights_module
        import app.services.roadmap_ai as roadmap_ai_module

        assert not hasattr(ai_insights_module, "_call_llm_json")
        assert not hasattr(roadmap_ai_module, "_call_llm_with_retries")
        with _install_ai_transport(valid_handler):
            llm_res = client.get(
                f"/api/v1/projects/recommendations?career_role_id={backend_role['id']}&limit=2",
                headers=headers,
            )
        assert llm_res.status_code == 200
        assert len(call_urls) == 2  # Exercises real ai_provider.httpx.Client for the 2 paged items
        llm_items = llm_res.json()["recommendations"]
        assert all(it["explanation_source"] == "llm" for it in llm_items)
        assert [it["career_relevance_score"] for it in llm_items] == [
            it["career_relevance_score"] for it in det_items
        ]
        assert secret_key not in llm_res.text

        # 2. Failure cases: 429, 500, 503, ReadTimeout, ConnectError, malformed JSON, missing field, short text -> deterministic fallback
        failure_handlers: list[Callable[[httpx.Request], httpx.Response]] = [
            lambda req: httpx.Response(429, headers={"Retry-After": "15"}, json={"error": "rate limit"}),
            lambda req: httpx.Response(500, json={"error": "internal error"}),
            lambda req: httpx.Response(503, json={"error": "overloaded"}),
            lambda req: (_ for _ in ()).throw(httpx.ReadTimeout("timeout", request=req)),
            lambda req: (_ for _ in ()).throw(httpx.ConnectError("refused", request=req)),
            lambda req: httpx.Response(200, json={"choices": [{"message": {"content": "{not-json"}}]}),
            lambda req: httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({"wrong_key": "hi"})}}]}),
            lambda req: httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({"why_recommended": "short"})}}]}),
        ]
        # Clear cached successful explanations so each failure case exercises the provider fallback.
        reset_rate_limits()
        for h in failure_handlers:
            with _install_ai_transport(h):
                fb_res = client.get(
                    f"/api/v1/projects/recommendations?career_role_id={backend_role['id']}&limit=1",
                    headers=headers,
                )
            assert fb_res.status_code == 200
            fb_item = fb_res.json()["recommendations"][0]
            assert fb_item["explanation_source"] == "deterministic_fallback"
            assert fb_item["career_relevance_score"] == det_items[0]["career_relevance_score"]
            assert secret_key not in fb_res.text

        assert secret_key not in caplog.text
    finally:
        get_settings.cache_clear()


def test_ai_endpoints_rate_limits_and_provider_failures_leave_clean_db(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify AI endpoint 429 enforcement and upstream LLM error/timeout fallbacks keep DB/logs clean."""
    caplog.set_level(logging.INFO)
    secret_key = "sk-test-ai-limits-SECRET-999"
    headers, user_id = _register_and_login(client, "ai_limits@careeros.ai")
    careers = client.get("/api/v1/careers", headers=headers).json()
    backend_role = next(c for c in careers if c["slug"] == "backend-developer")

    recs = client.get(f"/api/v1/projects/recommendations?career_role_id={backend_role['id']}", headers=headers).json()
    proj = client.post(
        "/api/v1/projects",
        json={"project_template_id": recs["recommendations"][0]["template_id"]},
        headers=headers,
    ).json()

    monkeypatch.setenv("LLM_API_KEY", secret_key)
    monkeypatch.setenv("LLM_MAX_RETRIES", "0")
    monkeypatch.setenv("RATE_LIMIT_AI_REQUESTS", "2")
    get_settings.cache_clear()
    reset_rate_limits()
    try:
        # Mentor calls under upstream 429 and ReadTimeout fall back cleanly (2 allowed)
        with _install_ai_transport(lambda req: httpx.Response(429, json={"error": "quota exceeded"})):
            m1 = client.post(
                f"/api/v1/projects/{proj['id']}/mentor",
                json={"topic": "architecture", "question": "How should I structure service boundaries cleanly?"},
                headers=headers,
            )
        assert m1.status_code == 201
        assert m1.json()["ai_metadata"]["fallback_used"] is True

        def timeout_handler(req: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("LLM timeout", request=req)

        with _install_ai_transport(timeout_handler):
            m2 = client.post(
                f"/api/v1/projects/{proj['id']}/mentor",
                json={"topic": "testing_strategy", "question": "What transaction rollback tests should I write?"},
                headers=headers,
            )
        assert m2.status_code == 201
        assert m2.json()["ai_metadata"]["fallback_used"] is True

        # 3rd Mentor request hits local AI rate limiter -> 429 + no 3rd ProjectMentorLog written
        m3 = client.post(
            f"/api/v1/projects/{proj['id']}/mentor",
            json={"topic": "debugging", "question": "This third call should hit local rate limiting cleanly."},
            headers=headers,
        )
        assert m3.status_code == 429
        assert "Retry-After" in m3.headers
        assert (
            len(
                db_session.scalars(
                    select(ProjectMentorLog).where(ProjectMentorLog.student_project_id == UUID(proj["id"]))
                ).all()
            )
            == 2
        )

        # Interview evaluation local rate limit -> 429 + leaves session in_progress with 0 answers
        monkeypatch.setenv("RATE_LIMIT_AI_REQUESTS", "1")
        get_settings.cache_clear()
        reset_rate_limits()

        s1 = client.post(
            "/api/v1/interviews/sessions",
            json={"career_role_id": backend_role["id"], "question_count": 3},
            headers=headers,
        ).json()
        s2 = client.post(
            "/api/v1/interviews/sessions",
            json={"career_role_id": backend_role["id"], "question_count": 3},
            headers=headers,
        ).json()
        assert (
            client.post(
                f"/api/v1/interviews/sessions/{s1['id']}/submit",
                json={"answers": [{"question_id": q["id"], "answer_text": "Architectural answer covering indexes and validation."} for q in s1["questions"]]},
                headers=headers,
            ).status_code
            == 200
        )
        s2_blocked = client.post(
            f"/api/v1/interviews/sessions/{s2['id']}/submit",
            json={"answers": [{"question_id": q["id"], "answer_text": "Second interview evaluation should hit rate limit."} for q in s2["questions"]]},
            headers=headers,
        )
        assert s2_blocked.status_code == 429
        db_s2 = db_session.get(MockInterviewSession, UUID(s2["id"]))
        assert db_s2 is not None and db_s2.status == "in_progress"
        assert len(db_session.scalars(select(MockInterviewAnswer).where(MockInterviewAnswer.session_id == UUID(s2["id"]))).all()) == 0

        # GitHub analyze AI rate limit -> 2nd request blocked with 429 + Retry-After before any external GitHub call
        gh_1 = client.post(
            "/api/v1/github/analyze",
            json={"repo_full_name": "student-dev/no-conn-yet"},
            headers=headers,
        )
        assert gh_1.status_code == 404  # No active connection, still counts against github_analyze rate bucket
        gh_2_blocked = client.post(
            "/api/v1/github/analyze",
            json={"repo_full_name": "student-dev/no-conn-yet"},
            headers=headers,
        )
        assert gh_2_blocked.status_code == 429
        assert "Retry-After" in gh_2_blocked.headers

        # Ensure secrets never appeared in logs
        assert secret_key not in caplog.text
    finally:
        reset_rate_limits()
        get_settings.cache_clear()


def test_end_to_end_seven_module_cross_consistency_and_trust_boundaries(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify full cross-module data consistency across all 7 differentiating backend capabilities."""
    headers, user_id = _register_and_login(client, "e2e_seven@careeros.ai", "Seven Module Student")
    careers = client.get("/api/v1/careers", headers=headers).json()
    backend_role = next(c for c in careers if c["slug"] == "backend-developer")

    # 1. Roadmap setup + initial portfolio
    rm = client.post(
        "/api/v1/roadmaps/generate",
        json={"career_role_id": backend_role["id"], "weekly_learning_hours": 10, "target_timeline_weeks": 12},
        headers=headers,
    ).json()
    pf_init = client.get("/api/v1/portfolio", headers=headers).json()
    assert pf_init["contents"]["verified_skills"] == []

    # 2. Project Intelligence + AI Project Mentor
    rec = client.get(f"/api/v1/projects/recommendations?career_role_id={backend_role['id']}", headers=headers).json()
    proj = client.post(
        "/api/v1/projects",
        json={"project_template_id": rec["recommendations"][0]["template_id"]},
        headers=headers,
    ).json()
    mentor = client.post(
        f"/api/v1/projects/{proj['id']}/mentor",
        json={"topic": "architecture", "question": "How should I modularize routes and database transactions?"},
        headers=headers,
    )
    assert mentor.status_code == 201

    # 3. GitHub Project Intelligence (MockTransport) -> candidate evidence ONLY, zero verified skills!
    monkeypatch.setenv("GITHUB_CLIENT_ID", "gh-e2e-id")
    monkeypatch.setenv("GITHUB_CLIENT_SECRET", "gh-e2e-secret")
    get_settings.cache_clear()
    try:
        state = client.get("/api/v1/github/oauth/authorize", headers=headers).json()["state"]
        readme_b64 = base64.b64encode(b"# API\n## Setup\npip install\n## Architecture\nFastAPI + SQL").decode("ascii")

        def gh_handler(req: httpx.Request) -> httpx.Response:
            if req.url.host == "github.com":
                return httpx.Response(200, json={"access_token": "gho_e2e_token_123", "scope": "read:user"})
            p = req.url.path
            if p == "/user":
                return httpx.Response(200, json={"id": 5150, "login": "e2e-dev"})
            if p == "/repos/e2e-dev/service":
                return httpx.Response(200, json={"full_name": "e2e-dev/service", "default_branch": "main", "owner": {"login": "e2e-dev"}})
            if p.endswith("/languages"):
                return httpx.Response(200, json={"Python": 9000})
            if p.endswith("/git/trees/main"):
                return httpx.Response(200, json={"tree": [{"path": "app.py"}, {"path": "tests/test_app.py"}]})
            if p.endswith("/readme"):
                return httpx.Response(200, json={"content": readme_b64})
            return httpx.Response(200, json=[])

        with _install_github_transport(gh_handler):
            assert (
                client.post("/api/v1/github/oauth/callback", json={"code": "code-1234", "state": state}, headers=headers).status_code
                == 200
            )
            ana = client.post(
                "/api/v1/github/analyze",
                json={"repo_full_name": "e2e-dev/service", "student_project_id": proj["id"]},
                headers=headers,
            )
            assert ana.status_code == 201
    finally:
        get_settings.cache_clear()

    # Portfolio auto-synced GitHub candidate evidence; verified skills must STILL be 0!
    pf_mid = client.get("/api/v1/portfolio", headers=headers).json()
    assert len(pf_mid["contents"]["github_evidence"]) == 1
    assert pf_mid["contents"]["github_evidence"][0]["verification_status"] == "candidate"
    assert pf_mid["contents"]["verified_skills"] == []

    # 4. Readiness Simulator -> explores boost without mutating real Skill Passport or Portfolio
    sim = client.post(
        "/api/v1/simulator/readiness",
        json={
            "career_role_id": backend_role["id"],
            "scenario_title": "Simulated Full Mastery",
            "skill_adjustments": [{"skill_slug": "python", "target_proficiency": 5.0}],
        },
        headers=headers,
    ).json()
    assert sim["projected_readiness_pct"] > sim["current_readiness_pct"]
    assert sim["mutates_real_evidence"] is False
    assert client.get("/api/v1/students/me/skill-passport", headers=headers).json()["verified_skills_count"] == 0

    # 5. Mock Interview -> adapts Roadmap without forging verified skills
    iv = client.post(
        "/api/v1/interviews/sessions",
        json={"career_role_id": backend_role["id"], "student_project_id": proj["id"], "question_count": 3},
        headers=headers,
    ).json()
    assert (
        client.post(
            f"/api/v1/interviews/sessions/{iv['id']}/submit",
            json={"answers": [{"question_id": q["id"], "answer_text": "Basic summary answer."} for q in iv["questions"]]},
            headers=headers,
        ).status_code
        == 200
    )
    assert client.get("/api/v1/students/me/skill-passport", headers=headers).json()["verified_skills_count"] == 0
    rm_after_iv = client.get(f"/api/v1/roadmaps/{rm['id']}", headers=headers).json()
    assert rm_after_iv["latest_adaptation"]["trigger_type"] == "interview_feedback"

    # 6. Complete project milestones + completion evidence -> promotes Skills Passport & adapts Roadmap & updates Portfolio
    for ms in proj["milestones"]:
        assert client.patch(f"/api/v1/project-milestones/{ms['id']}", json={"status": "completed"}, headers=headers).status_code == 200
    assert (
        client.post(
            f"/api/v1/projects/{proj['id']}/evidence",
            json={
                "submission_type": "completion",
                "repository_url": "https://github.com/e2e-dev/service",
                "summary": "Completed end-to-end backend project with full test coverage.",
            },
            headers=headers,
        ).status_code
        == 201
    )

    passport_final = client.get("/api/v1/students/me/skill-passport", headers=headers).json()
    assert passport_final["verified_skills_count"] >= 1
    assert any(r["evidence_source"] == "project_verified" for r in passport_final["records"])

    # 7. Public Portfolio reflects verified skills + completed project + candidate GitHub tag accurately
    client.put("/api/v1/portfolio", json={"is_public": True}, headers=headers)
    token = client.post("/api/v1/portfolio/share-links", json={"label": "Final Review"}, headers=headers).json()["share_token"]
    pub_final = client.get(f"/api/v1/public/portfolios/{token}").json()
    assert len(pub_final["verified_skills"]) >= 1
    assert len(pub_final["completed_projects"]) == 1
    assert pub_final["completed_projects"][0]["verified_evidence_submitted"] is True
    assert pub_final["github_evidence"][0]["verification_status"] == "candidate"
