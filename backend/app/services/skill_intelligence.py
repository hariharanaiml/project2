"""Deterministic Skill Intelligence Service.

Proficiency Scale (1-5):
  1 - Beginner: Foundational awareness; needs structured guidance.
  2 - Basic: Can apply concepts in small isolated tasks with references.
  3 - Intermediate: Independently builds production features and debugs issues.
  4 - Advanced: Designs scalable systems, optimizes performance, mentors others.
  5 - Expert: Deep domain mastery and architectural leadership.

Evidence Hierarchy:
  - Self-reported skills (from onboarding/profile): unverified (`is_verified=False`),
    assigned a conservative baseline of 1.5 (`evidence_source="self_reported"`).
  - Assessment results: verified (`is_verified=True`), computed deterministically
    from difficulty-weighted accuracy on backend-graded questions.
  - Missing evidence: represented as `proficiency_level=None` and
    `evidence_source="unknown"` rather than a confirmed zero.
"""

from contextlib import ExitStack
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.assessment import AssessmentAnswer, AssessmentAttempt, AssessmentQuestion
from app.models.career import Skill
from app.models.student_profile import StudentProfile
from app.models.student_skill import StudentSkill
from app.schemas.assessment import SkillAssessmentBreakdown
from app.services.skill_passport import (
    insert_or_get_student_skill,
    lock_student_skill,
    record_skill_evidence,
    skill_evidence_lock,
)

SELF_REPORTED_BASELINE_PROFICIENCY = 1.5

SKILL_ALIAS_TOKENS: dict[str, tuple[str, ...]] = {
    "python": ("python", "py"),
    "typescript": ("typescript", "ts", "javascript", "js"),
    "react": ("react", "reactjs", "react.js", "frontend"),
    "html-css": ("html", "css", "tailwind", "html/css", "html & css"),
    "rest-apis": ("fastapi", "rest", "rest api", "rest apis", "api", "apis", "backend"),
    "sql-databases": ("sql", "postgresql", "postgres", "mysql", "database", "databases"),
    "git-version-control": ("git", "github", "gitlab", "version control"),
    "testing-qa": ("pytest", "vitest", "testing", "unit testing", "qa"),
    "docker-containers": ("docker", "container", "containers"),
    "auth-security": ("jwt", "auth", "authentication", "security", "oauth"),
    "data-structures-algorithms": ("dsa", "algorithms", "data structures"),
    "pandas-numpy": ("pandas", "numpy", "dataframes"),
    "data-visualization": ("tableau", "power bi", "visualization", "recharts", "bi", "matplotlib"),
    "statistics-probability": ("statistics", "probability", "a/b testing", "stats"),
    "etl-pipelines": ("etl", "elt", "airflow", "pipelines", "data pipelines"),
    "apache-spark": ("spark", "pyspark", "apache spark"),
    "data-warehousing": ("data warehouse", "warehousing", "dbt", "snowflake", "bigquery"),
    "machine-learning": ("machine learning", "ml", "scikit-learn", "sklearn"),
    "deep-learning": ("deep learning", "pytorch", "tensorflow", "neural networks"),
    "mlops-evaluation": ("mlops", "model evaluation", "model serving"),
    "linux-cli": ("linux", "bash", "shell", "cli"),
    "cloud-architecture": ("aws", "gcp", "azure", "cloud"),
    "kubernetes": ("kubernetes", "k8s"),
    "terraform-iac": ("terraform", "iac", "infrastructure as code"),
    "cicd-devops": ("ci/cd", "cicd", "github actions", "devops", "observability"),
}


@dataclass(frozen=True)
class StudentSkillSnapshot:
    skill_id: UUID
    skill_slug: str
    skill_name: str
    skill_category: str
    proficiency_level: float | None
    evidence_source: str  # "assessment", "self_reported", "mixed", "project", "unknown"
    is_verified: bool
    assessment_score_pct: float | None = None
    last_assessed_at: datetime | None = None


def proficiency_label(level: float | None) -> str:
    """Convert numeric proficiency (1-5) or None to a human-readable label."""
    if level is None:
        return "Unknown"
    if level < 1.5:
        return "Beginner"
    if level < 2.5:
        return "Basic"
    if level < 3.5:
        return "Intermediate"
    if level < 4.5:
        return "Advanced"
    return "Expert"


