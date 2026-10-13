import re

from app.agents.helpers.sanitize import _append_disclaimer


def _unwrap_pipes(text: str) -> str:
    if not text:
        return text
    text = re.sub(r'\s*\|\s*', '\n', text)
    return text.strip()


def _format_qa_answer(
    *,
    question: str = "",
    choices: list[dict] | None = None,
    correct_letter: str = "",
    correct_answer: str = "",
    explanation: str = "",
    reference: str = "",
    term: str = "",
    term_content: str = "",
    why_others_wrong: str = "",
) -> str:
    """Format QA fields into a user-facing markdown string.

    Used by both qa_format_result (bypass) and generate (fallback) paths.
    """
    parts = []

    if question:
        parts.append(f"**Câu hỏi:**\n{question}")

    if choices:
        lines = [f"{c['letter']}. {c['text']}" for c in choices]
        parts.append("**Các phương án:**\n" + "\n".join(lines))

    parts.append(f"**Đáp án đúng: {correct_letter}. {correct_answer}**")

    explanation = _unwrap_pipes(explanation)
    if explanation:
        parts.append(f"**Giải thích:**\n{explanation}")

    if reference:
        parts.append(f"**Căn cứ pháp lý:**\n📌 {reference}")

    term_content = _unwrap_pipes(term_content)
    if term and term_content:
        parts.append(f"**Thuật ngữ liên quan:**\n{term}: {term_content}")

    why_others_wrong = _unwrap_pipes(why_others_wrong)
    if why_others_wrong:
        parts.append(f"**Tại sao các đáp án khác sai:**\n{why_others_wrong}")

    return _append_disclaimer("\n\n".join(parts), "qa")
