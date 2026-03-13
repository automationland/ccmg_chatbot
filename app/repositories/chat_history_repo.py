"""
Chat History Repository — MongoDB storage interface for chat sessions.
Adapted from examples/chatbot/src/repositories/chat_history_repo.py
"""
from typing import Dict, List, Optional

from app.config.settings import get_settings
from app.core.logger import logger
from app.repositories.mongodb_repository import MongoDBRepository


class ChatHistoryRepository:
    """
    Storage interface for chat sessions backed by MongoDB.
    Business logic lives in ChatHistoryService, not here.
    """

    def __init__(self):
        settings = get_settings()

        if not settings.mongodb_url:
            raise RuntimeError("MONGODB_URL is not configured in settings.")

        self._mongo = MongoDBRepository(
            settings.mongodb_url,
            settings.mongodb_database,
            settings.mongodb_chat_collection,
            settings.mongodb_timeout_ms,
        )
        logger.info("ChatHistoryRepository initialized with MongoDB.")

    def create_session(self, title: str = "New Chat", user_id: Optional[str] = None) -> Dict:
        return self._mongo.create_session(title=title, user_id=user_id)

    def get_session(self, session_id: str) -> Optional[Dict]:
        return self._mongo.get_session(session_id)

    def delete_session(self, session_id: str) -> None:
        self._mongo.delete_session(session_id)

    def get_all_sessions(self, user_id: Optional[str] = None) -> List[Dict]:
        return self._mongo.get_all_sessions(user_id=user_id)

    def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        *,
        sources: Optional[List] = None,
        metadata: Optional[Dict] = None,
    ) -> None:
        self._mongo.add_message(session_id, role, content, sources=sources, metadata=metadata)

    def get_session_messages(self, session_id: str) -> List[Dict]:
        return self._mongo.get_session_messages(session_id)
