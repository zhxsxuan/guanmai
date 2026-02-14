"""API router that aggregates all sub-routers."""

from fastapi import APIRouter

from app.api.auth import router as auth_router
from app.api.merchant import router as merchant_router
from app.api.tasks import router as tasks_router
from app.api.sku_router import router as sku_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth_router)
api_router.include_router(merchant_router)
api_router.include_router(tasks_router)
api_router.include_router(sku_router)
