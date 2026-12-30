"""Career Evidence Portfolio Service (Phase 7).

Builds and synchronizes the student's Career Evidence Portfolio from verified assessments,
completed projects, Skill Passport records, read-only GitHub analyses, active roadmaps,
and deterministic career readiness scores.

Security & Privacy Guarantees:
  - Private by default (`is_public = False`).
  - Public access requires an active, unrevoked, non-expired unguessable token AND `is_public = True`.
  - Raw tokens are stored only as SHA-256 digests (`token_hash`).
  - Public responses never expose emails, passwords, private assessment answers, or internal IDs.
  - Verified vs self-reported / GitHub-candidate distinctions are preserved strictly.
"""

from datetime import datetime, timedelta, timezone
import logging
import re
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select, text, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, selectinload

from app.core.crypto import generate_share_token, hash_share_token
from app.models.assessment import Assessment, AssessmentAttempt
from app.models.career import CareerRole, RoleSkill
from app.models.portfolio import CareerPortfolio, PortfolioShareLink
from app.models.project import ProjectAnalysis, StudentProject
from app.models.roadmap import Roadmap, RoadmapPhase
from app.models.student_profile import StudentProfile
from app.models.user import User
from app.schemas.portfolio import (
    PortfolioAssessmentEntry,
    PortfolioContentsSnapshot,
    PortfolioGitHubEntry,
    PortfolioProjectEntry,
    PortfolioReadinessSummary,
    PortfolioRoadmapSummary,
    PortfolioSkillEntry,
    PortfolioUpdateRequest,
    PortfolioVisibilitySettings,
    PrivatePortfolioResponse,
    PublicPortfolioView,
    ShareLinkCreateRequest,
    ShareLinkCreatedResponse,
    ShareLinkPublic,
)
from app.services.roadmap_progress import calculate_roadmap_progress_stats
from app.services.skill_gap import calculate_skill_gaps
from app.services.skill_intelligence import get_student_skill_snapshots, proficiency_label

logger = logging.getLogger("careeros.portfolio")

# Snapshot freshness bound for read-triggered refreshes. Explicit mutation hooks
# rebuild immediately after evidence changes; this bound covers any unhooked
# source change so public data is never served indefinitely stale.
PORTFOLIO_SNAPSHOT_MAX_AGE_SECONDS = 300
PORTFOLIO_LOCK_TIMEOUT_MS = 5000
PORTFOLIO_BUSY_DETAIL = "Portfolio is busy. Retry the request."

_READINESS_DISCLAIMER = (
    "Career readiness metrics reflect verified competency alignment on CareerOS AI—"
    "NOT employment probability or a job placement guarantee."
)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _normalize_repo_url(url: str | None) -> str:
    """Normalize a repository URL for privacy comparisons (host/path only, no scheme or .git)."""
    if not url:
        return ""
    value = url.strip().lower()
    for prefix in ("https://", "http://"):
        if value.startswith(prefix):
            value = value[len(prefix):]
            break
    if value.startswith("www."):
        value = value[4:]
    if value.endswith(".git"):
        value = value[:-4]
    return value.rstrip("/")


def _repo_identity(repo_full_name: str | None, repo_url: str | None) -> set[tuple[str, str]]:
    keys: set[tuple[str, str]] = set()
    name = (repo_full_name or "").strip().lower()
    if name:
        keys.add(("name", name))
    normalized = _normalize_repo_url(repo_url)
    if normalized:
        keys.add(("url", normalized))
    return keys


def _analysis_rows(db: Session, *, user_id: UUID) -> list[tuple[str | None, str | None, bool]]:
    """Load only repository identity and privacy columns for one privacy context."""
    rows = db.execute(
        select(
            ProjectAnalysis.repo_full_name,
            ProjectAnalysis.repo_url,
            ProjectAnalysis.is_private,
        )
        .where(ProjectAnalysis.user_id == user_id)
        .order_by(ProjectAnalysis.analyzed_at.desc())
    ).all()
    return [(row[0], row[1], bool(row[2])) for row in rows]


