"""Subphase 3G-P PostgreSQL concurrency tests for portfolio snapshot sync and public reads."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from uuid import UUID

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models.career import CareerRole, Skill
from app.models.portfolio import CareerPortfolio, PortfolioShareLink
from app.models.student_skill import StudentSkill
from app.models.user import User
from app.schemas.portfolio import PortfolioUpdateRequest, ShareLinkCreateRequest
from app.services.portfolio_service import (
    create_portfolio_share_link,
    get_private_portfolio,
    get_public_portfolio_by_token,
    sync_portfolio_if_exists,
    update_portfolio,
)

pytestmark = pytest.mark.postgres


def _create_user(db: Session, email: str) -> UUID:
    user = User(email=email, hashed_password="test-hash", full_name="PG Portfolio User")
    db.add(user)
    db.commit()
    return user.id


def _seed_user_role_skills(db: Session, email: str) -> tuple[UUID, UUID, Skill, Skill]:
    role = db.scalar(select(CareerRole).where(CareerRole.slug == "backend-developer"))
    assert role is not None
    py = db.scalar(select(Skill).where(Skill.slug == "python"))
    sql = db.scalar(select(Skill).where(Skill.slug == "sql-databases"))
    assert py is not None and sql is not None
    return _create_user(db, email), role.id, py, sql


def _run_concurrent(worker, count: int, timeout: int = 45) -> list:
    barrier = Barrier(count)

    def wrapped(index: int):
        barrier.wait(timeout=15)
        return worker(index)

    with ThreadPoolExecutor(max_workers=count) as pool:
        futures = [pool.submit(wrapped, index) for index in range(count)]
        return [future.result(timeout=timeout) for future in futures]


def test_concurrent_portfolio_syncs_keep_all_evidence_and_newer_snapshot(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, _role_id, py, sql = _seed_user_role_skills(
        pg_seeded_session, "pg_3gp_sync_race@careeros.ai"
    )
    assert get_private_portfolio(pg_seeded_session, user_id=user_id).is_public is False

    now = datetime.now(timezone.utc)
    skill_plan = [
        (py.id, 5.0),
        (sql.id, 4.0),
    ]
    inserted = Barrier(2)

    def worker(index: int) -> str:
        skill_id, proficiency = skill_plan[index]
        session = pg_session_factory()
        try:
            session.add(
                StudentSkill(
                    user_id=user_id,
                    skill_id=skill_id,
                    proficiency_level=proficiency,
                    evidence_source="assessment",
                    is_verified=True,
                    assessment_score_pct=100.0,
                    last_assessed_at=now,
                )
            )
            session.flush()
            inserted.wait(timeout=15)
            assert sync_portfolio_if_exists(session, user_id=user_id) is True
            session.commit()
            return "ok"
        finally:
            session.close()

    # Both sessions insert different verified skills, then serialize syncs via the
    # portfolio row lock. The final snapshot must include both committed skills.
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, index) for index in range(2)]
        results = [future.result(timeout=45) for future in futures]
    assert results == ["ok", "ok"]

    verify = pg_session_factory()
    try:
        portfolio = verify.scalar(
            select(CareerPortfolio).where(CareerPortfolio.user_id == user_id)
        )
        assert portfolio is not None
        assert portfolio.last_synced_at is not None
        snapshot = portfolio.cached_snapshot or {}
        names = {entry["skill_name"] for entry in snapshot.get("verified_skills", [])}
        assert {py.name, sql.name}.issubset(names)
    finally:
        verify.close()


def test_concurrent_public_reads_keep_atomic_access_count_and_snapshot(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id = _create_user(pg_seeded_session, "pg_3gp_public_counter@careeros.ai")
    get_private_portfolio(pg_seeded_session, user_id=user_id)
    update_portfolio(
        pg_seeded_session,
        user_id=user_id,
        payload=PortfolioUpdateRequest(is_public=True),
    )
    created = create_portfolio_share_link(
        pg_seeded_session,
        user_id=user_id,
        payload=ShareLinkCreateRequest(label="PG Counter", expires_in_days=7),
    )
    raw_token = created.share_token

    pg_seeded_session.expire_all()
    portfolio = pg_seeded_session.scalar(
        select(CareerPortfolio).where(CareerPortfolio.user_id == user_id)
    )
    assert portfolio is not None
    original_snapshot = dict(portfolio.cached_snapshot or {})
    original_synced_at = portfolio.last_synced_at
    link_row = pg_seeded_session.scalar(
        select(PortfolioShareLink).where(PortfolioShareLink.user_id == user_id)
    )
    assert link_row is not None
    link_id = link_row.id
    assert link_row.access_count == 0

    def worker(_: int) -> str:
        session = pg_session_factory()
        try:
            view = get_public_portfolio_by_token(session, raw_token=raw_token)
            assert view.student_display_name == "PG Portfolio User"
            return "ok"
        finally:
            session.close()

    results = _run_concurrent(worker, 5)
    assert results == ["ok"] * 5

    verify = pg_session_factory()
    try:
        link = verify.get(PortfolioShareLink, link_id)
        assert link is not None
        assert link.access_count == 5
        assert link.last_accessed_at is not None
        portfolio = verify.scalar(
            select(CareerPortfolio).where(CareerPortfolio.user_id == user_id)
        )
        assert portfolio is not None
        assert dict(portfolio.cached_snapshot or {}) == original_snapshot
        assert portfolio.last_synced_at == original_synced_at
    finally:
        verify.close()


def test_concurrent_stale_public_reads_refresh_once_and_keep_counter(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, _role_id, py, _sql = _seed_user_role_skills(
        pg_seeded_session, "pg_3gp_stale_public@careeros.ai"
    )
    get_private_portfolio(pg_seeded_session, user_id=user_id)
    update_portfolio(
        pg_seeded_session,
        user_id=user_id,
        payload=PortfolioUpdateRequest(is_public=True),
    )
    created = create_portfolio_share_link(
        pg_seeded_session,
        user_id=user_id,
        payload=ShareLinkCreateRequest(label="PG Stale", expires_in_days=7),
    )
    raw_token = created.share_token

    old_time = datetime.now(timezone.utc) - timedelta(hours=2)
    pg_seeded_session.add(
        StudentSkill(
            user_id=user_id,
            skill_id=py.id,
            proficiency_level=4.0,
            evidence_source="assessment",
            is_verified=True,
            assessment_score_pct=100.0,
            last_assessed_at=datetime.now(timezone.utc),
        )
    )
    portfolio = pg_seeded_session.scalar(
        select(CareerPortfolio).where(CareerPortfolio.user_id == user_id)
    )
    assert portfolio is not None
    portfolio.last_synced_at = old_time
    portfolio.cached_snapshot = {}
    pg_seeded_session.commit()
    link_id = pg_seeded_session.scalar(
        select(PortfolioShareLink.id).where(PortfolioShareLink.user_id == user_id)
    )
    assert link_id is not None

    def worker(_: int) -> str:
        session = pg_session_factory()
        try:
            view = get_public_portfolio_by_token(session, raw_token=raw_token)
            assert any(s.skill_name == py.name for s in view.verified_skills)
            return "ok"
        finally:
            session.close()

    results = _run_concurrent(worker, 4)
    assert results == ["ok"] * 4

    verify = pg_session_factory()
    try:
        link = verify.get(PortfolioShareLink, link_id)
        assert link is not None
        assert link.access_count == 4
        portfolio = verify.scalar(
            select(CareerPortfolio).where(CareerPortfolio.user_id == user_id)
        )
        assert portfolio is not None
        assert portfolio.last_synced_at is not None
        assert portfolio.last_synced_at > old_time
        snapshot = portfolio.cached_snapshot or {}
        names = {entry["skill_name"] for entry in snapshot.get("verified_skills", [])}
        assert py.name in names
        assert verify.execute(text("SELECT 1")).scalar_one() == 1
    finally:
        verify.close()
