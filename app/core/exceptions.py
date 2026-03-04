"""Custom application exceptions."""
from fastapi import HTTPException
from starlette import status


class DocumentNotFoundError(HTTPException):
    """Raised when a requested document is not found."""
    def __init__(self, doc_id: str):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{doc_id}' not found"
        )


class QdrantConnectionError(HTTPException):
    """Raised when Qdrant connection fails."""
    def __init__(self, detail: str = "Failed to connect to Qdrant"):
        super().__init__(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=detail
        )


class EmbeddingError(Exception):
    """Raised when embedding generation fails."""
    pass


class LLMGenerationError(Exception):
    """Raised when LLM generation fails."""
    pass
