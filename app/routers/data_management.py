"""API routes for data management — document upload and indexing."""
from fastapi import APIRouter, HTTPException
from app.models.data_models import IndexRequest, IndexResponse
from app.services.qdrant_service import QdrantManager
from scripts.text_processor import TextProcessor
from app.config.settings import get_settings
from loguru import logger

router = APIRouter(prefix="/data", tags=["data_management"])
qdrant_manager = QdrantManager()


@router.post("/index", response_model=IndexResponse)
async def index_documents(request: IndexRequest) -> IndexResponse:
    """
    Index documents into Qdrant.

    Args:
        request: Index request with documents to index

    Returns:
        Index response with status and count
    """
    try:
        logger.info(f"Received index request for {len(request.documents)} documents")

        settings = get_settings()
        processor = TextProcessor(
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap
        )

        # Process documents into chunks
        all_chunks = []
        for doc in request.documents:
            chunks = processor.process_document(doc)
            all_chunks.extend(chunks)

        # Index to Qdrant
        qdrant_manager.index_documents(all_chunks)

        return IndexResponse(
            status="success",
            indexed_count=len(all_chunks)
        )

    except Exception as e:
        logger.error(f"Error in index endpoint: {e}")
        raise HTTPException(status_code=500, detail=str(e))
