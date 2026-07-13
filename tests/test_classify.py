"""Tests for LLM-based query classification + search param extraction in graph.py."""

import pytest
from unittest.mock import MagicMock

from app.agents.state import CCMGState
from app.agents.nodes import _build_classify_query


def _make_state(query: str, messages: list | None = None) -> CCMGState:
    msgs = messages or [{"role": "user", "content": query}]
    return {"messages": msgs, "query": query, "retrieval_retry": 0}


def _fake_llm(json_body: str):
    """Return an object that quacks like a LangChain AIMessage + has .invoke()."""
    class _FakeResponse:
        def __init__(self, body: str):
            self.content = body
            self.usage_metadata = None

        def invoke(self, _messages):
            return self

    return _FakeResponse(json_body)


# ─── Fast-path: greeting ────────────────────────────────────────────────────

class TestClassifyFastPath:
    def test_short_greeting_bypasses_llm(self):
        """Short greeting queries skip LLM and go directly to greeting intent."""
        llm = MagicMock()
        fn = _build_classify_query(llm)
        state = _make_state("Xin chào bạn")
        result = fn(state)
        assert result["query_type"] == "greeting"
        assert result["search_params"] == {}
        llm.invoke.assert_not_called()

    def test_thank_you_is_greeting(self):
        llm = MagicMock()
        fn = _build_classify_query(llm)
        result = fn(_make_state("Cảm ơn bạn nhé"))
        assert result["query_type"] == "greeting"
        llm.invoke.assert_not_called()


# ─── LLM JSON extraction ─────────────────────────────────────────────────────