def _privacy_from_analysis_rows(
    rows: list[tuple[str | None, str | None, bool]],
) -> dict[tuple[str, str], bool]:
    privacy: dict[tuple[str, str], bool] = {}
    for repo_full_name, repo_url, is_private in rows:
        for key in _repo_identity(repo_full_name, repo_url):
            privacy.setdefault(key, is_private)
    return privacy


def _latest_repo_privacy(db: Session, *, user_id: UUID) -> dict[tuple[str, str], bool]:
    """Map repository identity keys to the privacy flag of the most recent analysis."""
    return _privacy_from_analysis_rows(_analysis_rows(db, user_id=user_id))


def _latest_analyses(db: Session, *, user_id: UUID) -> list[ProjectAnalysis]:
    return list(
        db.scalars(
            select(ProjectAnalysis)
            .where(ProjectAnalysis.user_id == user_id)
            .order_by(ProjectAnalysis.analyzed_at.desc())
        ).all()
    )


_REDACTED_REPO = "[redacted]"


def _private_pattern_from_analysis_rows(
    rows: list[tuple[str | None, str | None, bool]],
    privacy: dict[tuple[str, str], bool],
) -> re.Pattern[str] | None:
    full_identifiers: set[str] = set()
    bare_identifiers: set[str] = set()
    for repo_full_name, repo_url, is_private in rows:
        if not is_private:
            continue
        keys = _repo_identity(repo_full_name, repo_url)
        if not any(privacy.get(key) is True for key in keys):
            continue
        full_name = (repo_full_name or "").strip().lower()
        if full_name:
            full_identifiers.add(full_name)
            if "/" in full_name:
                owner, repo_name = full_name.split("/", 1)
                full_identifiers.add(f"{owner}%2f{repo_name}")
                if repo_name and (
                    any(ch in repo_name for ch in "-_.") or len(repo_name) >= 6
                ):
                    bare_identifiers.add(repo_name)
        normalized = _normalize_repo_url(repo_url)
        if normalized:
            full_identifiers.add(normalized)
    if not full_identifiers and not bare_identifiers:
        return None
    alternatives: list[str] = []
    for value in sorted(full_identifiers, key=len, reverse=True):
        escaped = re.escape(value)
        alternatives.append(rf"(?<![A-Za-z0-9_-]){escaped}(?![A-Za-z0-9_-])")
    for value in sorted(bare_identifiers, key=len, reverse=True):
        escaped = re.escape(value)
        alternatives.append(rf"(?<![A-Za-z0-9_.-]){escaped}(?![A-Za-z0-9_.-])")
    return re.compile("|".join(alternatives), re.IGNORECASE)


def _analysis_privacy_context(
    db: Session, *, user_id: UUID
) -> tuple[dict[tuple[str, str], bool], re.Pattern[str] | None]:
    """Build the public privacy map and redaction pattern from one analysis query."""
    rows = _analysis_rows(db, user_id=user_id)
    privacy = _privacy_from_analysis_rows(rows)
    pattern = _private_pattern_from_analysis_rows(rows, privacy)
    return privacy, pattern


def _private_repo_text_pattern(db: Session, *, user_id: UUID) -> re.Pattern[str] | None:
    """Build a case-insensitive pattern for private repository names and URL variants."""
    _privacy, pattern = _analysis_privacy_context(db, user_id=user_id)
    return pattern


def _redact_private_text(text: str | None, pattern: re.Pattern[str] | None) -> str | None:
    if not text or pattern is None:
        return text
    return pattern.sub(_REDACTED_REPO, text)


def _contains_private_identifier(value: str | None, pattern: re.Pattern[str] | None) -> bool:
    return bool(value and pattern is not None and pattern.search(value))


def _sanitize_model_text(model, pattern: re.Pattern[str] | None, fields: tuple[str, ...]):
    if model is None or pattern is None:
        return model
    updates = {}
    for field in fields:
        value = getattr(model, field, None)
        if isinstance(value, str):
            redacted = _redact_private_text(value, pattern)
            if redacted != value:
                updates[field] = redacted
    return model.model_copy(update=updates) if updates else model


