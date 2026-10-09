"""Application lifecycle management — startup and shutdown events."""
import time
from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.config.settings import get_settings
from app.core.logger import logger


def _prewarm():
    """Eagerly initialize heavy singletons so the first request is fast."""
    t0 = time.perf_counter()

    from app.services.search_service import get_search_service
    svc = get_search_service()
    svc.qdrant.embedding_service.model          # triggers model load
    dt_embed = time.perf_counter() - t0
    logger.info(f"[prewarm] embedding model ready ({dt_embed:.1f}s)")

    # Models used by the chat `retrieve` node (BM25 + ColBERT + Qdrant client) — ~12s cold start otherwise
    from app.agents.helpers.models import _get_hybrid_search_resources, check_dense_index_consistency
    try:
        _get_hybrid_search_resources()
        logger.info(f"[prewarm] hybrid search resources ready ({time.perf_counter() - t0:.1f}s)")
        try:
            check_dense_index_consistency()
        except Exception as exc:
            logger.warning(f"[prewarm] dense consistency check skipped: {exc}")
    except RuntimeError as exc:
        # Không chặn startup: retrieve sẽ thử khởi tạo lại ở request đầu tiên
        logger.warning(f"[prewarm] hybrid search resources failed, will retry lazily: {exc}")

    from app.agents.legal_agent import get_legal_agent
    get_legal_agent()
    dt_total = time.perf_counter() - t0
    logger.info(f"[prewarm] LegalAgent + graph ready ({dt_total:.1f}s)")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application startup and shutdown using FastAPI lifespan."""
    settings = get_settings()
    logger.info(f"Starting {settings.app_name} v{settings.app_version}")
    logger.info(f"Debug mode: {settings.debug}")
    logger.info(f"Qdrant URL: {settings.qdrant_url}")

    _prewarm()

    yield
    logger.info("Shutting down application")
