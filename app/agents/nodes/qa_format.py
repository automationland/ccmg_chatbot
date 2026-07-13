import logging

from app.agents.state import CCMGState
from app.agents.helpers.qa_formatter import _format_qa_answer

logger = logging.getLogger(__name__)


def qa_format_result(state: CCMGState) -> dict:
    result = state.get("qa_search_result")
    if not result:
        return {"generation": None}

    payload = result.payload

    answer = _format_qa_answer(
        question=payload.get("Question", ""),
        choices=result.choices,
        correct_letter=result.correct_letter,
        correct_answer=result.correct_answer,
        explanation=result.explanation,
        reference=payload.get("Reference", ""),
        term=payload.get("Term", ""),
        term_content=payload.get("Term Content", ""),
    )

    logger.info(f"[qa_format] answer length={len(answer)} chars")
    return {"generation": answer, "qa_answer": None, "qa_record": None}
