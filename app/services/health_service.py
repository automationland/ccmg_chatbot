"""Health service — checks the status of all application dependencies."""
from functools import lru_cache

from pymongo import MongoClient
from pymongo.errors import ConnectionFailure, ServerSelectionTimeoutError

from app.config.settings import get_settings
from app.schemas.data import HealthResponse
from app.services.qdrant_service import QdrantManager
from app.core.logger import logger


class HealthService:
    """Checks the health of all external dependencies and returns a typed response."""

    def __init__(self):
        self.qdrant = QdrantManager()

    def check(self) -> HealthResponse:
        settings = get_settings()
        qdrant_status = self._check_qdrant()
        mongodb_status = self._check_mongodb(settings.mongodb_url)

        all_ok = all(s.startswith("connected") for s in [qdrant_status, mongodb_status])

        return HealthResponse(
            status="healthy" if all_ok else "degraded",
            version=settings.app_version,
            qdrant_status=qdrant_status,
            mongodb_status=mongodb_status,
        )

    def _check_qdrant(self) -> str:
        try:
            info = self.qdrant.get_collection_info()
            return f"connected ({info['points_count']} documents)"
        except Exception as e:
            logger.error(f"Qdrant health check failed: {e}")
            return "disconnected"

    def _check_mongodb(self, mongo_url: str | None) -> str:
        if not mongo_url:
            return "not configured"
        try:
            client = MongoClient(mongo_url, serverSelectionTimeoutMS=3000)
            client.admin.command("ping")
            client.close()
            return "connected"
        except (ConnectionFailure, ServerSelectionTimeoutError) as e:
            logger.error(f"MongoDB health check failed: {e}")
            return "disconnected"


@lru_cache(maxsize=1)
def get_health_service() -> HealthService:
    """Singleton HealthService — use as FastAPI dependency."""
    return HealthService()
