"""
Chat History Service — business logic layer for chat session management.
Delegates all storage to ChatHistoryRepository (MongoDB).

Mirrors the ChatService pattern from examples/chatbot/src/services/chat_service.py.
"""
from typing import Dict, List, Optional

from app.core.logger import logger
from app.repositories.chat_history_repo import ChatHistoryRepository
from app.repositories.mongodb_repository import generate_session_id


class ChatHistoryService:
    """
    Business logic for chat sessions.
    Knows *what* to do (generate IDs, ensure sessions exist).
    Delegates *how* to store to ChatHistoryRepository.
    """

    def __init__(self):
        self.repo = ChatHistoryRepository()

    def ensure_session(self, session_id: Optional[str], title: str = "New Chat") -> Dict:
        """Return existing session or create a new one with a fresh ID."""
        if session_id:
            existing = self.repo.get_session(session_id)
            if existing:
                return existing
        new_id = session_id or generate_session_id()
        return self.repo.create_session(new_id, title=title)

    def create_session(self, session_id: Optional[str] = None, title: str = "New Chat") -> Dict:
        session_id = session_id or generate_session_id()
        return self.repo.create_session(session_id, title=title)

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

    def get_all_sessions(self) -> List[Dict]:
        return self.repo.get_all_sessions()

    def cleanup_empty_sessions(self, exclude_session_id: Optional[str] = None) -> int:
        """Remove sessions with no messages (like examples/chatbot ChatService)."""
        sessions = self.get_all_sessions()
        to_delete = [
            s["id"] for s in sessions
            if not s.get("messages") and s["id"] != exclude_session_id
        ]
        for session_id in to_delete:
            logger.info(f"Removing empty chat session: {session_id}")
            self.delete_session(session_id)
        return len(to_delete)

    def auto_title_from_first_message(self, session_id: str) -> None:
        """Log auto-title candidate from the first user message (extend when title-update endpoint is added)."""
        session = self.get_session(session_id)
        if not session or not session.get("messages"):
            return
        if not session["title"].startswith("New Chat"):
            return
        for msg in session["messages"]:
            if msg["role"] == "user":
                first_text = msg["content"][:50]
                if len(msg["content"]) > 50:
                    first_text += "..."
                logger.info(f"Auto-title candidate for {session_id}: {first_text}")
                break
