"""Health service — checks the status of all application dependencies."""
from functools import lru_cache

from app.config.settings import get_settings
from app.schemas.data import HealthResponse
from app.services.qdrant_service import QdrantManager
from app.core.logger import logger


class HealthService:
    """Checks the health of all external dependencies and returns a typed response."""


    def __init__(self):
        self.qdrant = QdrantManager()

    def check(self) -> HealthResponse:
        """
        Run health checks for all dependencies.

        Returns:
            HealthResponse with overall status and per-dependency statuses.
        """
        settings = get_settings()
        qdrant_status = self._check_qdrant()

        return HealthResponse(
            status="healthy",
            version=settings.app_version,
            qdrant_status=qdrant_status,
        )

    def _check_qdrant(self) -> str:
        """Attempt to connect and retrieve collection info from Qdrant."""
        try:
            info = self.qdrant.get_collection_info()
            return f"connected ({info['points_count']} documents)"
        except Exception as e:
            logger.error(f"Qdrant health check failed: {e}")
            return "disconnected"


@lru_cache(maxsize=1)
def get_health_service() -> HealthService:
    """Singleton HealthService — use as FastAPI dependency."""
    return HealthService()
