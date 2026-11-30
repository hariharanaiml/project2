from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.career import Skill
from app.models.user import User
from app.schemas.career import SkillPublic

router = APIRouter()


@router.get("", response_model=list[SkillPublic])
def list_skills(
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[SkillPublic]:
    """List all canonical technical skills in the catalogue."""
    skills = list(db.scalars(select(Skill).order_by(Skill.category, Skill.name)).all())
    return [SkillPublic.model_validate(s) for s in skills]
