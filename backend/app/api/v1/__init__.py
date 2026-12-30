from fastapi import APIRouter

from app.api.v1 import (
    assessments,
    auth,
    careers,
    github,
    health,
    intelligence,
    interviews,
    portfolios,
    projects,
    roadmaps,
    simulator,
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
api_router.include_router(projects.router, prefix="/projects", tags=["projects"])
api_router.include_router(projects.milestones_router, prefix="/project-milestones", tags=["project-milestones"])
api_router.include_router(github.router, prefix="/github", tags=["github"])
api_router.include_router(simulator.router, prefix="/simulator", tags=["simulator"])
api_router.include_router(interviews.router, prefix="/interviews", tags=["interviews"])
api_router.include_router(portfolios.router, prefix="/portfolio", tags=["portfolio"])
api_router.include_router(portfolios.public_router, prefix="/public/portfolios", tags=["public-portfolio"])