def _filter_public_github_evidence(
    db: Session,
    *,
    user_id: UUID,
    entries: list[PortfolioGitHubEntry],
    privacy: dict[tuple[str, str], bool] | None = None,
) -> list[PortfolioGitHubEntry]:
    """Keep only entries confirmed public by current database state.

    Cached snapshots are never trusted for visibility: legacy entries without `is_private`
    or entries whose repository is private/unknown are removed from public responses.
    """
    if privacy is None:
        privacy = _latest_repo_privacy(db, user_id=user_id)
    public_entries: list[PortfolioGitHubEntry] = []
    for entry in entries:
        if entry.is_private:
            continue
        keys = _repo_identity(entry.repo_full_name, entry.repo_url)
        if any(privacy.get(key) is True for key in keys):
            continue
        if not any(privacy.get(key) is False for key in keys):
            continue
        public_entries.append(entry)
    return public_entries


def _strip_private_project_repo_urls(
    db: Session,
    *,
    user_id: UUID,
    projects: list[PortfolioProjectEntry],
    pattern: re.Pattern[str] | None = None,
    privacy: dict[tuple[str, str], bool] | None = None,
) -> list[PortfolioProjectEntry]:
    """Remove private repository URLs and redact private identifiers in project text."""
    if privacy is None or pattern is None:
        context_privacy, context_pattern = _analysis_privacy_context(
            db, user_id=user_id
        )
        if privacy is None:
            privacy = context_privacy
        if pattern is None:
            pattern = context_pattern
    sanitized: list[PortfolioProjectEntry] = []
    for project in projects:
        updates: dict = {}
        for field in ("repository_url", "demo_url"):
            url = getattr(project, field)
            if not url:
                continue
            url_keys = _repo_identity(None, url)
            if any(privacy.get(key) is True for key in url_keys) or _contains_private_identifier(
                url, pattern
            ):
                updates[field] = None
        for field in ("title", "description", "career_title"):
            value = getattr(project, field)
            redacted = _redact_private_text(value, pattern)
            if redacted != value:
                updates[field] = redacted
        tech_stack = [
            item
            for item in project.tech_stack
            if not _contains_private_identifier(item, pattern)
        ]
        if tech_stack != project.tech_stack:
            updates["tech_stack"] = tech_stack
        if updates:
            project = project.model_copy(update=updates)
        sanitized.append(project)
    return sanitized


