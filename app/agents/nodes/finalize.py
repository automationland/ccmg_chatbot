import logging

from langchain_core.messages import AIMessage

from app.agents.state import CCMGState

logger = logging.getLogger(__name__)


def finalize(state: CCMGState) -> dict:
    """Add the final answer as an AI message for checkpointer history."""
    generation = state.get("generation") or "Xin lỗi, tôi không thể trả lời câu hỏi này."
    logger.info(f"[finalize] generation length={len(generation)} chars")
    return {"messages": [AIMessage(content=generation)]}
