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
from app.services.chat_history_service import ChatHistoryService
from app.services.qdrant_service import QdrantManager
from app.services.search_service import SearchService, get_search_service
from app.repositories.chat_history_repo import ChatHistoryRepository
from app.utils.text_processor import TextProcessor
from app.config.settings import get_settings


@lru_cache()
def get_rag_service() -> RAGService:
    """Singleton RAGService — handles both chat() and search()."""
    return RAGService()


@lru_cache()
def get_health_service() -> HealthService:
    """Singleton HealthService."""
    return HealthService()


@lru_cache()
def get_chat_history_service() -> ChatHistoryService:
    """Singleton ChatHistoryService (business logic layer)."""
    return ChatHistoryService()


@lru_cache()
def get_chat_history_repo() -> ChatHistoryRepository:
    """Singleton ChatHistoryRepository (storage layer) — use when only storage access is needed."""
    return ChatHistoryRepository()


@lru_cache()
def get_search_service_dependency() -> SearchService:
    """Singleton SearchService for FastAPI dependency injection."""
    return get_search_service()


def get_law_ingest_service() -> LawIngestionService:
    """New LawIngestionService per request (stateless pipeline)."""
    return LawIngestionService()


@lru_cache()
def get_qdrant() -> QdrantManager:
    """Singleton QdrantManager."""
    return QdrantManager()


def get_text_processor() -> TextProcessor:
    """TextProcessor with dynamic settings."""
    settings = get_settings()
    return TextProcessor(
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
    )
