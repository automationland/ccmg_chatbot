"""
Chat History Repository — MongoDB storage interface for chat sessions.
Adapted from examples/chatbot/src/repositories/chat_history_repo.py
"""
from typing import Dict, List, Optional

from app.config.settings import get_settings
from app.core.logger import logger
from app.repositories.mongodb_repository import MongoDBRepository


class InMemoryHistoryRepository:
    """In-memory fallback when MongoDB is unreachable."""

    def __init__(self):
        self._sessions: Dict[str, Dict] = {}

    def create_session(self, title: str = "New Chat", user_id: Optional[str] = None) -> Dict:
        import uuid
        from datetime import datetime, timezone
        sid = str(uuid.uuid4())[:24].rjust(24, "0")
        doc = {
            "id": sid,
            "_id": sid,
            "title": title,
            "user_id": user_id,
            "messages": [],
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
        }
        self._sessions[sid] = doc
        return doc

    def get_session(self, session_id: str) -> Optional[Dict]:
        return self._sessions.get(session_id)

    def delete_session(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)

    def get_all_sessions(self, user_id: Optional[str] = None) -> List[Dict]:
        return list(self._sessions.values())

    def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        *,
        sources: Optional[List] = None,
        metadata: Optional[Dict] = None,
    ) -> None:
        sess = self._sessions.get(session_id)
        if sess is not None:
            sess["messages"].append({
                "role": role,
                "content": content,
                "sources": sources or [],
                "metadata": metadata or {},
            })

    def get_session_messages(self, session_id: str) -> List[Dict]:
        sess = self._sessions.get(session_id)
        return sess.get("messages", []) if sess else []


class ChatHistoryRepository:
    """
    Storage interface for chat sessions backed by MongoDB with in-memory fallback.
    Business logic lives in ChatHistoryService, not here.
    """

    def __init__(self):
        settings = get_settings()

        if not settings.mongodb_url:
            logger.warning("MONGODB_URL is not configured in settings. Using InMemoryHistoryRepository.")
            self._mongo = InMemoryHistoryRepository()
            return

        try:
            self._mongo = MongoDBRepository(
                settings.mongodb_url,
                settings.mongodb_database,
                settings.mongodb_chat_collection,
                settings.mongodb_timeout_ms,
            )
            logger.info("ChatHistoryRepository initialized with MongoDB.")
        except Exception as exc:
            logger.warning(f"Failed to connect to MongoDB ({exc}). Falling back to InMemoryHistoryRepository.")
            self._mongo = InMemoryHistoryRepository()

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
