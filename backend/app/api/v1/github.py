from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.schemas.github import (
    GitHubAnalyzeRequest,
    GitHubAuthorizeResponse,
    GitHubCallbackRequest,
    GitHubConnectionPublic,
    GitHubRepoListResponse,
    ProjectAnalysisPublic,
)
from app.services.github_intelligence import (
    analyze_github_repository,
    build_github_authorize_url,
    complete_github_oauth_callback,
    disconnect_github_connection,
    get_active_github_connection,
    get_owned_analysis,
    list_accessible_repositories,
    list_github_analyses,
)

router = APIRouter()


@router.get("/oauth/authorize", response_model=GitHubAuthorizeResponse)
def get_github_oauth_authorize(
    current_user: Annotated[User, Depends(get_current_user)],
    include_private_repos: bool = Query(default=False),
) -> GitHubAuthorizeResponse:
    """Initiate least-privilege GitHub OAuth flow with explicit optional private-repo access."""
    return build_github_authorize_url(
        user_id=current_user.id,
        include_private_repos=include_private_repos,
    )


@router.post("/oauth/callback", response_model=GitHubConnectionPublic)
def post_github_oauth_callback(
    payload: GitHubCallbackRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> GitHubConnectionPublic:
    """Exchange OAuth code for encrypted read-only GitHub token bound to the current user."""
    return complete_github_oauth_callback(
        db,
        user_id=current_user.id,
        code=payload.code,
        state=payload.state,
    )


@router.get("/connection", response_model=GitHubConnectionPublic)
def get_my_github_connection(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> GitHubConnectionPublic:
    """Return active GitHub connection metadata without exposing credentials."""
    conn = get_active_github_connection(db, current_user.id)
    if conn is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active GitHub connection found",
        )
    return GitHubConnectionPublic.model_validate(conn)


@router.delete("/connection", response_model=dict)
def delete_my_github_connection(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    """Disconnect GitHub and wipe stored encrypted access tokens."""
    revoked = disconnect_github_connection(db, current_user.id)
    return {
        "disconnected": revoked is not None,
        "revoked_at": revoked.revoked_at.isoformat() if revoked and revoked.revoked_at else None,
    }


@router.get("/repositories", response_model=GitHubRepoListResponse)
def get_my_github_repositories(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    page: int = Query(default=1, ge=1, le=50),
    per_page: int = Query(default=20, ge=1, le=50),
) -> GitHubRepoListResponse:
    """List repositories accessible under the student's read-only GitHub authorization."""
    return list_accessible_repositories(
        db,
        user_id=current_user.id,
        page=page,
        per_page=per_page,
    )


@router.post("/analyze", response_model=ProjectAnalysisPublic, status_code=status.HTTP_201_CREATED)
def post_analyze_repository(
    payload: GitHubAnalyzeRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ProjectAnalysisPublic:
    """Analyze an accessible GitHub repository read-only and emit candidate skill evidence."""
    return analyze_github_repository(
        db,
        user_id=current_user.id,
        payload=payload,
    )


@router.get("/analyses", response_model=list[ProjectAnalysisPublic])
def get_my_analyses(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[ProjectAnalysisPublic]:
    """List paginated repository analysis history for the authenticated student."""
    return list_github_analyses(
        db,
        user_id=current_user.id,
        limit=limit,
        offset=offset,
    )


@router.get("/analyses/{analysis_id}", response_model=ProjectAnalysisPublic)
def get_analysis_detail(
    analysis_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ProjectAnalysisPublic:
    """Retrieve a single repository analysis owned by the authenticated student."""
    return get_owned_analysis(
        db,
        analysis_id=analysis_id,
        user_id=current_user.id,
    )
