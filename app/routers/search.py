"""API routes for document search operations."""
from fastapi import APIRouter, Depends, HTTPException

from app.schemas.data import SearchRequest, SearchResponse
from app.services.rag_service import RAGService
from app.dependencies import get_rag_service
from app.core.logger import logger

router = APIRouter(prefix="/search", tags=["search"])


@router.post("/", response_model=SearchResponse)
async def search(
    request: SearchRequest,
    svc: RAGService = Depends(get_rag_service),
) -> SearchResponse:
    """Search endpoint for document retrieval without LLM generation."""
    try:
        logger.info(f"Received search request: {request.query}")
        return svc.search(query=request.query, top_k=request.top_k, filters=request.filters)
    except Exception as e:
        logger.error(f"Error in search endpoint: {e}")
        raise HTTPException(status_code=500, detail=str(e))
