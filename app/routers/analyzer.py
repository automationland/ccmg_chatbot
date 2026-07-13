"""API routes for tool analyzer - test individual nodes/tools independently."""
from fastapi import APIRouter, Depends, HTTPException
from typing import Dict, Any, List, Optional

from app.agents.legal_agent import LegalAgent, get_legal_agent
from app.core.logger import logger

router = APIRouter(prefix="/analyzer", tags=["analyzer"])


@router.post("/rewrite")
async def rewrite_query_analyzer(
    request: Dict[str, Any],
    agent: LegalAgent = Depends(get_legal_agent),
) -> Dict[str, Any]:
    """
    Test rewrite_query node independently.

    Input JSON:
    {
        "query": "câu hỏi hiện tại",
        "history": [
            {"role": "user", "content": "..."},
            {"role": "assistant", "content": "..."}
        ]
    }

    Output JSON:
    {
        "original_query": "...",
        "rewritten_query": "...",
        "metadata": {...}
    }
    """
    try:
        query = request.get("query", "")
        history = request.get("history", [])

        if not query:
            raise HTTPException(status_code=400, detail="Missing 'query' field")

        logger.info(f"[Analyzer] Rewrite request for query: '{query[:100]}'")

        # Convert history to messages format
        messages = []
        for msg in history:
            if isinstance(msg, dict):
                role = msg.get("role", "")
                content = msg.get("content", "")
                if role in ["user", "assistant"]:
                    messages.append({"role": role, "content": content})

        # Add current query
        messages.append({"role": "user", "content": query})

        # Call rewrite logic directly
        from app.agents.nodes import _build_rewrite_query
        from app.agents.helpers.history import _build_history_context

        rewrite_func = _build_rewrite_query(agent.llm)

        # Create minimal state
        state = {
            "query": query,
            "messages": messages,
            "search_params": {},
            "retrieval_retry": 0,
        }

        # Execute rewrite
        result = rewrite_func(state)
        rewritten_query = result.get("query", query)

        logger.info(f"[Analyzer] Original: '{query[:80]}' → Rewritten: '{rewritten_query[:80]}'")

        # Build history context for metadata
        summary, recent_history = _build_history_context(messages, query)

        return {
            "original_query": query,
            "rewritten_query": rewritten_query,
            "metadata": {
                "history_length": len(history),
                "summary": summary or "",
                "recent_turns": len(recent_history),
            }
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[Analyzer] Rewrite failed: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Query rewrite failed: {str(e)}"
        )
