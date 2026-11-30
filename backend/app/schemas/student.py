from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class StudentProfilePublic(BaseModel):
    id: UUID
    user_id: UUID
    full_name: str | None = None
    education_level: str | None = None
    degree: str | None = None
    specialization: str | None = None
    institution: str | None = None
    graduation_year: int | None = None
    current_year_of_study: int | None = None
    interests: list[str] = Field(default_factory=list)
    self_reported_skills: list[str] = Field(default_factory=list)
    preferred_career: str | None = None
    weekly_learning_hours: int | None = None
    target_timeline: str | None = None
    onboarding_completed: bool = False
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class StudentProfileUpdate(BaseModel):
    full_name: str | None = Field(default=None, max_length=255)
    education_level: str | None = Field(default=None, max_length=100)
    degree: str | None = Field(default=None, max_length=150)
    specialization: str | None = Field(default=None, max_length=150)
    institution: str | None = Field(default=None, max_length=255)
    graduation_year: int | None = Field(default=None, ge=1970, le=2040)
    current_year_of_study: int | None = Field(default=None, ge=1, le=8)
    interests: list[str] | None = None
    self_reported_skills: list[str] | None = None
    preferred_career: str | None = Field(default=None, max_length=150)
    weekly_learning_hours: int | None = Field(default=None, ge=1, le=80)
    target_timeline: str | None = Field(default=None, max_length=100)


class OnboardingCompleteRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=255)
    education_level: str = Field(..., min_length=1, max_length=100)
    degree: str = Field(..., min_length=1, max_length=150)
    specialization: str | None = Field(default=None, max_length=150)
    institution: str = Field(..., min_length=1, max_length=255)
    graduation_year: int = Field(..., ge=1970, le=2040)
    current_year_of_study: int = Field(..., ge=1, le=8)
    interests: list[str] = Field(..., min_length=1)
    self_reported_skills: list[str] = Field(default_factory=list)
    preferred_career: str = Field(..., min_length=1, max_length=150)
    weekly_learning_hours: int = Field(..., ge=1, le=80)
    target_timeline: str = Field(..., min_length=1, max_length=100)


class OnboardingStatusResponse(BaseModel):
    onboarding_completed: bool
    has_profile: bool
