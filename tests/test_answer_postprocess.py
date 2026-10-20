"""Unit tests for `_postprocess_generated_answer` and `_append_disclaimer`."""

from app.agents.helpers.sanitize import _postprocess_generated_answer, _append_disclaimer


def test_inserts_paragraph_break_before_second_pin() -> None:
    pin = "\U0001f4cc"
    raw = f"a) end.{pin} khoản 2"
    out = _postprocess_generated_answer(raw, "concept")
    assert f"end.\n\n{pin}" in out


def test_strips_markdown_http_links_keeps_anchor() -> None:
    raw = "Căn cứ [Điều 64](https://example.com/x) quy định."
    out = _postprocess_generated_answer(raw, "mcq")
    assert "https://" not in out
    assert "[Điều 64]" not in out
    assert "Điều 64" in out


def test_strips_empty_markdown_link_with_url() -> None:
    raw = "Xem [](https://lexcentra.ai/path) thêm."
    out = _postprocess_generated_answer(raw, "concept")
    assert "https://" not in out


def test_horizontal_rule_on_own_line() -> None:
    raw = "summary --- next"
    out = _postprocess_generated_answer(raw, "concept")
    assert "\n\n---\n\n" in out


def test_strips_leading_bare_list_number_prefix() -> None:
    raw = "1.\n\n**Trả lời ngắn gọn:** Tóm tắt"
    out = _postprocess_generated_answer(raw, "concept")
    assert out.startswith("**Trả lời ngắn gọn:**")
    assert "1." not in out


def test_inserts_break_before_lex_style_header() -> None:
    raw = "intro **Trả lời ngắn gọn:** tóm tắt"
    out = _postprocess_generated_answer(raw, "concept")
    assert "intro\n\n**Trả lời ngắn gọn:**" in out


# ── _append_disclaimer tests ──────────────────────────────────────────────────

def test_disclaimer_appended_for_mcq() -> None:
    raw = "**Đáp án đúng: [B]**\n\n**Giải thích:** B đúng."
    out = _append_disclaimer(raw, "mcq")
    assert "Q-Broker AI" in out
    assert out.endswith("không thay thế tư vấn của luật sư.")


def test_disclaimer_appended_for_lookup() -> None:
    raw = "**Trả lời ngắn gọn:** Khái niệm bất động sản."
    out = _append_disclaimer(raw, "lookup")
    assert "Q-Broker AI" in out
    assert "không thay thế tư vấn của luật sư" in out


def test_disclaimer_appended_for_concept() -> None:
    raw = "Bất động sản là..."
    out = _append_disclaimer(raw, "concept")
    assert "Q-Broker AI" in out


def test_disclaimer_not_appended_for_greeting() -> None:
    raw = "Xin chào! Tôi là trợ lý CCMG."
    out = _append_disclaimer(raw, "greeting")
    assert "Q-Broker AI" not in out


def test_disclaimer_not_appended_for_general_chat() -> None:
    raw = "Xin lỗi, tôi chỉ hỗ trợ ôn thi CCMG."
    out = _append_disclaimer(raw, "general_chat")
    assert "Q-Broker AI" not in out


def test_disclaimer_not_duplicated_when_llm_added_it() -> None:
    # LLM may add its own disclaimer — code must not duplicate it
    raw = "Câu trả lời.\n\n---\n\nTrên đây là kết quả tra cứu của QBroker AI để bạn tham khảo."
    out = _append_disclaimer(raw, "mcq")
    assert out.count("QBroker AI") == 1


def test_mcq_splits_answer_from_can_cu() -> None:
    raw = "**Đáp án đúng: [B]**Căn cứ pháp lý:**"
    out = _postprocess_generated_answer(raw, "mcq")
    # both bolds stay valid markdown (the old expectation left "**Đáp án đúng: [B]" unclosed)
    assert "**Đáp án đúng: [B]**\n\n**Căn cứ pháp lý:**" in out


def test_mcq_splits_giai_thich_after_quote() -> None:
    raw = "> d) Tài sản khác.**Giải thích:** Vì sao B đúng."
    out = _postprocess_generated_answer(raw, "mcq")
    assert "khác.\n\n**Giải thích:**" in out


def test_mcq_splits_tai_sao_sai_after_explanation() -> None:
    raw = "Đáp án B khớp Điều 107.**Tại sao các đáp án khác sai:**\n- [A]:"
    out = _postprocess_generated_answer(raw, "mcq")
    assert "107.\n\n**Tại sao các đáp án khác sai:**" in out


def test_new_disclaimer_not_duplicated() -> None:
    raw = "Câu trả lời.\n\n---\n\nThông tin tham khảo từ Q-Broker AI, không thay thế tư vấn của luật sư."
    assert _append_disclaimer(raw, "concept") == raw


def test_icon_stays_attached_to_header() -> None:
    raw = "Câu trả lời.\n\n📌 **Căn cứ pháp lý:**\n- Điều 9"
    assert "📌 **Căn cứ pháp lý:**" in _postprocess_generated_answer(raw, "concept")


def test_plain_header_after_list_gets_own_paragraph() -> None:
    raw = "- Ý cuối cùng.**Căn cứ pháp lý:**\n- khoản 1, Điều 64"
    assert "Ý cuối cùng.\n\n**Căn cứ pháp lý:**" in _postprocess_generated_answer(raw, "concept")
