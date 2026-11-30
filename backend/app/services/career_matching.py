"""Deterministic Career Matching Engine.

Weighted Matching Formula (0 - 100):
  Match Score = 0.75 * SkillAlignment + 0.15 * InterestAlignment + 0.10 * PreferredCareerBonus

Where:
  - SkillAlignment (0-100):
      Weighted average over all RoleSkills using `importance_weight`:
      ratio = min(1.0, student_proficiency / required_proficiency) if evidence exists else 0.0
      SkillAlignment = (sum(weight * ratio) / sum(weight)) * 100
  - InterestAlignment (0-100):
      Fraction of career domain keywords/skills matched by StudentProfile.interests.
  - PreferredCareerBonus (0-100):
      100 if preferred_career matches role title/slug, 50 if category matches, else 0.

Note: Match Score measures current skill & profile alignment, NOT employment probability.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.career import CareerRole, RoleSkill
from app.models.student_profile import StudentProfile
from app.schemas.intelligence import CareerMatchItem, ScoreBreakdown
from app.services.skill_intelligence import StudentSkillSnapshot, get_student_skill_snapshots


def _compute_interest_alignment(interests: list[str], career: CareerRole) -> float:
    if not interests:
        return 0.0
    normalized_interests = [i.strip().lower() for i in interests if i and i.strip()]
    if not normalized_interests:
        return 0.0

    career_corpus = " ".join(
        [
            career.title.lower(),
            career.category.lower(),
            career.description.lower(),
            *[rs.skill.name.lower() for rs in career.role_skills],
            *[t.lower() for t in (career.typical_tools or [])],
        ]
    )

    hits = 0
    for interest in normalized_interests:
        tokens = [t for t in interest.replace("/", " ").split() if len(t) > 1]
        if interest in career_corpus or any(tok in career_corpus for tok in tokens):
            hits += 1

    return round(min(100.0, (hits / len(normalized_interests)) * 100.0), 1)


def _compute_preferred_career_bonus(preferred_career: str | None, career: CareerRole) -> float:
    if not preferred_career or not preferred_career.strip():
        return 0.0
    pref = preferred_career.strip().lower()
    title = career.title.lower()
    slug_words = career.slug.replace("-", " ")
    if pref == title or pref in title or title in pref or pref in slug_words:
        return 100.0
    if any(word in career.category.lower() for word in pref.split() if len(word) > 2):
        return 50.0
    return 0.0


def compute_career_matches(db: Session, user_id: UUID) -> list[CareerMatchItem]:
    """Compute deterministic ranked career matches for a student."""
    careers = list(
        db.scalars(
            select(CareerRole)
            .options(selectinload(CareerRole.role_skills).selectinload(RoleSkill.skill))
            .order_by(CareerRole.title)
        ).all()
    )
    profile = db.scalar(select(StudentProfile).where(StudentProfile.user_id == user_id))
    snapshots = get_student_skill_snapshots(db, user_id)

    interests = (profile.interests or []) if profile else []
    preferred_career = profile.preferred_career if profile else None

    matches: list[CareerMatchItem] = []

    for career in careers:
        total_weight = sum(rs.importance_weight for rs in career.role_skills)
        weighted_ratio_sum = 0.0
        covered_weight = 0.0
        verified_weight = 0.0

        matching_skills: list[str] = []
        missing_or_weak: list[str] = []
        unknown_skills: list[str] = []

        for rs in sorted(career.role_skills, key=lambda x: x.importance_weight, reverse=True):
            snap: StudentSkillSnapshot | None = snapshots.get(rs.skill_id)
            if snap is None or snap.proficiency_level is None:
                unknown_skills.append(rs.skill.name)
                continue

            covered_weight += rs.importance_weight
            if snap.is_verified:
                verified_weight += rs.importance_weight

            ratio = min(1.0, snap.proficiency_level / float(rs.required_proficiency))
            weighted_ratio_sum += rs.importance_weight * ratio

            if snap.proficiency_level >= rs.required_proficiency * 0.75:
                matching_skills.append(rs.skill.name)
            else:
                missing_or_weak.append(rs.skill.name)

        skill_alignment = round((weighted_ratio_sum / total_weight) * 100.0, 1) if total_weight > 0 else 0.0
        evidence_coverage = round((covered_weight / total_weight) * 100.0, 1) if total_weight > 0 else 0.0
        verified_coverage = round((verified_weight / total_weight) * 100.0, 1) if total_weight > 0 else 0.0

        interest_alignment = _compute_interest_alignment(interests, career)
        preferred_bonus = _compute_preferred_career_bonus(preferred_career, career)

        match_score = round(
            0.75 * skill_alignment + 0.15 * interest_alignment + 0.10 * preferred_bonus,
            1,
        )

        if verified_coverage >= 50.0 and evidence_coverage >= 65.0:
            confidence_level = "high"
        elif evidence_coverage >= 25.0:
            confidence_level = "moderate"
        else:
            confidence_level = "low"

        explanation_parts = [
            f"Skill alignment is {skill_alignment:.1f}% across {len(career.role_skills)} required skills "
            f"({evidence_coverage:.1f}% evidence coverage, {verified_coverage:.1f}% verified by assessments)."
        ]
        if interest_alignment > 0:
            explanation_parts.append(f"Profile interests align at {interest_alignment:.1f}%.")
        if preferred_bonus >= 100.0:
            explanation_parts.append("Matches your declared preferred career goal.")
        if unknown_skills:
            explanation_parts.append(
                f"{len(unknown_skills)} required skill(s) currently have no assessment or self-reported evidence."
            )

        matches.append(
            CareerMatchItem(
                career_role_id=career.id,
                slug=career.slug,
                title=career.title,
                category=career.category,
                match_score=match_score,
                evidence_coverage_pct=evidence_coverage,
                confidence_level=confidence_level,
                matching_skills=matching_skills,
                missing_or_weak_skills=missing_or_weak,
                unknown_skills=unknown_skills,
                score_breakdown=ScoreBreakdown(
                    skill_alignment_score=skill_alignment,
                    interest_alignment_score=interest_alignment,
                    preferred_career_bonus=preferred_bonus,
                ),
                explanation=" ".join(explanation_parts),
            )
        )

    matches.sort(key=lambda m: (m.match_score, m.evidence_coverage_pct, m.title), reverse=True)
    return matches
