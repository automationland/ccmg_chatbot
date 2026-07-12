"""FastAPI router for QA Management — List, Get, and Update QA records."""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from app.dependencies import get_qa_mongo_repository, get_qdrant_qa_service
from app.repositories.qa_repository import QAMongoRepository
from app.schemas.qa import QARecord
from app.services.qdrant_qa_service import QdrantQAService

router = APIRouter(prefix="/qa", tags=["QA Management"])


@router.get("/records", response_model=List[QARecord], response_model_by_alias=False)
def list_qa_records(
    status: Optional[str] = Query(None, description="Filter by review_status"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
    repo: QAMongoRepository = Depends(get_qa_mongo_repository),
):
    """List QA records with optional status filter and pagination."""
    return repo.list_qas(status=status, skip=skip, limit=limit)


@router.get("/records/{qa_id}", response_model=QARecord, response_model_by_alias=False)
def get_qa_record(
    qa_id: str,
    repo: QAMongoRepository = Depends(get_qa_mongo_repository),
):
    """Get a single QA record by its ObjectId."""
    record = repo.get_qa(qa_id)
    if not record:
        raise HTTPException(status_code=404, detail="QA record not found")
    return record


@router.put("/records/{qa_id}", response_model=QARecord, response_model_by_alias=False)
def update_qa_record(
    qa_id: str,
    record: QARecord,
    repo: QAMongoRepository = Depends(get_qa_mongo_repository),
    qa_svc: QdrantQAService = Depends(get_qdrant_qa_service),
):
    """Replace an entire QA record by its ObjectId (admin full edit).

    If synced_to_qdrant is True and qdrant_id is not set, automatically
    index the QAData into Qdrant and store the returned point ID.
    """
    if record.synced_to_qdrant and not record.qdrant_id:
        try:
            qdrant_id = qa_svc.index_single_qa(record.data)
            record.qdrant_id = qdrant_id
        except Exception as e:
            raise HTTPException(status_code=502, detail=f"Failed to sync to Qdrant: {e}")

    ok = repo.replace_record(qa_id, record)
    if not ok:
        raise HTTPException(status_code=404, detail="QA record not found")
    updated = repo.get_qa(qa_id)
    assert updated is not None
    return updated
