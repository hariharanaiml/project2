from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.portfolio import PortfolioShareLink
from app.models.user import User
from app.schemas.portfolio import (
    PortfolioUpdateRequest,
    PrivatePortfolioResponse,
    PublicPortfolioView,
    ShareLinkCreateRequest,
    ShareLinkCreatedResponse,
    ShareLinkPublic,
)
from app.services.portfolio_service import (
    create_portfolio_share_link,
    get_private_portfolio,
    get_public_portfolio_by_token,
    revoke_portfolio_share_link,
    update_portfolio,
)

router = APIRouter()
public_router = APIRouter()


@router.get("", response_model=PrivatePortfolioResponse)
def get_my_portfolio(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> PrivatePortfolioResponse:
    """Retrieve the authenticated student's private portfolio, refreshing only stale snapshots."""
    return get_private_portfolio(db, user_id=current_user.id)


@router.put("", response_model=PrivatePortfolioResponse)
def update_my_portfolio(
    payload: PortfolioUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> PrivatePortfolioResponse:
    """Update portfolio headline, bio, public visibility toggle, and section filters."""
    return update_portfolio(db, user_id=current_user.id, payload=payload)


@router.post("/sync", response_model=PrivatePortfolioResponse)
def sync_my_portfolio(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> PrivatePortfolioResponse:
    """Force a rebuild of the portfolio snapshot from latest verified evidence."""
    return get_private_portfolio(db, user_id=current_user.id, force_sync=True)


@router.get("/share-links", response_model=list[ShareLinkPublic])
def list_my_share_links(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[ShareLinkPublic]:
    """List paginated portfolio share links (raw secret tokens are never re-exposed)."""
    rows = list(
        db.scalars(
            select(PortfolioShareLink)
            .where(PortfolioShareLink.user_id == current_user.id)
            .order_by(PortfolioShareLink.created_at.desc(), PortfolioShareLink.id.desc())
            .offset(offset)
            .limit(limit)
        ).all()
    )
    return [ShareLinkPublic.model_validate(r) for r in rows]


@router.post("/share-links", response_model=ShareLinkCreatedResponse, status_code=status.HTTP_201_CREATED)
def create_my_share_link(
    payload: ShareLinkCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ShareLinkCreatedResponse:
    """Generate a revocable, optionally expiring unguessable share link for this portfolio."""
    return create_portfolio_share_link(db, user_id=current_user.id, payload=payload)


@router.delete("/share-links/{link_id}", response_model=ShareLinkPublic)
def delete_my_share_link(
    link_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ShareLinkPublic:
    """Revoke an active portfolio share link immediately."""
    return revoke_portfolio_share_link(db, link_id=link_id, user_id=current_user.id)


@public_router.get("/{share_token}", response_model=PublicPortfolioView)
def view_public_portfolio(
    share_token: str,
    db: Annotated[Session, Depends(get_db)],
) -> PublicPortfolioView:
    """Public unauthenticated endpoint serving only approved, privacy-filtered evidence fields."""
    return get_public_portfolio_by_token(db, raw_token=share_token)
