"""API routes for health check and status."""
from fastapi import APIRouter
from app.models.data_models import HealthResponse
from app.services.qdrant_service import QdrantManager
from app.config.settings import get_settings
from app.core.logger import logger

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    """
    Health check endpoint.

    Returns:
        Health status of the service and dependencies
    """
    settings = get_settings()

    # Check Qdrant connection
    try:
        qdrant = QdrantManager()
        info = qdrant.get_collection_info()
        qdrant_status = f"connected ({info['points_count']} documents)"
    except Exception as e:
        logger.error(f"Qdrant connection error: {e}")
        qdrant_status = "disconnected"

    return HealthResponse(
        status="healthy",
        version=settings.app_version,
        qdrant_status=qdrant_status
    )


@router.get("/")
async def root():
    """Root endpoint."""
    return {
        "message": "RAG Chatbot API",
        "docs": "/docs",
        "health": "/health"
    }
