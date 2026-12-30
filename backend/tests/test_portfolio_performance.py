"""Subphase 3G-P tests: portfolio snapshot lifecycle, bounded queries, and privacy preservation."""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.orm import Session

import app.services.portfolio_service as portfolio_service
from app.models.career import Skill
from app.models.portfolio import CareerPortfolio, PortfolioShareLink
from app.models.project import ProjectAnalysis, ProjectEvidenceSubmission, StudentProject
from app.models.student_skill import StudentSkill
from app.services.skill_passport import record_github_candidate_evidence

PRIVATE_REPO = "secret-org/private-vault"
PRIVATE_URL = "https://github.com/secret-org/private-vault"
PUBLIC_REPO = "public-org/open-api"
PUBLIC_URL = "https://github.com/public-org/open-api"


def _register_and_login(
    client: TestClient, email: str, full_name: str = "Portfolio Perf Student"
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


@contextmanager
def _statement_counter(db: Session):
    engine = db.get_bind()
    counter = {"select": 0, "write": 0}

    def before(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            counter["select"] += 1
        else:
            counter["write"] += 1

    event.listen(engine, "before_cursor_execute", before)
    try:
        yield counter
    finally:
        event.remove(engine, "before_cursor_execute", before)


def _complete_backend_assessment(client: TestClient, headers: dict[str, str]) -> dict:
    careers = client.get("/api/v1/careers", headers=headers).json()
    role = next(c for c in careers if c["slug"] == "backend-developer")
    assmt = client.get(f"/api/v1/careers/{role['id']}/assessment", headers=headers).json()
    attempt = client.post(f"/api/v1/assessments/{assmt['id']}/attempts", headers=headers).json()
    sub = client.post(
        f"/api/v1/assessments/attempts/{attempt['attempt_id']}/submit",
        json={
            "answers": [
                {"question_id": q["id"], "selected_option_index": 0}
                for q in assmt["questions"]
            ]
        },
        headers=headers,
    )
    assert sub.status_code == 200
    return role


def _seed_analysis(
    db: Session,
    *,
    user_id: UUID,
    repo_full_name: str,
    repo_url: str,
    is_private: bool,
    analyzed_at: datetime,
) -> None:
    db.add(
        ProjectAnalysis(
            user_id=user_id,
            repo_full_name=repo_full_name,
            repo_url=repo_url,
            is_private=is_private,
            analysis_status="completed",
            detected_technologies=["Python", "FastAPI"],
            has_tests=True,
            has_ci=not is_private,
            has_docs=True,
            analyzed_at=analyzed_at,
        )
    )
    db.commit()


def _make_public_and_share(client: TestClient, headers: dict[str, str]) -> tuple[str, str]:
    upd = client.put("/api/v1/portfolio", json={"is_public": True}, headers=headers)
    assert upd.status_code == 200
    link = client.post(
        "/api/v1/portfolio/share-links",
        json={"label": "Perf Review", "expires_in_days": 7},
        headers=headers,
    )
    assert link.status_code == 201
    return link.json()["share_token"], link.json()["id"]


def _create_custom_project(
    client: TestClient,
    headers: dict[str, str],
    *,
    career_role_id: str,
    title: str,
    milestone_count: int = 4,
    target_skill_slugs: list[str] | None = None,
) -> dict:
    res = client.post(
        "/api/v1/projects",
        json={
            "career_role_id": career_role_id,
            "title": title,
            "description": f"{title} with verifiable scope and passing tests.",
            "start_immediately": True,
            "target_skill_slugs": target_skill_slugs or [],
            "milestones": [
                {
                    "title": f"Milestone {i}",
                    "description": f"Deliver milestone {i} with tests.",
                    "estimated_hours": 3.0,
                }
                for i in range(1, milestone_count + 1)
            ],
        },
        headers=headers,
    )
    assert res.status_code == 201, res.text
    return res.json()


def _portfolio_snapshot(db: Session, *, user_id: UUID) -> dict:
    db.expire_all()
    portfolio = db.scalar(select(CareerPortfolio).where(CareerPortfolio.user_id == user_id))
    assert portfolio is not None
    return dict(portfolio.cached_snapshot or {})


def test_repeated_private_reads_reuse_snapshot_without_rebuild_or_writes(
    client: TestClient,
    seeded_db: Session,
    monkeypatch,
) -> None:
    headers, _ = _register_and_login(client, "perf_private_reads@careeros.ai")
    _complete_backend_assessment(client, headers)

    first = client.get("/api/v1/portfolio", headers=headers)
    assert first.status_code == 200
    assert len(first.json()["contents"]["verified_skills"]) >= 1
    synced_at = first.json()["last_synced_at"]

    calls = {"n": 0}
    original = portfolio_service._build_portfolio_snapshot

    def spy(*args, **kwargs):
        calls["n"] += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(portfolio_service, "_build_portfolio_snapshot", spy)

    for _ in range(3):
        with _statement_counter(seeded_db) as counter:
            res = client.get("/api/v1/portfolio", headers=headers)
        assert res.status_code == 200
        assert res.json()["last_synced_at"] == synced_at
        assert res.json()["contents"] == first.json()["contents"]
        assert calls["n"] == 0
        assert counter["select"] <= 4
        assert counter["write"] == 0

    # Explicit sync still forces a rebuild.
    sync_res = client.post("/api/v1/portfolio/sync", headers=headers)
    assert sync_res.status_code == 200
    assert calls["n"] == 1


def test_repeated_public_reads_reuse_snapshot_with_bounded_queries_and_counter(
    client: TestClient,
    seeded_db: Session,
    monkeypatch,
) -> None:
    headers, user_id = _register_and_login(client, "perf_public_reads@careeros.ai")
    role = _complete_backend_assessment(client, headers)
    now = datetime.now(timezone.utc)
    _seed_analysis(
        seeded_db,
        user_id=user_id,
        repo_full_name=PRIVATE_REPO,
        repo_url=PRIVATE_URL,
        is_private=True,
        analyzed_at=now,
    )
    for i in range(10):
        _seed_analysis(
            seeded_db,
            user_id=user_id,
            repo_full_name=f"public-org/repo-{i}",
            repo_url=f"https://github.com/public-org/repo-{i}",
            is_private=False,
            analyzed_at=now - timedelta(minutes=i + 1),
        )
    seeded_db.add(
        StudentProject(
            user_id=user_id,
            career_role_id=UUID(role["id"]),
            title="Private Repo Project",
            description=f"Project linked to {PRIVATE_REPO}.",
            difficulty=3,
            status="completed",
            progress_pct=100.0,
            repository_url=PRIVATE_URL,
            completed_at=now,
        )
    )
    seeded_db.commit()

    token, link_id = _make_public_and_share(client, headers)
    warm = client.get(f"/api/v1/public/portfolios/{token}")
    assert warm.status_code == 200
    assert PRIVATE_REPO not in json.dumps(warm.json())

    calls = {"n": 0}
    original = portfolio_service._build_portfolio_snapshot

    def spy(*args, **kwargs):
        calls["n"] += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(portfolio_service, "_build_portfolio_snapshot", spy)

    for _ in range(2):
        with _statement_counter(seeded_db) as counter:
            res = client.get(f"/api/v1/public/portfolios/{token}")
        assert res.status_code == 200
        data = res.json()
        dumped = json.dumps(data)
        assert PRIVATE_REPO not in dumped
        assert PRIVATE_URL not in dumped
        assert "public-org/repo-0" in dumped
        assert calls["n"] == 0
        assert counter["select"] <= 3
        assert counter["write"] <= 1

    seeded_db.expire_all()
    link = seeded_db.scalar(select(PortfolioShareLink).where(PortfolioShareLink.id == UUID(link_id)))
    assert link is not None
    assert link.access_count == 3  # warm read + two repeated reads
    assert link.last_accessed_at is not None


def test_evidence_change_hook_and_stale_snapshot_refresh(
    client: TestClient,
    seeded_db: Session,
    monkeypatch,
) -> None:
    headers, user_id = _register_and_login(client, "perf_freshness@careeros.ai")

    initial = client.get("/api/v1/portfolio", headers=headers)
    assert initial.status_code == 200
    assert initial.json()["contents"]["verified_skills"] == []

    calls = {"n": 0}
    original = portfolio_service._build_portfolio_snapshot

    def spy(*args, **kwargs):
        calls["n"] += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(portfolio_service, "_build_portfolio_snapshot", spy)

    # Assessment submission hook rebuilds the snapshot in the same transaction.
    _complete_backend_assessment(client, headers)
    assert calls["n"] >= 1
    rebuilt_count = calls["n"]
    fresh = client.get("/api/v1/portfolio", headers=headers)
    assert fresh.status_code == 200
    assert len(fresh.json()["contents"]["verified_skills"]) >= 1
    assert calls["n"] == rebuilt_count  # read reused the snapshot

    # A stale snapshot is refreshed on read even without a new mutation hook.
    seeded_db.expire_all()
    portfolio = seeded_db.scalar(select(CareerPortfolio).where(CareerPortfolio.user_id == user_id))
    assert portfolio is not None
    portfolio.last_synced_at = datetime.now(timezone.utc) - timedelta(hours=1)
    seeded_db.commit()
    calls["n"] = 0
    stale = client.get("/api/v1/portfolio", headers=headers)
    assert stale.status_code == 200
    assert calls["n"] == 1

    # Stale public snapshot also refreshes safely and includes current evidence.
    token, _ = _make_public_and_share(client, headers)
    seeded_db.expire_all()
    portfolio = seeded_db.scalar(select(CareerPortfolio).where(CareerPortfolio.user_id == user_id))
    assert portfolio is not None
    portfolio.last_synced_at = datetime.now(timezone.utc) - timedelta(hours=1)
    seeded_db.commit()
    calls["n"] = 0
    pub = client.get(f"/api/v1/public/portfolios/{token}")
    assert pub.status_code == 200
    assert len(pub.json()["verified_skills"]) >= 1
    assert calls["n"] == 1


def test_project_status_completion_and_milestone_changes_update_portfolio(
    client: TestClient,
    seeded_db: Session,
) -> None:
    headers, user_id = _register_and_login(client, "perf_project_sync@careeros.ai")
    assert client.get("/api/v1/portfolio", headers=headers).status_code == 200
    careers = client.get("/api/v1/careers", headers=headers).json()
    role = careers[0]

    project = _create_custom_project(
        client,
        headers,
        career_role_id=role["id"],
        title="Status Completion Project",
        milestone_count=4,
    )
    pid = project["id"]
    for ms in project["milestones"][:2]:
        assert (
            client.patch(
                f"/api/v1/project-milestones/{ms['id']}",
                json={"status": "completed", "completion_notes": "Done."},
                headers=headers,
            ).status_code
            == 200
        )
    assert (
        client.patch(
            f"/api/v1/projects/{pid}/status", json={"status": "submitted"}, headers=headers
        ).status_code
        == 200
    )
    now = datetime.now(timezone.utc)
    seeded_db.add(
        ProjectEvidenceSubmission(
            student_project_id=UUID(pid),
            user_id=user_id,
            submission_type="completion",
            summary="Pre-existing verified completion evidence for status transition test.",
            verification_status="verified",
            submitted_at=now,
            verified_at=now,
        )
    )
    seeded_db.commit()

    completed = client.patch(
        f"/api/v1/projects/{pid}/status", json={"status": "completed"}, headers=headers
    )
    assert completed.status_code == 200
    snapshot = _portfolio_snapshot(seeded_db, user_id=user_id)
    entry = next(p for p in snapshot["completed_projects"] if p["title"] == "Status Completion Project")
    assert entry["completed_milestones"] == 4
    assert entry["verified_evidence_submitted"] is True

    # Reverting a milestone on a completed project updates the cached snapshot.
    first_ms_id = project["milestones"][0]["id"]
    reopened = client.patch(
        f"/api/v1/project-milestones/{first_ms_id}",
        json={"status": "pending"},
        headers=headers,
    )
    assert reopened.status_code == 200
    snapshot = _portfolio_snapshot(seeded_db, user_id=user_id)
    entry = next(p for p in snapshot["completed_projects"] if p["title"] == "Status Completion Project")
    assert entry["completed_milestones"] == 3


def test_project_evidence_completion_and_passport_verification_update_portfolio(
    client: TestClient,
    seeded_db: Session,
) -> None:
    headers, user_id = _register_and_login(client, "perf_passport_sync@careeros.ai")
    assert client.get("/api/v1/portfolio", headers=headers).status_code == 200
    careers = client.get("/api/v1/careers", headers=headers).json()
    role = careers[0]
    python_skill = seeded_db.scalar(select(Skill).where(Skill.slug == "python"))
    assert python_skill is not None

    project = _create_custom_project(
        client,
        headers,
        career_role_id=role["id"],
        title="Evidence Sync Project",
        milestone_count=4,
        target_skill_slugs=["python"],
    )
    pid = project["id"]
    for ms in project["milestones"]:
        assert (
            client.patch(
                f"/api/v1/project-milestones/{ms['id']}",
                json={"status": "completed", "completion_notes": "Done."},
                headers=headers,
            ).status_code
            == 200
        )
    evidence = client.post(
        f"/api/v1/projects/{pid}/evidence",
        json={
            "submission_type": "completion",
            "repository_url": "https://github.com/perf/evidence-sync",
            "summary": "Completed project with verified artifacts and passing tests.",
        },
        headers=headers,
    )
    assert evidence.status_code == 201

    snapshot = _portfolio_snapshot(seeded_db, user_id=user_id)
    assert any(p["title"] == "Evidence Sync Project" for p in snapshot["completed_projects"])
    assert any(s["skill_name"] == python_skill.name for s in snapshot["verified_skills"])
    assert any(s["evidence_source"] == "project" for s in snapshot["verified_skills"])

    # Candidate evidence stays unverified until the explicit verification hook runs.
    candidate = record_github_candidate_evidence(
        seeded_db,
        user_id=user_id,
        skill_ids=[python_skill.id],
        repo_full_name="perf/candidate-repo",
    )[0]
    seeded_db.commit()
    verify = client.post(
        f"/api/v1/students/me/skill-passport/records/{candidate.id}/verify",
        json={"related_project_id": pid},
        headers=headers,
    )
    assert verify.status_code == 200, verify.text

    refreshed = _portfolio_snapshot(seeded_db, user_id=user_id)
    verified_names = {s["skill_name"] for s in refreshed["verified_skills"]}
    assert python_skill.name in verified_names
    owner = client.get("/api/v1/portfolio", headers=headers).json()
    assert any(
        s["skill_name"] == python_skill.name for s in owner["contents"]["verified_skills"]
    )


def test_public_privacy_revocation_and_expiry_with_reused_snapshot(
    client: TestClient,
    seeded_db: Session,
) -> None:
    headers, user_id = _register_and_login(client, "perf_public_privacy@careeros.ai")
    role = _complete_backend_assessment(client, headers)
    now = datetime.now(timezone.utc)
    _seed_analysis(
        seeded_db,
        user_id=user_id,
        repo_full_name=PRIVATE_REPO,
        repo_url=PRIVATE_URL,
        is_private=True,
        analyzed_at=now,
    )
    _seed_analysis(
        seeded_db,
        user_id=user_id,
        repo_full_name=PUBLIC_REPO,
        repo_url=PUBLIC_URL,
        is_private=False,
        analyzed_at=now - timedelta(minutes=1),
    )
    seeded_db.add(
        StudentProject(
            user_id=user_id,
            career_role_id=UUID(role["id"]),
            title="Mixed Project",
            description=f"Uses {PRIVATE_REPO} and {PUBLIC_REPO}.",
            difficulty=3,
            status="completed",
            progress_pct=100.0,
            repository_url=PUBLIC_URL,
            demo_url=PRIVATE_URL,
            completed_at=now,
        )
    )
    seeded_db.commit()

    token, link_id = _make_public_and_share(client, headers)
    first = client.get(f"/api/v1/public/portfolios/{token}")
    assert first.status_code == 200
    second = client.get(f"/api/v1/public/portfolios/{token}")
    assert second.status_code == 200
    dumped = json.dumps(second.json())
    assert PRIVATE_REPO not in dumped
    assert PRIVATE_URL not in dumped
    assert "secret-org" not in dumped
    assert PUBLIC_REPO in dumped
    project = next(p for p in second.json()["completed_projects"] if p["title"] == "Mixed Project")
    assert project["demo_url"] is None
    assert "secret-org/private-vault" not in project["description"].lower()
    assert "[redacted]" in project["description"]

    # Revocation blocks the next request immediately.
    revoke = client.delete(f"/api/v1/portfolio/share-links/{link_id}", headers=headers)
    assert revoke.status_code == 200
    assert client.get(f"/api/v1/public/portfolios/{token}").status_code == 404

    # Private toggle and expiry are still enforced on fresh snapshots.
    token2, link2_id = _make_public_and_share(client, headers)
    assert client.get(f"/api/v1/public/portfolios/{token2}").status_code == 200
    assert (
        client.put("/api/v1/portfolio", json={"is_public": False}, headers=headers).status_code
        == 200
    )
    assert client.get(f"/api/v1/public/portfolios/{token2}").status_code == 404
    assert (
        client.put("/api/v1/portfolio", json={"is_public": True}, headers=headers).status_code
        == 200
    )
    seeded_db.expire_all()
    link2 = seeded_db.scalar(select(PortfolioShareLink).where(PortfolioShareLink.id == UUID(link2_id)))
    assert link2 is not None
    link2.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
    seeded_db.commit()
    assert client.get(f"/api/v1/public/portfolios/{token2}").status_code == 404


def test_private_response_keeps_owner_private_evidence_while_snapshot_reused(
    client: TestClient,
    seeded_db: Session,
) -> None:
    headers, user_id = _register_and_login(client, "perf_owner_private@careeros.ai")
    _complete_backend_assessment(client, headers)
    now = datetime.now(timezone.utc)
    _seed_analysis(
        seeded_db,
        user_id=user_id,
        repo_full_name=PRIVATE_REPO,
        repo_url=PRIVATE_URL,
        is_private=True,
        analyzed_at=now,
    )
    seeded_db.add(
        StudentProject(
            user_id=user_id,
            career_role_id=UUID(
                next(
                    c["id"]
                    for c in client.get("/api/v1/careers", headers=headers).json()
                    if c["slug"] == "backend-developer"
                )
            ),
            title="Owner Private Project",
            description=f"Private repo {PRIVATE_REPO} stays visible to owner.",
            difficulty=3,
            status="completed",
            progress_pct=100.0,
            repository_url=PRIVATE_URL,
            completed_at=now,
        )
    )
    seeded_db.commit()
    assert client.put("/api/v1/portfolio", json={"headline": "Owner View"}, headers=headers).status_code == 200
    owner = client.get("/api/v1/portfolio", headers=headers)
    assert owner.status_code == 200
    data = owner.json()
    project = next(p for p in data["contents"]["completed_projects"] if p["title"] == "Owner Private Project")
    assert project["repository_url"] == PRIVATE_URL
    assert PRIVATE_REPO in project["description"]
    assert any(e["repo_full_name"] == PRIVATE_REPO for e in data["contents"]["github_evidence"])

    # Saving privacy settings still forces a fresh snapshot and preserves owner data.
    update = client.put(
        "/api/v1/portfolio",
        json={"visibility_settings": {"show_github_evidence": False}},
        headers=headers,
    )
    assert update.status_code == 200
    assert any(
        e["repo_full_name"] == PRIVATE_REPO
        for e in update.json()["contents"]["github_evidence"]
    )
