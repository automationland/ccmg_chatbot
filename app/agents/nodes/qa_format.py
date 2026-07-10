import logging
import re

from app.agents.state import CCMGState
from app.agents.helpers.sanitize import _append_disclaimer

logger = logging.getLogger(__name__)


def _unwrap_pipes(text: str) -> str:
    """Replace | newline markers with actual newlines and clean up whitespace."""
    if not text:
        return text
    text = re.sub(r'\s*\|\s*', '\n', text)
    return text.strip()


def qa_format_result(state: CCMGState) -> dict:
    result = state.get("qa_search_result")
    if not result:
        return {"generation": None}

    payload = result.payload
    choices = result.choices
    correct_letter = result.correct_letter
    correct_answer = result.correct_answer
    explanation = result.explanation
    question = payload.get("Question", "")
    reference = payload.get("Reference", "")
    term = payload.get("Term", "")
    term_content = _unwrap_pipes(payload.get("Term Content", ""))
    explanation = _unwrap_pipes(explanation)

    parts = []

    if question:
        parts.append(f"**Câu hỏi:**\n{question}")

    if choices:
        lines = [f"{c['letter']}. {c['text']}" for c in choices]
        parts.append("**Các phương án:**\n" + "\n".join(lines))

    parts.append(f"**Đáp án đúng: {correct_letter}. {correct_answer}**")

    if explanation:
        parts.append(f"**Giải thích:**\n{explanation}")

    if reference:
        parts.append(f"**Căn cứ pháp lý:**\n\U0001F4CC {reference}")

    if term and term_content:
        parts.append(f"**Thuật ngữ liên quan:**\n{term}: {term_content}")

    answer = _append_disclaimer("\n\n".join(parts), "qa")
    logger.info(f"[qa_format] answer length={len(answer)} chars")
    return {"generation": answer}
