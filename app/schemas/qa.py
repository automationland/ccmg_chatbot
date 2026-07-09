"""Pydantic models for QA ingestion and retrieval."""
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class QAData(BaseModel):
    """Represents a single row from the standardized CSV."""

    id: str = Field("", alias="ID")
    question: str = Field(..., alias="Question")
    options: str = Field("", alias="Options")
    correct_answer: str = Field("", alias="Correct Answer")
    topic: str = Field("", alias="Topic")
    explanation: str = Field("", alias="Explanation")
    term: str = Field("", alias="Term")
    term_content: str = Field("", alias="Term Content")
    reference: str = Field("", alias="Reference")

    model_config = {"populate_by_name": True}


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
    correct_answer: str = Field("", description="Best‑matching option text")
    correct_letter: str = Field("", description="Letter of the best‑matching option")
    explanation: str = Field("", description="Explanation text from payload")
    choices: List[Dict[str, Any]] = Field([], description="Each parsed option with its similarity score")
