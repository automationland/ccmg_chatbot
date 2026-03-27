"""Chat-specific Pydantic schemas for API requests and responses."""
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any


class DocumentChunk(BaseModel):
    """Model for a document chunk."""
    id: str = Field(..., description="Document chunk ID")
    content: str = Field(..., description="Document content")
    score: float = Field(..., description="Relevance score")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Document metadata")


class ChatRequest(BaseModel):
    """Request model for chat endpoint."""
    query: str = Field(..., description="User's question or query")
    user_id: Optional[str] = Field(
        None,
        description="User ID to associate this chat session with. Used to manage per-user sessions.",
    )
    session_id: Optional[str] = Field(
        None,
        description="Existing chat session ID. Leave empty to create a new session.",
    )
    top_k: int = Field(5, ge=1, le=20, description="Number of relevant documents to retrieve (default: 5)")
    filters: Optional[Dict[str, Any]] = Field(None, description="Metadata filters for search")


class ChatResponse(BaseModel):
    """Response model for chat endpoint."""
    answer: str = Field(..., description="Generated answer")
    sources: List[DocumentChunk] = Field(default_factory=list, description="Source documents used")
    web_context: List[str] = Field(default_factory=list, description="Web context blocks from SerpAPI")
    web_context_markdown: str = Field(default="", description="Merged markdown from SerpAPI context")
    web_references: List[Dict[str, str]] = Field(default_factory=list, description="Compact web references for UI")
    query: str = Field(..., description="Original query")
    session_id: str = Field(..., description="Session ID for tracking history")
    user_id: Optional[str] = Field(None, description="User ID owning this session")
