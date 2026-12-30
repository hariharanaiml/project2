from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.schemas.simulator import (
    ReadinessSimulationRequest,
    ReadinessSimulationResponse,
    SavedSimulationScenarioPublic,
    ScenarioCompareRequest,
    ScenarioCompareResponse,
)
from app.services.readiness_simulator import (
    compare_readiness_scenarios,
    delete_saved_scenario,
    list_saved_scenarios,
    run_readiness_simulation,
)

router = APIRouter()


@router.post("/readiness", response_model=ReadinessSimulationResponse)
def simulate_readiness(
    payload: ReadinessSimulationRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ReadinessSimulationResponse:
    """Run a deterministic what-if readiness simulation without modifying actual user skills."""
    return run_readiness_simulation(db, user_id=current_user.id, payload=payload)


@router.post("/compare", response_model=ScenarioCompareResponse)
def compare_scenarios(
    payload: ScenarioCompareRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ScenarioCompareResponse:
    """Compare up to four alternative learning scenarios against the student's current baseline."""
    return compare_readiness_scenarios(db, user_id=current_user.id, payload=payload)


@router.get("/scenarios", response_model=list[SavedSimulationScenarioPublic])
def get_my_scenarios(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[SavedSimulationScenarioPublic]:
    """List saved read-only simulation scenarios for the authenticated student."""
    return list_saved_scenarios(db, user_id=current_user.id, limit=limit, offset=offset)


@router.delete("/scenarios/{scenario_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_saved_scenario(
    scenario_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """Delete an owned saved simulation scenario."""
    delete_saved_scenario(db, scenario_id=scenario_id, user_id=current_user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