def _build_portfolio_snapshot(
    db: Session,
    *,
    user_id: UUID,
    target_career_id: UUID | None,
) -> PortfolioContentsSnapshot:
    snapshots = get_student_skill_snapshots(db, user_id)

    verified_skills: list[PortfolioSkillEntry] = []
    unverified_skills: list[PortfolioSkillEntry] = []
    for snap in snapshots.values():
        entry = PortfolioSkillEntry(
            skill_name=snap.skill_name,
            skill_category=snap.skill_category,
            proficiency_level=snap.proficiency_level,
            proficiency_label=proficiency_label(snap.proficiency_level),
            evidence_source=snap.evidence_source,
            is_verified=snap.is_verified,
        )
        if snap.is_verified:
            verified_skills.append(entry)
        else:
            unverified_skills.append(entry)

    verified_skills.sort(key=lambda s: (-(s.proficiency_level or 0.0), s.skill_name))
    unverified_skills.sort(key=lambda s: s.skill_name)

    attempts = list(
        db.scalars(
            select(AssessmentAttempt)
            .where(
                AssessmentAttempt.user_id == user_id,
                AssessmentAttempt.status == "submitted",
            )
            .options(selectinload(AssessmentAttempt.assessment).selectinload(Assessment.career_role))
            .order_by(AssessmentAttempt.submitted_at.desc())
        ).all()
    )
    assessments = [
        PortfolioAssessmentEntry(
            career_title=a.assessment.career_role.title if a.assessment and a.assessment.career_role else "Technical Assessment",
            score_percentage=a.score_percentage,
            correct_count=a.correct_count,
            total_questions=a.total_questions,
            submitted_at=a.submitted_at,
        )
        for a in attempts
    ]

    projects = list(
        db.scalars(
            select(StudentProject)
            .where(
                StudentProject.user_id == user_id,
                StudentProject.status == "completed",
            )
            .options(
                selectinload(StudentProject.career_role),
                selectinload(StudentProject.milestones),
                selectinload(StudentProject.evidence_submissions),
            )
            .order_by(StudentProject.completed_at.desc())
        ).all()
    )
    completed_projects = [
        PortfolioProjectEntry(
            title=p.title,
            career_title=p.career_role.title if p.career_role else "Career",
            description=p.description,
            difficulty=p.difficulty,
            tech_stack=list(p.tech_stack or []),
            repository_url=p.repository_url,
            demo_url=p.demo_url,
            completed_milestones=sum(1 for m in (p.milestones or []) if m.status == "completed"),
            total_milestones=len(p.milestones or []),
            verified_evidence_submitted=any(
                e.verification_status == "verified" for e in (p.evidence_submissions or [])
            ),
            completed_at=p.completed_at,
        )
        for p in projects
    ]

    analyses = list(
        db.scalars(
            select(ProjectAnalysis)
            .where(ProjectAnalysis.user_id == user_id)
            .order_by(ProjectAnalysis.analyzed_at.desc())
            .limit(10)
        ).all()
    )
    github_evidence = [
        PortfolioGitHubEntry(
            repo_full_name=a.repo_full_name,
            repo_url=a.repo_url,
            is_private=bool(a.is_private),
            detected_technologies=list(a.detected_technologies or []),
            has_tests=a.has_tests,
            has_ci=a.has_ci,
            has_docs=a.has_docs,
            verification_status="candidate",
            analyzed_at=a.analyzed_at,
        )
        for a in analyses
    ]

    roadmaps = list(
        db.scalars(
            select(Roadmap)
            .where(Roadmap.user_id == user_id, Roadmap.status.in_(("active", "completed")))
            .options(
                selectinload(Roadmap.career_role),
                selectinload(Roadmap.phases).selectinload(RoadmapPhase.items),
            )
            .order_by(Roadmap.updated_at.desc())
        ).all()
    )
    roadmap_progress: list[PortfolioRoadmapSummary] = []
    for rm in roadmaps:
        stats = calculate_roadmap_progress_stats(rm)
        roadmap_progress.append(
            PortfolioRoadmapSummary(
                career_title=rm.career_role.title if rm.career_role else "Career",
                completion_percentage=stats.completion_percentage,
                completed_items=stats.completed_items,
                total_items=stats.total_items,
                completed_phases=sum(1 for ph in rm.phases if ph.status == "completed"),
                total_phases=len(rm.phases),
            )
        )

    # Readiness summary against explicit target career or profile preferred career
    career: CareerRole | None = None
    if target_career_id is not None:
        career = db.scalar(
            select(CareerRole)
            .where(CareerRole.id == target_career_id)
            .options(selectinload(CareerRole.role_skills).selectinload(RoleSkill.skill))
        )
    if career is None:
        profile = db.scalar(select(StudentProfile).where(StudentProfile.user_id == user_id))
        all_careers = list(
            db.scalars(
                select(CareerRole).options(
                    selectinload(CareerRole.role_skills).selectinload(RoleSkill.skill)
                )
            ).all()
        )
        if profile and profile.preferred_career:
            pref = profile.preferred_career.lower()
            career = next((c for c in all_careers if c.title.lower() == pref or c.slug.lower() == pref), None)
        if career is None and all_careers:
            career = all_careers[0]

    readiness_summary: PortfolioReadinessSummary | None = None
    if career is not None:
        overall_gap, readiness_pct, coverage_pct, _, _ = calculate_skill_gaps(career, snapshots)
        readiness_summary = PortfolioReadinessSummary(
            career_title=career.title,
            readiness_alignment_pct=readiness_pct,
            evidence_coverage_pct=coverage_pct,
            overall_gap_score=overall_gap,
            disclaimer=_READINESS_DISCLAIMER,
        )

    return PortfolioContentsSnapshot(
        verified_skills=verified_skills,
        unverified_skills=unverified_skills,
        assessments=assessments,
        completed_projects=completed_projects,
        github_evidence=github_evidence,
        roadmap_progress=roadmap_progress,
        readiness_summary=readiness_summary,
    )


def _pg_sqlstate(exc: OperationalError) -> str | None:
    orig = getattr(exc, "orig", None)
    return getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)


