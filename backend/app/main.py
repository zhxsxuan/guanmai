"""FastAPI application entry point."""

import logging
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.router import api_router
from app.api.product_router import router as product_router
from app.api.webhook import router as webhook_router
from app.api.order_sync_router import router as order_sync_router
from app.config import settings
from app.services.yjy_client import yjy_manager

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    docs_url="/docs",
    redoc_url="/redoc",
)

# Configure logging to stdout
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
@app.on_event("startup")
async def startup_event():
    """Start background services."""
    await yjy_manager.start_all()

@app.on_event("shutdown")
async def shutdown_event():
    """Stop background services."""
    await yjy_manager.stop_all()

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register routes
app.include_router(api_router)
app.include_router(webhook_router, prefix="/api/v1")
app.include_router(product_router, prefix="/api/v1")
app.include_router(order_sync_router, prefix="/api/v1")

# Test agent router — only in debug mode
if settings.debug:
    from app.api.test_agent import router as test_agent_router

    app.include_router(test_agent_router, prefix="/api/v1")

# Optional temporal router
try:
    from app.api.temporal import router as temporal_router

    app.include_router(temporal_router, prefix="/api/v1")
except ImportError:
    pass

# Static files (for serving uploaded images, test images, etc.)
_static_dir = os.path.join(os.path.dirname(__file__), "..", "static")
os.makedirs(_static_dir, exist_ok=True)
app.mount("/static", StaticFiles(directory=_static_dir), name="static")


@app.get("/health")
async def health_check() -> dict[str, str]:
    """Health check endpoint."""
    return {"status": "ok", "version": settings.app_version}

