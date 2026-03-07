import asyncio
from types import SimpleNamespace

import pytest

from app.agents import legal_agent as legal_agent_module
from app.core.exceptions import ChatProcessingError, ChatValidationError
from app.services import chat_history_service as chat_history_service_module
from app.services.chat_history_service import ChatHistoryService


class FakeMessage:
    def __init__(self, content, *, message_type="assistant", name=None, artifact=None):
        self.content = content
        self.type = message_type
        self.name = name
        self.artifact = artifact
        self.additional_kwargs = {"artifact": artifact} if artifact is not None else {}


class FakeRuntimeAgent:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def invoke(self, payload, config=None):
        self.calls.append((payload, config))
        current = self.responses.pop(0)
        if isinstance(current, Exception):
            raise current
        return current


class _FakeRepo:
    """In-memory repo for legal agent tests (no real MongoDB needed)."""

    def __init__(self):
        self._sessions: dict = {}

    def create_session(self, title: str = "New Chat") -> dict:
        import uuid
        from datetime import datetime, timezone
        session_id = uuid.uuid4().hex
        now = datetime.now(timezone.utc).isoformat()
        session = {"id": session_id, "title": title, "messages": [], "created_at": now, "updated_at": now}
        self._sessions[session_id] = session
        return session

    def get_session(self, session_id: str):
        return self._sessions.get(session_id)

    def delete_session(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)

    def get_all_sessions(self) -> list:
        return list(self._sessions.values())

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


def _build_agent(monkeypatch, runtime_agent, history_service):
    monkeypatch.setattr(legal_agent_module, "get_settings", _agent_settings)
    monkeypatch.setattr(legal_agent_module, "get_tools_list", lambda: [])
    monkeypatch.setattr(legal_agent_module, "ChatGoogleGenerativeAI", lambda **kwargs: object())
    monkeypatch.setattr(legal_agent_module, "MongoClient", lambda *a, **kw: None)

    # Patch create_agent to return our fake agent
    monkeypatch.setattr(legal_agent_module, "create_agent", lambda **kwargs: runtime_agent)

    # Patch MemorySaver so _init_checkpointer doesn't need the real LangGraph
    monkeypatch.setattr(legal_agent_module, "MemorySaver", lambda: None)

    return legal_agent_module.LegalAgent(chat_history_service=history_service)


def test_process_message_generates_session_and_returns_sources(monkeypatch):
    history_service = _build_history_service(monkeypatch)
    runtime_agent = FakeRuntimeAgent(
        [
            {
                "messages": [
                    FakeMessage(
                        "search summary",
                        message_type="tool",
                        name="search_law_documents",
                        artifact=[
                            {
                                "id": "chunk-1",
                                "content": "Noi dung dieu luat",
                                "score": 0.95,
                                "metadata": {"law_id": "LAW-1", "exact_citation": "Điều 1"},
                            }
                        ],
                    ),
                    FakeMessage("Tra loi cuoi cung"),
                ]
            },
        ]
    )
    agent = _build_agent(monkeypatch, runtime_agent, history_service)

    request = SimpleNamespace(query="Hoi ve luat", session_id=None, top_k=3, filters={"law_id": "LAW-1"})
    result = asyncio.run(agent.process_message(request))

    assert result["session_id"]
    assert result["answer"] == "Tra loi cuoi cung"
    assert len(result["sources"]) == 1
    assert result["sources"][0]["id"] == "chunk-1"

    # thread_id in config must match the generated session_id
    assert runtime_agent.calls[0][1]["configurable"]["thread_id"] == result["session_id"]
    assert runtime_agent.calls[0][1]["configurable"]["filters"] == {"law_id": "LAW-1"}


def test_process_message_isolates_unrelated_sessions(monkeypatch):
    history_service = _build_history_service(monkeypatch)
    runtime_agent = FakeRuntimeAgent(
        [
            {"messages": [FakeMessage("Tra loi A")]},
            {"messages": [FakeMessage("Tra loi B")]},
        ]
    )
    agent = _build_agent(monkeypatch, runtime_agent, history_service)

    result_a = asyncio.run(agent.process_message(SimpleNamespace(query="A", session_id=None, top_k=None, filters=None)))
    result_b = asyncio.run(agent.process_message(SimpleNamespace(query="B", session_id=None, top_k=None, filters=None)))

    assert result_a["session_id"] != result_b["session_id"]

    # Each call passes only the current message — LangGraph checkpointer handles history
    assert runtime_agent.calls[0][0] == {"messages": [{"role": "user", "content": "A"}]}
    assert runtime_agent.calls[1][0] == {"messages": [{"role": "user", "content": "B"}]}


def test_process_message_reuses_existing_session(monkeypatch):
    history_service = _build_history_service(monkeypatch)
    runtime_agent = FakeRuntimeAgent(
        [
            {"messages": [FakeMessage("Tra loi lan 1")]},
            {"messages": [FakeMessage("Tra loi lan 2")]},
        ]
    )
    agent = _build_agent(monkeypatch, runtime_agent, history_service)

    first = asyncio.run(agent.process_message(SimpleNamespace(query="Hoi lan 1", session_id=None, top_k=None, filters=None)))
    session_id = first["session_id"]

    second = asyncio.run(agent.process_message(SimpleNamespace(query="Hoi lan 2", session_id=session_id, top_k=None, filters=None)))

    assert second["session_id"] == session_id
    assert runtime_agent.calls[1][1]["configurable"]["thread_id"] == session_id


def test_process_message_raises_validation_error_for_empty_query(monkeypatch):
    history_service = _build_history_service(monkeypatch)
    runtime_agent = FakeRuntimeAgent([])
    agent = _build_agent(monkeypatch, runtime_agent, history_service)

    with pytest.raises(ChatValidationError):
        asyncio.run(agent.process_message(SimpleNamespace(query="  ", session_id=None, top_k=None, filters=None)))


def test_process_message_raises_processing_error_on_agent_failure(monkeypatch):
    history_service = _build_history_service(monkeypatch)
    runtime_agent = FakeRuntimeAgent([RuntimeError("llm is down")])
    agent = _build_agent(monkeypatch, runtime_agent, history_service)

    with pytest.raises(ChatProcessingError):
        asyncio.run(agent.process_message(SimpleNamespace(query="Hoi", session_id=None, top_k=None, filters=None)))
