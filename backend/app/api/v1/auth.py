from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import get_current_user, bearer_scheme
from app.core.rate_limit import enforce_rate_limit, resolve_client_ip
from app.core.security import create_access_token, decode_access_token, get_dummy_password_hash, hash_password, verify_password
from app.core.token_revocation import TokenRevocationError, revoke_token
from app.models.student_profile import StudentProfile
from app.models.user import User
from app.schemas.auth import LoginRequest, LogoutResponse, RegisterRequest, TokenResponse, UserPublic

router = APIRouter()


def build_user_public(user: User) -> UserPublic:
    onboarding_completed = False
    if user.student_profile and user.student_profile.onboarding_completed:
        onboarding_completed = True

    return UserPublic(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        is_active=user.is_active,
        is_verified=user.is_verified,
        onboarding_completed=onboarding_completed,
        created_at=user.created_at,
    )


@router.post("/register", response_model=UserPublic, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)) -> UserPublic:
    settings = get_settings()
    client_ip = resolve_client_ip(request)
    enforce_rate_limit("auth", subject_key=client_ip, limit=settings.rate_limit_auth_requests)

    existing = db.scalar(select(User).where(User.email == payload.email.lower()))
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    user = User(
        email=payload.email.lower(),
        hashed_password=hash_password(payload.password),
        full_name=payload.full_name,
        is_active=True,
        is_verified=False,
    )
    db.add(user)
    db.flush()

    # Pre-create student profile placeholder associated with the user
    profile = StudentProfile(
        user_id=user.id,
        full_name=payload.full_name,
        onboarding_completed=False,
    )
    db.add(profile)
    db.commit()
    db.refresh(user)

    return build_user_public(user)


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)) -> TokenResponse:
    settings = get_settings()
    client_ip = resolve_client_ip(request)
    enforce_rate_limit("auth", subject_key=client_ip, limit=settings.rate_limit_auth_requests)

    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if user is None:
        # Keep password hashing work constant for unknown accounts.
        verify_password(payload.password, get_dummy_password_hash())
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    if not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is inactive")

    token = create_access_token(subject=user.id)
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        user=build_user_public(user),
    )


@router.get("/me", response_model=UserPublic)
def me(current_user: Annotated[User, Depends(get_current_user)]) -> UserPublic:
    return build_user_public(current_user)


@router.post("/logout", response_model=LogoutResponse)
def logout(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Session = Depends(get_db),
) -> LogoutResponse:
    """Revoke the current bearer token until its natural expiry."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        return LogoutResponse(
            message="Logged out successfully. Client must discard access token."
        )

    try:
        payload = decode_access_token(credentials.credentials)
        subject = payload.get("sub")
        if not subject:
            raise ValueError("missing subject")
        user_id = UUID(subject)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token") from exc

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")

    jti = payload.get("jti")
    exp = payload.get("exp")
    try:
        revoke_token(db, jti=jti, expires_at=exp, user_id=user.id)
    except TokenRevocationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Token revocation is temporarily unavailable.",
        ) from exc

    return LogoutResponse(
        message="Logged out successfully. Access token has been revoked."
    )
