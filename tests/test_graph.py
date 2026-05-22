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

from app.agents import graph as graph_module
from app.agents.graph import (
    extract_query,
    classify_query,
    grade_documents,
    finalize,
    route_after_classify,
    route_after_grading,
    CCMGState,
    GRADE_TOP1_MIN_COSINE,
    _compute_grade_threshold,
    _build_history_context,
    _build_summarize_history,
    build_ccmg_graph,
)


# ─── Helpers ───────────────────────────────────────────────────────────────────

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
        result = classify_query(_make_state(query="Câu 15. Thời hạn sở hữu nhà ở là bao lâu?"))
        assert result["query_type"] == "mcq"

    def test_mcq_with_options(self):
        result = classify_query(_make_state(query="A. 50 năm  B. 70 năm  C. Vĩnh viễn  D. Không xác định"))
        assert result["query_type"] == "mcq"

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
            {"id": "1", "content": "test", "score": 0.70, "metadata": {}},
            {"id": "2", "content": "test", "score": 0.69, "metadata": {}},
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


# ─── route_after_grading ──────────────────────────────────────────────────────

class TestRouteAfterGrading:
    def test_routes_to_generate_when_relevant(self):
        state = _make_state(docs_relevant=True, retrieval_retry=0)
        assert route_after_grading(state) == "summarize_history"

    def test_routes_to_rewrite_when_irrelevant_first_time(self):
        state = _make_state(docs_relevant=False, retrieval_retry=0)
        assert route_after_grading(state) == "rewrite_query"

    def test_routes_to_generate_after_max_retries(self):
        state = _make_state(docs_relevant=False, retrieval_retry=1)
        assert route_after_grading(state) == "summarize_history"


class TestSummarizeHistory:
    def test_skips_when_history_short(self):
        class FakeLLM:
            def invoke(self, messages):
                return SimpleNamespace(content="should not be used")

        node = _build_summarize_history(FakeLLM())
        result = node(_make_state(messages=[{"role": "user", "content": "Xin chao"}], query="Xin chao"))
        assert result == {}

    def test_generates_summary_when_history_long(self):
        class FakeLLM:
            def invoke(self, messages):
                return SimpleNamespace(content="Tóm tắt: User hỏi về Điều 5 Luật Nhà ở.")

        node = _build_summarize_history(FakeLLM())
        long_messages = []
        for i in range(16):
            role = "user" if i % 2 == 0 else "assistant"
            long_messages.append({"role": role, "content": f"Message {i}"})

        result = node(_make_state(messages=long_messages, query="Message 16"))
        assert "conversation_summary" in result
        assert "Điều 5" in result["conversation_summary"]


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

        monkeypatch.setattr(graph_module, "get_search_service", lambda: FakeSearchService())

        graph = build_ccmg_graph(llm=FakeLLM(), checkpointer=MemorySaver())
        config = {"configurable": {"thread_id": "thread-1"}}

        graph.invoke(
            {"messages": [{"role": "user", "content": "Tên tôi là An"}], "request_filters": {}},
            config,
        )
        result = graph.invoke(
            {"messages": [{"role": "user", "content": "Tôi đã nói tên tôi là gì?"}], "request_filters": {}},
            config,
        )

        assert "An" in result["generation"]