def required_proficiency_label(level: int) -> str:
    return {
        1: "Beginner",
        2: "Basic",
        3: "Intermediate",
        4: "Advanced",
        5: "Expert",
    }.get(level, "Intermediate")


def match_self_reported_skills(self_reported: list[str], skills: list[Skill]) -> set[UUID]:
    """Match free-text self-reported skill strings to canonical Skill IDs."""
    normalized_inputs = [s.strip().lower() for s in self_reported if s and s.strip()]
    if not normalized_inputs:
        return set()

    matched_ids: set[UUID] = set()
    for skill in skills:
        aliases = set(SKILL_ALIAS_TOKENS.get(skill.slug, ()))
        aliases.add(skill.slug.lower())
        aliases.add(skill.name.lower())

        for raw in normalized_inputs:
            if raw in aliases or skill.name.lower() in raw or raw in skill.name.lower():
                matched_ids.add(skill.id)
                break
            if any(alias == raw or (len(alias) > 2 and alias in raw.split()) for alias in aliases):
                matched_ids.add(skill.id)
                break
    return matched_ids


def calculate_skill_proficiency_from_answers(
    items: list[tuple[AssessmentQuestion, AssessmentAnswer]],
) -> tuple[float, int, int, float]:
    """Deterministically compute (proficiency_1_to_5, correct_count, total_count, raw_accuracy_pct).

    Formula:
      weighted_accuracy = sum(q.difficulty for correct) / sum(q.difficulty for all)
      proficiency = round(clamp(1.0 + 4.0 * weighted_accuracy, 1.0, 5.0), 2)
    """
    if not items:
        return 1.0, 0, 0, 0.0

    total_count = len(items)
    correct_count = sum(1 for _, ans in items if ans.is_correct)
    total_weight = sum(q.difficulty for q, _ in items)
    correct_weight = sum(q.difficulty for q, ans in items if ans.is_correct)

    weighted_accuracy = (correct_weight / total_weight) if total_weight > 0 else 0.0
    raw_accuracy_pct = round((correct_count / total_count) * 100.0, 1)
    proficiency = round(min(5.0, max(1.0, 1.0 + 4.0 * weighted_accuracy)), 2)
    return proficiency, correct_count, total_count, raw_accuracy_pct


