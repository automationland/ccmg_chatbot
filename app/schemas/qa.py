
"""Pydantic schemas for QA Collection (question-answer pairs) and QA search results."""
from typing import List, Literal, Optional
from pydantic import BaseModel, Field


class QAMetadata(BaseModel):
    """Metadata attached to a QA record — all fields are optional except law_id."""

    law_id: str = Field(..., description="Internal law identifier (e.g. LKDBDS2023)")
    article_no: Optional[str] = Field(None, description="Article number (e.g. '61')")
    clause_no: Optional[str] = Field(None, description="Clause number (e.g. '1')")
    effective_date: Optional[str] = Field(None, description="Effective date (YYYY-MM-DD)")
    expiry_date: Optional[str] = Field(None, description="Expiry date (YYYY-MM-DD), null if still valid")
    tags: Optional[List[str]] = Field(None, description="Keywords / legal terms related to this QA")
    created_at: Optional[str] = Field(None, description="Creation timestamp (ISO 8601)")
    updated_at: Optional[str] = Field(None, description="Last update timestamp (ISO 8601)")
    created_by: Optional[str] = Field(None, description="Admin username who created this record")
    term_label: Optional[str] = Field(None, description="Term label from MCQ data (Thuật ngữ column)")
    correct_letter: Optional[str] = Field(None, description="Correct answer letter for MCQ (A/B/C/D or ĐÚNG/SAI)")


class QARecord(BaseModel):
    """A single QA pair stored in MongoDB's qa_collection, ready to be served by the lookup layer."""

    id: Optional[str] = Field(None, alias="_id", description="MongoDB ObjectId as string")
    question: str = Field(..., description="User question or MCQ question text")
    answer: str = Field(..., description="Curated answer or legal explanation")
    metadata: QAMetadata = Field(..., description="Legal metadata for this QA record")
    review_status: Literal["pending", "approved", "rejected"] = Field(
        "pending",
        description="Admin review state: pending (awaiting review) | approved (live) | rejected (invalid)",
    )
    synced_to_qdrant: bool = Field(
        False,
        description="True when the question vector has been upserted into Qdrant ccmg_qa collection",
    )
    qdrant_id: Optional[str] = Field(
        None,
        description="Qdrant point ID — equals MongoDB _id string for idempotent upserts",
    )

    model_config = {"populate_by_name": True}


class QASearchResult(BaseModel):
    """A single hit returned by a dense vector search on the ccmg_qa Qdrant collection."""

    qa_id: str = Field(..., description="MongoDB ObjectId of the matched QA record")
    question: str = Field(..., description="Matched question text")
    answer: str = Field(..., description="Curated answer for this match")
    score: float = Field(..., description="Dense similarity score from Qdrant (0.0 – 1.0)")
    metadata: Optional[QAMetadata] = Field(None, description="Legal metadata attached to the QA record")
