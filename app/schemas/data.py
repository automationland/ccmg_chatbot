"""Pydantic validators/schemas for API data models (search, health, index)."""
from dataclasses import dataclass, field
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
from fastapi import Form

from app.schemas.chat import DocumentChunk


class SearchRequest(BaseModel):
    """Request model for search endpoint."""
    query: str = Field(..., description="Search query")
    top_k: Optional[int] = Field(None, description="Number of results to return")
    filters: Optional[Dict[str, Any]] = Field(None, description="Metadata filters")
    search_type: Optional[str] = Field("hybrid", description="Search strategy (hybrid, dense, sparse, colbert)")
    dense_candidates: Optional[int] = Field(None, description="Dense retrieval candidates (hybrid only, default from settings)")
    sparse_candidates: Optional[int] = Field(None, description="Sparse retrieval candidates (hybrid only, default from settings)")
    rrf_candidates: Optional[int] = Field(None, description="RRF fusion candidates before ColBERT rerank (hybrid only, default from settings)")


class SearchResponse(BaseModel):
    """Response model for search endpoint."""
    query: str = Field(..., description="Original query")
    results: List[DocumentChunk] = Field(..., description="Search results")
    execution_time: Optional[float] = Field(None, description="Search execution time in seconds")
    search_type: Optional[str] = Field(None, description="Search strategy used")


class HealthResponse(BaseModel):
    """Response model for health check."""
    status: str = Field(..., description="Overall service status: healthy | degraded")
    version: str = Field(..., description="API version")
    qdrant_status: str = Field(..., description="Qdrant connection status")
    mongodb_status: str = Field(..., description="MongoDB connection status")


# ==================== Law Form DTO ====================

@dataclass
class LawDocumentForm:
    """
    Shared Form-data DTO for law document endpoints.
    Use via FastAPI's Depends(): `form: LawDocumentForm = Depends()`
    """
    law_id: str = field(default=Form(..., description="Internal law ID"))
    law_no: str = field(default=Form("", description="Official law number"))
    law_title: str = field(default=Form("", description="Full law title"))
    issued_date: str = field(default=Form("", description="Issue date (YYYY-MM-DD)"))
    effective_date: str = field(default=Form("", description="Effective date (YYYY-MM-DD)"))
    expiry_date: Optional[str] = field(default=Form(None, description="Expiry date (optional)"))
    signer: str = field(default=Form("", description="Signatory"))


# ==================== Law Chunking / Ingestion Schemas ====================

class LawChunkMetadata(BaseModel):
    """Metadata attached to a single law chunk."""
    law_no: str = Field("", description="Law number (e.g. 52/2014/QH13)")
    law_id: str = Field("", description="Internal law identifier")
    law_title: str = Field("", description="Full law title")
    chapter: str = Field("", description="Chapter title")
    article_no: Optional[int] = Field(None, description="Article number")
    clause_no: Optional[int] = Field(None, description="Clause number")
    point_letter: Optional[str] = Field(None, description="Point letter (a, b, c, ...)")
    exact_citation: str = Field("", description="Exact legal citation string")


class LawChunk(BaseModel):
    """A single structural chunk from a law document."""
    id: str = Field(..., description="Unique chunk ID (e.g. LDAT2024-D5-K2-a)")
    content: str = Field(..., description="Text content of the chunk")
    metadata: LawChunkMetadata = Field(..., description="Structural metadata")


class LawChunkingStats(BaseModel):
    """Statistics produced by the law chunker."""
    total_chunks: int = Field(..., description="Total number of chunks produced")
    chapters: int = Field(0, description="Number of chapters found")
    articles: int = Field(0, description="Number of articles found")
    clauses: int = Field(0, description="Number of clauses found")
    points: int = Field(0, description="Number of points found")


class ChunkLawResponse(BaseModel):
    """Response model for POST /data/chunk-law."""
    status: str = Field(..., description="Operation status")
    filename: str = Field(..., description="Original uploaded filename")
    law_id: str = Field(..., description="Law identifier used for chunking")
    total_chunks: int = Field(..., description="Number of chunks produced")
    saved_file: str = Field(..., description="Path to saved JSON chunks file")
    stats: Dict[str, Any] = Field(..., description="Chunking statistics")
    chunks: List[Dict[str, Any]] = Field(..., description="All produced chunks")


class IngestLawResponse(BaseModel):
    """Response model for POST /data/ingest-law."""
    status: str = Field(..., description="Operation status")
    filename: str = Field(..., description="Original uploaded filename")
    law_id: str = Field(..., description="Law identifier")
    saved_file: str = Field(..., description="Path to saved JSON chunks file")
    collection: str = Field(..., description="Target Qdrant collection name")
    chunks_indexed: int = Field(..., description="Number of chunks uploaded to Qdrant")
    chunking_stats: Dict[str, Any] = Field(..., description="Chunking statistics")
    collection_total_points: Optional[int] = Field(None, description="Total points in collection after ingest")


class IngestChunkFileResponse(BaseModel):
    """Response model for POST /data/ingest-chunks-file."""
    status: str = Field(..., description="Operation status")
    filename: str = Field(..., description="Original uploaded chunk filename")
    law_id: str = Field(..., description="Law identifier resolved from chunk metadata")
    collection: str = Field(..., description="Target Qdrant collection name")
    chunks_indexed: int = Field(..., description="Number of chunks uploaded to Qdrant")
    collection_total_points: Optional[int] = Field(None, description="Total points in collection after ingest")


class UploadedLawStat(BaseModel):
    """Statistics for a single uploaded law."""
    law_title: str = Field(..., description="Full law title")
    law_id: str = Field(..., description="Internal law identifier")
    chunk_count: int = Field(..., description="Number of chunks for this law")


class UploadedLawsResponse(BaseModel):
    """Response model for tracking uploaded laws."""
    status: str = Field(..., description="Operation status")
    total_laws: int = Field(..., description="Total number of distinct laws")
    total_chunks: int = Field(..., description="Total number of chunks across all laws")
    collection_name: str = Field(..., description="Qdrant collection name")
    laws: List[UploadedLawStat] = Field(..., description="List of uploaded laws statistics")


class IngestQACsvResponse(BaseModel):
    """Response model for POST /data/ingest-qa-csv."""
    status: str = Field(..., description="Operation status")
    filename: str = Field(..., description="Original uploaded filename")
    collection: str = Field(..., description="Target Qdrant collection name")
    rows_indexed: int = Field(..., description="Number of QA rows uploaded to Qdrant")
