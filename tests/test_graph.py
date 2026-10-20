"""
Unit tests for the CCMG StateGraph node functions and routing logic.

Tests:
- Heuristic nodes (no LLM needed)
- Conditional edge functions
- Thread memory behavior with checkpointer
"""

import pytest
from types import SimpleNamespace
from langgraph.checkpoint.memory import MemorySaver

from app.agents.graph import build_ccmg_graph
from app.agents.nodes import (
    extract_query,
    grade_documents,
    finalize,
)
from app.agents.nodes.classify_query import _build_classify_query
from app.agents.edges import (
    route_after_classify,
    route_after_grading,
)
from app.agents.state import CCMGState
from app.agents.helpers.constants import GRADE_TOP1_MIN_COSINE
from app.agents.helpers.scoring import _compute_grade_threshold
from app.agents.helpers.history import _build_history_context


# ─── Helpers ───────────────────────────────────────────────────────────────────

def _make_classify_fn():
    mock_llm = SimpleNamespace()
    mock_llm.invoke = lambda msgs: SimpleNamespace(content="general_chat")
    return _build_classify_query(mock_llm)

classify_query = _make_classify_fn()

def _make_state(**overrides) -> CCMGState:
    base: CCMGState = {
        "messages": [],
        "query": "",
        "query_type": "concept",
        "search_params": {},
        "retrieved_docs": [],
        "generation": "",
        "docs_relevant": False,
        "retrieval_retry": 0,
        "request_filters": {},
        "conversation_summary": "",
    }
    base.update(overrides)
    return base


# ─── extract_query ─────────────────────────────────────────────────────────────

class TestExtractQuery:
    def test_extracts_from_dict_messages(self):
        state = _make_state(messages=[{"role": "user", "content": "Câu hỏi test"}])
        result = extract_query(state)
        assert result["query"] == "Câu hỏi test"
        assert result["retrieval_retry"] == 0

    def test_extracts_from_langchain_message(self):
        from langchain_core.messages import HumanMessage
        state = _make_state(messages=[HumanMessage(content="Luật đất đai")])
        result = extract_query(state)
        assert result["query"] == "Luật đất đai"

    def test_picks_last_user_message(self):
        state = _make_state(messages=[
            {"role": "user", "content": "first"},
            {"role": "assistant", "content": "reply"},
            {"role": "user", "content": "second"},
        ])
        result = extract_query(state)
        assert result["query"] == "second"

    def test_empty_messages(self):
        result = extract_query(_make_state(messages=[]))
        assert result["query"] == ""


# ─── classify_query ───────────────────────────────────────────────────────────

