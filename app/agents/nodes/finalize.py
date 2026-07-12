import logging

from langchain_core.messages import AIMessage

from app.agents.state import CCMGState
from app.config.settings import get_settings
from app.repositories.qa_repository import QAMongoRepository

logger = logging.getLogger(__name__)


def _insert_qa_record(state: CCMGState) -> None:
    """Insert QARecord into MongoDB if present."""
    qa_record = state.get("qa_record")
    if qa_record is None:
        logger.info("qa_record is None, no QARecord to save")
        return

    qa_answer = state.get("qa_answer")
    if qa_answer is None:
        logger.info("qa_answer is None, no QARecord to save")
        return

    settings = get_settings()
    try:
        repo = QAMongoRepository(
            mongo_url=settings.mongodb_url,
            database_name=settings.mongodb_database,
            collection_name=settings.mongodb_qa_collection,
            timeout_ms=settings.mongodb_timeout_ms,
        )
        qa_id = repo.insert_qa(qa_record)
        logger.info(f"[finalize] QARecord saved: {qa_id}")
        repo.close()
    except Exception as exc:
        logger.warning(f"[finalize] failed to save QARecord: {exc}")


def finalize(state: CCMGState) -> dict:
    """Add the final answer as an AI message for checkpointer history."""
    _insert_qa_record(state)

    generation = state.get("generation") or "Xin lỗi, tôi không thể trả lời câu hỏi này."
    logger.info(f"[finalize] generation length={len(generation)} chars")
    return {"messages": [AIMessage(content=generation)]}
