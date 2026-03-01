"""API router that aggregates all sub-routers."""

from fastapi import APIRouter

from app.api import auth, merchant, product_router, prompts, sku_router, tasks, test_agent, webhook, admin

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(merchant.router)
api_router.include_router(prompts.router)
api_router.include_router(sku_router.router)
api_router.include_router(tasks.router)
api_router.include_router(product_router.router)
api_router.include_router(webhook.router)
api_router.include_router(test_agent.router)
api_router.include_router(admin.router)
