from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.assessment import Assessment, AssessmentQuestion
    from app.models.student_skill import StudentSkill


class CareerRole(Base):
    """Structured technology career role in the CareerOS AI catalogue."""

    __tablename__ = "career_roles"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    slug: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(150), unique=True, index=True, nullable=False)
    category: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)

    responsibilities: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    recommended_beginner_knowledge: Mapped[list[str]] = mapped_column(
        JSON, default=list, server_default="[]"
    )
    typical_tools: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    example_projects: Mapped[list[dict]] = mapped_column(JSON, default=list, server_default="[]")

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    role_skills: Mapped[list["RoleSkill"]] = relationship(
        "RoleSkill",
        back_populates="career_role",
        cascade="all, delete-orphan",
    )
    assessment: Mapped["Assessment | None"] = relationship(
        "Assessment",
        back_populates="career_role",
        uselist=False,
        cascade="all, delete-orphan",
    )


class Skill(Base):
    """Canonical technical skill shared across career roles and assessments."""

    __tablename__ = "skills"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    slug: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), unique=True, index=True, nullable=False)
    category: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    role_skills: Mapped[list["RoleSkill"]] = relationship(
        "RoleSkill",
        back_populates="skill",
        cascade="all, delete-orphan",
    )
    questions: Mapped[list["AssessmentQuestion"]] = relationship(
        "AssessmentQuestion",
        back_populates="skill",
        cascade="all, delete-orphan",
    )
    student_skills: Mapped[list["StudentSkill"]] = relationship(
        "StudentSkill",
        back_populates="skill",
        cascade="all, delete-orphan",
    )


class RoleSkill(Base):
    """Weighted skill requirement linking a CareerRole to a Skill."""

    __tablename__ = "role_skills"
    __table_args__ = (
        UniqueConstraint("career_role_id", "skill_id", name="uq_role_skills_career_skill"),
        CheckConstraint("required_proficiency >= 1 AND required_proficiency <= 5", name="ck_role_skills_prof_range"),
        CheckConstraint("importance_weight > 0 AND importance_weight <= 1.0", name="ck_role_skills_weight_range"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    career_role_id: Mapped[UUID] = mapped_column(
        ForeignKey("career_roles.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    skill_id: Mapped[UUID] = mapped_column(
        ForeignKey("skills.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    required_proficiency: Mapped[int] = mapped_column(Integer, nullable=False)
    importance_weight: Mapped[float] = mapped_column(Float, nullable=False)
    importance_label: Mapped[str] = mapped_column(String(30), nullable=False, default="High")

    career_role: Mapped["CareerRole"] = relationship("CareerRole", back_populates="role_skills")
    skill: Mapped["Skill"] = relationship("Skill", back_populates="role_skills")
