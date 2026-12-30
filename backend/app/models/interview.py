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
    from app.models.career import CareerRole, Skill
    from app.models.project import StudentProject
    from app.models.user import User


class MockInterviewSession(Base):
    """Role-specific, gap- and project-aware adaptive mock interview session."""

    __tablename__ = "mock_interview_sessions"
    __table_args__ = (
        CheckConstraint("question_count >= 1 AND question_count <= 20", name="ck_mock_sessions_qcount"),
        UniqueConstraint("user_id", "idempotency_key", name="uq_mock_interview_user_idem"),
    )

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
    student_project_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("student_projects.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    difficulty: Mapped[str] = mapped_column(
        String(30), nullable=False, default="standard"
    )  # "foundational", "standard", "advanced"
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="in_progress", index=True
    )  # "in_progress", "submitted", "evaluated", "abandoned"
    question_count: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    overall_score: Mapped[float | None] = mapped_column(Float, nullable=True)

    rubric_summary: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    ai_feedback: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    ai_metadata: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    recommended_skill_slugs: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)

    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    evaluated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    user: Mapped["User"] = relationship("User")
    career_role: Mapped["CareerRole"] = relationship("CareerRole")
    project: Mapped["StudentProject | None"] = relationship("StudentProject")
    questions: Mapped[list["MockInterviewQuestion"]] = relationship(
        "MockInterviewQuestion",
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="MockInterviewQuestion.sequence_number",
    )
    answers: Mapped[list["MockInterviewAnswer"]] = relationship(
        "MockInterviewAnswer",
        back_populates="session",
        cascade="all, delete-orphan",
    )


class MockInterviewQuestion(Base):
    """Question generated inside a mock interview session with hidden grading criteria."""

    __tablename__ = "mock_interview_questions"
    __table_args__ = (
        CheckConstraint("difficulty >= 1 AND difficulty <= 5", name="ck_mock_questions_difficulty"),
        CheckConstraint("max_score > 0", name="ck_mock_questions_max_score"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(
        ForeignKey("mock_interview_sessions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    question_type: Mapped[str] = mapped_column(
        String(40), nullable=False
    )  # "technical_gap", "project_architecture", "problem_solving"
    target_skill_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("skills.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    difficulty: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    expected_key_points: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    max_score: Mapped[float] = mapped_column(Float, nullable=False, default=5.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    session: Mapped["MockInterviewSession"] = relationship("MockInterviewSession", back_populates="questions")
    target_skill: Mapped["Skill | None"] = relationship("Skill")


class MockInterviewAnswer(Base):
    """Candidate answer and rubric-backed evaluation for one interview question."""

    __tablename__ = "mock_interview_answers"
    __table_args__ = (
        UniqueConstraint("session_id", "question_id", name="uq_mock_answers_session_question"),
        CheckConstraint("question_score >= 0.0 AND question_score <= 5.0", name="ck_mock_answers_score"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(
        ForeignKey("mock_interview_sessions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    question_id: Mapped[UUID] = mapped_column(
        ForeignKey("mock_interview_questions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    answer_text: Mapped[str] = mapped_column(Text, nullable=False)
    rubric_scores: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    question_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    feedback: Mapped[str] = mapped_column(Text, nullable=False, default="")
    improvement_suggestions: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    evaluated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    session: Mapped["MockInterviewSession"] = relationship("MockInterviewSession", back_populates="answers")
    question: Mapped["MockInterviewQuestion"] = relationship("MockInterviewQuestion")
