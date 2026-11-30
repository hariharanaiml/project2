from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.career import Skill


class StudentSkill(Base):
    """Tracked proficiency and evidence source for a student's skill."""

    __tablename__ = "student_skills"
    __table_args__ = (
        UniqueConstraint("user_id", "skill_id", name="uq_student_skills_user_skill"),
        CheckConstraint(
            "proficiency_level IS NULL OR (proficiency_level >= 1.0 AND proficiency_level <= 5.0)",
            name="ck_student_skills_prof_range",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    skill_id: Mapped[UUID] = mapped_column(
        ForeignKey("skills.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    proficiency_level: Mapped[float | None] = mapped_column(Float, nullable=True)
    evidence_source: Mapped[str] = mapped_column(String(50), nullable=False, default="self_reported")
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    assessment_score_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    last_assessed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    skill: Mapped["Skill"] = relationship("Skill", back_populates="student_skills")
