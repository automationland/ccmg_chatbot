"""API routes for chat and RAG operations."""
from fastapi import APIRouter, HTTPException
from app.models.schemas import ChatRequest, ChatResponse, DocumentChunk
from app.services.rag_service import RAGService
from loguru import logger

router = APIRouter(prefix="/chat", tags=["chat"])
rag_service = RAGService()


@router.post("/", response_model=ChatResponse)
async def chat(request: ChatRequest) -> ChatResponse:
    """
    Chat endpoint for RAG-based question answering.
    
    Args:
        request: Chat request with query and optional parameters
        
    Returns:
        Chat response with answer and sources
    """
    try:
        logger.info(f"Received chat request: {request.query}")
        
        # Perform RAG
        result = rag_service.chat(
            query=request.query,
            top_k=request.top_k,
            filters=request.filters
        )
        
        # Format sources
        sources = [
            DocumentChunk(
                id=doc['id'],
                content=doc['content'],
                score=doc['score'],
                metadata=doc['metadata']
            )
            for doc in result['sources']
        ]
        
        return ChatResponse(
            answer=result['answer'],
            sources=sources,
            query=result['query']
        )
        
    except Exception as e:
        logger.error(f"Error in chat endpoint: {e}")
        raise HTTPException(status_code=500, detail=str(e))
