"""Pydantic validators/schemas for API data models (search, health, index)."""
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any

from app.models.chat_schemas import DocumentChunk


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
