"""Idempotent database seeder for Phase 2 CareerRoles, Skills, RoleSkills, and Assessments."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.assessment import Assessment, AssessmentQuestion
from app.models.career import CareerRole, RoleSkill, Skill
from app.models.project import ProjectTemplate
from app.services.project_seed_data import PROJECT_TEMPLATES_DATA
from app.services.seed_data import ASSESSMENTS_DATA, CAREER_ROLES_DATA, SKILLS_DATA


def seed_phase2_data(db: Session) -> dict[str, int]:
    """Seed or update the initial Phase 2 catalogue and assessments idempotently.

    Safe to run multiple times without creating duplicate roles, skills,
    role-skill mappings, assessments, or questions.
    """
    counts = {
        "skills_created": 0,
        "careers_created": 0,
        "role_skills_created": 0,
        "assessments_created": 0,
        "questions_created": 0,
    }

    # 1. Upsert Skills by slug
    skill_by_slug: dict[str, Skill] = {}
    for s_data in SKILLS_DATA:
        skill = db.scalar(select(Skill).where(Skill.slug == s_data["slug"]))
        if skill is None:
            skill = Skill(**s_data)
            db.add(skill)
            db.flush()
            counts["skills_created"] += 1
        else:
            skill.name = s_data["name"]
            skill.category = s_data["category"]
            skill.description = s_data["description"]
        skill_by_slug[s_data["slug"]] = skill

    # 2. Upsert CareerRoles & RoleSkills by slug
    career_by_slug: dict[str, CareerRole] = {}
    for c_data in CAREER_ROLES_DATA:
        career = db.scalar(select(CareerRole).where(CareerRole.slug == c_data["slug"]))
        if career is None:
            career = CareerRole(
                slug=c_data["slug"],
                title=c_data["title"],
                category=c_data["category"],
                description=c_data["description"],
                responsibilities=c_data["responsibilities"],
                recommended_beginner_knowledge=c_data["recommended_beginner_knowledge"],
                typical_tools=c_data["typical_tools"],
                example_projects=c_data["example_projects"],
            )
            db.add(career)
            db.flush()
            counts["careers_created"] += 1
        else:
            career.title = c_data["title"]
            career.category = c_data["category"]
            career.description = c_data["description"]
            career.responsibilities = c_data["responsibilities"]
            career.recommended_beginner_knowledge = c_data["recommended_beginner_knowledge"]
            career.typical_tools = c_data["typical_tools"]
            career.example_projects = c_data["example_projects"]

        career_by_slug[c_data["slug"]] = career

        for rs_data in c_data["skills"]:
            skill = skill_by_slug[rs_data["slug"]]
            role_skill = db.scalar(
                select(RoleSkill).where(
                    RoleSkill.career_role_id == career.id,
                    RoleSkill.skill_id == skill.id,
                )
            )
            if role_skill is None:
                role_skill = RoleSkill(
                    career_role_id=career.id,
                    skill_id=skill.id,
                    required_proficiency=rs_data["required_proficiency"],
                    importance_weight=rs_data["importance_weight"],
                    importance_label=rs_data["importance_label"],
                )
                db.add(role_skill)
                counts["role_skills_created"] += 1
            else:
                role_skill.required_proficiency = rs_data["required_proficiency"]
                role_skill.importance_weight = rs_data["importance_weight"]
                role_skill.importance_label = rs_data["importance_label"]

    db.flush()

    # 3. Upsert Assessments & Questions
    for career_slug, a_data in ASSESSMENTS_DATA.items():
        career = career_by_slug[career_slug]
        assessment = db.scalar(select(Assessment).where(Assessment.career_role_id == career.id))
        if assessment is None:
            assessment = Assessment(
                career_role_id=career.id,
                title=a_data["title"],
                description=a_data["description"],
                estimated_minutes=a_data["estimated_minutes"],
            )
            db.add(assessment)
            db.flush()
            counts["assessments_created"] += 1
        else:
            assessment.title = a_data["title"]
            assessment.description = a_data["description"]
            assessment.estimated_minutes = a_data["estimated_minutes"]

        for idx, q_data in enumerate(a_data["questions"]):
            skill = skill_by_slug[q_data["skill_slug"]]
            existing_q = db.scalar(
                select(AssessmentQuestion).where(
                    AssessmentQuestion.assessment_id == assessment.id,
                    AssessmentQuestion.order_index == idx,
                )
            )
            if existing_q is None:
                db.add(
                    AssessmentQuestion(
                        assessment_id=assessment.id,
                        skill_id=skill.id,
                        prompt=q_data["prompt"],
                        options=q_data["options"],
                        correct_option_index=q_data["correct_option_index"],
                        difficulty=q_data["difficulty"],
                        explanation=q_data["explanation"],
                        order_index=idx,
                    )
                )
                counts["questions_created"] += 1
            else:
                existing_q.skill_id = skill.id
                existing_q.prompt = q_data["prompt"]
                existing_q.options = q_data["options"]
                existing_q.correct_option_index = q_data["correct_option_index"]
                existing_q.difficulty = q_data["difficulty"]
                existing_q.explanation = q_data["explanation"]

    counts["project_templates_created"] = seed_phase4_data(db, career_by_slug=career_by_slug, commit=False)
    db.commit()
    return counts


def seed_phase4_data(
    db: Session,
    *,
    career_by_slug: dict[str, CareerRole] | None = None,
    commit: bool = True,
) -> int:
    """Idempotently seed structured Phase 4 project templates for all career roles."""
    if career_by_slug is None:
        careers = list(db.scalars(select(CareerRole)).all())
        career_by_slug = {c.slug: c for c in careers}

    created = 0
    for tpl_data in PROJECT_TEMPLATES_DATA:
        career = career_by_slug.get(tpl_data["career_slug"])
        if career is None:
            continue

        existing = db.scalar(select(ProjectTemplate).where(ProjectTemplate.slug == tpl_data["slug"]))
        if existing is None:
            db.add(
                ProjectTemplate(
                    career_role_id=career.id,
                    slug=tpl_data["slug"],
                    title=tpl_data["title"],
                    description=tpl_data["description"],
                    difficulty=tpl_data["difficulty"],
                    estimated_hours=tpl_data["estimated_hours"],
                    suggested_tech_stack=tpl_data["suggested_tech_stack"],
                    required_skill_slugs=tpl_data["required_skill_slugs"],
                    developed_skill_slugs=tpl_data["developed_skill_slugs"],
                    learning_outcomes=tpl_data["learning_outcomes"],
                    default_milestones=tpl_data["default_milestones"],
                )
            )
            created += 1
        else:
            existing.career_role_id = career.id
            existing.title = tpl_data["title"]
            existing.description = tpl_data["description"]
            existing.difficulty = tpl_data["difficulty"]
            existing.estimated_hours = tpl_data["estimated_hours"]
            existing.suggested_tech_stack = tpl_data["suggested_tech_stack"]
            existing.required_skill_slugs = tpl_data["required_skill_slugs"]
            existing.developed_skill_slugs = tpl_data["developed_skill_slugs"]
            existing.learning_outcomes = tpl_data["learning_outcomes"]
            existing.default_milestones = tpl_data["default_milestones"]

    if commit:
        db.commit()
    return created
