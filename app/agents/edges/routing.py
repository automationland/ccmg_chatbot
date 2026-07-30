import logging
from typing import Literal

from app.agents.state import CCMGState
from app.config.settings import get_settings

logger = logging.getLogger(__name__)


def route_after_classify(state: CCMGState) -> Literal["retrieve", "generate_greeting", "generate_general_chat", "qa_convert_query", "execute_calculation_tool", "generate"]:
    query_type = state.get("query_type", "")
    if query_type == "greeting":
        target = "generate_greeting"
    elif query_type == "general_chat":
        target = "generate_general_chat"
    elif query_type == "qa":
        target = "qa_convert_query"
    elif query_type == "calculation":
        target = "execute_calculation_tool"
    elif query_type == "land_price":
        target = "generate"
    else:
        target = "retrieve"
    logger.info(f"[route] classify → {target}")
    return target


def route_after_qa_search(state: CCMGState) -> Literal["qa_format_result", "retrieve"]:
    result = state.get("qa_search_result")
    threshold = get_settings().qa_score_threshold

    if result and result.score >= threshold:
        logger.info(f"[route] qa_search → qa_format_result (score={result.score:.4f})")
        return "qa_format_result"

    logger.info(f"[route] qa_search → retrieve fallback (score={result.score if result else 'N/A'} < {threshold})")
    return "retrieve"


def route_after_grading(state: CCMGState) -> Literal["generate", "rewrite_query"]:
    is_initial_concept_followup = (
        state.get("is_followup") and
        state.get("query_type") == "concept" and
        state.get("retrieval_retry", 0) == 0
    )

    if is_initial_concept_followup:
        logger.info("[route] grade → rewrite_query (forced for concept follow-up context)")
        return "rewrite_query"

    if state.get("docs_relevant", False):
        logger.info("[route] grade → generate (summarize_history DISABLED)")
        return "generate"

    # QA: skip rewrite_query để giữ nguyên câu hỏi + options gốc
    if state.get("query_type") == "qa":
        logger.info("[route] grade → generate (qa bypass rewrite_query)")
        return "generate"

    if state.get("retrieval_retry", 0) >= 1:
        logger.info("[route] grade → generate (max retries reached, force generate)")
        return "generate"

    logger.info("[route] grade → rewrite_query (docs irrelevant, will retry)")
    return "rewrite_query"
