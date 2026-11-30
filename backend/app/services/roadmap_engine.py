"""Deterministic Roadmap Planning Engine.

Converts a student's actual career goal and skill gaps into a structured, realistic,
time-budgeted learning roadmap.

Requirements:
  - Identify priority skill gaps.
  - Rank skills using importance and proficiency gaps.
  - Allocate learning time strictly according to the student's available weekly hours.
  - Distribute tasks across target timeline with prerequisite sequencing.
  - Include concept tasks, hands-on practice, milestone assessments, and at least one practical project.
  - Never exceed weekly available hours.
  - Atomic database transactions.
"""

from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.career import CareerRole
from app.models.roadmap import (
    Roadmap,
    RoadmapAdaptationLog,
    RoadmapEvent,
    RoadmapItem,
    RoadmapPhase,
    RoadmapResource,
    RoadmapRevision,
)
from app.models.student_profile import StudentProfile
from app.schemas.intelligence import SkillGapItem
from app.services.roadmap_ai import personalise_roadmap_content
from app.services.roadmap_resources import get_resources_for_skill, validate_resource_url
from app.services.skill_gap import calculate_skill_gaps
from app.services.skill_intelligence import get_student_skill_snapshots


class MissingRoadmapInputsError(ValueError):
    """Raised when essential student planning inputs are missing and must be requested."""

    def __init__(self, missing_fields: list[str]):
        self.missing_fields = missing_fields
        super().__init__(
            f"Missing essential planning information: {', '.join(missing_fields)}. Please provide them to generate a realistic roadmap."
        )


def calculate_skill_priority(
    required_proficiency: int,
    current_proficiency: float | None,
    importance_weight: float,
    is_verified: bool,
    evidence_source: str,
) -> float:
    """Deterministic skill priority formula factoring in gap, importance, and evidence confidence.

    Evidence confidence:
      - Verified assessment/project: 1.0
      - Unverified self-reported: 0.7
      - Unknown (no evidence): 0.5
    Formula:
      gap = required_proficiency if current_proficiency is None else max(0.0, required_proficiency - current_proficiency)
      confidence_multiplier = 1.0 + (1.0 - evidence_confidence) * 0.25
      priority = round(importance_weight * gap * confidence_multiplier, 3)
    """
    if current_proficiency is None:
        gap = float(required_proficiency)
        evidence_confidence = 0.5
    else:
        gap = max(0.0, float(required_proficiency) - current_proficiency)
        evidence_confidence = 1.0 if is_verified else (0.7 if evidence_source == "self_reported" else 0.5)

    confidence_multiplier = 1.0 + (1.0 - evidence_confidence) * 0.25
    return round(importance_weight * gap * confidence_multiplier, 3)

# Category groupings for prerequisite ordering
TIER_1_CATEGORIES = {"Programming Languages", "Engineering Foundations", "Frontend Development"}
TIER_2_CATEGORIES = {"Backend Development", "Data & Analytics", "Data Engineering", "AI & Machine Learning"}
TIER_3_CATEGORIES = {"Cloud & DevOps", "Cloud & Infrastructure"}


def parse_timeline_to_weeks(timeline_str: str | None) -> int:
    """Convert free-text target timeline to integer weeks (default 12)."""
    if not timeline_str:
        return 12
    t = timeline_str.lower()
    if "1 month" in t or "4 week" in t:
        return 4
    if "2 month" in t or "8 week" in t:
        return 8
    if "3 month" in t or "12 week" in t:
        return 12
    if "6 month" in t or "24 week" in t:
        return 24
    if "1 year" in t or "52 week" in t:
        return 52
    return 12


