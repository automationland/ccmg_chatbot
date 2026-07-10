import logging

from app.agents.state import CCMGState
from app.services.qdrant_qa_service import get_qa_service

logger = logging.getLogger(__name__)


def qa_search(state: CCMGState) -> dict:
    qa_query = state.get("qa_query_v2")
    if not qa_query:
        logger.info("[qa_search] no qa_query_v2, skipping")
        return {"qa_search_result": None}

    service = get_qa_service()
    results = service.search(qa_query)

    top = results[0] if results else None
    if top:
        logger.info(f"[qa_search] found result: score={top.score:.4f} letter={top.correct_letter}")
    else:
        logger.info("[qa_search] no results from Qdrant")
    return {"qa_search_result": top}
