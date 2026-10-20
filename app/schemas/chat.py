"""Chat-specific Pydantic schemas for API requests and responses."""
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any


class CrossRefChunk(BaseModel):
    """A cross-referenced Điều fetched from Qdrant by chunk ID."""
    id: str = Field(..., description="Chunk ID of the referenced article")
    citation: str = Field(..., description="Display label, e.g. 'Điều 17'")
    content: str = Field(..., description="Full text of the referenced article")


class DocumentChunk(BaseModel):
    """Model for a document chunk."""
    id: str = Field(..., description="Document chunk ID")
    content: str = Field(..., description="Document content")
    score: float = Field(..., description="Relevance score")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Document metadata")
    references: Optional[List[CrossRefChunk]] = Field(
        default=None,
        description="Cross-referenced articles auto-fetched after initial search",
    )
    parent_content: Optional[str] = Field(
        default=None,
        description="Full text of the parent Điều (for Khoản/Điểm chunks)",
    )
    cross_encoder_score: Optional[float] = Field(
        default=None,
        description="Cross-encoder rerank score (0-10 scale, higher = better)",
    )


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
    correct_answer_text: Optional[str] = Field(
        None,
        description=(
            "Text of the exam's official correct option, sent when a learner asks about a question from a test. "
            "Matched against the 'A. …' lines of `query` (options are shuffled in the mini app, so a letter "
            "would be ambiguous); the bot then explains that answer instead of picking its own."
        ),
    )


class ChatResponse(BaseModel):
    """Response model for chat endpoint."""
    answer: str = Field(..., description="Generated answer")
    sources: List[DocumentChunk] = Field(default_factory=list, description="Source documents used")
    web_provider: str = Field(default="serpapi", description="Web search provider: 'serpapi' or 'tavily'")
    web_context: List[str] = Field(default_factory=list, description="Web context blocks")
    web_context_markdown: str = Field(default="", description="Merged markdown from web context")
    web_references: List[Dict[str, str]] = Field(default_factory=list, description="Compact web references for UI")
    query: str = Field(..., description="Original query")
    session_id: str = Field(..., description="Session ID for tracking history")
    user_id: Optional[str] = Field(None, description="User ID owning this session")
