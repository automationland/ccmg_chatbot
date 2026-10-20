"""Answer cache: identical stand-alone questions skip the graph; follow-ups never use the cache."""

import asyncio
from types import SimpleNamespace
from unittest.mock import patch

from app.agents import legal_agent as legal_agent_module
from app.services.answer_cache import AnswerCache, make_cache_key


# ─── AnswerCache ──────────────────────────────────────────────────────────────

def test_key_ignores_case_spacing_and_trailing_question_mark():
    assert make_cache_key("Người môi giới có  quyền gì?") == make_cache_key("người môi giới có quyền gì")


def test_key_keeps_numbers_and_filters_distinct():
    assert make_cache_key("Dự án dưới 20 ha") != make_cache_key("Dự án dưới 30 ha")
    assert make_cache_key("q", {"law_id": "A"}) != make_cache_key("q", {"law_id": "B"})


def test_entries_expire_after_ttl():
    cache = AnswerCache(max_items=10, ttl_seconds=60)
    with patch("app.services.answer_cache.time.monotonic", return_value=1000.0):
        cache.set("k", "v")
    with patch("app.services.answer_cache.time.monotonic", return_value=1059.0):
        assert cache.get("k") == "v"
    with patch("app.services.answer_cache.time.monotonic", return_value=1061.0):
        assert cache.get("k") is None


def test_least_recently_used_entry_is_evicted():
    cache = AnswerCache(max_items=2, ttl_seconds=60)
    cache.set("a", 1)
    cache.set("b", 2)
    cache.get("a")
    cache.set("c", 3)
    assert cache.get("b") is None and cache.get("a") == 1 and cache.get("c") == 3


# ─── LegalAgent integration ───────────────────────────────────────────────────

class _Graph:
    """Compiled-graph stand-in with per-thread message memory."""

    def __init__(self):
        self.invocations = 0
        self.memory: dict[str, list] = {}

    def get_state(self, config):
        return SimpleNamespace(values={"messages": self.memory.get(config["configurable"]["thread_id"], [])})

    def update_state(self, config, values, as_node=None):
        self.memory.setdefault(config["configurable"]["thread_id"], []).extend(values["messages"])

    def invoke(self, payload, config):
        self.invocations += 1
        thread = self.memory.setdefault(config["configurable"]["thread_id"], [])
        thread.extend(payload["messages"] + [{"role": "assistant", "content": f"answer {self.invocations}"}])
        return {"generation": f"answer {self.invocations}", "retrieved_docs": [], "query_type": "concept"}


class _History:
    def ensure_session(self, session_id, user_id=None):
        return {"id": session_id or f"s{id(object())}"}

    def get_messages(self, session_id):
        return []

    def add_message(self, *args, **kwargs):
        pass


def _agent(monkeypatch, graph):
    settings = SimpleNamespace(answer_cache_enabled=True, answer_cache_max_items=100, answer_cache_ttl_seconds=3600)
    monkeypatch.setattr(legal_agent_module, "get_settings", lambda: settings)
    monkeypatch.setattr(legal_agent_module, "build_ccmg_graph", lambda **kw: graph)
    return legal_agent_module.LegalAgent(llm=object(), chat_history_service=_History(), checkpointer=object())


def _ask(agent, query, session_id=None):
    req = SimpleNamespace(query=query, session_id=session_id, user_id=None, filters=None)
    return asyncio.run(agent.process_message(req))


def test_same_question_in_new_session_is_served_from_cache(monkeypatch):
    graph = _Graph()
    agent = _agent(monkeypatch, graph)
    first = _ask(agent, "Người môi giới bất động sản có những quyền gì?", "s1")
    second = _ask(agent, "người môi giới bất động sản có những quyền gì", "s2")
    assert graph.invocations == 1
    assert second["answer"] == first["answer"]
    # the cached turn is still recorded in s2's conversation memory
    assert [m.content for m in graph.memory["s2"]] == ["người môi giới bất động sản có những quyền gì", first["answer"]]


def test_followup_question_bypasses_cache(monkeypatch):
    graph = _Graph()
    agent = _agent(monkeypatch, graph)
    _ask(agent, "Còn nghĩa vụ thì sao?", "s1")        # first turn → cached
    _ask(agent, "Người môi giới có những quyền gì?", "s2")
    _ask(agent, "Còn nghĩa vụ thì sao?", "s2")        # follow-up with history → must not reuse s1's answer
    assert graph.invocations == 3


def test_land_price_answers_are_not_cached(monkeypatch):
    graph = _Graph()
    original = graph.invoke
    graph.invoke = lambda p, c: {**original(p, c), "query_type": "land_price"}
    agent = _agent(monkeypatch, graph)
    _ask(agent, "Giá đất đường Lê Lợi phường 1", "s1")
    _ask(agent, "Giá đất đường Lê Lợi phường 1", "s2")
    assert graph.invocations == 2


# ─── Conversation memory restored after a restart ────────────────────────────

class _PersistedHistory(_History):
    def __init__(self, stored):
        self.stored = stored

    def get_messages(self, session_id):
        return self.stored.get(session_id, [])


def test_history_is_restored_from_storage_after_restart(monkeypatch):
    stored = {"s1": [
        {"role": "user", "content": "Người môi giới bất động sản có những quyền gì?"},
        {"role": "assistant", "content": "Có 5 quyền..."},
    ]}
    graph = _Graph()  # empty RAM memory, as right after a restart
    settings = SimpleNamespace(answer_cache_enabled=True, answer_cache_max_items=100, answer_cache_ttl_seconds=3600)
    monkeypatch.setattr(legal_agent_module, "get_settings", lambda: settings)
    monkeypatch.setattr(legal_agent_module, "build_ccmg_graph", lambda **kw: graph)
    agent = legal_agent_module.LegalAgent(llm=object(), chat_history_service=_PersistedHistory(stored), checkpointer=object())

    _ask(agent, "Còn nghĩa vụ thì sao?", "s1")

    contents = [getattr(m, "content", None) or m.get("content") for m in graph.memory["s1"]]
    assert contents[:3] == ["Người môi giới bất động sản có những quyền gì?", "Có 5 quyền...", "Còn nghĩa vụ thì sao?"]


def test_history_not_restored_when_memory_already_has_it(monkeypatch):
    graph = _Graph()
    graph.memory["s1"] = [{"role": "user", "content": "câu cũ trong RAM"}]
    stored = {"s1": [{"role": "user", "content": "không được nạp lại"}]}
    settings = SimpleNamespace(answer_cache_enabled=True, answer_cache_max_items=100, answer_cache_ttl_seconds=3600)
    monkeypatch.setattr(legal_agent_module, "get_settings", lambda: settings)
    monkeypatch.setattr(legal_agent_module, "build_ccmg_graph", lambda **kw: graph)
    agent = legal_agent_module.LegalAgent(llm=object(), chat_history_service=_PersistedHistory(stored), checkpointer=object())

    _ask(agent, "Còn nghĩa vụ thì sao?", "s1")
    assert all((getattr(m, "content", None) or m.get("content")) != "không được nạp lại" for m in graph.memory["s1"])
