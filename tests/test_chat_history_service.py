"""
Tests for ChatHistoryService (business logic layer).
MongoDB is mocked via a lightweight FakeRepo injected through monkeypatch,
so tests run without a real MongoDB connection.
"""
from datetime import datetime, timezone

import pytest

from app.services import chat_history_service as chat_history_service_module
from app.services.chat_history_service import ChatHistoryService


class FakeRepo:
    """In-memory repository that mirrors ChatHistoryRepository's interface."""

    def __init__(self):
        self._sessions: dict = {}
        self._counter: int = 0

    def create_session(self, title: str = "New Chat", user_id=None) -> dict:
        self._counter += 1
        session_id = f"fakesession{self._counter:04d}"
        now = datetime.now(timezone.utc).isoformat()
        session = {"id": session_id, "title": title, "user_id": user_id, "messages": [], "created_at": now, "updated_at": now}
        self._sessions[session_id] = session
        return session

    def get_session(self, session_id: str):
        return self._sessions.get(session_id)

    def delete_session(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)

    def get_all_sessions(self, user_id=None) -> list:
        return [s for s in self._sessions.values() if user_id is None or s.get("user_id") == user_id]

    def add_message(self, session_id: str, role: str, content: str, *, sources=None, metadata=None) -> None:
        if session_id in self._sessions:
            self._sessions[session_id]["messages"].append({
                "role": role,
                "content": content,
                "sources": sources or [],
                "metadata": metadata or {},
                "timestamp": datetime.now(timezone.utc).isoformat(),
            })

    def get_session_messages(self, session_id: str) -> list:
        session = self._sessions.get(session_id)
        return session["messages"] if session else []


def _build_service(monkeypatch) -> ChatHistoryService:
    """Create ChatHistoryService backed by FakeRepo (no real MongoDB needed)."""
    fake_repo = FakeRepo()
    monkeypatch.setattr(chat_history_service_module, "ChatHistoryRepository", lambda: fake_repo)
    return ChatHistoryService()


def test_ensure_session_generates_unique_ids(monkeypatch):
    service = _build_service(monkeypatch)

    first = service.ensure_session(None)
    second = service.ensure_session(None)

    assert first["id"] != second["id"]


def test_ensure_session_reuses_existing_session(monkeypatch):
    service = _build_service(monkeypatch)

    created = service.ensure_session(None)
    session_id = created["id"]

    fetched = service.ensure_session(session_id)
    assert fetched["id"] == session_id


def test_add_and_get_messages(monkeypatch):
    service = _build_service(monkeypatch)

    session = service.ensure_session(None)
    session_id = session["id"]

    service.add_message(session_id, "user", "Xin chao")
    service.add_message(
        session_id,
        "assistant",
        "Chao ban",
        sources=[{"id": "src-1", "content": "Noi dung", "score": 0.9, "metadata": {"law_id": "LAW-1"}}],
    )

    messages = service.get_messages(session_id)

    assert len(messages) == 2
    assert messages[0]["role"] == "user"
    assert messages[1]["sources"][0]["id"] == "src-1"


def test_delete_session(monkeypatch):
    service = _build_service(monkeypatch)

    session = service.create_session(title="To Delete")
    session_id = session["id"]

    service.delete_session(session_id)
    assert service.get_session(session_id) is None


def test_get_all_sessions(monkeypatch):
    service = _build_service(monkeypatch)

    service.create_session(title="Session A")
    service.create_session(title="Session B")

    all_sessions = service.get_all_sessions()
    assert len(all_sessions) == 2


def test_cleanup_empty_sessions(monkeypatch):
    service = _build_service(monkeypatch)

    empty = service.create_session(title="Empty")
    active = service.create_session(title="Active")
    service.add_message(active["id"], "user", "Hello")

    removed = service.cleanup_empty_sessions(exclude_session_id=active["id"])

    assert removed == 1
    assert service.get_session(empty["id"]) is None
    assert service.get_session(active["id"]) is not None