def _is_portfolio_user_unique_violation(exc: IntegrityError) -> bool:
    """Return True only for the unique `career_portfolios.user_id` constraint."""
    orig = getattr(exc, "orig", None)
    sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    diag = getattr(orig, "diag", None)
    constraint = getattr(diag, "constraint_name", None) or getattr(
        orig, "constraint_name", None
    )
    detail = str(orig or exc).lower()
    if sqlstate is not None:
        if sqlstate != "23505":
            return False
        return (
            (constraint and "career_portfolios_user_id" in str(constraint).lower())
            or "career_portfolios_user_id_key" in detail
            or ("career_portfolios" in detail and "user_id" in detail)
        )
    if "unique constraint failed" in detail:
        return "career_portfolios.user_id" in detail
    return (
        "career_portfolios_user_id_key" in detail
        or ("career_portfolios" in detail and "user_id" in detail and "unique" in detail)
    )


def _get_or_create_portfolio(db: Session, user_id: UUID) -> CareerPortfolio:
    """Concurrency-safe get-or-create for the one-portfolio-per-user constraint.

    Two first-time requests can both miss the initial SELECT. The insert runs in
    a savepoint; only the expected unique `user_id` conflict is recovered by
    re-reading the winning row. Unrelated integrity errors still propagate.
    """
    stmt = (
        select(CareerPortfolio)
        .where(CareerPortfolio.user_id == user_id)
        .options(selectinload(CareerPortfolio.share_links))
    )
    portfolio = db.scalar(stmt)
    if portfolio is not None:
        return portfolio

    user = db.get(User, user_id)
    default_headline = f"{user.full_name} — Career Evidence Portfolio" if user else "Career Evidence Portfolio"
    new_portfolio = CareerPortfolio(
        user_id=user_id,
        headline=default_headline,
        is_public=False,  # Always private by default
        visibility_settings=PortfolioVisibilitySettings().model_dump(),
        share_links=[],
    )
    try:
        with db.begin_nested():
            db.add(new_portfolio)
            db.flush()
        return new_portfolio
    except IntegrityError as exc:
        if not _is_portfolio_user_unique_violation(exc):
            raise
        existing = db.scalar(stmt)
        if existing is None:
            raise
        return existing


def _snapshot_values_fresh(
    cached_snapshot: dict | None,
    last_synced_at: datetime | None,
    *,
    now: datetime,
) -> bool:
    if not cached_snapshot or last_synced_at is None:
        return False
    age = (now - _ensure_utc(last_synced_at)).total_seconds()
    return 0 <= age <= PORTFOLIO_SNAPSHOT_MAX_AGE_SECONDS


def _snapshot_is_fresh(portfolio: CareerPortfolio, *, now: datetime) -> bool:
    return _snapshot_values_fresh(
        portfolio.cached_snapshot,
        portfolio.last_synced_at,
        now=now,
    )


def _lock_and_reload_portfolio(db: Session, portfolio_id: UUID) -> CareerPortfolio | None:
    """Lock one portfolio row with a bounded transaction-local timeout on PostgreSQL."""
    stmt = (
        select(CareerPortfolio)
        .where(CareerPortfolio.id == portfolio_id)
        .options(selectinload(CareerPortfolio.share_links))
        .execution_options(populate_existing=True)
    )
    bind = db.get_bind()
    dialect_name = getattr(getattr(bind, "dialect", None), "name", "")
    if dialect_name != "postgresql":
        return db.scalar(stmt)

    previous_timeout = db.execute(
        text("SELECT current_setting('lock_timeout')")
    ).scalar_one()
    db.execute(
        text("SELECT set_config('lock_timeout', :timeout, true)"),
        {"timeout": f"{int(PORTFOLIO_LOCK_TIMEOUT_MS)}ms"},
    )
    try:
        row = db.scalar(stmt.with_for_update())
    except OperationalError as exc:
        if _pg_sqlstate(exc) in ("55P03", "57014") or "lock timeout" in str(exc).lower():
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=PORTFOLIO_BUSY_DETAIL,
            ) from exc
        raise
    db.execute(
        text("SELECT set_config('lock_timeout', :previous, true)"),
        {"previous": str(previous_timeout)},
    )
    return row


