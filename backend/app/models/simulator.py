from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Float, ForeignKey, JSON, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.career import CareerRole
    from app.models.user import User


class SimulationScenario(Base):
    """Saved read-only what-if readiness scenario (strictly isolated from real student evidence)."""

    __tablename__ = "simulation_scenarios"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    career_role_id: Mapped[UUID] = mapped_column(
        ForeignKey("career_roles.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    assumptions: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    baseline_readiness_pct: Mapped[float] = mapped_column(Float, nullable=False)
    projected_readiness_pct: Mapped[float] = mapped_column(Float, nullable=False)
    result_payload: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    user: Mapped["User"] = relationship("User")
    career_role: Mapped["CareerRole"] = relationship("CareerRole")