class TestClassifyQuery:
    def test_mcq_with_cau_pattern(self):
        """'Câu 15.' alone is not an exam question: without options it is a normal concept question."""
        result = classify_query(_make_state(query="Câu 15. Thời hạn sở hữu nhà ở là bao lâu?"))
        assert result["query_type"] == "concept"

    def test_mcq_with_options(self):
        """Options + a legal stem → the exam-question (qa) branch."""
        result = classify_query(_make_state(
            query="Thời hạn sở hữu nhà chung cư theo Luật Nhà ở? A. 50 năm  B. 70 năm  C. Vĩnh viễn  D. Không xác định"
        ))
        assert result["query_type"] == "qa"

    def test_lookup_with_dieu(self):
        result = classify_query(_make_state(query="Điều 19 Luật Nhà ở 2023"))
        assert result["query_type"] == "lookup"
        assert result["search_params"]["article_no"] == 19
        assert result["search_params"]["law_id"] == "LNO2023"

    def test_lookup_without_known_law(self):
        result = classify_query(_make_state(query="Điều 5 Nghị định gì đó"))
        assert result["query_type"] == "lookup"
        assert result["search_params"]["article_no"] == 5
        assert "law_id" not in result["search_params"]

    def test_concept_default(self):
        result = classify_query(_make_state(query="Chứng chỉ hành nghề môi giới là gì?"))
        assert result["query_type"] == "concept"
        assert result["search_params"] == {}

    def test_lookup_luat_kinh_doanh_bds(self):
        result = classify_query(_make_state(query="Điều 10 Luật Kinh doanh Bất động sản 2023"))
        assert result["query_type"] == "lookup"
        assert result["search_params"]["law_id"] == "LKDBDS2023"

    def test_lookup_luat_dat_dai(self):
        result = classify_query(_make_state(query="Điều 76 Luật Đất đai 2024"))
        assert result["query_type"] == "lookup"
        assert result["search_params"]["law_id"] == "LDD2024"

    def test_lookup_luat_dan_su_without_year(self):
        result = classify_query(_make_state(query="Điều 158 luật dân sự là gì"))
        assert result["query_type"] == "lookup"
        assert result["search_params"]["article_no"] == 158
        assert result["search_params"]["law_id"] == "LDS2015"

    def test_lookup_luat_nha_o_without_year(self):
        result = classify_query(_make_state(query="Điều 19 Luật nhà ở"))
        assert result["query_type"] == "lookup"
        assert result["search_params"]["law_id"] == "LNO2023"

    def test_lookup_luat_dat_dai_without_year(self):
        result = classify_query(_make_state(query="Điều 5 Luật đất đai"))
        assert result["query_type"] == "lookup"
        assert result["search_params"]["law_id"] == "LDD2024"

    def test_lookup_luat_dat_dai_sdbs(self):
        result = classify_query(_make_state(query="Điều 1 Luật Đất đai 2024 sửa đổi bổ sung"))
        assert result["query_type"] == "lookup"
        assert result["search_params"]["law_id"] == "LDD2024-SDBS"

    def test_greeting_xin_chao(self):
        result = classify_query(_make_state(query="xin chào"))
        assert result["query_type"] == "greeting"

    def test_greeting_hello(self):
        result = classify_query(_make_state(query="hello"))
        assert result["query_type"] == "greeting"

    def test_greeting_ban_la_ai(self):
        result = classify_query(_make_state(query="bạn là ai"))
        assert result["query_type"] == "greeting"

    def test_long_text_not_greeting(self):
        result = classify_query(_make_state(query="xin chào bạn giải thích cho tôi về điều kiện cấp chứng chỉ hành nghề môi giới bất động sản"))
        assert result["query_type"] != "greeting"


# ─── grade_documents (heuristic) ──────────────────────────────────────────────

class TestGradeDocuments:
    def test_no_docs_is_irrelevant(self):
        result = grade_documents(_make_state(retrieved_docs=[]))
        assert result["docs_relevant"] is False

    def test_high_score_docs_relevant(self):
        docs = [
            {"id": "1", "content": "test", "score": 0.95, "metadata": {}},
            {"id": "2", "content": "test", "score": 0.90, "metadata": {}},
        ]
        result = grade_documents(_make_state(retrieved_docs=docs))
        assert result["docs_relevant"] is True

    def test_low_score_docs_irrelevant(self):
        docs = [
            {"id": "1", "content": "test", "score": GRADE_TOP1_MIN_COSINE - 0.01, "metadata": {}},
            {"id": "2", "content": "test", "score": GRADE_TOP1_MIN_COSINE - 0.02, "metadata": {}},
        ]
        result = grade_documents(_make_state(retrieved_docs=docs))
        assert result["docs_relevant"] is False

    def test_borderline_score(self):
        docs = [{"id": "1", "content": "test", "score": GRADE_TOP1_MIN_COSINE, "metadata": {}}]
        result = grade_documents(_make_state(retrieved_docs=docs))
        assert result["docs_relevant"] is True

    def test_mcq_top1_cosine_not_blocked_by_followup_flag(self):
        """MCQ + top1=1.0 must pass; follow-up penalty applies only to concept."""
        docs = [{"id": "1", "content": "test", "score": 1.0, "metadata": {}}]
        result = grade_documents(
            _make_state(
                query_type="mcq",
                is_followup=True,
                retrieved_docs=docs,
            )
        )
        assert result["docs_relevant"] is True

    def test_cosine_threshold_never_exceeds_cap_with_followup(self):
        threshold, domain = _compute_grade_threshold(0.95, is_followup_initial=True)
        assert domain == "cosine"
        assert threshold <= 0.99

    def test_compute_grade_threshold_rerank_domain(self):
        threshold, domain = _compute_grade_threshold(5.0, is_followup_initial=True)
        assert domain == "rerank"
        assert threshold == 5.0  # 4.5 + 0.5


# ─── finalize ──────────────────────────────────────────────────────────────────

class TestFinalize:
    def test_adds_ai_message(self):
        result = finalize(_make_state(generation="Đáp án đúng là B"))
        assert len(result["messages"]) == 1
        assert result["messages"][0].content == "Đáp án đúng là B"

    def test_fallback_when_no_generation(self):
        result = finalize(_make_state(generation=""))
        assert "Xin lỗi" in result["messages"][0].content


