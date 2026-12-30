from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, model_validator


class UserPublic(BaseModel):
    id: UUID
    email: EmailStr
    full_name: str | None = None
    is_active: bool = True
    is_verified: bool = False
    onboarding_completed: bool = False
    created_at: datetime

    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserPublic | None = None


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    password_confirm: str | None = Field(default=None, max_length=128)
    confirm_password: str | None = Field(default=None, max_length=128)
    full_name: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def verify_password_match(self) -> "RegisterRequest":
        confirm = self.password_confirm or self.confirm_password
        if confirm is not None and confirm != self.password:
            raise ValueError("Passwords do not match")
        return self


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)


class LogoutResponse(BaseModel):
    message: str = "Successfully logged out"
