"""Tests for the overview (tư vấn chung / tổng quan) nodes and the weak-context generate path."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.agents.nodes import overview_retrieve, _build_generate_overview, _build_generate
from app.schemas.chat import DocumentChunk


def _chunk(law_id, article_no, article_title, content, clause_no=None):
    return DocumentChunk(
        id=f"{law_id}-{article_no}-{clause_no}",
        content=content,
        score=1.0,
        metadata={
            "law_id": law_id, "law_title": f"Luật {law_id}", "law_no": "1/2023/QH15",
            "article_no": article_no, "article_title": article_title, "clause_no": clause_no,
        },
    )


_FAKE_DB = {
    ("LNO2023", 1): [
        _chunk("LNO2023", 1, "Phạm vi điều chỉnh", "Điều 1. Phạm vi điều chỉnh Khoản 2. Nội dung khoản 2", 2),
        _chunk("LNO2023", 1, "Phạm vi điều chỉnh", "Điều 1. Phạm vi điều chỉnh Khoản 1. Nội dung khoản 1", 1),
    ],
    ("LNO2023", 2): [_chunk("LNO2023", 2, "Giải thích từ ngữ", "Điều 2. Giải thích từ ngữ ...", 1)],
    ("LDD2024", 1): [_chunk("LDD2024", 1, "Phạm vi điều chỉnh", "Điều 1. Phạm vi điều chỉnh\nLuật này quy định...")],
    ("LDD2024", 2): [_chunk("LDD2024", 2, "Đối tượng áp dụng", "Điều 2. Đối tượng áp dụng Khoản 1. Cơ quan nhà nước", 1)],
}


def _fake_search_service():
    service = MagicMock()
    service.lookup_by_filter.side_effect = lambda filters, limit: SimpleNamespace(
        results=list(_FAKE_DB.get((filters["law_id"], filters["article_no"]), []))
    )
    return service


@patch("app.agents.helpers.article_fetch.get_search_service", side_effect=_fake_search_service)
class TestOverviewRetrieve:
    def test_fetches_scope_articles_and_skips_non_scope_article_2(self, _):
        out = overview_retrieve({"search_params": {"law_ids": ["LNO2023", "LDD2024"]}})
        ids = [d["id"] for d in out["retrieved_docs"]]
        assert ids == ["LNO2023_D1", "LDD2024_D1", "LDD2024_D2"]  # LNO2023 Điều 2 = Giải thích từ ngữ → bỏ

    def test_merges_clauses_in_order_with_single_header(self, _):
        out = overview_retrieve({"search_params": {"law_ids": ["LNO2023"]}})
        content = out["retrieved_docs"][0]["content"]
        assert content.count("Điều 1. Phạm vi điều chỉnh") == 1
        assert content.index("Khoản 1.") < content.index("Khoản 2.")
        assert out["retrieved_docs"][0]["metadata"]["exact_citation"] == "Điều 1"

    def test_missing_law_is_skipped(self, _):
        out = overview_retrieve({"search_params": {"law_ids": ["LCC2024", "LDD2024"]}})
        assert {d["metadata"]["law_id"] for d in out["retrieved_docs"]} == {"LDD2024"}

    def test_clears_stale_web_context(self, _):
        out = overview_retrieve({"search_params": {"law_ids": ["LDD2024"]}})
        assert out["web_text_blocks"] == [] and out["web_references"] == []


def _llm_returning(text):
    llm = MagicMock()
    llm.invoke.return_value = SimpleNamespace(content=text, usage_metadata=None, response_metadata={})
    return llm


class TestGenerateOverview:
    def test_no_docs_fallback(self):
        llm = _llm_returning("x")
        out = _build_generate_overview(llm)({"query": "tư vấn luật nhà đất", "retrieved_docs": []})
        assert "chưa có đủ dữ liệu" in out["generation"]
        llm.invoke.assert_not_called()

    def test_prompt_contains_scope_docs_and_overview_instruction(self):
        llm = _llm_returning("🎯 **Tổng quan:** ...")
        docs = [{"id": "LDD2024_D1", "content": "Điều 1. Phạm vi điều chỉnh\nLuật này quy định...", "score": 1.0,
                 "metadata": {"law_title": "Luật đất đai 2024", "law_no": "31/2024/QH15", "exact_citation": "Điều 1"}}]
        out = _build_generate_overview(llm)({"query": "tư vấn luật nhà đất", "retrieved_docs": docs})
        user_msg = llm.invoke.call_args[0][0][1]["content"]
        assert "Luật đất đai 2024 (31/2024/QH15) — Điều 1" in user_msg
        assert "TỔNG QUAN" in user_msg
        assert out["generation"].startswith("🎯 **Tổng quan:**")


class TestGenerateWeakContext:
    _docs = [{"id": "1", "content": "Điều 22. ...", "score": 0.5,
              "metadata": {"law_id": "LDT2025", "law_title": "Luật đầu tư 2025", "exact_citation": "Điều 22"}}]

    def test_irrelevant_concept_still_answers_with_caveat(self):
        llm = _llm_returning("🎯 **Kết luận trọng tâm:** ...")
        state = {"query": "câu hỏi", "query_type": "concept", "retrieved_docs": self._docs, "docs_relevant": False}
        out = _build_generate(llm)(state)
        assert "chưa có đủ dữ liệu" not in out["generation"]
        assert "có thể không khớp hoàn toàn" in llm.invoke.call_args[0][0][1]["content"]

    def test_irrelevant_qa_answers_with_caveat_but_is_not_persisted(self):
        """Exam question + weak context → answered with the caveat, but never saved as a QARecord."""
        llm = _llm_returning("**Đáp án đúng: B. ...**")
        state = {"query": "câu hỏi", "query_type": "qa", "retrieved_docs": self._docs, "docs_relevant": False}
        out = _build_generate(llm)(state)
        assert "chưa có đủ dữ liệu" not in out["generation"]
        assert "có thể không khớp hoàn toàn" in llm.invoke.call_args[0][0][1]["content"]
        assert "qa_record" not in out

    def test_relevant_context_has_no_caveat(self):
        llm = _llm_returning("ok")
        state = {"query": "câu hỏi", "query_type": "concept", "retrieved_docs": self._docs, "docs_relevant": True}
        _build_generate(llm)(state)
        assert "có thể không khớp hoàn toàn" not in llm.invoke.call_args[0][0][1]["content"]


class TestOverviewMarkdownTable:
    def test_postprocess_keeps_table_separator_and_splits_hr(self):
        from app.agents.helpers.sanitize import _postprocess_generated_answer
        text = (
            "📚 **Các văn bản chính:**\n\n| Văn bản | Số hiệu |\n|---|---|\n| Luật Nhà ở | 27/2023/QH15 |\n"
            "Kết thúc --- Hết"
        )
        out = _postprocess_generated_answer(text, "overview")
        assert "| Văn bản | Số hiệu |\n|---|---|\n| Luật Nhà ở | 27/2023/QH15 |" in out
        assert "\n\n---\n\nHết" in out


def test_postprocess_strips_leaked_prompt_heading():
    from app.agents.helpers.sanitize import _postprocess_generated_answer
    out = _postprocess_generated_answer("🔷 **CẤU TRÚC 4 KHỐI CHUẨN MỰC**\n\n🎯 **Kết luận trọng tâm:**\nNội dung", "concept")
    assert out.startswith("🎯 **Kết luận trọng tâm:**")


def test_postprocess_keeps_bold_subheading_on_its_own_line():
    from app.agents.helpers.sanitize import _postprocess_generated_answer
    out = _postprocess_generated_answer("Có các quyền sau:\n\n**1. Quyền:**\n* Thu phí", "concept")
    assert "sau:\n\n**1. Quyền:**" in out


def test_postprocess_joins_lone_bullet_with_bold_title():
    from app.agents.helpers.sanitize import _postprocess_generated_answer
    out = _postprocess_generated_answer("Ý chính\n-\n**Điều kiện:** có chứng chỉ", "concept")
    assert "- **Điều kiện:** có chứng chỉ" in out
