from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.schemas.health import HealthResponse, ReadinessResponse

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        environment=settings.environment,
    )


@router.get("/health/ready", response_model=ReadinessResponse)
def readiness(db: Session = Depends(get_db)) -> JSONResponse:
    settings = get_settings()
    payload = ReadinessResponse(
        status="ok",
        service=settings.app_name,
        environment=settings.environment,
        database="connected",
    )
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        payload.status = "degraded"
        payload.database = "unavailable"
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload.model_dump(),
        )
    return JSONResponse(status_code=status.HTTP_200_OK, content=payload.model_dump())
