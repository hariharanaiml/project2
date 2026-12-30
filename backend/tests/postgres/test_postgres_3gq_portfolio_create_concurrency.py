"""Subphase 3G-Q (D4): concurrent first-time portfolio creation on PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.portfolio import CareerPortfolio, PortfolioShareLink
from app.models.user import User
from app.schemas.portfolio import ShareLinkCreateRequest
from app.services.portfolio_service import (
    create_portfolio_share_link,
    get_private_portfolio,
)

pytestmark = pytest.mark.postgres


def _create_user(db: Session, email: str) -> UUID:
    user = User(email=email, hashed_password="test-hash", full_name="PG 3GQ User")
    db.add(user)
    db.commit()
    return user.id


def _run_concurrent(workers, timeout: int = 45) -> list:
    barrier = Barrier(len(workers))

    def wrapped(index: int):
        barrier.wait(timeout=15)
        return workers[index]()

    with ThreadPoolExecutor(max_workers=len(workers)) as pool:
        futures = [pool.submit(wrapped, index) for index in range(len(workers))]
        return [future.result(timeout=timeout) for future in futures]


def test_concurrent_first_portfolio_reads_create_one_row_and_same_identity(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id = _create_user(pg_seeded_session, "pg_3gq_first_reads@careeros.ai")

    def worker() -> str:
        session = pg_session_factory()
        try:
            result = get_private_portfolio(session, user_id=user_id)
            return str(result.id)
        finally:
            session.close()

    ids = _run_concurrent([worker, worker])
    assert len(ids) == 2
    assert ids[0] == ids[1]

    verify = pg_session_factory()
    try:
        row_count = verify.scalar(
            select(func.count())
            .select_from(CareerPortfolio)
            .where(CareerPortfolio.user_id == user_id)
        )
        assert row_count == 1
        portfolio = verify.scalar(
            select(CareerPortfolio).where(CareerPortfolio.user_id == user_id)
        )
        assert portfolio is not None
        assert str(portfolio.id) == ids[0]
        assert portfolio.cached_snapshot
        assert portfolio.last_synced_at is not None
        assert (
            verify.scalar(
                select(func.count())
                .select_from(PortfolioShareLink)
                .where(PortfolioShareLink.user_id == user_id)
            )
            == 0
        )
    finally:
        verify.close()


def test_concurrent_first_portfolio_read_and_share_link_reuse_one_portfolio(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id = _create_user(pg_seeded_session, "pg_3gq_first_share@careeros.ai")

    def read_worker() -> str:
        session = pg_session_factory()
        try:
            return str(get_private_portfolio(session, user_id=user_id).id)
        finally:
            session.close()

    def share_worker() -> tuple[str, str]:
        session = pg_session_factory()
        try:
            created = create_portfolio_share_link(
                session,
                user_id=user_id,
                payload=ShareLinkCreateRequest(label="First Share", expires_in_days=7),
            )
            portfolio = session.scalar(
                select(CareerPortfolio).where(CareerPortfolio.user_id == user_id)
            )
            assert portfolio is not None
            return str(portfolio.id), str(created.id)
        finally:
            session.close()

    results = _run_concurrent([read_worker, share_worker])
    read_id = results[0]
    share_portfolio_id, share_id = results[1]
    assert read_id == share_portfolio_id

    verify = pg_session_factory()
    try:
        portfolios = list(
            verify.scalars(
                select(CareerPortfolio).where(CareerPortfolio.user_id == user_id)
            ).all()
        )
        assert len(portfolios) == 1
        assert str(portfolios[0].id) == read_id
        links = list(
            verify.scalars(
                select(PortfolioShareLink).where(PortfolioShareLink.user_id == user_id)
            ).all()
        )
        assert len(links) == 1
        assert str(links[0].id) == share_id
        assert links[0].portfolio_id == portfolios[0].id
        assert links[0].is_revoked is False
    finally:
        verify.close()


def test_portfolio_get_or_create_does_not_hide_unrelated_integrity_errors(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    missing_user_id = uuid4()
    session = pg_session_factory()
    try:
        with pytest.raises(IntegrityError):
            get_private_portfolio(session, user_id=missing_user_id)
    finally:
        session.close()

    verify = pg_session_factory()
    try:
        assert (
            verify.scalar(
                select(func.count())
                .select_from(CareerPortfolio)
                .where(CareerPortfolio.user_id == missing_user_id)
            )
            == 0
        )
    finally:
        verify.close()
