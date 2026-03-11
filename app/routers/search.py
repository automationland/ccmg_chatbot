"""API routes for document search operations."""
from fastapi import APIRouter, Depends, HTTPException

from app.schemas.data import SearchRequest, SearchResponse
from app.core.exceptions import ChatError
from app.dependencies import get_search_service_dependency
from app.services.search_service import SearchService
from app.core.logger import logger

router = APIRouter(prefix="/search", tags=["search"])


@router.post("/", response_model=SearchResponse)
async def search(
    request: SearchRequest,
    svc: SearchService = Depends(get_search_service_dependency),
) -> SearchResponse:
    """Search endpoint for document retrieval without LLM generation."""
    try:
        logger.info(f"Received search request: {request.query} with type {request.search_type}")
        return svc.search(
            query=request.query,
            top_k=request.top_k,
            filters=request.filters,
            search_type=request.search_type,
            dense_candidates=request.dense_candidates,
            sparse_candidates=request.sparse_candidates,
            rrf_candidates=request.rrf_candidates,
        )
    except ChatError as e:
        logger.warning(f"Search request failed safely: {e}")
        raise HTTPException(status_code=e.status_code, detail=e.user_message)
    except Exception as e:
        logger.error(f"Error in search endpoint: {e}")
        raise HTTPException(status_code=500, detail="Search service is temporarily unavailable.")
