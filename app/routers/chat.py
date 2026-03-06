"""API routes for chat and RAG operations."""
from fastapi import APIRouter, Depends, HTTPException

from app.schemas.chat import ChatRequest, ChatResponse
from app.services.rag_service import RAGService
from app.dependencies import get_rag_service
from app.core.logger import logger

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("/", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    svc: RAGService = Depends(get_rag_service),
) -> ChatResponse:
    """Chat endpoint for RAG-based question answering."""
    try:
        logger.info(f"Received chat request: {request.query}")
        return svc.chat(query=request.query, top_k=request.top_k, filters=request.filters)
    except Exception as e:
        logger.error(f"Error in chat endpoint: {e}")
        raise HTTPException(status_code=500, detail=str(e))
