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
from app.services.qdrant_qa_service import QdrantQAService, get_qa_service
from app.services.search_service import SearchService, get_search_service
from app.services.land_price_service import LandPriceService
from app.repositories.chat_history_repo import ChatHistoryRepository
from app.repositories.qa_repository import QAMongoRepository
from app.repositories.land_price_repository import LandPriceRepository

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


@lru_cache()
def get_qdrant_qa_service() -> QdrantQAService:
    """Singleton QdrantQAService for QA pair operations."""
    return get_qa_service()

@lru_cache()
def get_qa_mongo_repository() -> "QAMongoRepository":
    """Singleton QAMongoRepository for MongoDB QA record operations."""
    from app.config.settings import get_settings
    s = get_settings()
    return QAMongoRepository(
        mongo_url=s.mongodb_url,
        database_name=s.mongodb_database,
        collection_name=s.mongodb_qa_collection,
        timeout_ms=s.mongodb_timeout_ms,
    )


@lru_cache()
def get_land_price_service() -> LandPriceService:
    """Singleton LandPriceService for land price lookups."""
    return LandPriceService()


@lru_cache()
def get_land_price_repository() -> LandPriceRepository:
    """Singleton LandPriceRepository for land price records."""
    from app.config.settings import get_settings
    s = get_settings()
    return LandPriceRepository(
        mongo_url=s.mongodb_url,
        database_name=s.mongodb_database,
        collection_name=s.mongodb_land_price_collection,
        timeout_ms=s.mongodb_timeout_ms,
    )