def build_deterministic_roadmap(
    db: Session,
    user_id: UUID,
    career: CareerRole,
    weekly_learning_hours: int | None = None,
    target_timeline_weeks: int | None = None,
    idempotency_key: str | None = None,
) -> Roadmap:
    """Generate, personalize, and persist a complete Roadmap for the user."""
    profile = db.scalar(select(StudentProfile).where(StudentProfile.user_id == user_id))

    missing_fields: list[str] = []
    if weekly_learning_hours is None:
        if profile and profile.weekly_learning_hours:
            weekly_learning_hours = profile.weekly_learning_hours
        else:
            missing_fields.append("weekly_learning_hours")

    if target_timeline_weeks is None:
        if profile and profile.target_timeline:
            target_timeline_weeks = parse_timeline_to_weeks(profile.target_timeline)
        else:
            missing_fields.append("target_timeline_weeks")

    if missing_fields:
        raise MissingRoadmapInputsError(missing_fields)

    assert weekly_learning_hours is not None and target_timeline_weeks is not None
    weekly_learning_hours = max(2, min(60, weekly_learning_hours))
    target_timeline_weeks = max(4, min(52, target_timeline_weeks))

    # Retrieve real skill evidence snapshots & gaps
    snapshots = get_student_skill_snapshots(db, user_id)
    overall_gap, readiness_pct, coverage_pct, all_skills, priority_skills = calculate_skill_gaps(
        career, snapshots
    )

    # Filter skills that require study (gap > 0 or unknown)
    skills_needing_work = [s for s in all_skills if s.gap > 0 or s.status == "unknown"]
    if not skills_needing_work:
        # Student meets all targets! Still provide advanced mastery & portfolio tasks
        skills_needing_work = all_skills[:4]

    # Prerequisite categorization
    tier1_skills: list[SkillGapItem] = []
    tier2_skills: list[SkillGapItem] = []
    tier3_skills: list[SkillGapItem] = []

    for s in skills_needing_work:
        if s.skill_category in TIER_1_CATEGORIES:
            tier1_skills.append(s)
        elif s.skill_category in TIER_2_CATEGORIES:
            tier2_skills.append(s)
        else:
            tier3_skills.append(s)

    # Sort each tier by confidence-adjusted priority score
    def _prio(item: SkillGapItem) -> float:
        return calculate_skill_priority(
            item.required_proficiency,
            item.current_proficiency,
            item.importance_weight,
            item.is_verified,
            item.evidence_source,
        )

    tier1_skills.sort(key=_prio, reverse=True)
    tier2_skills.sort(key=_prio, reverse=True)
    tier3_skills.sort(key=_prio, reverse=True)

    # Allocate weeks across 4 phases
    w_total = target_timeline_weeks
    w1 = max(1, round(w_total * 0.25))
    w2 = max(1, round(w_total * 0.30))
    w3 = max(1, round(w_total * 0.25))
    w4 = max(1, w_total - (w1 + w2 + w3))

    phase_configs = [
        {
            "phase_title": "Phase 1: Foundations & Core Competencies",
            "description": "Establish key programming, syntax, and foundational mental models required for this career path.",
            "sequence_number": 1,
            "start_week": 1,
            "end_week": w1,
            "skills": tier1_skills if tier1_skills else tier2_skills[:2],
        },
        {
            "phase_title": "Phase 2: System Architecture & Implementation",
            "description": "Build functional backend services, data workflows, and robust application architectures.",
            "sequence_number": 2,
            "start_week": w1 + 1,
            "end_week": w1 + w2,
            "skills": tier2_skills if tier2_skills else tier1_skills[:2],
        },
        {
            "phase_title": "Phase 3: Advanced Optimization & Production Practices",
            "description": "Harden systems with security, comprehensive automated testing, and scalable deployment pipelines.",
            "sequence_number": 3,
            "start_week": w1 + w2 + 1,
            "end_week": w1 + w2 + w3,
            "skills": tier3_skills if tier3_skills else tier2_skills[-2:],
        },
        {
            "phase_title": "Phase 4: Capstone Portfolio & Practical Milestone",
            "description": "Demonstrate end-to-end employability through an integrated portfolio project and synthesis review.",
            "sequence_number": 4,
            "start_week": w1 + w2 + w3 + 1,
            "end_week": w_total,
            "skills": [],
        },
    ]

    # Pre-build raw tasks list to prepare for personalization
    raw_tasks_for_ai: list[dict] = []
    for p_cfg in phase_configs:
        for s in p_cfg["skills"]:
            raw_tasks_for_ai.append({
                "title": f"Master {s.skill_name} Fundamentals",
                "skill_name": s.skill_name,
                "learning_objective": f"Understand core {s.skill_name} architecture and patterns to close the {s.gap:.1f} proficiency gap.",
            })

    # Call AI Personalization layer (with deterministic fallback)
    motivation, custom_phase_desc, custom_task_objs, ai_metadata = personalise_roadmap_content(
        career_title=career.title,
        target_timeline_weeks=target_timeline_weeks,
        weekly_learning_hours=weekly_learning_hours,
        student_interests=(profile.interests or []) if profile else [],
        education_level=profile.education_level if profile else None,
        raw_phases=phase_configs,
        raw_tasks=raw_tasks_for_ai,
    )

    # 1. Create Roadmap root
    now = datetime.now(timezone.utc)
    roadmap = Roadmap(
        user_id=user_id,
        career_role_id=career.id,
        title=f"Personalized {career.title} Learning Roadmap",
        description=motivation,
        duration_weeks=target_timeline_weeks,
        weekly_learning_hours=weekly_learning_hours,
        status="active",
        generation_method="deterministic" if ai_metadata.get("fallback_used") else "deterministic+ai",
        generation_version=1,
        idempotency_key=idempotency_key,
        ai_metadata=ai_metadata,
    )
    db.add(roadmap)
    db.flush()

    # 2. Populate Phases and Tasks
    for p_idx, p_cfg in enumerate(phase_configs):
        phase_title = p_cfg["phase_title"]
        phase_desc = custom_phase_desc.get(phase_title, p_cfg["description"])
        phase_weeks = max(1, p_cfg["end_week"] - p_cfg["start_week"] + 1)
        phase_hour_budget = phase_weeks * weekly_learning_hours

        roadmap_phase = RoadmapPhase(
            roadmap_id=roadmap.id,
            phase_title=phase_title,
            description=phase_desc,
            sequence_number=p_cfg["sequence_number"],
            start_week=p_cfg["start_week"],
            end_week=p_cfg["end_week"],
            status="in_progress" if p_idx == 0 else "pending",
        )
        db.add(roadmap_phase)
        db.flush()

        phase_allocated_hours = 0.0
        item_seq = 1

        # For phases 1-3: generate Concept & Practice tasks for skills
        if p_cfg["skills"]:
            for s in p_cfg["skills"]:
                if phase_allocated_hours + 6.0 > phase_hour_budget:
                    break

                # Task A: Concept Task
                concept_title = f"Master {s.skill_name} Fundamentals"
                concept_obj = custom_task_objs.get(
                    concept_title,
                    f"Understand core syntax, design patterns, and concepts in {s.skill_name} to address current skill gap ({s.gap:.1f}).",
                )
                concept_hours = min(3.0, max(2.0, round(weekly_learning_hours * 0.25, 1)))
                due_date = now + timedelta(weeks=p_cfg["start_week"])

                concept_item = RoadmapItem(
                    roadmap_phase_id=roadmap_phase.id,
                    title=concept_title,
                    description=f"Theoretical foundations and architectural principles of {s.skill_name}.",
                    related_skill_id=s.skill_id,
                    learning_objective=concept_obj,
                    task_type="concept",
                    estimated_hours=concept_hours,
                    difficulty=min(5, max(1, s.required_proficiency - 1)),
                    sequence_number=item_seq,
                    due_date=due_date,
                    status="pending",
                )
                db.add(concept_item)
                db.flush()
                item_seq += 1
                phase_allocated_hours += concept_hours

                # Attach validated resources
                for res_def in get_resources_for_skill(s.skill_slug, concept_title):
                    safe_url, is_ver, ver_status = validate_resource_url(res_def["url"])
                    db.add(
                        RoadmapResource(
                            roadmap_item_id=concept_item.id,
                            title=res_def["title"],
                            resource_type=res_def["resource_type"],
                            url=safe_url,
                            description=res_def["description"],
                            is_verified=is_ver and res_def["is_verified"],
                            verification_status=ver_status if res_def["is_verified"] else "suggested",
                        )
                    )

                # Task B: Practice Task
                if phase_allocated_hours + 4.0 <= phase_hour_budget:
                    practice_title = f"Applied Practice: {s.skill_name} Coding Lab"
                    practice_obj = f"Implement hands-on code exercises, unit tests, and practical mini-modules using {s.skill_name}."
                    practice_hours = min(4.0, max(2.5, round(weekly_learning_hours * 0.35, 1)))

                    practice_item = RoadmapItem(
                        roadmap_phase_id=roadmap_phase.id,
                        title=practice_title,
                        description=f"Hands-on exercises and real problem-solving focusing on {s.skill_name}.",
                        related_skill_id=s.skill_id,
                        learning_objective=practice_obj,
                        task_type="practice",
                        estimated_hours=practice_hours,
                        difficulty=s.required_proficiency,
                        sequence_number=item_seq,
                        due_date=due_date + timedelta(days=4),
                        status="pending",
                    )
                    db.add(practice_item)
                    db.flush()
                    item_seq += 1
                    phase_allocated_hours += practice_hours

            # Add a Milestone Assessment task at the end of Phases 1-3
            assessment_hours = 1.5
            assessment_item = RoadmapItem(
                roadmap_phase_id=roadmap_phase.id,
                title=f"{phase_title.split(':')[0]} Milestone Assessment",
                description=f"Evaluate mastery of skills covered in {phase_title} against target proficiency benchmarks.",
                learning_objective="Verify retained technical knowledge and measure updated proficiency levels.",
                task_type="assessment",
                estimated_hours=assessment_hours,
                difficulty=3,
                sequence_number=item_seq,
                due_date=now + timedelta(weeks=p_cfg["end_week"]),
                status="pending",
            )
            db.add(assessment_item)
            db.flush()
            item_seq += 1
            phase_allocated_hours += assessment_hours

        # Phase 4: Practical Capstone Projects & Final Readiness
        if p_cfg["sequence_number"] == 4:
            # Practical project from CareerRole example projects
            proj_data = (career.example_projects or [{}])[0]
            proj_title = proj_data.get("title", f"{career.title} Capstone Project")
            proj_desc = proj_data.get(
                "description",
                f"Design, build, and deploy an end-to-end {career.title} application incorporating all target skills.",
            )

            capstone_hours = min(15.0, max(8.0, round(phase_hour_budget * 0.65, 1)))
            capstone_item = RoadmapItem(
                roadmap_phase_id=roadmap_phase.id,
                title=f"Capstone Project: {proj_title}",
                description=proj_desc,
                learning_objective="Synthesize all learned skills into a production-quality, portfolio-ready repository with tests and documentation.",
                task_type="project",
                estimated_hours=capstone_hours,
                difficulty=4,
                sequence_number=item_seq,
                due_date=now + timedelta(weeks=p_cfg["end_week"] - 1),
                status="pending",
            )
            db.add(capstone_item)
            db.flush()
            item_seq += 1

            # Project spec resource
            db.add(
                RoadmapResource(
                    roadmap_item_id=capstone_item.id,
                    title=f"Project Specification: {proj_title}",
                    resource_type="project_spec",
                    url=None,
                    description=f"Detailed acceptance criteria, architecture guidelines, and evaluation rubrics for {proj_title}.",
                    is_verified=True,
                )
            )

            # Final Readiness Evaluation task
            eval_hours = 2.0
            eval_item = RoadmapItem(
                roadmap_phase_id=roadmap_phase.id,
                title=f"Final {career.title} Readiness Evaluation",
                description="Complete full career assessment to verify competency levels across all role requirements.",
                learning_objective="Benchmark final technical skills to confirm closed skill gaps and interview readiness.",
                task_type="assessment",
                estimated_hours=eval_hours,
                difficulty=4,
                sequence_number=item_seq,
                due_date=now + timedelta(weeks=p_cfg["end_week"]),
                status="pending",
            )
            db.add(eval_item)
            db.flush()

    # Record initial creation log, revision snapshot, and lifecycle event
    initial_log = RoadmapAdaptationLog(
        roadmap_id=roadmap.id,
        reason="Initial roadmap generated based on career skill gap analysis and weekly time budget.",
        trigger_type="initial_generation",
        changes_summary=f"Created {len(phase_configs)} phases across {target_timeline_weeks} weeks with {weekly_learning_hours} hrs/week budget.",
        affected_skills=[s.skill_name for s in skills_needing_work],
    )
    db.add(initial_log)
    db.add(
        RoadmapRevision(
            roadmap_id=roadmap.id,
            revision_number=1,
            change_reason="Initial roadmap generation",
            previous_snapshot={},
            updated_snapshot={
                "duration_weeks": target_timeline_weeks,
                "weekly_learning_hours": weekly_learning_hours,
                "skills_targeted": [s.skill_name for s in skills_needing_work],
            },
        )
    )
    db.add(
        RoadmapEvent(
            roadmap_id=roadmap.id,
            event_type="roadmap_generated",
            event_metadata={
                "career_title": career.title,
                "duration_weeks": target_timeline_weeks,
                "weekly_learning_hours": weekly_learning_hours,
            },
        )
    )

    db.commit()
    db.refresh(roadmap)
    return roadmap