def _write_portfolio_snapshot(db: Session, target: CareerPortfolio) -> CareerPortfolio:
    snapshot = _build_portfolio_snapshot(
        db,
        user_id=target.user_id,
        target_career_id=target.target_career_id,
    )
    now = datetime.now(timezone.utc)
    target.cached_snapshot = snapshot.model_dump(mode="json")
    target.last_synced_at = now
    target.updated_at = now
    db.flush()
    return target


def _sync_portfolio_entity(db: Session, portfolio: CareerPortfolio) -> CareerPortfolio:
    # Flush pending portfolio edits, then lock the row on PostgreSQL so concurrent
    # evidence-driven syncs cannot overwrite a newer cached snapshot with stale data.
    # The lock is taken before rebuilding from source records; a later sync rebuilds
    # after the lock is granted and therefore observes all committed evidence.
    db.flush()
    locked = _lock_and_reload_portfolio(db, portfolio.id)
    target = locked if locked is not None else portfolio
    return _write_portfolio_snapshot(db, target)


def _refresh_stale_portfolio(
    db: Session,
    portfolio: CareerPortfolio,
    *,
    now: datetime,
) -> CareerPortfolio:
    """Read-triggered refresh: lock, re-check freshness, then rebuild only if stale."""
    locked = _lock_and_reload_portfolio(db, portfolio.id)
    target = locked if locked is not None else portfolio
    if _snapshot_is_fresh(target, now=now):
        return target
    return _write_portfolio_snapshot(db, target)


def _ensure_portfolio_fresh(
    db: Session,
    portfolio: CareerPortfolio,
    *,
    force: bool = False,
    now: datetime | None = None,
) -> bool:
    """Rebuild only when forced or when the cached snapshot is stale."""
    effective_now = now or datetime.now(timezone.utc)
    if not force and _snapshot_is_fresh(portfolio, now=effective_now):
        return False
    _sync_portfolio_entity(db, portfolio)
    return True


def sync_portfolio_if_exists(db: Session, *, user_id: UUID) -> bool:
    """Flow F: Refresh cached portfolio snapshot automatically when evidence changes."""
    portfolio = db.scalar(select(CareerPortfolio).where(CareerPortfolio.user_id == user_id))
    if portfolio is None:
        return False
    _sync_portfolio_entity(db, portfolio)
    return True


def _to_private_response(portfolio: CareerPortfolio) -> PrivatePortfolioResponse:
    vis = PortfolioVisibilitySettings.model_validate(portfolio.visibility_settings or {})
    contents = PortfolioContentsSnapshot.model_validate(portfolio.cached_snapshot or {})
    links = [ShareLinkPublic.model_validate(l) for l in (portfolio.share_links or [])]
    return PrivatePortfolioResponse(
        id=portfolio.id,
        user_id=portfolio.user_id,
        headline=portfolio.headline,
        bio=portfolio.bio,
        target_career_id=portfolio.target_career_id,
        is_public=portfolio.is_public,
        visibility_settings=vis,
        contents=contents,
        share_links=links,
        last_synced_at=portfolio.last_synced_at,
        created_at=portfolio.created_at,
        updated_at=portfolio.updated_at,
    )


def get_private_portfolio(
    db: Session,
    *,
    user_id: UUID,
    force_sync: bool = False,
) -> PrivatePortfolioResponse:
    try:
        portfolio = _get_or_create_portfolio(db, user_id)
        changed = _ensure_portfolio_fresh(db, portfolio, force=force_sync)
        if changed:
            db.commit()
        # On the unchanged path no commit occurs and no reload query is needed.
        return _to_private_response(portfolio)
    except Exception:
        db.rollback()
        raise


