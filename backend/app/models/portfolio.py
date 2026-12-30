from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, JSON, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.career import CareerRole
    from app.models.user import User


class CareerPortfolio(Base):
    """Student-owned Career Evidence Portfolio (private by default)."""

    __tablename__ = "career_portfolios"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
    headline: Mapped[str] = mapped_column(
        String(200), nullable=False, default="Career Evidence Portfolio"
    )
    bio: Mapped[str | None] = mapped_column(Text, nullable=True)
    target_career_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("career_roles.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    is_public: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false", index=True
    )
    visibility_settings: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    cached_snapshot: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    user: Mapped["User"] = relationship("User")
    target_career: Mapped["CareerRole | None"] = relationship("CareerRole")
    share_links: Mapped[list["PortfolioShareLink"]] = relationship(
        "PortfolioShareLink",
        back_populates="portfolio",
        cascade="all, delete-orphan",
        order_by="PortfolioShareLink.created_at.desc()",
    )


class PortfolioShareLink(Base):
    """Revocable, unguessable, optionally expiring share token for a public portfolio."""

    __tablename__ = "portfolio_share_links"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    portfolio_id: Mapped[UUID] = mapped_column(
        ForeignKey("career_portfolios.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    label: Mapped[str] = mapped_column(String(120), nullable=False, default="Share Link")
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    token_preview: Mapped[str] = mapped_column(String(24), nullable=False)
    is_revoked: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false", index=True
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_accessed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    access_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    portfolio: Mapped["CareerPortfolio"] = relationship(
        "CareerPortfolio", back_populates="share_links"
    )
