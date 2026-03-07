"""API routes for chat and RAG operations."""
from fastapi import APIRouter, Depends, HTTPException

from app.schemas.chat import ChatRequest, ChatResponse
from app.agents.legal_agent import LegalAgent, get_legal_agent
from app.core.exceptions import ChatError
from app.core.logger import logger

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("/", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    agent: LegalAgent = Depends(get_legal_agent),
) -> ChatResponse:
    """Chat endpoint using LegalAgent with persistent session history."""
    try:
        logger.info(f"Received chat request: {request.query} [Session: {request.session_id}]")

        result = await agent.process_message(request)

        return ChatResponse(**result)
    except ChatError as e:
        logger.warning(f"Chat request failed safely: {e}")
        raise HTTPException(status_code=e.status_code, detail=e.user_message)
    except Exception as e:
        logger.error(f"Error in chat endpoint: {e}")
        raise HTTPException(status_code=500, detail="Chat service is temporarily unavailable.")
