"""Tests for rank-preserving context selection and citation verification."""

from types import SimpleNamespace
from unittest.mock import MagicMock

from app.agents.nodes import _build_generate
from app.agents.helpers.citation_check import flag_unverified_citations, UNVERIFIED_MARK


def _doc(i, law_id, article_no, score=0.5, law_title="Luật"):
    return {"id": str(i), "content": f"Điều {article_no}. nội dung {i}", "score": score,
            "metadata": {"law_id": law_id, "article_no": article_no, "law_title": law_title,
                         "exact_citation": f"Điều {article_no}"}}


def _llm(text):
    llm = MagicMock()
    llm.invoke.return_value = SimpleNamespace(content=text, usage_metadata=None, response_metadata={})
    return llm


class TestContextSelection:
    def test_top_ranked_docs_reach_llm_even_with_late_law_id(self):
        """8 docs: the 2 most relevant (LNO) come first but sort last alphabetically — must still be in context."""
        docs = [_doc(1, "LNO2023", 115), _doc(2, "LNO2023", 116)] + [_doc(i, "LCRT2022", i) for i in range(3, 9)]
        llm = _llm("ok")
        _build_generate(llm)({"query": "q", "query_type": "concept", "retrieved_docs": docs, "docs_relevant": True})
        user_msg = llm.invoke.call_args[0][0][1]["content"]
        assert "nội dung 1" in user_msg and "nội dung 2" in user_msg
        assert "nội dung 8" not in user_msg  # concept keeps top-6 only


class TestCitationCheck:
    ctx = [_doc(1, "LKDBDS2023", 26), _doc(2, "LDT2025", 22)]

    def test_known_citation_untouched(self):
        ans = "📌 **Căn cứ pháp lý:**\n📌 khoản 1, Điều 26 - Luật Kinh doanh bất động sản 2023"
        out, n = flag_unverified_citations(ans, self.ctx)
        assert n == 0 and out == ans

    def test_unknown_article_flagged(self):
        ans = "📌 khoản 2, Điều 4 - Luật Kinh doanh bất động sản 2023"
        out, n = flag_unverified_citations(ans, self.ctx)
        assert n == 1 and out.endswith(UNVERIFIED_MARK)

    def test_right_article_wrong_law_flagged(self):
        out, n = flag_unverified_citations("📌 Điều 26 - Luật Nhà ở 2023", self.ctx)
        assert n == 1

    def test_pattern_id_matches_qdrant_id_family(self):
        """_LAW_PATTERNS gives 'LDT' while Qdrant stores 'LDT2025'."""
        out, n = flag_unverified_citations("📌 Điều 22 - Luật Đầu tư 2025", self.ctx)
        assert n == 0

    def test_non_citation_lines_ignored(self):
        ans = "Theo Điều 99 thì ...\n> \"Điều 4 quy định\""
        assert flag_unverified_citations(ans, self.ctx) == (ans, 0)

    def test_bullet_citations_under_header_checked(self):
        ans = (
            "**Căn cứ pháp lý:**\n"
            "- khoản 1, Điều 26 - Luật Kinh doanh bất động sản 2023\n"
            "> \"trích dẫn\"\n"
            "- khoản 2, Điều 4 - Luật Kinh doanh bất động sản 2023"
        )
        out, n = flag_unverified_citations(ans, self.ctx)
        lines = out.split("\n")
        assert n == 1
        assert not lines[1].endswith(UNVERIFIED_MARK) and lines[3].endswith(UNVERIFIED_MARK)

    def test_bullets_outside_citation_block_ignored(self):
        ans = (
            "**Căn cứ pháp lý:**\n- Điều 26 - Luật Kinh doanh bất động sản 2023\n\n"
            "**Vì sao các phương án khác sai:**\n- B. Sai, Điều 99 quy định khác."
        )
        assert flag_unverified_citations(ans, self.ctx) == (ans, 0)


