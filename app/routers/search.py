"""API routes for search operations."""
from fastapi import APIRouter, HTTPException
from app.models.data_models import SearchRequest, SearchResponse
from app.models.chat_schemas import DocumentChunk
from app.services.qdrant_service import QdrantManager
from app.core.logger import logger

router = APIRouter(prefix="/search", tags=["search"])
qdrant_manager = QdrantManager()


@router.post("/", response_model=SearchResponse)
async def search(request: SearchRequest) -> SearchResponse:
    """
    Search endpoint for document retrieval only (no LLM generation).

    Args:
        request: Search request with query and optional parameters

    Returns:
        Search results with relevant documents
    """
    try:
        logger.info(f"Received search request: {request.query}")

        # Search documents
        results = qdrant_manager.search(
            query=request.query,
            top_k=request.top_k,
            filter_conditions=request.filters
        )

        # Format results
        formatted_results = [
            DocumentChunk(
                id=doc['id'],
                content=doc['content'],
                score=doc['score'],
                metadata=doc['metadata']
            )
            for doc in results
        ]

        return SearchResponse(
            query=request.query,
            results=formatted_results
        )

    except Exception as e:
        logger.error(f"Error in search endpoint: {e}")
        raise HTTPException(status_code=500, detail=str(e))
