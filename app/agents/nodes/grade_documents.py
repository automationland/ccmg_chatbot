import logging

from app.agents.state import CCMGState
from app.agents.helpers.scoring import _compute_grade_threshold

logger = logging.getLogger(__name__)


def grade_documents(state: CCMGState) -> dict:
    """Relevance check based on top-1 score — no LLM call needed."""
    docs = state.get("retrieved_docs", [])

    if not docs:
        logger.info("[grade] no docs → irrelevant")
        return {"docs_relevant": False}

    scores = [d["score"] for d in docs if d.get("score") is not None]
    if not scores:
        logger.info("[grade] no scored docs → irrelevant")
        return {"docs_relevant": False}

    top1_score = max(scores)

    is_followup_initial = (
        bool(state.get("is_followup"))
        and state.get("retrieval_retry", 0) == 0
        and state.get("query_type") == "concept"
    )
    threshold, score_domain = _compute_grade_threshold(
        top1_score,
        is_followup_initial=is_followup_initial,
    )
    is_relevant = top1_score >= threshold

    logger.info(
        f"[grade] {len(docs)} docs | top1={top1_score:.3f} | "
        f"threshold={threshold:.3f} domain={score_domain} "
        f"followup_penalty={is_followup_initial} -> "
        f"{'relevant' if is_relevant else 'irrelevant'}"
    )
    return {"docs_relevant": is_relevant}
