from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ExampleProjectSchema(BaseModel):
    title: str
    description: str
    skills: list[str] = Field(default_factory=list)


class SkillPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    slug: str
    name: str
    category: str
    description: str


class RoleSkillPublic(BaseModel):
    skill_id: UUID
    skill_slug: str
    skill_name: str
    skill_category: str
    required_proficiency: int
    required_proficiency_label: str
    importance_weight: float
    importance_label: str


class CareerRoleSummary(BaseModel):
    id: UUID
    slug: str
    title: str
    category: str
    description: str
    typical_tools: list[str]
    top_skills: list[RoleSkillPublic]
    has_assessment: bool


class CareerRoleDetail(BaseModel):
    id: UUID
    slug: str
    title: str
    category: str
    description: str
    responsibilities: list[str]
    recommended_beginner_knowledge: list[str]
    typical_tools: list[str]
    example_projects: list[ExampleProjectSchema]
    required_skills: list[RoleSkillPublic]
    assessment_id: UUID | None = None
    question_count: int = 0
