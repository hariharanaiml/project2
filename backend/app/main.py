import asyncio
from contextlib import asynccontextmanager
import logging
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.v1 import api_router
from app.core import database as database_module
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.observability import (
    RequestBodyLimitMiddleware,
    SecurityAndCorrelationMiddleware,
    configure_structured_logging,
    error_logger,
    sanitize_request_path,
)
from app.core.rate_limit import GeneralRateLimitMiddleware
from app.schemas.health import HealthResponse
from app.services.seeder import seed_phase2_data

settings = get_settings()
configure_structured_logging()
startup_logger = logging.getLogger("careeros.startup")


def _run_startup_seed(session_factory, seed_fn) -> None:
    """Verify database connectivity, serialize multi-worker seeding, and seed catalog data.

    Raises the original exception on failure. Callers must not log connection
    strings or credentials; the lifespan converts failures to a safe message.
    """
    db = session_factory()
    try:
        db.execute(text("SELECT 1"))
        try:
            dialect_name = db.get_bind().dialect.name
        except Exception:
            dialect_name = ""
        if dialect_name == "postgresql":
            # Workers start at the same time; serialize the idempotent catalog seed
            # so concurrent upserts cannot race on unique slugs/keys.
            db.execute(text("SELECT pg_advisory_xact_lock(7100000002)"))
        seed_fn(db)
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        try:
            db.close()
        except Exception:
            pass


def _engine_should_be_disposed(engine) -> bool:
    """Skip disposal of in-memory SQLite engines shared by test sessions."""
    dialect = getattr(getattr(engine, "dialect", None), "name", "")
    if dialect == "sqlite":
        url = getattr(engine, "url", None)
        database = getattr(url, "database", None)
        if database in (None, "", ":memory:"):
            return False
    return True


async def _dispose_engine_safely() -> None:
    """Dispose the application engine once per shutdown; safe when partially initialized."""
    engine = getattr(database_module, "engine", None)
    if engine is None or not hasattr(engine, "dispose"):
        return
    if not _engine_should_be_disposed(engine):
        return
    try:
        await asyncio.to_thread(engine.dispose)
    except Exception as exc:
        startup_logger.warning(
            "Database engine disposal failed err=%s", type(exc).__name__
        )


@asynccontextmanager
async def lifespan(_: FastAPI):
    current_settings = get_settings()
    current_settings.validate_startup_configuration()
    try:
        await asyncio.to_thread(_run_startup_seed, SessionLocal, seed_phase2_data)
    except Exception as exc:
        startup_logger.error(
            "Application startup failed: required database dependency unavailable err=%s",
            type(exc).__name__,
        )
        await _dispose_engine_safely()
        raise RuntimeError(
            "Application startup failed: required database dependency is unavailable."
        ) from None
    try:
        yield
    finally:
        await _dispose_engine_safely()


app = FastAPI(
    title=settings.app_name,
    version="0.3.0",
    description="Adaptive Career Intelligence & Employability Platform",
    debug=settings.debug,
    lifespan=lifespan,
)

app.add_middleware(SecurityAndCorrelationMiddleware)
app.add_middleware(RequestBodyLimitMiddleware)
app.add_middleware(GeneralRateLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
)

app.include_router(api_router, prefix=settings.api_v1_prefix)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Log unexpected failures safely without exception text, secrets, or raw paths."""
    request_id = getattr(request.state, "request_id", None) or str(uuid4())
    error_logger.error(
        "request_id=%s method=%s path=%s error_type=%s status=500",
        request_id,
        request.method,
        sanitize_request_path(request.url.path),
        type(exc).__name__,
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error"},
        headers={
            "X-Request-ID": request_id,
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "strict-origin-when-cross-origin",
        },
    )


@app.get("/health", response_model=HealthResponse, tags=["health"])
def root_health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        environment=settings.environment,
    )
