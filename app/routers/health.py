"""API routes for health check and status."""
from fastapi import APIRouter, Depends

from app.schemas.data import HealthResponse
from app.services.health_service import HealthService
from app.dependencies import get_health_service

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health_check(svc: HealthService = Depends(get_health_service)) -> HealthResponse:
    """Health check endpoint — verifies service and dependency status."""
    return svc.check()


@router.get("/")
async def root():
    """Root endpoint."""
    return {"message": "RAG Chatbot API", "docs": "/docs", "health": "/health"}
