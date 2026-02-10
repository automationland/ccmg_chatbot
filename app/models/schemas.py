"""Pydantic models for API requests and responses."""
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any


class ChatRequest(BaseModel):
    """Request model for chat endpoint."""
    query: str = Field(..., description="User's question or query")
    top_k: Optional[int] = Field(None, description="Number of relevant documents to retrieve")
    filters: Optional[Dict[str, Any]] = Field(None, description="Metadata filters for search")


class DocumentChunk(BaseModel):
    """Model for a document chunk."""
    id: str = Field(..., description="Document chunk ID")
    content: str = Field(..., description="Document content")
    score: float = Field(..., description="Relevance score")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Document metadata")


class ChatResponse(BaseModel):
    """Response model for chat endpoint."""
    answer: str = Field(..., description="Generated answer")
    sources: List[DocumentChunk] = Field(default_factory=list, description="Source documents used")
    query: str = Field(..., description="Original query")


class SearchRequest(BaseModel):
    """Request model for search endpoint."""
    query: str = Field(..., description="Search query")
    top_k: Optional[int] = Field(None, description="Number of results to return")
    filters: Optional[Dict[str, Any]] = Field(None, description="Metadata filters")


class SearchResponse(BaseModel):
    """Response model for search endpoint."""
    query: str = Field(..., description="Original query")
    results: List[DocumentChunk] = Field(..., description="Search results")


class HealthResponse(BaseModel):
    """Response model for health check."""
    status: str = Field(..., description="Service status")
    version: str = Field(..., description="API version")
    qdrant_status: str = Field(..., description="Qdrant connection status")


class IndexRequest(BaseModel):
    """Request model for indexing documents."""
    documents: List[Dict[str, Any]] = Field(..., description="Documents to index")


class IndexResponse(BaseModel):
    """Response model for indexing."""
    status: str = Field(..., description="Indexing status")
    indexed_count: int = Field(..., description="Number of documents indexed")
