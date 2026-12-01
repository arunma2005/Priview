"""API v1 router registry."""

from fastapi import APIRouter

from app.api.v1.analysis import router as analysis_router
from app.api.v1.documents import router as documents_router
from app.api.v1.health import router as health_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(documents_router)
api_router.include_router(analysis_router)
