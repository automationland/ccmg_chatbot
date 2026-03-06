"""Centralized FastAPI dependency injection factories.

Usage in routers:
    from fastapi import Depends
    from app.dependencies import get_rag_service

    @router.post("/")
    async def endpoint(svc: RAGService = Depends(get_rag_service)):
        ...
"""
from functools import lru_cache

from app.services.rag_service import RAGService
from app.services.health_service import HealthService
from app.services.law_ingest_service import LawIngestionService


@lru_cache(maxsize=1)
def get_rag_service() -> RAGService:
    """Singleton RAGService — handles both chat() and search()."""
    return RAGService()


@lru_cache(maxsize=1)
def get_health_service() -> HealthService:
    """Singleton HealthService."""
    return HealthService()


def get_law_ingest_service() -> LawIngestionService:
    """New LawIngestionService per request (stateless pipeline)."""
    return LawIngestionService()

