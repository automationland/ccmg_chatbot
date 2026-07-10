import logging

from app.agents.state import CCMGState
from app.agents.helpers.sanitize import _sanitize_query

logger = logging.getLogger(__name__)


def extract_query(state: CCMGState) -> dict:
    """Pull and sanitize the user query from the latest message."""
    messages = state.get("messages", [])
    raw_query = ""
    for msg in reversed(messages):
        if hasattr(msg, "content") and getattr(msg, "type", None) == "human":
            raw_query = msg.content
            break
        if isinstance(msg, dict) and msg.get("role") == "user":
            raw_query = msg["content"]
            break

    query = _sanitize_query(raw_query)

    if query != raw_query:
        logger.info(f"[extract_query] sanitized: '{raw_query[:50]}' → '{query[:50]}'")
    logger.info(f"[extract_query] query='{query[:100]}'")
    return {"query": query, "retrieval_retry": 0}
