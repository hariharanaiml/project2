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

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from threading import Lock
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.models.career import CareerRole, Skill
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
from app.services.roadmap_progress import (
    compute_phase_week_spans,
    enforce_roadmap_workload_budget,
)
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


_LOCAL_GENERATION_LOCKS_GUARD = Lock()
_LOCAL_GENERATION_LOCKS: dict[str, tuple[Lock, int]] = {}

# Upper bound for acquiring the shared per-user roadmap lifecycle lock on
# PostgreSQL. Applied as a transaction-local lock_timeout so unrelated
# statements and transactions are not affected.
ROADMAP_LOCK_TIMEOUT_MS = 5000
ROADMAP_ROW_LOCK_TIMEOUT_MS = 5000


class RoadmapLockTimeoutError(RuntimeError):
    """Raised when a roadmap lock cannot be acquired in bounded time."""


ROADMAP_ACTIVE_ROLE_INDEX = "uq_roadmaps_one_active_per_role"
ROADMAP_ACTIVE_ROLE_CONFLICT_DETAIL = (
    "Another roadmap is already active for this career role. "
    "Archive it before continuing."
)


def is_active_roadmap_role_conflict(exc: IntegrityError) -> bool:
    """Return True only for the one-active-roadmap-per-role unique index."""
    orig = getattr(exc, "orig", None)
    diag = getattr(orig, "diag", None)
    constraint_name = getattr(diag, "constraint_name", None)
    if constraint_name:
        return constraint_name == ROADMAP_ACTIVE_ROLE_INDEX
    message = str(orig or exc)
    if ROADMAP_ACTIVE_ROLE_INDEX in message:
        return True
    # SQLite reports the indexed columns for a partial unique index violation.
    return (
        "UNIQUE constraint failed: roadmaps.user_id, roadmaps.career_role_id"
        in message
    )


def _pg_sqlstate(exc: OperationalError) -> str | None:
    orig = getattr(exc, "orig", None)
    return getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)


def lock_roadmap_row(
    db: Session,
    *,
    roadmap_id: UUID,
    timeout_ms: int | None = None,
) -> Roadmap | None:
    """Lock one roadmap row on PostgreSQL with a bounded transaction-local timeout.

    The lock is taken before callers load or decide on roadmap/task state. On
    SQLite (isolated tests) the read refreshes session state without a row lock.
    The caller owns rollback on timeout so caller-owned savepoints stay valid.
    """
    stmt = (
        select(Roadmap)
        .where(Roadmap.id == roadmap_id)
        .execution_options(populate_existing=True)
    )
    bind = db.get_bind()
    dialect_name = getattr(getattr(bind, "dialect", None), "name", "")
    if dialect_name != "postgresql":
        return db.scalar(stmt)

    effective_timeout_ms = (
        ROADMAP_ROW_LOCK_TIMEOUT_MS if timeout_ms is None else timeout_ms
    )
    previous_timeout = db.execute(
        text("SELECT current_setting('lock_timeout')")
    ).scalar_one()
    db.execute(
        text("SELECT set_config('lock_timeout', :timeout, true)"),
        {"timeout": f"{int(effective_timeout_ms)}ms"},
    )
    try:
        row = db.scalar(stmt.with_for_update())
    except OperationalError as exc:
        if _pg_sqlstate(exc) in ("55P03", "57014") or "lock timeout" in str(exc).lower():
            raise RoadmapLockTimeoutError("Roadmap row lock timeout") from exc
        raise
    db.execute(
        text("SELECT set_config('lock_timeout', :previous, true)"),
        {"previous": str(previous_timeout)},
    )
    return row