class TestClassifyLLMExtraction:
    def test_lcc2024_lookup(self):
        """LCC2024 = Luật Công chứng 2024."""
        llm = _fake_llm(
            '{"intent":"lookup","is_followup":false,"law_id":"LCC2024","article_no":1}'
        )
        fn = _build_classify_query(llm)
        result = fn(_make_state("Điều 1 Luật Công chứng quy định gì?"))
        assert result["search_params"]["law_id"] == "LCC2024"
        assert result["search_params"]["article_no"] == 1

    def test_full_lookup_params(self):
        """LLM returns law_no + article + clause + point → all extracted."""
        llm = _fake_llm(
            '{"intent":"lookup","is_followup":false,"law_id":"LDD2024",'
            '"law_no":"31/2024/QH15","article_no":124,"clause_no":3,"point_letter":"b"}'
        )
        fn = _build_classify_query(llm)
        result = fn(_make_state(
            "Luật số 31/2024/QH15 Điều 124 khoản 3 điểm b là gì?"
        ))
        assert result["query_type"] == "lookup"
        assert result["search_params"]["law_id"] == "LDD2024"
        assert result["search_params"]["law_no"] == "31/2024/QH15"
        assert result["search_params"]["article_no"] == 124
        assert result["search_params"]["clause_no"] == 3
        assert result["search_params"]["point_letter"] == "b"

    def test_luat_dat_dai_lookup(self):
        """'Luật Đất đai' → LDD2024, law_no extracted."""
        llm = _fake_llm(
            '{"intent":"lookup","is_followup":false,"law_id":"LDD2024",'
            '"law_no":"31/2024/QH15","article_no":125,"clause_no":null,"point_letter":null}'
        )
        fn = _build_classify_query(llm)
        result = fn(_make_state(
            "Theo Luật số: 31/2024/QH15 – Luật Đất đai, Điều 125 quy định gì?"
        ))
        assert result["query_type"] == "lookup"
        assert result["search_params"]["law_no"] == "31/2024/QH15"

    def test_concept_with_law_filter(self):
        """Concept intent carries law_no filter."""
        llm = _fake_llm(
            '{"intent":"concept","is_followup":false,"law_id":"LNO2023",'
            '"law_no":"27/2023/QH15","topic_keywords":"quyền sở hữu nhà ở"}'
        )
        fn = _build_classify_query(llm)
        result = fn(_make_state("Quyền sở hữu nhà ở của cá nhân là gì?"))
        assert result["query_type"] == "concept"
        assert result["search_params"]["law_id"] == "LNO2023"
        assert result["search_params"]["law_no"] == "27/2023/QH15"
        assert result["search_params"]["topic_keywords"] == "quyền sở hữu nhà ở"

    def test_mcq_carries_filters(self):
        """MCQ intent carries law_id if recognized."""
        llm = _fake_llm(
            '{"intent":"mcq","is_followup":false,"law_id":"LKDBDS2023",'
            '"topic_keywords":"chứng chỉ môi giới bất động sản"}'
        )
        fn = _build_classify_query(llm)
        result = fn(_make_state("Câu 15: Điều kiện cấp chứng chỉ môi giới là gì?"))
        assert result["query_type"] == "mcq"
        assert result["search_params"]["law_id"] == "LKDBDS2023"

    def test_general_chat_no_params(self):
        """general_chat returns empty search_params."""
        llm = _fake_llm('{"intent":"general_chat","is_followup":false}')
        fn = _build_classify_query(llm)
        result = fn(_make_state("Hôm nay trời mưa"))
        assert result["query_type"] == "general_chat"
        assert result["search_params"] == {}

    def test_is_followup_true_when_flagged(self):
        llm = _fake_llm('{"intent":"concept","is_followup":true}')
        fn = _build_classify_query(llm)
        result = fn(_make_state("Điều kiện thế nào?", messages=[
            {"role": "user", "content": "Quyền sở hữu nhà ở?"},
            {"role": "assistant", "content": "..."},
            {"role": "user", "content": "Điều kiện thế nào?"},
        ]))
        assert result["is_followup"] is True

    def test_is_followup_true_without_flag_when_history(self):
        """With history + concept intent, is_followup defaults True even if LLM didn't set it."""
        llm = _fake_llm('{"intent":"lookup","is_followup":false}')
        fn = _build_classify_query(llm)
        result = fn(_make_state("Điều 5 quy định gì?", messages=[
            {"role": "user", "content": "Quyền sở hữu nhà ở?"},
            {"role": "assistant", "content": "..."},
            {"role": "user", "content": "Điều 5 quy định gì?"},
        ]))
        assert result["is_followup"] is True

    def test_invalid_intent_defaults_to_concept(self):
        """LLM returns unknown intent → fallback to concept."""
        llm = _fake_llm('{"intent":"legal_question","is_followup":false}')
        fn = _build_classify_query(llm)
        result = fn(_make_state("Quy định về nhà ở"))
        assert result["query_type"] == "concept"

    def test_llm_failure_defaults_to_concept(self):
        """LLM throws → fallback to concept with empty params."""
        broken_llm = MagicMock(side_effect=RuntimeError("model down"))
        fn = _build_classify_query(broken_llm)
        result = fn(_make_state("Quyền sở hữu nhà ở"))
        assert result["query_type"] == "concept"
        assert result["search_params"] == {}

    def test_point_letter_normalized_lowercase(self):
        """point_letter extracted as lowercase even if LLM returns uppercase."""
        llm = _fake_llm(
            '{"intent":"lookup","is_followup":false,"article_no":10,"point_letter":"Đ"}'
        )
        fn = _build_classify_query(llm)
        result = fn(_make_state("Điều 10 điểm Đ là gì?"))
        assert result["search_params"]["point_letter"] == "đ"

    def test_article_no_int_cast(self):
        """article_no returned as int even if LLM returns float."""
        llm = _fake_llm(
            '{"intent":"lookup","is_followup":false,"article_no":125.0}'
        )
        fn = _build_classify_query(llm)
        result = fn(_make_state("Điều 125 quy định gì?"))
        assert result["search_params"]["article_no"] == 125
        assert isinstance(result["search_params"]["article_no"], int)

    def test_null_fields_absent_from_params(self):
        """Fields that are null in JSON are NOT included in search_params."""
        llm = _fake_llm(
            '{"intent":"concept","is_followup":false,"law_no":null,"article_no":null}'
        )
        fn = _build_classify_query(llm)
        result = fn(_make_state("Quyền sở hữu"))
        assert "law_no" not in result["search_params"]
        assert "article_no" not in result["search_params"]

    def test_markdown_fence_stripped(self):
        """LLM wraps JSON in ```json ... ``` → still parses correctly."""
        llm = _fake_llm(
            '```json\n{"intent":"lookup","is_followup":false,"law_id":"LNO2023"}\n```'
        )
        fn = _build_classify_query(llm)
        result = fn(_make_state("Điều 5 Luật Nhà ở quy định gì?"))
        assert result["query_type"] == "lookup"
        assert result["search_params"]["law_id"] == "LNO2023"
