from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import api_router
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.schemas.health import HealthResponse
from app.services.seeder import seed_phase2_data

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        db = SessionLocal()
        try:
            seed_phase2_data(db)
        finally:
            db.close()
    except Exception:
        # Allow app startup in unit-test or pre-migration environments
        pass
    yield


app = FastAPI(
    title=settings.app_name,
    version="0.2.0",
    description="Adaptive Career Intelligence & Employability Platform",
    debug=settings.debug,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix=settings.api_v1_prefix)


@app.get("/health", response_model=HealthResponse, tags=["health"])
def root_health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        environment=settings.environment,
    )
