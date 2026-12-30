"""Subphase 3G-C regression tests: public portfolio must never expose private GitHub repositories."""

from datetime import datetime, timedelta, timezone
import json
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.career import CareerRole, Skill
from app.models.portfolio import CareerPortfolio, PortfolioShareLink
from app.models.project import ProjectAnalysis, ProjectEvidenceSubmission, StudentProject
from app.services.skill_passport import record_github_candidate_evidence

PRIVATE_REPO = "secret-org/private-vault"
PRIVATE_URL = "https://github.com/secret-org/private-vault"
PUBLIC_REPO = "public-org/open-api"
PUBLIC_URL = "https://github.com/public-org/open-api"


def _register_and_login(
    client: TestClient, email: str, full_name: str = "Portfolio Privacy Student"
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


def _add_verified_skill_via_assessment(
    client: TestClient, headers: dict[str, str]
) -> str:
    careers = client.get("/api/v1/careers", headers=headers).json()
    backend_role = next(c for c in careers if c["slug"] == "backend-developer")
    assmt = client.get(
        f"/api/v1/careers/{backend_role['id']}/assessment", headers=headers
    ).json()
    attempt = client.post(
        f"/api/v1/assessments/{assmt['id']}/attempts", headers=headers
    ).json()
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
    return backend_role["id"]


def _seed_analysis(
    db: Session,
    *,
    user_id: UUID,
    repo_full_name: str,
    repo_url: str,
    is_private: bool,
    analyzed_at: datetime | None = None,
) -> ProjectAnalysis:
    row = ProjectAnalysis(
        user_id=user_id,
        repo_full_name=repo_full_name,
        repo_url=repo_url,
        is_private=is_private,
        analysis_status="completed",
        detected_technologies=["Python", "FastAPI"],
        has_tests=True,
        has_ci=bool(not is_private),
        has_docs=True,
        analyzed_at=analyzed_at or datetime.now(timezone.utc),
    )
    db.add(row)
    db.commit()
    return row


def _make_public_and_share(client: TestClient, headers: dict[str, str]) -> tuple[str, str]:
    upd = client.put("/api/v1/portfolio", json={"is_public": True}, headers=headers)
    assert upd.status_code == 200
    link = client.post(
        "/api/v1/portfolio/share-links",
        json={"label": "Privacy Review", "expires_in_days": 7},
        headers=headers,
    )
    assert link.status_code == 201
    return link.json()["share_token"], link.json()["id"]


def _seed_completed_project_with_private_repo(
    db: Session, *, user_id: UUID, career_role_id: UUID
) -> None:
    role = db.get(CareerRole, career_role_id)
    assert role is not None
    db.add(
        StudentProject(
            user_id=user_id,
            career_role_id=career_role_id,
            title="Private Repo Project",
            description="Completed project linked to a private repository.",
            difficulty=3,
            status="completed",
            progress_pct=100.0,
            repository_url=PRIVATE_URL,
            completed_at=datetime.now(timezone.utc),
        )
    )
    db.commit()


def _seed_custom_project(
    db: Session,
    *,
    user_id: UUID,
    career_role_id: UUID,
    title: str,
    description: str,
    tech_stack: list[str] | None = None,
    repository_url: str | None = None,
    demo_url: str | None = None,
    evidence_summary: str | None = None,
) -> StudentProject:
    project = StudentProject(
        user_id=user_id,
        career_role_id=career_role_id,
        title=title,
        description=description,
        difficulty=3,
        status="completed",
        progress_pct=100.0,
        tech_stack=tech_stack or [],
        repository_url=repository_url,
        demo_url=demo_url,
        completed_at=datetime.now(timezone.utc),
    )
    db.add(project)
    db.flush()
    if evidence_summary is not None:
        db.add(
            ProjectEvidenceSubmission(
                student_project_id=project.id,
                user_id=user_id,
                submission_type="completion",
                repository_url=repository_url,
                summary=evidence_summary,
                verification_status="verified",
            )
        )
    db.commit()
    return project


def test_public_portfolio_redacts_private_repo_identifiers_in_free_text(
    client: TestClient,
    seeded_db: Session,
) -> None:
    """3G-C1: private repo names/URLs never appear in public free text; public refs and owner data stay."""
    headers, user_id = _register_and_login(client, "privacy_c1_text@careeros.ai")
    role_id = _add_verified_skill_via_assessment(client, headers)
    _seed_analysis(
        seeded_db,
        user_id=user_id,
        repo_full_name=PRIVATE_REPO,
        repo_url=PRIVATE_URL,
        is_private=True,
    )
    _seed_analysis(
        seeded_db,
        user_id=user_id,
        repo_full_name=PUBLIC_REPO,
        repo_url=PUBLIC_URL,
        is_private=False,
    )

    original_headline = "Public API work with public-org/open-api"
    original_bio = "Built secret-org/private-vault and public-org/open-api."
    original_description = (
        "Private name secret-org/private-vault, URL "
        "HTTPS://WWW.GitHub.com/Secret-Org/Private-Vault.git, encoded "
        "secret-org%2fprivate-vault, bare private-vault, and public "
        f"repo {PUBLIC_REPO} at {PUBLIC_URL}."
    )
    original_tech = ["Python", PRIVATE_REPO, "FastAPI"]
    original_evidence = f"Evidence for {PRIVATE_REPO} with {PUBLIC_REPO}."

    project = _seed_custom_project(
        seeded_db,
        user_id=user_id,
        career_role_id=UUID(role_id),
        title="Mixed Reference Project",
        description=original_description,
        tech_stack=original_tech,
        repository_url=PUBLIC_URL,
        demo_url=PRIVATE_URL,
        evidence_summary=original_evidence,
    )

    # Mixed headline/bio: private identifiers in one, public references in the other.
    assert client.put(
        "/api/v1/portfolio",
        json={"headline": original_headline, "bio": original_bio},
        headers=headers,
    ).status_code == 200
    token, _ = _make_public_and_share(client, headers)

    pub = client.get(f"/api/v1/public/portfolios/{token}")
    assert pub.status_code == 200
    data = pub.json()
    dumped = data["headline"] + "\n" + (data["bio"] or "") + "\n" + json.dumps(data)
    lowered = dumped.lower()
    for leaked in ("secret-org", "private-vault", "secret-org%2fprivate-vault"):
        assert leaked not in lowered

    # Private identifiers are replaced, unrelated public text is preserved.
    assert data["headline"] == original_headline
    assert data["bio"] == "Built [redacted] and public-org/open-api."
    pub_project = next(
        p for p in data["completed_projects"] if p["title"] == "Mixed Reference Project"
    )
    desc = pub_project["description"]
    assert desc.count("[redacted]") >= 4
    assert PRIVATE_REPO not in desc.lower()
    assert "private-vault" not in desc.lower()
    assert "secret-org" not in desc.lower()
    assert PUBLIC_REPO in desc
    assert PUBLIC_URL in desc
    assert pub_project["tech_stack"] == ["Python", "FastAPI"]
    assert pub_project["repository_url"] == PUBLIC_URL
    assert pub_project["demo_url"] is None
    assert pub_project["verified_evidence_submitted"] is True

    # Legitimate public repository information stays visible.
    assert [e["repo_full_name"] for e in data["github_evidence"]] == [PUBLIC_REPO]
    assert data["github_evidence"][0]["repo_url"] == PUBLIC_URL

    # Owner private portfolio keeps the original free text.
    owner = client.get("/api/v1/portfolio", headers=headers)
    assert owner.status_code == 200
    owner_data = owner.json()
    assert owner_data["headline"] == original_headline
    assert owner_data["bio"] == original_bio
    owner_project = next(
        p
        for p in owner_data["contents"]["completed_projects"]
        if p["title"] == "Mixed Reference Project"
    )
    assert owner_project["description"] == original_description
    assert owner_project["tech_stack"] == original_tech
    assert owner_project["repository_url"] == PUBLIC_URL
    assert owner_project["demo_url"] == PRIVATE_URL

    # Database rows keep the original records.
    seeded_db.refresh(project)
    portfolio_row = seeded_db.scalar(
        select(CareerPortfolio).where(CareerPortfolio.user_id == user_id)
    )
    assert portfolio_row is not None
    seeded_db.refresh(portfolio_row)
    assert portfolio_row.headline == original_headline
    assert portfolio_row.bio == original_bio
    assert project.description == original_description
    assert project.tech_stack == original_tech
    assert project.demo_url == PRIVATE_URL
    evidence_row = seeded_db.scalar(
        select(ProjectEvidenceSubmission).where(
            ProjectEvidenceSubmission.student_project_id == project.id
        )
    )
    assert evidence_row is not None
    assert evidence_row.summary == original_evidence


def test_public_portfolio_redacts_legacy_snapshot_free_text_private_identifiers(
    client: TestClient,
    seeded_db: Session,
    monkeypatch,
) -> None:
    """3G-C1: legacy cached snapshot free text with private identifiers is sanitized publicly."""
    headers, user_id = _register_and_login(client, "privacy_c1_legacy@careeros.ai")
    _add_verified_skill_via_assessment(client, headers)
    _seed_analysis(
        seeded_db,
        user_id=user_id,
        repo_full_name=PRIVATE_REPO,
        repo_url=PRIVATE_URL,
        is_private=True,
    )
    _seed_analysis(
        seeded_db,
        user_id=user_id,
        repo_full_name=PUBLIC_REPO,
        repo_url=PUBLIC_URL,
        is_private=False,
    )
    token, _ = _make_public_and_share(client, headers)
    assert client.post("/api/v1/portfolio/sync", headers=headers).status_code == 200

    portfolio = seeded_db.scalar(
        select(CareerPortfolio).where(CareerPortfolio.user_id == user_id)
    )
    assert portfolio is not None
    original_headline = "Legacy headline for secret-org/private-vault"
    original_bio = "Legacy bio links https://www.github.com/Secret-Org/Private-Vault.git"
    portfolio.headline = original_headline
    portfolio.bio = original_bio

    legacy = dict(portfolio.cached_snapshot or {})
    legacy["github_evidence"] = [
        {
            "repo_full_name": PRIVATE_REPO,
            "repo_url": PRIVATE_URL,
            "detected_technologies": ["Python"],
            "has_tests": True,
            "has_ci": False,
            "has_docs": True,
            "verification_status": "candidate",
            "analyzed_at": datetime.now(timezone.utc).isoformat(),
        },
        {
            "repo_full_name": PUBLIC_REPO,
            "repo_url": PUBLIC_URL,
            "detected_technologies": ["Python"],
            "has_tests": True,
            "has_ci": True,
            "has_docs": True,
            "verification_status": "candidate",
            "analyzed_at": datetime.now(timezone.utc).isoformat(),
        },
    ]
    legacy["completed_projects"] = [
        {
            "title": "Legacy secret-org/private-vault dashboard",
            "career_title": "Backend Developer",
            "description": (
                "Legacy text uses https://github.com/secret-org/private-vault "
                "and public-org/open-api."
            ),
            "difficulty": 2,
            "tech_stack": ["Python", PRIVATE_REPO],
            "repository_url": PRIVATE_URL,
            "demo_url": "https://www.github.com/Secret-Org/Private-Vault.git",
            "completed_milestones": 3,
            "total_milestones": 3,
            "verified_evidence_submitted": True,
            "completed_at": datetime.now(timezone.utc).isoformat(),
        }
    ]
    legacy["verified_skills"] = [
        {
            "skill_name": "Legacy skill for secret-org/private-vault",
            "skill_category": "Backend",
            "proficiency_level": 3.0,
            "proficiency_label": "Advanced",
            "evidence_source": "github:secret-org/private-vault",
            "is_verified": True,
        }
    ]
    portfolio.cached_snapshot = legacy
    seeded_db.commit()

    # Skip snapshot refresh to prove the public response filter handles stale free text.
    monkeypatch.setattr(
        "app.services.portfolio_service._sync_portfolio_entity",
        lambda db, portfolio: portfolio,
    )
    pub = client.get(f"/api/v1/public/portfolios/{token}")
    assert pub.status_code == 200
    data = pub.json()
    dumped = json.dumps(data)
    lowered = dumped.lower()
    assert "secret-org" not in lowered
    assert "private-vault" not in lowered
    assert data["headline"] == "Legacy headline for [redacted]"
    assert data["bio"] == "Legacy bio links https://www.[redacted].git"
    assert [e["repo_full_name"] for e in data["github_evidence"]] == [PUBLIC_REPO]
    project = data["completed_projects"][0]
    assert project["title"] == "Legacy [redacted] dashboard"
    assert project["description"] == "Legacy text uses https://[redacted] and public-org/open-api."
    assert project["tech_stack"] == ["Python"]
    assert project["repository_url"] is None
    assert project["demo_url"] is None
    assert data["verified_skills"][0]["skill_name"] == "Legacy skill for [redacted]"
    assert data["verified_skills"][0]["evidence_source"] == "github:[redacted]"

    # Owner private response keeps the legacy snapshot text unchanged.
    owner = client.get("/api/v1/portfolio", headers=headers)
    assert owner.status_code == 200
    owner_data = owner.json()
    assert owner_data["headline"] == original_headline
    assert owner_data["bio"] == original_bio
    owner_project = owner_data["contents"]["completed_projects"][0]
    assert PRIVATE_REPO in owner_project["title"]
    assert PRIVATE_REPO in owner_project["description"]
    assert owner_project["repository_url"] == PRIVATE_URL
    seeded_db.refresh(portfolio)
    assert portfolio.headline == original_headline
    assert portfolio.bio == original_bio


def test_public_portfolio_evidence_submission_text_with_private_repo_is_not_exposed(
    client: TestClient,
    seeded_db: Session,
) -> None:
    """3G-C1: evidence submission summaries with private repo identifiers stay internal."""
    headers, user_id = _register_and_login(client, "privacy_c1_evidence@careeros.ai")
    role_id = _add_verified_skill_via_assessment(client, headers)
    _seed_analysis(
        seeded_db,
        user_id=user_id,
        repo_full_name=PRIVATE_REPO,
        repo_url=PRIVATE_URL,
        is_private=True,
    )
    original_summary = (
        "Evidence description mentions secret-org/private-vault and public-org/open-api."
    )
    project = _seed_custom_project(
        seeded_db,
        user_id=user_id,
        career_role_id=UUID(role_id),
        title="Evidence Submission Project",
        description="Completed project with verified evidence.",
        tech_stack=["Python"],
        repository_url=PUBLIC_URL,
        evidence_summary=original_summary,
    )
    token, _ = _make_public_and_share(client, headers)

    pub = client.get(f"/api/v1/public/portfolios/{token}")
    assert pub.status_code == 200
    data = pub.json()
    dumped = json.dumps(data)
    lowered = dumped.lower()
    assert "secret-org" not in lowered
    assert "private-vault" not in lowered
    assert "Evidence description mentions" not in dumped
    pub_project = next(
        p for p in data["completed_projects"] if p["title"] == "Evidence Submission Project"
    )
    assert pub_project["verified_evidence_submitted"] is True
    assert pub_project["repository_url"] == PUBLIC_URL

    evidence = seeded_db.scalar(
        select(ProjectEvidenceSubmission).where(
            ProjectEvidenceSubmission.student_project_id == project.id
        )
    )
    assert evidence is not None
    assert evidence.summary == original_summary
    seeded_db.refresh(project)
    assert project.description == "Completed project with verified evidence."


def test_public_portfolio_excludes_private_repositories_and_preserves_verified_skills(
    client: TestClient,
    seeded_db: Session,
) -> None:
    """Test A + C + D + F: private repo hidden publicly, public repo and verified skills kept, owner keeps access."""
    headers, user_id = _register_and_login(client, "privacy_a@careeros.ai")
    other_headers, _ = _register_and_login(client, "privacy_a_other@careeros.ai", "Other Student")
    role_id = _add_verified_skill_via_assessment(client, headers)

    _seed_analysis(
        seeded_db,
        user_id=user_id,
        repo_full_name=PRIVATE_REPO,
        repo_url=PRIVATE_URL,
        is_private=True,
        analyzed_at=datetime.now(timezone.utc),
    )
    _seed_analysis(
        seeded_db,
        user_id=user_id,
        repo_full_name=PUBLIC_REPO,
        repo_url=PUBLIC_URL,
        is_private=False,
        analyzed_at=datetime.now(timezone.utc) - timedelta(minutes=1),
    )
    _seed_completed_project_with_private_repo(
        seeded_db, user_id=user_id, career_role_id=UUID(role_id)
    )

    # Candidate evidence from the private repo stays in the Skill Passport as candidate-only.
    python_skill = seeded_db.scalar(select(Skill).where(Skill.slug == "python"))
    assert python_skill is not None
    record_github_candidate_evidence(
        seeded_db,
        user_id=user_id,
        skill_ids=[python_skill.id],
        repo_full_name=PRIVATE_REPO,
    )
    seeded_db.commit()

    token, link_id = _make_public_and_share(client, headers)

    # Repeated sync must never make the private repository reappear.
    for _ in range(2):
        sync_res = client.post("/api/v1/portfolio/sync", headers=headers)
        assert sync_res.status_code == 200
        priv_data = sync_res.json()
        owner_entries = {e["repo_full_name"]: e for e in priv_data["contents"]["github_evidence"]}
        assert PRIVATE_REPO in owner_entries
        assert owner_entries[PRIVATE_REPO]["is_private"] is True
        assert owner_entries[PRIVATE_REPO]["repo_url"] == PRIVATE_URL
        assert PUBLIC_REPO in owner_entries
        assert owner_entries[PUBLIC_REPO]["is_private"] is False
        owner_project = next(
            p for p in priv_data["contents"]["completed_projects"] if p["title"] == "Private Repo Project"
        )
        assert owner_project["repository_url"] == PRIVATE_URL

    pub = client.get(f"/api/v1/public/portfolios/{token}")
    assert pub.status_code == 200
    pub_data = pub.json()
    pub_dump = json.dumps(pub_data)

    # Private repository name, URL, and metadata are absent from the whole public payload.
    assert PRIVATE_REPO not in pub_dump
    assert PRIVATE_URL not in pub_dump
    assert "secret-org" not in pub_dump
    assert "private-vault" not in pub_dump
    assert all(e["repo_full_name"] != PRIVATE_REPO for e in pub_data["github_evidence"])
    assert all(e["repo_url"] != PRIVATE_URL for e in pub_data["github_evidence"])

    # Public repository information remains visible.
    assert [e["repo_full_name"] for e in pub_data["github_evidence"]] == [PUBLIC_REPO]
    assert pub_data["github_evidence"][0]["repo_url"] == PUBLIC_URL
    assert pub_data["github_evidence"][0]["is_private"] is False

    # Completed project with a private repository URL loses only the private URL publicly.
    pub_project = next(
        p for p in pub_data["completed_projects"] if p["title"] == "Private Repo Project"
    )
    assert pub_project["repository_url"] is None

    # Verified skill evidence is preserved independently of repository visibility.
    assert len(pub_data["verified_skills"]) >= 1
    assert all(s["is_verified"] is True for s in pub_data["verified_skills"])

    # Another user's private portfolio does not include the owner's repositories or projects.
    other_pf = client.get("/api/v1/portfolio", headers=other_headers).json()
    other_dump = json.dumps(other_pf)
    assert PRIVATE_REPO not in other_dump
    assert PUBLIC_REPO not in other_dump
    assert "Private Repo Project" not in other_dump
    assert client.delete(
        f"/api/v1/portfolio/share-links/{link_id}", headers=other_headers
    ).status_code == 403

    # After adding another public analysis and syncing again, the private repo is still absent.
    _seed_analysis(
        seeded_db,
        user_id=user_id,
        repo_full_name="public-org/second-api",
        repo_url="https://github.com/public-org/second-api",
        is_private=False,
        analyzed_at=datetime.now(timezone.utc) + timedelta(minutes=1),
    )
    assert client.post("/api/v1/portfolio/sync", headers=headers).status_code == 200
    pub_after = client.get(f"/api/v1/public/portfolios/{token}")
    assert pub_after.status_code == 200
    names = {e["repo_full_name"] for e in pub_after.json()["github_evidence"]}
    assert PRIVATE_REPO not in names
    assert {PUBLIC_REPO, "public-org/second-api"}.issubset(names)
    assert PRIVATE_REPO not in json.dumps(pub_after.json())


def test_public_portfolio_filters_legacy_cached_snapshot_private_repositories(
    client: TestClient,
    seeded_db: Session,
    monkeypatch,
) -> None:
    """Test B: a legacy cached snapshot with private repo data is filtered at public response time."""
    headers, user_id = _register_and_login(client, "privacy_b@careeros.ai")
    _add_verified_skill_via_assessment(client, headers)
    _seed_analysis(
        seeded_db,
        user_id=user_id,
        repo_full_name=PRIVATE_REPO,
        repo_url=PRIVATE_URL,
        is_private=True,
    )
    _seed_analysis(
        seeded_db,
        user_id=user_id,
        repo_full_name=PUBLIC_REPO,
        repo_url=PUBLIC_URL,
        is_private=False,
    )
    token, _ = _make_public_and_share(client, headers)
    # Populate the snapshot with the current implementation.
    assert client.post("/api/v1/portfolio/sync", headers=headers).status_code == 200

    # Simulate a legacy snapshot generated before the privacy fix: private entry serialized
    # without an is_private field, plus a stale private URL inside a completed project.
    portfolio = seeded_db.scalar(select(CareerPortfolio).where(CareerPortfolio.user_id == user_id))
    assert portfolio is not None
    legacy = dict(portfolio.cached_snapshot or {})
    legacy["github_evidence"] = [
        {
            "repo_full_name": PRIVATE_REPO,
            "repo_url": PRIVATE_URL,
            "detected_technologies": ["Python", "FastAPI"],
            "has_tests": True,
            "has_ci": False,
            "has_docs": True,
            "verification_status": "candidate",
            "analyzed_at": datetime.now(timezone.utc).isoformat(),
        },
        {
            "repo_full_name": PUBLIC_REPO,
            "repo_url": PUBLIC_URL,
            "detected_technologies": ["Python"],
            "has_tests": True,
            "has_ci": True,
            "has_docs": True,
            "verification_status": "candidate",
            "analyzed_at": datetime.now(timezone.utc).isoformat(),
        },
    ]
    legacy["completed_projects"] = [
        {
            "title": "Legacy Project",
            "career_title": "Backend Developer",
            "description": "Legacy snapshot entry.",
            "difficulty": 2,
            "tech_stack": ["Python"],
            "repository_url": PRIVATE_URL,
            "demo_url": None,
            "completed_milestones": 3,
            "total_milestones": 3,
            "verified_evidence_submitted": True,
            "completed_at": datetime.now(timezone.utc).isoformat(),
        }
    ]
    portfolio.cached_snapshot = legacy
    seeded_db.commit()

    # Skip snapshot refresh to prove the public response filter itself blocks stale private data.
    monkeypatch.setattr(
        "app.services.portfolio_service._sync_portfolio_entity",
        lambda db, portfolio: portfolio,
    )
    pub = client.get(f"/api/v1/public/portfolios/{token}")
    assert pub.status_code == 200
    data = pub.json()
    dumped = json.dumps(data)
    assert PRIVATE_REPO not in dumped
    assert PRIVATE_URL not in dumped
    assert "secret-org" not in dumped
    assert [e["repo_full_name"] for e in data["github_evidence"]] == [PUBLIC_REPO]
    assert data["completed_projects"][0]["repository_url"] is None
    assert len(data["verified_skills"]) >= 1


def test_public_portfolio_share_link_security_with_private_repositories(
    client: TestClient,
    seeded_db: Session,
) -> None:
    """Test E: expired, revoked, invalid, cross-user, and private-visibility link behavior is preserved."""
    headers, user_id = _register_and_login(client, "privacy_e@careeros.ai")
    other_headers, _ = _register_and_login(client, "privacy_e_other@careeros.ai", "Other Student")
    _seed_analysis(
        seeded_db,
        user_id=user_id,
        repo_full_name=PRIVATE_REPO,
        repo_url=PRIVATE_URL,
        is_private=True,
    )

    # Private portfolio refuses public access even with a valid token.
    private_link = client.post(
        "/api/v1/portfolio/share-links",
        json={"label": "Private Check", "expires_in_days": 7},
        headers=headers,
    )
    assert private_link.status_code == 201
    assert client.get(
        f"/api/v1/public/portfolios/{private_link.json()['share_token']}"
    ).status_code == 404

    # Invalid token format/unknown token rejected.
    assert client.get("/api/v1/public/portfolios/not-a-real-token").status_code == 404

    token, link_id = _make_public_and_share(client, headers)
    assert client.get(f"/api/v1/public/portfolios/{token}").status_code == 200

    # Expired link rejected.
    link = seeded_db.scalar(select(PortfolioShareLink).where(PortfolioShareLink.id == UUID(link_id)))
    assert link is not None
    link.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
    seeded_db.commit()
    assert client.get(f"/api/v1/public/portfolios/{token}").status_code == 404

    # Restore expiry; another user cannot revoke it.
    link.expires_at = datetime.now(timezone.utc) + timedelta(days=7)
    seeded_db.commit()
    assert client.delete(
        f"/api/v1/portfolio/share-links/{link_id}", headers=other_headers
    ).status_code == 403

    # Owner revocation blocks the link permanently.
    rev = client.delete(f"/api/v1/portfolio/share-links/{link_id}", headers=headers)
    assert rev.status_code == 200
    assert rev.json()["is_revoked"] is True
    assert client.get(f"/api/v1/public/portfolios/{token}").status_code == 404

    # Turning public visibility off blocks a fresh, valid link again.
    token2, _ = _make_public_and_share(client, headers)
    assert client.get(f"/api/v1/public/portfolios/{token2}").status_code == 200
    assert client.put(
        "/api/v1/portfolio", json={"is_public": False}, headers=headers
    ).status_code == 200
    assert client.get(f"/api/v1/public/portfolios/{token2}").status_code == 404
