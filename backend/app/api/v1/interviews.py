from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.schemas.interview import (
    MockInterviewCreateRequest,
    MockInterviewSessionDetail,
    MockInterviewSessionSummary,
    MockInterviewSubmitRequest,
)
from app.services.interview_engine import (
    _get_owned_session,
    _to_session_detail,
    create_mock_interview_session,
    list_mock_interview_sessions,
    submit_and_evaluate_mock_interview,
)

router = APIRouter()


@router.post("/sessions", response_model=MockInterviewSessionDetail, status_code=status.HTTP_201_CREATED)
def start_mock_interview(
    payload: MockInterviewCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    idempotency_header: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> MockInterviewSessionDetail:
    """Create a role-, skill-gap-, and project-grounded adaptive mock interview session."""
    return create_mock_interview_session(
        db,
        user_id=current_user.id,
        payload=payload,
        idempotency_key=idempotency_header,
    )


@router.get("/sessions", response_model=list[MockInterviewSessionSummary])
def get_my_interview_sessions(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[MockInterviewSessionSummary]:
    """List paginated mock interview sessions for the authenticated student."""
    return list_mock_interview_sessions(
        db,
        user_id=current_user.id,
        limit=limit,
        offset=offset,
    )


@router.get("/sessions/{session_id}", response_model=MockInterviewSessionDetail)
def get_mock_interview_detail(
    session_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> MockInterviewSessionDetail:
    """Retrieve a mock interview session (hides grading key points before evaluation)."""
    session = _get_owned_session(db, session_id=session_id, user_id=current_user.id)
    return _to_session_detail(session)


@router.post("/sessions/{session_id}/submit", response_model=MockInterviewSessionDetail)
def submit_mock_interview(
    session_id: UUID,
    payload: MockInterviewSubmitRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> MockInterviewSessionDetail:
    """Submit answers once and evaluate against the structured 6-dimension rubric."""
    return submit_and_evaluate_mock_interview(
        db,
        session_id=session_id,
        user_id=current_user.id,
        payload=payload,
    )
