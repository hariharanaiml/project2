from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SimulatedSkillInput(BaseModel):
    skill_id: UUID | None = None
    skill_slug: str | None = None
    target_proficiency: float = Field(ge=1.0, le=5.0)
    simulated_evidence_source: str = Field(
        default="assessment",
        pattern="^(assessment|project)$",
    )

    @model_validator(mode="after")
    def require_identifier(self) -> "SimulatedSkillInput":
        if self.skill_id is None and not self.skill_slug:
            raise ValueError("Each simulated skill adjustment requires skill_id or skill_slug")
        return self


class ReadinessSimulationRequest(BaseModel):
    career_role_id: UUID
    scenario_title: str = Field(default="What-If Readiness Scenario", min_length=2, max_length=160)
    skill_adjustments: list[SimulatedSkillInput] = Field(default_factory=list, max_length=30)
    simulated_project_template_ids: list[UUID] = Field(default_factory=list, max_length=10)
    save_scenario: bool = False


class SimulatedSkillDelta(BaseModel):
    skill_id: UUID
    skill_slug: str
    skill_name: str
    importance_weight: float
    required_proficiency: int
    current_proficiency: float | None = None
    simulated_proficiency: float | None = None
    proficiency_delta: float
    readiness_contribution_pct: float
    evidence_before: str
    evidence_after: str
    confidence_before: float
    confidence_after: float
    status_before: str
    status_after: str


class ReadinessSimulationResponse(BaseModel):
    scenario_id: UUID | None = None
    scenario_title: str
    career_role_id: UUID
    career_title: str
    disclaimer: str
    mutates_real_evidence: bool = False

    current_readiness_pct: float
    projected_readiness_pct: float
    readiness_delta_pct: float

    current_gap_score: float
    projected_gap_score: float

    current_evidence_coverage_pct: float
    projected_evidence_coverage_pct: float

    current_match_score: float
    projected_match_score: float

    skill_changes: list[SimulatedSkillDelta] = Field(default_factory=list)
    remaining_gaps: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    calculation_explanation: str


class ScenarioCompareRequest(BaseModel):
    career_role_id: UUID
    scenarios: list[ReadinessSimulationRequest] = Field(min_length=2, max_length=4)


class ScenarioCompareResponse(BaseModel):
    career_role_id: UUID
    career_title: str
    disclaimer: str
    results: list[ReadinessSimulationResponse] = Field(default_factory=list)


class SavedSimulationScenarioPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    career_role_id: UUID
    title: str
    baseline_readiness_pct: float
    projected_readiness_pct: float
    assumptions: dict = Field(default_factory=dict)
    result_payload: dict = Field(default_factory=dict)
    created_at: datetime