class TestExpandTopArticles:
    """Top-N articles in rank order are replaced by their full text (all clauses, legal order)."""

    @staticmethod
    def _chunk(law_id, art, clause, text, point=None):
        from app.schemas.chat import DocumentChunk
        return DocumentChunk(id=f"{law_id}-{art}-{clause}{point or ''}", content=f"Điều {art}. Tiêu đề {text}", score=1.0,
                             metadata={"law_id": law_id, "article_no": art, "clause_no": clause, "point_letter": point,
                                       "article_title": "Tiêu đề", "chunk_id": f"{law_id}-D{art}-K{clause}{point or ''}"})

    def _service(self, db):
        service = MagicMock()
        service.lookup_by_filter.side_effect = lambda filters, limit: SimpleNamespace(
            results=list(db.get((filters["law_id"], filters["article_no"]), [])))
        return service

    def _db(self):
        c = self._chunk
        return {
            ("LKDBDS2023", 9): [c("LKDBDS2023", 9, 3, "Khoản 3. ngoại lệ quy mô nhỏ"),
                                c("LKDBDS2023", 9, 1, "Khoản 1. phải thành lập doanh nghiệp")],
            ("LNO2023", 2): [c("LNO2023", 2, 1, "Khoản 1. định nghĩa")],
        }

    def _docs(self):
        return [
            {"id": "a", "content": "Khoản 1. phải thành lập doanh nghiệp", "score": 0.9,
             "metadata": {"law_id": "LKDBDS2023", "article_no": 9, "clause_no": 1, "chunk_id": "LKDBDS2023-D9-K1"}},
            {"id": "b", "content": "Khoản 1. định nghĩa", "score": 0.8,
             "metadata": {"law_id": "LNO2023", "article_no": 2, "clause_no": 1, "chunk_id": "LNO2023-D2-K1"}},
            {"id": "c", "content": "khác", "score": 0.7,
             "metadata": {"law_id": "LDS2015", "article_no": 5, "clause_no": 1}},
        ]

    def test_expands_top_n_with_all_clauses_in_order(self):
        from unittest.mock import patch
        from app.agents.helpers.article_fetch import expand_top_articles
        with patch("app.agents.helpers.article_fetch.get_search_service", return_value=self._service(self._db())):
            out = expand_top_articles(self._docs(), n_articles=1, max_chars=3000)
        assert [d["id"] for d in out] == ["a", "b", "c"]
        text = out[0]["content"]
        assert text.startswith("Điều 9. Tiêu đề") and text.count("Điều 9. Tiêu đề") == 1
        assert text.index("Khoản 1.") < text.index("Khoản 3.")  # exception clause now in context
        assert out[0]["metadata"]["expanded"] is True and out[0]["metadata"]["exact_citation"] == "Điều 9"
        assert out[1]["content"] == "Khoản 1. định nghĩa"  # not in top-1 → unchanged

    def test_budget_keeps_retrieved_clause(self):
        from unittest.mock import patch
        from app.agents.helpers.article_fetch import expand_top_articles
        with patch("app.agents.helpers.article_fetch.get_search_service", return_value=self._service(self._db())):
            out = expand_top_articles(self._docs()[:1], n_articles=1, max_chars=60)
        assert "phải thành lập doanh nghiệp" in out[0]["content"]

    def test_zero_disables(self):
        from app.agents.helpers.article_fetch import expand_top_articles
        docs = self._docs()
        assert expand_top_articles(docs, n_articles=0, max_chars=3000) is docs


def test_mcq_record_parser_handles_new_template():
    from app.agents.nodes.generate import _parse_markdown_to_qa_answer
    answer = (
        "🎯 **Đáp án đúng: B. 15%**\n\n"
        "📌 **Căn cứ pháp lý:**\n📌 điểm c, khoản 2, Điều 9 - Luật Kinh doanh bất động sản 2023\n"
        "> \"...không thấp hơn 15%...\"\n\n"
        "💡 **Giải thích:** Dự án từ 20 ha trở lên áp dụng mức 15%.\n\n"
        "**Vì sao các phương án khác sai:**\n- C. 20%: áp dụng cho dự án dưới 20 ha\n\n"
        "⚠️ **Bẫy thi:** Nhầm hai mốc 15% và 20%."
    )
    qa = _parse_markdown_to_qa_answer(answer)
    assert qa.correct_answer == "B. 15%"
    assert "Điều 9" in qa.term
    assert "mức 15%" in qa.explanation
    assert "dưới 20 ha" in qa.why_others_wrong
