import asyncio
import math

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
    """Liveness probe: the process is alive and serving HTTP; no dependency checks."""
    settings = get_settings()
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        environment=settings.environment,
    )


def _bounded_timeout() -> float:
    try:
        value = float(get_settings().health_check_timeout_seconds)
    except (TypeError, ValueError):
        return 3.0
    if not math.isfinite(value) or value <= 0:
        return 3.0
    return min(value, 30.0)


@router.get("/health/ready", response_model=ReadinessResponse)
async def readiness(db: Session = Depends(get_db)) -> JSONResponse:
    """Readiness probe: essential database dependency must respond within a bound."""
    settings = get_settings()
    payload = ReadinessResponse(
        status="ok",
        service=settings.app_name,
        environment=settings.environment,
        database="connected",
    )
    try:
        await asyncio.wait_for(
            asyncio.to_thread(db.execute, text("SELECT 1")),
            timeout=_bounded_timeout(),
        )
    except Exception:
        payload.status = "degraded"
        payload.database = "unavailable"
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload.model_dump(),
        )
    return JSONResponse(status_code=status.HTTP_200_OK, content=payload.model_dump())
