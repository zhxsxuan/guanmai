"""Top-level API router aggregating all sub-routers."""

from fastapi import APIRouter

from app.api.tasks import router as tasks_router

api_router = APIRouter()
api_router.include_router(tasks_router, prefix="/tasks", tags=["tasks"])