def update_portfolio(
    db: Session,
    *,
    user_id: UUID,
    payload: PortfolioUpdateRequest,
) -> PrivatePortfolioResponse:
    portfolio = _get_or_create_portfolio(db, user_id)
    if payload.target_career_id is not None:
        career = db.get(CareerRole, payload.target_career_id)
        if career is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target career role not found")
        portfolio.target_career_id = career.id
    if payload.headline is not None:
        portfolio.headline = payload.headline.strip()
    if payload.bio is not None:
        portfolio.bio = payload.bio.strip()
    if payload.is_public is not None:
        portfolio.is_public = payload.is_public
    if payload.visibility_settings is not None:
        portfolio.visibility_settings = payload.visibility_settings.model_dump()

    _sync_portfolio_entity(db, portfolio)
    db.commit()
    loaded = db.scalar(
        select(CareerPortfolio)
        .where(CareerPortfolio.id == portfolio.id)
        .options(selectinload(CareerPortfolio.share_links))
    )
    assert loaded is not None
    return _to_private_response(loaded)


def create_portfolio_share_link(
    db: Session,
    *,
    user_id: UUID,
    payload: ShareLinkCreateRequest,
) -> ShareLinkCreatedResponse:
    portfolio = _get_or_create_portfolio(db, user_id)
    _sync_portfolio_entity(db, portfolio)

    raw_token, token_digest, preview = generate_share_token()
    expires_at = (
        datetime.now(timezone.utc) + timedelta(days=payload.expires_in_days)
        if payload.expires_in_days is not None
        else None
    )
    link = PortfolioShareLink(
        portfolio_id=portfolio.id,
        user_id=user_id,
        label=payload.label.strip(),
        token_hash=token_digest,
        token_preview=preview,
        is_revoked=False,
        expires_at=expires_at,
    )
    db.add(link)
    db.commit()
    db.refresh(link)
    return ShareLinkCreatedResponse(
        id=link.id,
        label=link.label,
        token_preview=link.token_preview,
        is_revoked=link.is_revoked,
        expires_at=link.expires_at,
        last_accessed_at=link.last_accessed_at,
        access_count=link.access_count,
        created_at=link.created_at,
        revoked_at=link.revoked_at,
        share_token=raw_token,
        share_path=f"/api/v1/public/portfolios/{raw_token}",
    )


def revoke_portfolio_share_link(
    db: Session,
    *,
    link_id: UUID,
    user_id: UUID,
) -> ShareLinkPublic:
    link = db.scalar(select(PortfolioShareLink).where(PortfolioShareLink.id == link_id))
    if link is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Share link not found")
    if link.user_id != user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to revoke share link")
    if not link.is_revoked:
        link.is_revoked = True
        link.revoked_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(link)
    return ShareLinkPublic.model_validate(link)


