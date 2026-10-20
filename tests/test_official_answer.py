"""'Hỏi AI' from a test: the exam's official answer is matched by its text (options are shuffled in the
mini app) and the bot explains that answer instead of picking its own."""

from types import SimpleNamespace
from unittest.mock import MagicMock

from app.agents.edges.routing import route_after_qa_search
from app.agents.legal_agent import LegalAgent, _official_label
from app.agents.nodes import _build_generate

QUERY = (
    "Cá nhân kinh doanh BĐS quy mô nhỏ có phải thành lập doanh nghiệp không?\n"
    "A. Có, trong mọi trường hợp.\n"
    "B. Không, nhưng phải kê khai nộp thuế.\n"
    "C. Không, và được miễn thuế.\n"
    "D. Chỉ khi doanh thu trên 1 tỷ đồng."
)


def test_label_found_from_text_even_when_options_are_shuffled():
    assert _official_label(QUERY, "Không, nhưng phải kê khai nộp thuế.") == "B"
    assert _official_label(QUERY, "  không nhưng phải kê khai nộp thuế ") == "B"  # spacing / punctuation / case


def test_no_label_when_text_missing_or_not_an_option():
    assert _official_label(QUERY, None) == ""
    assert _official_label(QUERY, "") == ""
    assert _official_label(QUERY, "B") == ""  # an old mini-app build sends only the (shuffled) letter
    assert _official_label("Câu hỏi không có phương án", "Không, nhưng phải kê khai nộp thuế.") == ""


def test_graph_input_always_sets_the_field():
    with_answer = SimpleNamespace(query=QUERY, filters=None, correct_answer_text="Không, nhưng phải kê khai nộp thuế.")
    without = SimpleNamespace(query=QUERY, filters=None)
    assert LegalAgent._graph_input(with_answer)["exam_correct_answer"] == "B"
    assert LegalAgent._graph_input(without)["exam_correct_answer"] == ""


def test_official_answer_skips_stored_qa_answer():
    stored = SimpleNamespace(score=0.99)
    assert route_after_qa_search({"qa_search_result": stored, "exam_correct_answer": "B"}) == "retrieve"
    assert route_after_qa_search({"qa_search_result": stored, "exam_correct_answer": ""}) == "qa_format_result"


def _docs():
    return [{"id": "1", "content": "Điều 9. Cá nhân kinh doanh quy mô nhỏ ...", "score": 0.9,
             "metadata": {"law_id": "LKDBDS2023", "article_no": 9, "exact_citation": "khoản 3 Điều 9"}}]


def _prompt(state):
    llm = MagicMock()
    llm.invoke.return_value = SimpleNamespace(content="**Đáp án đúng: B. ...**", usage_metadata=None)
    _build_generate(llm)(state)
    return llm.invoke.call_args[0][0][1]["content"]


def test_generate_is_told_to_explain_the_official_answer():
    prompt = _prompt({"query": QUERY, "query_type": "qa", "retrieved_docs": _docs(), "docs_relevant": True,
                      "exam_correct_answer": "B"})
    assert "ĐÁP ÁN CHÍNH THỨC CỦA ĐỀ: phương án B" in prompt


def test_no_official_note_without_an_official_answer():
    prompt = _prompt({"query": QUERY, "query_type": "qa", "retrieved_docs": _docs(), "docs_relevant": True,
                      "exam_correct_answer": ""})
    assert "ĐÁP ÁN CHÍNH THỨC" not in prompt
