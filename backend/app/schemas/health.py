from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str
    service: str
    environment: str


class ReadinessResponse(HealthResponse):
    database: str = Field(description="connected or unavailable")