def get_public_portfolio_by_token(
    db: Session,
    *,
    raw_token: str,
) -> PublicPortfolioView:
    """Resolve unguessable share token strictly enforcing visibility, revocation, and expiry.

    The hot path loads only the columns required for the response in one joined
    query, reuses a fresh cached snapshot, and computes privacy redaction from one
    analysis query. The snapshot is rebuilt only when stale. The access counter is
    updated with one atomic SQL statement so concurrent public reads never lose
    increments and never rewrite the cached snapshot.
    """
    token_digest = hash_share_token(raw_token)
    try:
        row = db.execute(
            select(
                PortfolioShareLink.id.label("link_id"),
                PortfolioShareLink.is_revoked,
                PortfolioShareLink.expires_at,
                PortfolioShareLink.portfolio_id,
                CareerPortfolio.user_id,
                CareerPortfolio.is_public,
                CareerPortfolio.headline,
                CareerPortfolio.bio,
                CareerPortfolio.visibility_settings,
                CareerPortfolio.cached_snapshot,
                CareerPortfolio.last_synced_at,
                User.full_name,
            )
            .join(PortfolioShareLink.portfolio)
            .outerjoin(User, User.id == CareerPortfolio.user_id)
            .where(PortfolioShareLink.token_hash == token_digest)
        ).first()
        if row is None or row.is_revoked:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Portfolio link is invalid or revoked",
            )

        now = datetime.now(timezone.utc)
        if row.expires_at is not None and _ensure_utc(row.expires_at) < now:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Portfolio link has expired",
            )
        if not row.is_public:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Portfolio is private or unavailable",
            )

        portfolio_user_id = row.user_id
        headline = row.headline
        bio = row.bio
        visibility_settings = row.visibility_settings
        cached_snapshot = row.cached_snapshot
        last_synced_at = row.last_synced_at
        display_name = row.full_name or "CareerOS Student"

        if not _snapshot_values_fresh(
            cached_snapshot, last_synced_at, now=now
        ):
            portfolio = db.get(CareerPortfolio, row.portfolio_id)
            if portfolio is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Portfolio is private or unavailable",
                )
            portfolio = _refresh_stale_portfolio(db, portfolio, now=now)
            # Re-check revocation, expiry, and visibility after waiting for the lock.
            current_link = db.execute(
                select(PortfolioShareLink.is_revoked, PortfolioShareLink.expires_at)
                .where(PortfolioShareLink.id == row.link_id)
            ).first()
            if current_link is None or current_link.is_revoked:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Portfolio link is invalid or revoked",
                )
            if (
                current_link.expires_at is not None
                and _ensure_utc(current_link.expires_at) < now
            ):
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Portfolio link has expired",
                )
            if not portfolio.is_public:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Portfolio is private or unavailable",
                )
            portfolio_user_id = portfolio.user_id
            headline = portfolio.headline
            bio = portfolio.bio
            visibility_settings = portfolio.visibility_settings
            cached_snapshot = portfolio.cached_snapshot
            last_synced_at = portfolio.last_synced_at

        vis = PortfolioVisibilitySettings.model_validate(visibility_settings or {})
        contents = PortfolioContentsSnapshot.model_validate(cached_snapshot or {})

        # Defense in depth: never trust cached snapshot data for private repository
        # visibility. One query builds both the privacy map and redaction pattern.
        privacy, private_pattern = _analysis_privacy_context(
            db, user_id=portfolio_user_id
        )
        public_projects = (
            _strip_private_project_repo_urls(
                db,
                user_id=portfolio_user_id,
                projects=contents.completed_projects,
                pattern=private_pattern,
                privacy=privacy,
            )
            if vis.show_completed_projects
            else []
        )
        public_github = (
            [
                _sanitize_model_text(
                    entry,
                    private_pattern,
                    ("repo_full_name", "repo_url"),
                )
                for entry in _filter_public_github_evidence(
                    db,
                    user_id=portfolio_user_id,
                    entries=contents.github_evidence,
                    privacy=privacy,
                )
            ]
            if vis.show_github_evidence
            else []
        )
        public_verified_skills = [
            _sanitize_model_text(
                entry,
                private_pattern,
                ("skill_name", "skill_category", "proficiency_label", "evidence_source"),
            )
            for entry in contents.verified_skills
        ]
        public_unverified_skills = [
            _sanitize_model_text(
                entry,
                private_pattern,
                ("skill_name", "skill_category", "proficiency_label", "evidence_source"),
            )
            for entry in contents.unverified_skills
        ]
        public_assessments = [
            _sanitize_model_text(entry, private_pattern, ("career_title",))
            for entry in contents.assessments
        ]
        public_roadmap = [
            _sanitize_model_text(entry, private_pattern, ("career_title",))
            for entry in contents.roadmap_progress
        ]
        public_readiness = _sanitize_model_text(
            contents.readiness_summary, private_pattern, ("career_title",)
        )

        response = PublicPortfolioView(
            student_display_name=_redact_private_text(display_name, private_pattern)
            or display_name,
            headline=_redact_private_text(headline, private_pattern) or "",
            bio=_redact_private_text(bio, private_pattern),
            verified_skills=public_verified_skills if vis.show_verified_skills else [],
            unverified_skills=public_unverified_skills if vis.show_self_reported_skills else [],
            assessments=public_assessments if vis.show_assessments else [],
            completed_projects=public_projects,
            github_evidence=public_github,
            roadmap_progress=public_roadmap if vis.show_roadmap_progress else [],
            readiness_summary=public_readiness if vis.show_readiness_summary else None,
            last_synced_at=last_synced_at,
        )

        # One atomic statement preserves the analytics counter under concurrency.
        db.execute(
            update(PortfolioShareLink)
            .where(PortfolioShareLink.id == row.link_id)
            .values(
                access_count=PortfolioShareLink.access_count + 1,
                last_accessed_at=now,
            )
        )
        db.commit()
        return response
    except Exception:
        db.rollback()
        raise