@contextmanager
def roadmap_generation_lock(
    db: Session,
    *,
    user_id: UUID,
    timeout_ms: int | None = None,
    rollback_on_timeout: bool = True,
):
    """Serialize roadmap generation and lifecycle activation per user.

    On PostgreSQL this takes a transaction-scoped advisory lock keyed by user, so
    separate sessions/workers cannot pass the idempotency or active-roadmap checks
    at the same time, and duplicate AI personalization calls are avoided. The lock
    is released automatically when the transaction commits or rolls back. Users
    have independent keys and never block each other.

    Lock acquisition uses a bounded, transaction-local lock_timeout. If the lock
    cannot be acquired, the transaction is rolled back and RoadmapLockTimeoutError
    is raised.

    When rollback_on_timeout is False, the caller must roll back its own savepoint
    after a lock failure. This keeps caller-owned transactions intact.

    SQLite (isolated tests) uses an in-process per-user lock with the same scope.
    """
    bind = db.get_bind()
    dialect_name = getattr(getattr(bind, "dialect", None), "name", "")
    if dialect_name == "postgresql":
        effective_timeout_ms = (
            ROADMAP_LOCK_TIMEOUT_MS if timeout_ms is None else timeout_ms
        )
        previous_timeout = db.execute(text("SELECT current_setting('lock_timeout')")).scalar_one()
        db.execute(
            text("SELECT set_config('lock_timeout', :timeout, true)"),
            {"timeout": f"{int(effective_timeout_ms)}ms"},
        )
        try:
            db.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:lock_key, 0))"),
                {"lock_key": f"roadmap_generate:{user_id}"},
            )
        except OperationalError as exc:
            if rollback_on_timeout:
                db.rollback()
            if _pg_sqlstate(exc) in ("55P03", "57014") or "lock timeout" in str(exc).lower():
                raise RoadmapLockTimeoutError("Roadmap lifecycle lock timeout") from exc
            raise
        # Restore the session default immediately after the advisory lock is held.
        db.execute(
            text("SELECT set_config('lock_timeout', :previous, true)"),
            {"previous": str(previous_timeout)},
        )
        yield
        return

    key = str(user_id)
    with _LOCAL_GENERATION_LOCKS_GUARD:
        entry = _LOCAL_GENERATION_LOCKS.get(key)
        lock_obj = entry[0] if entry is not None else Lock()
        refs = (entry[1] if entry is not None else 0) + 1
        _LOCAL_GENERATION_LOCKS[key] = (lock_obj, refs)
    lock_obj.acquire()
    try:
        yield
    finally:
        lock_obj.release()
        with _LOCAL_GENERATION_LOCKS_GUARD:
            current = _LOCAL_GENERATION_LOCKS.get(key)
            if current is not None:
                current_lock, current_refs = current
                if current_refs <= 1:
                    _LOCAL_GENERATION_LOCKS.pop(key, None)
                else:
                    _LOCAL_GENERATION_LOCKS[key] = (current_lock, current_refs - 1)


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
    weekly_learning_hours = max(1, min(80, weekly_learning_hours))
    target_timeline_weeks = max(2, min(52, target_timeline_weeks))
    total_hour_budget = round(float(weekly_learning_hours) * float(target_timeline_weeks), 1)

    # Retrieve real skill evidence snapshots & gaps
    snapshots = get_student_skill_snapshots(db, user_id)
    overall_gap, readiness_pct, coverage_pct, all_skills, priority_skills = calculate_skill_gaps(
        career, snapshots
    )
    gaps_by_skill_id = {s.skill_id: s for s in all_skills}

    # Filter skills that require study (gap > 0 or unknown)
    skills_needing_work = [s for s in all_skills if s.gap > 0 or s.status == "unknown"]
    if not skills_needing_work:
        # Student meets all targets! Still provide advanced mastery & portfolio tasks
        skills_needing_work = all_skills[:4]

    # Sort each tier by confidence-adjusted priority score
    def _prio(item: SkillGapItem) -> float:
        return calculate_skill_priority(
            item.required_proficiency,
            item.current_proficiency,
            item.importance_weight,
            item.is_verified,
            item.evidence_source,
        )

    skill_priority_scores: dict[UUID, float] = {
        s.skill_id: _prio(s) for s in all_skills
    }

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

    tier1_skills.sort(key=_prio, reverse=True)
    tier2_skills.sort(key=_prio, reverse=True)
    tier3_skills.sort(key=_prio, reverse=True)

    # Allocate weeks safely across 4 phases within [1, target_timeline_weeks]
    w_total = target_timeline_weeks
    spans = compute_phase_week_spans(w_total)

    phase_configs = [
        {
            "phase_title": "Phase 1: Foundations & Core Competencies",
            "description": "Establish key programming, syntax, and foundational mental models required for this career path.",
            "sequence_number": 1,
            "start_week": spans[0][0],
            "end_week": spans[0][1],
            "skills": tier1_skills,
        },
        {
            "phase_title": "Phase 2: System Architecture & Implementation",
            "description": "Build functional backend services, data workflows, and robust application architectures.",
            "sequence_number": 2,
            "start_week": spans[1][0],
            "end_week": spans[1][1],
            "skills": tier2_skills,
        },
        {
            "phase_title": "Phase 3: Advanced Optimization & Production Practices",
            "description": "Harden systems with security, comprehensive automated testing, and scalable deployment pipelines.",
            "sequence_number": 3,
            "start_week": spans[2][0],
            "end_week": spans[2][1],
            "skills": tier3_skills,
        },
        {
            "phase_title": "Phase 4: Capstone Portfolio & Practical Milestone",
            "description": "Demonstrate end-to-end employability through an integrated portfolio project and synthesis review.",
            "sequence_number": 4,
            "start_week": spans[3][0],
            "end_week": spans[3][1],
            "skills": [],
        },
    ]

    # Ensure Phases 1-3 don't all stay empty when a specialty role only maps into 1-2 categories
    if not phase_configs[0]["skills"] and tier2_skills:
        phase_configs[0]["skills"] = tier2_skills[:2]
        phase_configs[1]["skills"] = tier2_skills[2:]
    elif not phase_configs[1]["skills"] and len(tier1_skills) > 2:
        midpoint = max(1, len(tier1_skills) // 2)
        phase_configs[0]["skills"] = tier1_skills[:midpoint]
        phase_configs[1]["skills"] = tier1_skills[midpoint:]

    # Pre-build raw tasks list to prepare for personalization (capped to bounded prompt size)
    raw_tasks_for_ai: list[dict] = []
    for p_cfg in phase_configs:
        for s in p_cfg["skills"]:
            raw_tasks_for_ai.append({
                "title": f"Master {s.skill_name} Fundamentals",
                "skill_name": s.skill_name,
                "learning_objective": f"Understand core {s.skill_name} architecture and patterns to close the {s.gap:.1f} proficiency gap.",
            })
    raw_tasks_for_ai = raw_tasks_for_ai[:10]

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

    skill_orm_by_id = {
        sk.id: sk
        for sk in db.scalars(
            select(Skill).where(Skill.id.in_([s.skill_id for s in skills_needing_work]))
        ).all()
    }
    skill_gap_by_concept_title: dict[str, SkillGapItem] = {}
    proj_data = (career.example_projects or [{}])[0]
    proj_title = proj_data.get("title", f"{career.title} Capstone Project")
    proj_desc = proj_data.get(
        "description",
        f"Design, build, and deploy an end-to-end {career.title} application incorporating all target skills.",
    )
    capstone_item_ref: RoadmapItem | None = None

    # 2. Populate Candidate Phases and Realistic Tasks (prioritized before global budget enforcement)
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
        roadmap.phases.append(roadmap_phase)
        db.flush()

        item_seq = 1

        # For phases 1-3: generate Concept & Practice tasks for skills (realistic estimates)
        if p_cfg["skills"]:
            for s in p_cfg["skills"]:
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
                if s.skill_id in skill_orm_by_id:
                    concept_item.related_skill = skill_orm_by_id[s.skill_id]
                roadmap_phase.items.append(concept_item)
                skill_gap_by_concept_title[concept_title] = s
                item_seq += 1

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
                if s.skill_id in skill_orm_by_id:
                    practice_item.related_skill = skill_orm_by_id[s.skill_id]
                roadmap_phase.items.append(practice_item)
                item_seq += 1

            # Milestone Assessment at the end of Phases 1-3 (pruned if skills defer or budget tight)
            assessment_item = RoadmapItem(
                roadmap_phase_id=roadmap_phase.id,
                title=f"{phase_title.split(':')[0]} Milestone Assessment",
                description=f"Evaluate mastery of skills covered in {phase_title} against target proficiency benchmarks.",
                learning_objective="Verify retained technical knowledge and measure updated proficiency levels.",
                task_type="assessment",
                estimated_hours=1.5,
                difficulty=3,
                sequence_number=item_seq,
                due_date=now + timedelta(weeks=p_cfg["end_week"]),
                status="pending",
            )
            roadmap_phase.items.append(assessment_item)
            item_seq += 1

        # Phase 4: Practical Capstone Project & Final Readiness Evaluation
        if p_cfg["sequence_number"] == 4:
            if total_hour_budget >= 36.0:
                capstone_hours = min(15.0, max(8.0, round(phase_hour_budget * 0.65, 1)))
                eval_hours = 2.0
            else:
                capstone_hours = min(8.0, max(4.0, round(total_hour_budget * 0.35, 1)))
                eval_hours = 1.5

            capstone_item = RoadmapItem(
                roadmap_phase_id=roadmap_phase.id,
                title=f"Capstone Project: {proj_title}",
                description=proj_desc,
                learning_objective="Synthesize all learned skills into a production-quality, portfolio-ready repository with tests and documentation.",
                task_type="project",
                estimated_hours=capstone_hours,
                difficulty=4,
                sequence_number=item_seq,
                due_date=now + timedelta(weeks=max(1, p_cfg["end_week"] - 1)),
                status="pending",
            )
            roadmap_phase.items.append(capstone_item)
            capstone_item_ref = capstone_item
            item_seq += 1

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
            roadmap_phase.items.append(eval_item)
            item_seq += 1

    db.flush()

    # 3. Enforce weekly capacity guardrails while preserving realistic minimums & transparent deferrals
    guardrail_changes: list[str] = []
    deferred_tasks, scheduling_constraint = enforce_roadmap_workload_budget(
        db,
        roadmap,
        gaps_by_skill_id=gaps_by_skill_id,
        skill_priority_scores=skill_priority_scores,
        changes=guardrail_changes,
        concept_floor=1.5,
        practice_floor=2.0,
        assessment_floor=1.5,
        project_floor=4.0,
        prune_orphan_phase_assessments=True,
    )

    # 4. Attach learning & project spec resources strictly to scheduled items that survived
    for ph in roadmap.phases:
        for seq_idx, item in enumerate(ph.items, start=1):
            item.sequence_number = seq_idx
            if item.task_type == "concept" and item.title in skill_gap_by_concept_title:
                gap_ref = skill_gap_by_concept_title[item.title]
                for res_def in get_resources_for_skill(gap_ref.skill_slug, item.title):
                    safe_url, is_ver, ver_status = validate_resource_url(res_def["url"])
                    db.add(
                        RoadmapResource(
                            roadmap_item_id=item.id,
                            title=res_def["title"],
                            resource_type=res_def["resource_type"],
                            url=safe_url,
                            description=res_def["description"],
                            is_verified=is_ver and res_def["is_verified"],
                            verification_status=ver_status if res_def["is_verified"] else "suggested",
                        )
                    )
            elif capstone_item_ref is not None and item is capstone_item_ref:
                db.add(
                    RoadmapResource(
                        roadmap_item_id=item.id,
                        title=f"Project Specification: {proj_title}",
                        resource_type="project_spec",
                        url=None,
                        description=f"Detailed acceptance criteria, architecture guidelines, and evaluation rubrics for {proj_title}.",
                        is_verified=True,
                    )
                )

    scheduled_hours = round(
        sum(float(i.estimated_hours or 0.0) for ph in roadmap.phases for i in ph.items if i.status in ("pending", "in_progress")),
        1,
    )
    summary_parts = [
        f"Created {len(roadmap.phases)} phases across {target_timeline_weeks} weeks with {weekly_learning_hours} hrs/week budget ({scheduled_hours:.1f}h scheduled)."
    ]
    if deferred_tasks:
        summary_parts.append(
            f"Deferred {len(deferred_tasks)} lower-priority task(s) transparently to respect weekly capacity."
        )
    if scheduling_constraint and scheduling_constraint.get("code") == "insufficient_capacity_for_essential_scope":
        summary_parts.append(scheduling_constraint["message"])

    # Record initial creation log, revision snapshot, and lifecycle event
    initial_log = RoadmapAdaptationLog(
        roadmap_id=roadmap.id,
        reason="Initial roadmap generated based on career skill gap analysis and weekly time budget.",
        trigger_type="initial_generation",
        changes_summary=" ".join(summary_parts),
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
                "available_total_hours": total_hour_budget,
                "pending_hours": scheduled_hours,
                "skills_targeted": [s.skill_name for s in skills_needing_work],
                "deferred_tasks": deferred_tasks,
                "scheduling_constraint": scheduling_constraint or {"has_constraint": False},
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
                "scheduled_hours": scheduled_hours,
                "deferred_count": len(deferred_tasks),
            },
        )
    )

    db.commit()
    db.refresh(roadmap)
    return roadmap
