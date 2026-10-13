"""Pydantic models for QA ingestion and retrieval."""
import re
from typing import Any, Dict, List, Literal, Optional
from bson import ObjectId
from pydantic import BaseModel, Field, field_validator


class QAData(BaseModel):
    """Represents a single row from the standardized CSV."""

    id: str = Field("", alias="ID")
    question: str = Field(..., alias="Question")
    options: Dict[str, str] = Field(default_factory=dict, alias="Options")
    correct_answer: str = Field("", alias="Correct Answer")
    topic: str = Field("", alias="Topic")
    explanation: str = Field("", alias="Explanation")
    term: str = Field("", alias="Term", description="Term label from MCQ data (Thuật ngữ column)")
    term_content: str = Field("", alias="Term Content")
    reference: str = Field("", alias="Reference")

    model_config = {"populate_by_name": True}

    @field_validator("options", mode="before")
    @classmethod
    def parse_options_string(cls, v: object) -> object:
        if isinstance(v, dict):
            return v
        if not isinstance(v, str):
            return v
        result: Dict[str, str] = {}
        for part in re.split(r"\s*\|\s*", v):
            part = part.strip()
            if not part:
                continue
            m = re.match(r"^([A-DĐE])[\.\)]\s*(.*)", part)
            if m:
                result[m.group(1)] = m.group(2).strip()
        return result


class QADataGroup(BaseModel):
    """A collection of QA rows — the data model passed to the ingest pipeline."""

    rows: List[QAData] = Field(..., description="List of QA rows to index")


class QAQueryV2(BaseModel):
    """User input for QA retrieval V2."""

    question: str = Field(..., description="User's question text")
    options: Dict[str, str] = Field(..., description="Dict mapping letter → option text, e.g. {\"A\": \"Tối thiểu 10%.\", ...}")
    top_k: Optional[int] = Field(None, description="Number of results to return")


class QASearchResult(BaseModel):
    """A single QA search result returned by Qdrant."""

    id: str = Field(..., description="Qdrant point ID")
    score: float = Field(..., description="Dense similarity score from Qdrant")
    payload: Dict[str, Any] = Field(..., description="Full QA row payload stored in Qdrant")
    question: str = Field("", description="Question text from the matched Qdrant point")
    correct_answer: str = Field("", description="Best‑matching option text")
    correct_letter: str = Field("", description="Letter of the best‑matching option")
    explanation: str = Field("", description="Explanation text from payload")
    choices: List[Dict[str, Any]] = Field([], description="Each parsed option with its similarity score")


class QAAnswer(BaseModel):
    """Structured output for LLM generate node (QA fallback path).

    Khớp với 4 phần trong prompt QA: đáp án đúng → căn cứ → giải thích → loại trừ.
    """
    correct_answer: str = Field(
        ...,
        description="Đáp án đúng kèm chữ cái, VD: 'C. Tối thiểu 20%'",
    )
    term: str = Field(
        ...,
        description="Căn cứ pháp lý: điều/khoản/điểm + tên luật, "
        "VD: 'khoản 1, Điều 9 - Luật Công chứng'",
    )
    explanation: str = Field(
        ...,
        description="Giải thích tại sao đáp án đúng, "
        "có trích dẫn nội dung điều luật từ RAG",
    )
    why_others_wrong: str = Field(
        "",
        description="Phân tích từng phương án sai: "
        "nêu rõ luật KHÔNG quy định nội dung đó, "
        "hoặc quy định khác với phương án",
    )


""" Schemas for QA record in MongoDB. These are used for Law team review before ingesting into Qdrant. The MongoDB schema is more permissive than the standardized CSV schema, allowing for additional fields and optional values. """
class QAMetadata(BaseModel):
    """Metadata attached to a QA record — all fields are optional except law_id."""

    law_id: str = Field(..., description="Internal law identifier (e.g. LKDBDS2023)")
    article_no: Optional[str] = Field(None, description="Article number (e.g. '61')")
    clause_no: Optional[str] = Field(None, description="Clause number (e.g. '1')")
    effective_date: Optional[str] = Field(None, description="Effective date (YYYY-MM-DD)")
    expiry_date: Optional[str] = Field(None, description="Expiry date (YYYY-MM-DD), null if still valid")
    topic: Optional[str] = Field(None, description="Topic number from CSV (e.g. '1', '2')")
    reference: Optional[str] = Field(None, description="Reference code from CSV (e.g. 'Luat_KDBDS')")
    tags: Optional[List[str]] = Field(None, description="Keywords / legal terms related to this QA")
    created_at: Optional[str] = Field(None, description="Creation timestamp (ISO 8601)")
    updated_at: Optional[str] = Field(None, description="Last update timestamp (ISO 8601)")
    created_by: Optional[str] = Field(None, description="Admin username who created this record")


class QARecord(BaseModel):
    """A single QA pair stored in MongoDB's qa_collection, ready to be served by the lookup layer."""

    id: Optional[str] = Field(None, alias="_id", description="MongoDB ObjectId as string")
    data : QAData = Field(..., description="The question, options, answer, explanation, and related fields")
    ai_answer : Optional[QAAnswer] = Field(None, description="The answer generated by the Legal AI model")
    metadata: Optional[QAMetadata] = Field(None, description="Legal metadata for this QA record")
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
    legal_ai_answered: bool = Field(
        False,
        description="True if the Legal AI has already answered this question in a chat session, need human review to verify correctness",
    )

    model_config = {"populate_by_name": True}

    @field_validator("id", mode="before")
    @classmethod
    def coerce_object_id(cls, v: object) -> object:
        if isinstance(v, ObjectId):
            return str(v)
        return v
