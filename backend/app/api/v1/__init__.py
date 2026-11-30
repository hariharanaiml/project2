from fastapi import APIRouter

from app.api.v1 import (
    assessments,
    auth,
    careers,
    health,
    intelligence,
    roadmaps,
    skills,
    students,
)

api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(students.router, prefix="/students", tags=["students"])
api_router.include_router(intelligence.router, prefix="/students", tags=["career-intelligence"])
api_router.include_router(careers.router, prefix="/careers", tags=["careers"])
api_router.include_router(skills.router, prefix="/skills", tags=["skills"])
api_router.include_router(assessments.router, prefix="/assessments", tags=["assessments"])
api_router.include_router(roadmaps.router, prefix="/roadmaps", tags=["roadmaps"])
api_router.include_router(roadmaps.tasks_router, prefix="/roadmap-items", tags=["roadmap-tasks"])
