from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, JSON, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.user import User


class StudentProfile(Base):
    __tablename__ = "student_profiles"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )

    full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    education_level: Mapped[str | None] = mapped_column(String(100), nullable=True)
    degree: Mapped[str | None] = mapped_column(String(150), nullable=True)
    specialization: Mapped[str | None] = mapped_column(String(150), nullable=True)
    institution: Mapped[str | None] = mapped_column(String(255), nullable=True)

    graduation_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    current_year_of_study: Mapped[int | None] = mapped_column(Integer, nullable=True)

    interests: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    self_reported_skills: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")

    preferred_career: Mapped[str | None] = mapped_column(String(150), nullable=True)
    weekly_learning_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    target_timeline: Mapped[str | None] = mapped_column(String(100), nullable=True)

    onboarding_completed: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    user: Mapped["User"] = relationship("User", back_populates="student_profile")
