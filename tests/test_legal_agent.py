"""
Tests for LegalAgent with custom StateGraph.

The graph is patched out entirely — FakeGraph.invoke returns a state dict
matching the CCMGState schema (generation, retrieved_docs, messages, …).
"""

import asyncio
from types import SimpleNamespace

import pytest

from app.agents import legal_agent as legal_agent_module
from app.core.exceptions import ChatProcessingError, ChatValidationError
from app.services import chat_history_service as chat_history_service_module
from app.services.chat_history_service import ChatHistoryService


class FakeGraph:
    """Mimics a compiled StateGraph — invoke returns pre-built state dicts."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def invoke(self, payload, config=None):
        self.calls.append((payload, config))
        current = self.responses.pop(0)
        if isinstance(current, Exception):
            raise current
        return current

    def get_state(self, config):
        return SimpleNamespace(values={"messages": []})

    def update_state(self, config, values, as_node=None):
        pass


class _FakeRepo:
    """In-memory repo for legal agent tests (no real MongoDB needed)."""

    def __init__(self):
        self._sessions: dict = {}

    def create_session(self, title: str = "New Chat", user_id: str = None) -> dict:
        import uuid
        from datetime import datetime, timezone
        session_id = uuid.uuid4().hex
        now = datetime.now(timezone.utc).isoformat()
        session = {
            "id": session_id, "title": title, "user_id": user_id,
            "messages": [], "created_at": now, "updated_at": now,
        }
        self._sessions[session_id] = session
        return session

    def get_session(self, session_id: str):
        return self._sessions.get(session_id)

    def delete_session(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)

    def get_all_sessions(self, user_id: str = None) -> list:
        sessions = list(self._sessions.values())
        if user_id:
            return [s for s in sessions if s.get("user_id") == user_id]
        return sessions

    def add_message(self, session_id: str, role: str, content: str, *, sources=None, metadata=None) -> None:
        if session_id in self._sessions:
            from datetime import datetime, timezone
            self._sessions[session_id]["messages"].append({
                "role": role, "content": content,
                "sources": sources or [], "metadata": metadata or {},
                "timestamp": datetime.now(timezone.utc).isoformat(),
            })

    def get_session_messages(self, session_id: str) -> list:
        session = self._sessions.get(session_id)
        return session["messages"] if session else []


def _agent_settings():
    return SimpleNamespace(
        llm_model="test-model",
        gemini_api_key="fake-key",
        temperature=0.0,
        mongodb_url=None,
        mongodb_database="test_db",
    )


def _build_history_service(monkeypatch):
    fake_repo = _FakeRepo()
    monkeypatch.setattr(chat_history_service_module, "ChatHistoryRepository", lambda: fake_repo)
    return ChatHistoryService()


def _build_agent(monkeypatch, fake_graph, history_service):
    """Build a LegalAgent wired to a FakeGraph (no LLM, no Qdrant)."""
    monkeypatch.setattr(legal_agent_module, "get_settings", _agent_settings)
    monkeypatch.setattr(legal_agent_module, "MongoClient", lambda *a, **kw: None)
    monkeypatch.setattr(legal_agent_module, "MemorySaver", lambda: None)

    monkeypatch.setattr(legal_agent_module, "build_ccmg_graph", lambda **kwargs: fake_graph)

    fake_llm = object()
    return legal_agent_module.LegalAgent(llm=fake_llm, chat_history_service=history_service)


# ─── Helper: build a typical graph response ───────────────────────────────────

def _graph_response(
    generation: str = "Default answer",
    retrieved_docs: list | None = None,
) -> dict:
    """Build a state dict matching CCMGState output."""
    return {
        "generation": generation,
        "retrieved_docs": retrieved_docs or [],
        "messages": [],
        "query": "",
        "query_type": "concept",
        "search_params": {},
        "docs_relevant": True,
        "retrieval_retry": 0,
    }


# ─── Tests ─────────────────────────────────────────────────────────────────────

def test_process_message_generates_session_and_returns_sources(monkeypatch):
    history_service = _build_history_service(monkeypatch)
    fake_graph = FakeGraph([
        _graph_response(
            generation="Tra loi cuoi cung",
            retrieved_docs=[
                {
                    "id": "chunk-1",
                    "content": "Noi dung dieu luat",
                    "score": 0.95,
                    "metadata": {"law_id": "LAW-1", "exact_citation": "Điều 1"},
                }
            ],
        ),
    ])
    agent = _build_agent(monkeypatch, fake_graph, history_service)

    request = SimpleNamespace(query="Hoi ve luat", session_id=None, filters={"law_id": "LAW-1"})
    result = asyncio.run(agent.process_message(request))

    assert result["session_id"]
    assert result["answer"] == "Tra loi cuoi cung"
    assert len(result["sources"]) == 1
    assert result["sources"][0]["id"] == "chunk-1"

    assert fake_graph.calls[0][1]["configurable"]["thread_id"] == result["session_id"]


def test_process_message_isolates_unrelated_sessions(monkeypatch):
    history_service = _build_history_service(monkeypatch)
    fake_graph = FakeGraph([
        _graph_response(generation="Tra loi A"),
        _graph_response(generation="Tra loi B"),
    ])
    agent = _build_agent(monkeypatch, fake_graph, history_service)

    result_a = asyncio.run(agent.process_message(SimpleNamespace(query="A", session_id=None, filters=None)))
    result_b = asyncio.run(agent.process_message(SimpleNamespace(query="B", session_id=None, filters=None)))

    assert result_a["session_id"] != result_b["session_id"]
    assert fake_graph.calls[0][0] == {
        "messages": [{"role": "user", "content": "A"}],
        "request_filters": {},
        "exam_correct_answer": "",
    }
    assert fake_graph.calls[1][0] == {
        "messages": [{"role": "user", "content": "B"}],
        "request_filters": {},
        "exam_correct_answer": "",
    }


def test_process_message_reuses_existing_session(monkeypatch):
    history_service = _build_history_service(monkeypatch)
    fake_graph = FakeGraph([
        _graph_response(generation="Tra loi lan 1"),
        _graph_response(generation="Tra loi lan 2"),
    ])
    agent = _build_agent(monkeypatch, fake_graph, history_service)

    first = asyncio.run(agent.process_message(SimpleNamespace(query="Hoi lan 1", session_id=None, filters=None)))
    session_id = first["session_id"]

    second = asyncio.run(agent.process_message(SimpleNamespace(query="Hoi lan 2", session_id=session_id, filters=None)))

    assert second["session_id"] == session_id
    assert fake_graph.calls[1][1]["configurable"]["thread_id"] == session_id


def test_process_message_raises_validation_error_for_empty_query(monkeypatch):
    history_service = _build_history_service(monkeypatch)
    fake_graph = FakeGraph([])
    agent = _build_agent(monkeypatch, fake_graph, history_service)

    with pytest.raises(ChatValidationError):
        asyncio.run(agent.process_message(SimpleNamespace(query="  ", session_id=None, filters=None)))


def test_process_message_extracts_sources_from_retrieved_docs(monkeypatch):
    """retrieved_docs in graph state should appear as response sources."""
    history_service = _build_history_service(monkeypatch)
    fake_graph = FakeGraph([
        _graph_response(
            generation="Giai thich dieu 19",
            retrieved_docs=[
                {
                    "id": "chunk-exact-1",
                    "content": "Dieu 19 khoan 1 Luat Nha o",
                    "score": 1.0,
                    "metadata": {"law_id": "LNO2023", "exact_citation": "Điều 19 khoản 1"},
                }
            ],
        ),
    ])
    agent = _build_agent(monkeypatch, fake_graph, history_service)

    request = SimpleNamespace(query="Dieu 19 Luat Nha o", session_id=None, filters=None)
    result = asyncio.run(agent.process_message(request))

    assert result["answer"] == "Giai thich dieu 19"
    assert len(result["sources"]) == 1
    assert result["sources"][0]["id"] == "chunk-exact-1"
    assert result["sources"][0]["metadata"]["law_id"] == "LNO2023"


def test_process_message_deduplicates_sources(monkeypatch):
    """Duplicate doc ids in retrieved_docs should be deduplicated."""
    history_service = _build_history_service(monkeypatch)
    shared_chunk = {
        "id": "chunk-shared",
        "content": "Noi dung chung",
        "score": 0.9,
        "metadata": {"law_id": "LKDBDS2023"},
    }
    fake_graph = FakeGraph([
        _graph_response(
            generation="Ket qua tong hop",
            retrieved_docs=[shared_chunk, shared_chunk],
        ),
    ])
    agent = _build_agent(monkeypatch, fake_graph, history_service)

    request = SimpleNamespace(query="Hoi gi do", session_id=None, filters=None)
    result = asyncio.run(agent.process_message(request))

    assert len(result["sources"]) == 1
    assert result["sources"][0]["id"] == "chunk-shared"


def test_process_message_raises_processing_error_on_graph_failure(monkeypatch):
    history_service = _build_history_service(monkeypatch)
    fake_graph = FakeGraph([RuntimeError("llm is down")])
    agent = _build_agent(monkeypatch, fake_graph, history_service)

    with pytest.raises(ChatProcessingError):
        asyncio.run(agent.process_message(SimpleNamespace(query="Hoi", session_id=None, filters=None)))


def test_process_message_handles_empty_retrieved_docs(monkeypatch):
    """When no docs pass the score threshold, sources should be empty."""
    history_service = _build_history_service(monkeypatch)
    fake_graph = FakeGraph([
        _graph_response(generation="Khong tim thay tai lieu", retrieved_docs=[]),
    ])
    agent = _build_agent(monkeypatch, fake_graph, history_service)

    request = SimpleNamespace(query="Cau hoi kho", session_id=None, filters=None)
    result = asyncio.run(agent.process_message(request))

    assert result["answer"] == "Khong tim thay tai lieu"
    assert result["sources"] == []


def test_process_message_stores_user_id_in_session(monkeypatch):
    """user_id from request should be stored in session and returned in response."""
    history_service = _build_history_service(monkeypatch)
    fake_graph = FakeGraph([_graph_response(generation="Xin chao user-123")])
    agent = _build_agent(monkeypatch, fake_graph, history_service)

    request = SimpleNamespace(query="Xin chao", session_id=None, user_id="user-123", filters=None)
    result = asyncio.run(agent.process_message(request))

    assert result["user_id"] == "user-123"
    assert result["session_id"]

    session = history_service.get_session(result["session_id"])
    assert session["user_id"] == "user-123"


def test_process_message_user_id_none_by_default(monkeypatch):
    """When user_id is not provided, it should be None."""
    history_service = _build_history_service(monkeypatch)
    fake_graph = FakeGraph([_graph_response(generation="Anonymous")])
    agent = _build_agent(monkeypatch, fake_graph, history_service)

    request = SimpleNamespace(query="Hoi gi do", session_id=None, filters=None)
    result = asyncio.run(agent.process_message(request))

    assert result["user_id"] is None


def test_get_user_sessions_filters_by_user(monkeypatch):
    """get_user_sessions should only return sessions for the given user."""
    history_service = _build_history_service(monkeypatch)
    fake_graph = FakeGraph([
        _graph_response(generation="A"),
        _graph_response(generation="B"),
        _graph_response(generation="C"),
    ])
    agent = _build_agent(monkeypatch, fake_graph, history_service)

    asyncio.run(agent.process_message(SimpleNamespace(query="Q1", session_id=None, user_id="alice", filters=None)))
    asyncio.run(agent.process_message(SimpleNamespace(query="Q2", session_id=None, user_id="bob", filters=None)))
    asyncio.run(agent.process_message(SimpleNamespace(query="Q3", session_id=None, user_id="alice", filters=None)))

    alice_sessions = history_service.get_user_sessions("alice")
    bob_sessions = history_service.get_user_sessions("bob")

    assert len(alice_sessions) == 2
    assert len(bob_sessions) == 1
    assert all(s["user_id"] == "alice" for s in alice_sessions)
    assert all(s["user_id"] == "bob" for s in bob_sessions)
