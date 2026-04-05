"""Unit tests for `_postprocess_generated_answer` (markdown / newline cleanup)."""

from app.agents.graph import _postprocess_generated_answer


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


def test_inserts_break_before_lex_style_header() -> None:
    raw = "intro **Trả lời ngắn gọn:** tóm tắt"
    out = _postprocess_generated_answer(raw, "concept")
    assert "intro\n\n**Trả lời ngắn gọn:**" in out