# ─── route_after_classify ─────────────────────────────────────────────────────

class TestRouteAfterClassify:
    def test_greeting_skips_retrieval(self):
        state = _make_state(query_type="greeting")
        assert route_after_classify(state) == "generate_greeting"

    def test_mcq_goes_to_retrieve(self):
        state = _make_state(query_type="mcq")
        assert route_after_classify(state) == "retrieve"

    def test_concept_goes_to_retrieve(self):
        state = _make_state(query_type="concept")
        assert route_after_classify(state) == "retrieve"

    def test_lookup_goes_to_retrieve(self):
        state = _make_state(query_type="lookup")
        assert route_after_classify(state) == "retrieve"

    def test_overview_goes_to_overview_retrieve(self):
        state = _make_state(query_type="overview")
        assert route_after_classify(state) == "overview_retrieve"


# ─── route_after_grading ──────────────────────────────────────────────────────

class TestRouteAfterGrading:
    def test_routes_to_generate_when_relevant(self):
        state = _make_state(docs_relevant=True, retrieval_retry=0)
        assert route_after_grading(state) == "generate"

    def test_irrelevant_goes_to_generate_without_retry(self):
        state = _make_state(docs_relevant=False, retrieval_retry=0)
        assert route_after_grading(state) == "generate"

    def test_routes_to_generate_after_max_retries(self):
        state = _make_state(docs_relevant=False, retrieval_retry=1)
        assert route_after_grading(state) == "generate"


# ─── memory helpers / checkpointer behavior ───────────────────────────────────

class TestConversationMemory:
    def test_build_history_context_excludes_current_query(self):
        messages = [
            {"role": "user", "content": "Mình tên An"},
            {"role": "assistant", "content": "Chào An"},
            {"role": "user", "content": "Tên mình là gì?"},
        ]
        summary, recent = _build_history_context(messages, "Tên mình là gì?")
        assert summary == ""
        assert len(recent) == 2
        assert recent[0] == ("user", "Mình tên An")
        assert recent[1] == ("assistant", "Chào An")

    def test_graph_remembers_context_same_thread(self, monkeypatch):
        class FakeSearchService:
            def search(self, query, top_k=None, filters=None, search_type="dense", **kwargs):
                return SimpleNamespace(
                    results=[
                        SimpleNamespace(
                            id="doc-1",
                            content="Điều mẫu về ghi nhớ ngữ cảnh.",
                            score=0.95,
                            metadata={"law_id": "LDS2015", "exact_citation": "Điều 1"},
                        )
                    ]
                )

            def lookup_by_filter(self, filters, limit=10):
                return SimpleNamespace(results=[])

        class FakeLLM:
            def invoke(self, messages):
                user_prompt = ""
                for m in messages:
                    if isinstance(m, dict) and m.get("role") == "user":
                        user_prompt = m.get("content", "")
                if "Tôi đã nói tên tôi là gì" in user_prompt:
                    if "Tên tôi là An" in user_prompt:
                        return SimpleNamespace(content="Bạn đã nói tên là An.")
                    return SimpleNamespace(content="Mình chưa thấy bạn nói tên.")
                return SimpleNamespace(content="Đã ghi nhận thông tin của bạn.")

        monkeypatch.setattr("app.agents.nodes.retrieve.get_search_service", lambda: FakeSearchService())

        graph = build_ccmg_graph(llm=FakeLLM(), checkpointer=MemorySaver())
        config = {"configurable": {"thread_id": "thread-1"}}

        # Off-topic small talk ("Tên tôi là An") is refused by design, so memory is checked in scope:
        # a legal question, then "Nãy tôi hỏi gì" must list it from the same thread's memory.
        graph.invoke(
            {"messages": [{"role": "user", "content": "Người môi giới bất động sản có những quyền gì?"}],
             "request_filters": {}},
            config,
        )
        result = graph.invoke(
            {"messages": [{"role": "user", "content": "Nãy tôi hỏi gì"}], "request_filters": {}},
            config,
        )

        assert "Người môi giới bất động sản có những quyền gì?" in result["generation"]

        other = graph.invoke(
            {"messages": [{"role": "user", "content": "Nãy tôi hỏi gì"}], "request_filters": {}},
            {"configurable": {"thread_id": "thread-2"}},
        )
        assert "Người môi giới" not in other["generation"]  # memory is per thread
