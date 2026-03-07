"""Repositories — data access layer (MongoDB / JSON fallback)."""
from app.repositories.mongodb_repository import MongoDBRepository, MONGODB_AVAILABLE, generate_session_id
from app.repositories.chat_history_repo import ChatHistoryRepository

__all__ = [
    "MongoDBRepository",
    "MONGODB_AVAILABLE",
    "generate_session_id",
    "ChatHistoryRepository",
]
