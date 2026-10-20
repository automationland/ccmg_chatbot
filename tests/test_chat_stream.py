"""POST /chat/stream: status → answer tokens → done (post-processed result); cache hits are a single done."""

import asyncio
import json
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessageChunk

from app.agents import legal_agent as legal_agent_module
from app.agents.legal_agent import get_legal_agent
from app.core.exceptions import ChatProcessingError
from app.routers import chat as chat_router


class _StreamGraph:
    def __init__(self):
        self.runs = 0
        self.memory: dict[str, list] = {}

    def get_state(self, config):
        return SimpleNamespace(values={"messages": self.memory.get(config["configurable"]["thread_id"], [])})

    def update_state(self, config, values, as_node=None):
        self.memory.setdefault(config["configurable"]["thread_id"], []).extend(values["messages"])

    async def astream(self, payload, config, stream_mode=None):
        self.runs += 1
        self.memory.setdefault(config["configurable"]["thread_id"], []).extend(payload["messages"])
        yield "updates", {"classify_query": {}}
        yield "messages", (AIMessageChunk(content="ignored"), {"langgraph_node": "rewrite_query"})
        yield "updates", {"grade_documents": {}}
        yield "messages", (AIMessageChunk(content=[{"type": "text", "text": "Gồm "}]), {"langgraph_node": "generate"})
        yield "messages", (AIMessageChunk(content="3 điều kiện"), {"langgraph_node": "generate"})
        yield "values", {"generation": "Gồm 3 điều kiện.\n\n---\nDisclaimer", "retrieved_docs": [], "query_type": "concept"}


class _History:
    def ensure_session(self, session_id, user_id=None):
        return {"id": session_id or "new-session"}

    def get_messages(self, session_id):
        return []

    def add_message(self, *args, **kwargs):
        pass


def _agent(monkeypatch, graph):
    settings = SimpleNamespace(answer_cache_enabled=True, answer_cache_max_items=100, answer_cache_ttl_seconds=3600)
    monkeypatch.setattr(legal_agent_module, "get_settings", lambda: settings)
    monkeypatch.setattr(legal_agent_module, "build_ccmg_graph", lambda **kw: graph)
    return legal_agent_module.LegalAgent(llm=object(), chat_history_service=_History(), checkpointer=object())


def _collect(agent, query, session_id):
    req = SimpleNamespace(query=query, session_id=session_id, user_id=None, filters=None)

    async def run():
        return [event async for event in agent.process_message_stream(req)]

    return asyncio.run(run())


def test_stream_emits_status_answer_tokens_then_final(monkeypatch):
    events = _collect(_agent(monkeypatch, _StreamGraph()), "Điều kiện cấp chứng chỉ môi giới?", "s1")
    kinds = [kind for kind, _ in events]
    assert kinds == ["status", "status", "token", "token", "done"]
    assert [d["stage"] for k, d in events if k == "status"] == ["searching", "generating"]
    assert "".join(d["text"] for k, d in events if k == "token") == "Gồm 3 điều kiện"  # rewrite tokens excluded
    assert events[-1][1]["answer"] == "Gồm 3 điều kiện.\n\n---\nDisclaimer"


def test_stream_cache_hit_is_a_single_done_event(monkeypatch):
    graph = _StreamGraph()
    agent = _agent(monkeypatch, graph)
    _collect(agent, "Điều kiện cấp chứng chỉ môi giới?", "s1")
    events = _collect(agent, "điều kiện cấp chứng chỉ môi giới", "s2")
    assert graph.runs == 1
    assert [k for k, _ in events] == ["done"] and events[0][1]["session_id"] == "s2"


def _client(agent):
    app = FastAPI()
    app.include_router(chat_router.router)
    app.dependency_overrides[get_legal_agent] = lambda: agent
    return TestClient(app)


def _parse_sse(text):
    events = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.split("\n"))
        events.append((lines["event"], json.loads(lines["data"])))
    return events


def test_endpoint_streams_sse_with_no_buffering_headers(monkeypatch):
    client = _client(_agent(monkeypatch, _StreamGraph()))
    res = client.post("/chat/stream", json={"query": "Điều kiện cấp chứng chỉ môi giới?"})
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/event-stream")
    assert res.headers["x-accel-buffering"] == "no"
    events = _parse_sse(res.text)
    assert events[-1][0] == "done" and events[-1][1]["answer"].startswith("Gồm 3 điều kiện")


def test_endpoint_reports_failures_as_error_event():
    class _Failing:
        async def process_message_stream(self, request):
            raise ChatProcessingError("boom")
            yield  # pragma: no cover

    res = _client(_Failing()).post("/chat/stream", json={"query": "q"})
    events = _parse_sse(res.text)
    assert events == [("error", {"detail": ChatProcessingError("boom").user_message, "status_code": ChatProcessingError("boom").status_code})]
