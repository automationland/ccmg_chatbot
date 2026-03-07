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


class ChatError(Exception):
    """Base exception for chat-related failures."""

    def __init__(
        self,
        message: str = "Chat processing failed.",
        *,
        status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR,
        user_message: str | None = None,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.user_message = user_message or "Chat service is temporarily unavailable."


class ChatValidationError(ChatError):
    """Raised when a chat request is invalid."""

    def __init__(self, message: str = "Invalid chat request."):
        super().__init__(
            message,
            status_code=status.HTTP_400_BAD_REQUEST,
            user_message=message,
        )


class ChatPersistenceError(ChatError):
    """Raised when chat persistence fails."""

    def __init__(self, message: str = "Failed to persist chat history."):
        super().__init__(
            message,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            user_message="Chat history is temporarily unavailable.",
        )


class ChatRetrievalError(ChatError):
    """Raised when retrieval dependencies fail."""

    def __init__(self, message: str = "Failed to retrieve supporting documents."):
        super().__init__(
            message,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            user_message="Document retrieval is temporarily unavailable.",
        )


class ChatProcessingError(ChatError):
    """Raised when the agent cannot complete chat processing."""

    def __init__(self, message: str = "Failed to generate chat response."):
        super().__init__(
            message,
            status_code=status.HTTP_502_BAD_GATEWAY,
            user_message="Could not generate a chat response right now.",
        )
