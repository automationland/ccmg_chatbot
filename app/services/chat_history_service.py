"""
Chat History Service — business logic layer for chat session management.
ID generation is delegated to MongoDB (ObjectId), not handled here.

Mirrors the ChatService pattern from examples/chatbot/src/services/chat_service.py.
"""
from typing import Dict, List, Optional

from app.core.logger import logger
from app.repositories.chat_history_repo import ChatHistoryRepository


class ChatHistoryService:
    """
    Business logic for chat sessions.
    MongoDB generates the session ID (ObjectId) on insert — this layer never creates IDs manually.
    """

    def __init__(self):
        self.repo = ChatHistoryRepository()

    def ensure_session(
        self,
        session_id: Optional[str],
        user_id: Optional[str] = None,
        title: str = "New Chat",
    ) -> Dict:
        """Return existing session if session_id is valid, otherwise create a new one."""
        if session_id:
            existing = self.repo.get_session(session_id)
            if existing:
                return existing
        return self.repo.create_session(title=title, user_id=user_id)

    def create_session(self, title: str = "New Chat", user_id: Optional[str] = None) -> Dict:
        return self.repo.create_session(title=title, user_id=user_id)

    def get_session(self, session_id: str) -> Optional[Dict]:
        return self.repo.get_session(session_id)

    def get_messages(self, session_id: str) -> List[Dict]:
        return self.repo.get_session_messages(session_id)

    def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        *,
        sources: Optional[List] = None,
        metadata: Optional[Dict] = None,
    ) -> None:
        self.repo.add_message(session_id, role, content, sources=sources, metadata=metadata)

    def delete_session(self, session_id: str) -> None:
        self.repo.delete_session(session_id)

    def get_all_sessions(self, user_id: Optional[str] = None) -> List[Dict]:
        """Get all sessions, optionally filtered by user_id."""
        return self.repo.get_all_sessions(user_id=user_id)

    def get_user_sessions(self, user_id: str) -> List[Dict]:
        """Get all sessions belonging to a specific user."""
        return self.repo.get_all_sessions(user_id=user_id)

    def cleanup_empty_sessions(self, exclude_session_id: Optional[str] = None) -> int:
        """Remove sessions with no messages."""
        sessions = self.get_all_sessions()
        to_delete = [
            s["id"] for s in sessions
            if not s.get("messages") and s["id"] != exclude_session_id
        ]
        for session_id in to_delete:
            logger.info(f"Removing empty chat session: {session_id}")
            self.delete_session(session_id)
        return len(to_delete)
