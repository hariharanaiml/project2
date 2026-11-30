"""AI Personalisation Service for Learning Roadmaps with bounded retries, token tracking, and fallbacks.

Strict rules:
  - Backend planning determines all skills, sequences, hours, and deadlines.
  - LLM only crafts natural-language explanations, learning objectives, and motivation.
  - All outputs validated via Pydantic; any error falls back deterministically.
  - No PII or secrets logged.
"""

import json
import logging
import time

import httpx
from pydantic import BaseModel, Field, ValidationError

from app.core.config import get_settings

logger = logging.getLogger("careeros.ai")


class PhasePersonalisationOutput(BaseModel):
    phase_title: str
    description: str
    learning_context: str = ""


class TaskPersonalisationOutput(BaseModel):
    task_title: str
    learning_objective: str
    study_tips: str = ""


class RoadmapPersonalisationResponse(BaseModel):
    roadmap_motivation: str
    phases: list[PhasePersonalisationOutput] = Field(default_factory=list)
    tasks: list[TaskPersonalisationOutput] = Field(default_factory=list)


def _call_llm_with_retries(
    system_prompt: str,
    user_prompt: str,
    max_retries: int = 2,
) -> tuple[dict | None, dict]:
    """Call configured LLM with bounded retries, timeout handling, and token/latency metadata."""
    settings = get_settings()
    metadata: dict = {
        "provider": "openai_compatible" if settings.llm_api_key else "none",
        "model": settings.llm_model if settings.llm_api_key else "deterministic",
        "fallback_used": True,
        "attempts": 0,
        "token_usage": None,
        "latency_ms": 0,
    }

    if not settings.llm_api_key:
        return None, metadata

    url = f"{settings.llm_base_url.rstrip('/')}/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.llm_api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": settings.llm_model,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }

    start_ts = time.perf_counter()
    for attempt in range(1, max_retries + 2):
        metadata["attempts"] = attempt
        try:
            with httpx.Client(timeout=settings.llm_timeout_seconds) as client:
                resp = client.post(url, headers=headers, json=payload)
                resp.raise_for_status()
                data = resp.json()
                content = data["choices"][0]["message"]["content"]
                parsed = json.loads(content)
                usage = data.get("usage")
                if isinstance(usage, dict):
                    metadata["token_usage"] = {
                        "prompt_tokens": usage.get("prompt_tokens"),
                        "completion_tokens": usage.get("completion_tokens"),
                        "total_tokens": usage.get("total_tokens"),
                    }
                metadata["fallback_used"] = False
                metadata["latency_ms"] = int((time.perf_counter() - start_ts) * 1000)
                logger.info(
                    "AI roadmap personalisation succeeded model=%s attempts=%d latency_ms=%d",
                    settings.llm_model,
                    attempt,
                    metadata["latency_ms"],
                )
                return parsed, metadata
        except (httpx.TimeoutException, httpx.HTTPStatusError, json.JSONDecodeError, KeyError, TypeError) as exc:
            logger.warning(
                "AI roadmap personalisation attempt=%d failed type=%s",
                attempt,
                type(exc).__name__,
            )
            if attempt <= max_retries:
                time.sleep(0.2 * attempt)
        except Exception as exc:
            logger.warning("Unexpected AI provider error type=%s", type(exc).__name__)
            break

    metadata["latency_ms"] = int((time.perf_counter() - start_ts) * 1000)
    return None, metadata


def personalise_roadmap_content(
    career_title: str,
    target_timeline_weeks: int,
    weekly_learning_hours: int,
    student_interests: list[str],
    education_level: str | None,
    raw_phases: list[dict],
    raw_tasks: list[dict],
) -> tuple[str, dict[str, str], dict[str, str], dict]:
    """Generate personalized roadmap motivation and task descriptions with deterministic fallback.

    Returns:
      (roadmap_motivation, phase_descriptions_by_title, task_objectives_by_title, ai_metadata)
    """
    edu_str = education_level or "student"

    fallback_motivation = (
        f"This personalized {target_timeline_weeks}-week roadmap prepares you for the {career_title} role. "
        f"Designed around your weekly budget of {weekly_learning_hours} hours and background as a {edu_str}, "
        f"it sequences foundational concepts, hands-on practice, and a capstone portfolio project."
    )
    phase_descriptions: dict[str, str] = {
        p["phase_title"]: p.get("description", "") for p in raw_phases
    }
    task_objectives: dict[str, str] = {
        t["title"]: t.get("learning_objective", "") for t in raw_tasks
    }

    system_prompt = (
        "You are an expert technical career mentor. Personalize learning roadmap descriptions "
        "and objectives for a student. Return valid JSON matching the schema with keys: "
        "'roadmap_motivation' (string), 'phases' (list of {phase_title, description, learning_context}), "
        "'tasks' (list of {task_title, learning_objective, study_tips}). "
        "Never invent fake URLs, scores, or change hours."
    )

    user_prompt = json.dumps(
        {
            "career_title": career_title,
            "target_timeline_weeks": target_timeline_weeks,
            "weekly_learning_hours": weekly_learning_hours,
            "student_interests": student_interests[:10],
            "education_level": edu_str,
            "phases": [
                {"phase_title": p["phase_title"], "default_description": p.get("description", "")}
                for p in raw_phases
            ],
            "tasks": [
                {
                    "task_title": t["title"],
                    "skill": t.get("skill_name", ""),
                    "default_objective": t.get("learning_objective", ""),
                }
                for t in raw_tasks[:8]
            ],
        }
    )

    llm_raw, ai_metadata = _call_llm_with_retries(system_prompt, user_prompt)
    if llm_raw:
        try:
            validated = RoadmapPersonalisationResponse.model_validate(llm_raw)
            if validated.roadmap_motivation:
                fallback_motivation = validated.roadmap_motivation
            for p in validated.phases:
                if p.phase_title in phase_descriptions and p.description:
                    phase_descriptions[p.phase_title] = p.description
            for t in validated.tasks:
                if t.task_title in task_objectives and t.learning_objective:
                    task_objectives[t.task_title] = t.learning_objective
        except (ValidationError, KeyError, TypeError) as exc:
            logger.warning("AI output failed Pydantic validation: %s", type(exc).__name__)
            ai_metadata["fallback_used"] = True

    return fallback_motivation, phase_descriptions, task_objectives, ai_metadata