def _as_utc(value: datetime) -> datetime:
    """Normalize naive SQLite timestamps to UTC for safe comparisons."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def update_student_skills_from_attempt(
    db: Session,
    user_id: UUID,
    attempt: AssessmentAttempt,
    items: list[tuple[AssessmentQuestion, AssessmentAnswer]],
) -> list[SkillAssessmentBreakdown]:
    """Persist updated StudentSkill proficiencies from a submitted assessment attempt."""
    by_skill: dict[UUID, list[tuple[AssessmentQuestion, AssessmentAnswer]]] = {}
    for question, answer in items:
        by_skill.setdefault(question.skill_id, []).append((question, answer))

    profile = db.scalar(select(StudentProfile).where(StudentProfile.user_id == user_id))
    all_skills = list(db.scalars(select(Skill)).all())
    skill_map = {s.id: s for s in all_skills}
    self_reported_ids = (
        match_self_reported_skills(profile.self_reported_skills or [], all_skills)
        if profile is not None
        else set()
    )

    now = attempt.submitted_at or datetime.now(timezone.utc)
    attempt_ts = _as_utc(now)
    breakdowns: list[SkillAssessmentBreakdown] = []

    def _is_stale(row: StudentSkill) -> bool:
        # Only assessment/mixed snapshots carry an assessment timestamp that can
        # make an incoming attempt stale. Project-created rows are never stale here.
        return (
            row.is_verified is True
            and row.evidence_source in ("assessment", "mixed")
            and row.last_assessed_at is not None
            and _as_utc(row.last_assessed_at) > attempt_ts
        )

    def _apply(row: StudentSkill) -> None:
        row.proficiency_level = proficiency
        row.evidence_source = evidence_source
        row.is_verified = True
        row.assessment_score_pct = accuracy_pct
        row.last_assessed_at = now

    with ExitStack() as stack:
        for locked_skill_id in sorted(by_skill, key=str):
            stack.enter_context(
                skill_evidence_lock(db, user_id=user_id, skill_id=locked_skill_id)
            )

        for skill_id, skill_items in by_skill.items():
            skill = skill_map[skill_id]
            proficiency, correct_count, total_count, accuracy_pct = calculate_skill_proficiency_from_answers(
                skill_items
            )
            evidence_source = "mixed" if skill_id in self_reported_ids else "assessment"

            student_skill = lock_student_skill(db, user_id=user_id, skill_id=skill_id)
            if student_skill is None:
                student_skill, created = insert_or_get_student_skill(
                    db,
                    user_id=user_id,
                    skill_id=skill_id,
                    defaults={
                        "proficiency_level": proficiency,
                        "evidence_source": evidence_source,
                        "is_verified": True,
                        "assessment_score_pct": accuracy_pct,
                        "last_assessed_at": now,
                    },
                )
                if not created and not _is_stale(student_skill):
                    # A concurrent writer created the row first; update under the lock.
                    _apply(student_skill)
            elif not _is_stale(student_skill):
                # Never let an older assessment attempt overwrite newer verified state.
                _apply(student_skill)

            record_skill_evidence(
                db,
                user_id=user_id,
                skill_id=skill_id,
                evidence_source="assessment_verified",
                verification_status="verified",
                proficiency_level=proficiency,
                confidence=min(1.0, round(0.65 + 0.08 * total_count, 2)),
                related_assessment_attempt_id=attempt.id,
                evidence_reference=f"assessment_attempt:{attempt.id}",
                notes=f"Assessment accuracy {accuracy_pct:.1f}% ({correct_count}/{total_count} correct).",
            )

            breakdowns.append(
                SkillAssessmentBreakdown(
                    skill_id=skill_id,
                    skill_name=skill.name,
                    correct_count=correct_count,
                    total_count=total_count,
                    accuracy_pct=accuracy_pct,
                    calculated_proficiency=proficiency,
                    proficiency_label=proficiency_label(proficiency),
                )
            )

    db.flush()
    breakdowns.sort(key=lambda b: b.skill_name)
    return breakdowns


def get_student_skill_snapshots(db: Session, user_id: UUID) -> dict[UUID, StudentSkillSnapshot]:
    """Return all skills for which the student has assessed or self-reported evidence.

    Skills with no evidence are omitted (representing `unknown`, not zero).
    """
    all_skills = list(db.scalars(select(Skill)).all())
    skill_by_id = {s.id: s for s in all_skills}

    snapshots: dict[UUID, StudentSkillSnapshot] = {}

    # 1. Assessed / tracked skills from StudentSkill table
    tracked_rows = list(
        db.scalars(select(StudentSkill).where(StudentSkill.user_id == user_id)).all()
    )
    for row in tracked_rows:
        skill = skill_by_id.get(row.skill_id)
        if skill is None:
            continue
        snapshots[skill.id] = StudentSkillSnapshot(
            skill_id=skill.id,
            skill_slug=skill.slug,
            skill_name=skill.name,
            skill_category=skill.category,
            proficiency_level=row.proficiency_level,
            evidence_source=row.evidence_source,
            is_verified=row.is_verified,
            assessment_score_pct=row.assessment_score_pct,
            last_assessed_at=row.last_assessed_at,
        )

    # 2. Unverified self-reported skills from StudentProfile (only if not yet assessed)
    profile = db.scalar(select(StudentProfile).where(StudentProfile.user_id == user_id))
    if profile and profile.self_reported_skills:
        self_reported_ids = match_self_reported_skills(profile.self_reported_skills, all_skills)
        for skill_id in self_reported_ids:
            if skill_id not in snapshots:
                skill = skill_by_id[skill_id]
                snapshots[skill_id] = StudentSkillSnapshot(
                    skill_id=skill.id,
                    skill_slug=skill.slug,
                    skill_name=skill.name,
                    skill_category=skill.category,
                    proficiency_level=SELF_REPORTED_BASELINE_PROFICIENCY,
                    evidence_source="self_reported",
                    is_verified=False,
                    assessment_score_pct=None,
                    last_assessed_at=None,
                )

    return snapshots
