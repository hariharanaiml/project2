from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.security import create_access_token, hash_password, verify_password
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
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> UserPublic:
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
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if user is None or not verify_password(payload.password, user.hashed_password):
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
def logout() -> LogoutResponse:
    """Stateless JWT logout.
    
    JWT tokens are cryptographically self-contained and signed. Server-side token
    blacklisting/revocation can be added in a future phase with Redis or a token blocklist table.
    The client must discard the token upon logout.
    """
    return LogoutResponse(
        message="Logged out successfully. Client must discard access token."
    )
