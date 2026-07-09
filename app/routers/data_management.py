"""API routes for data management — document upload and indexing."""
import os
import json
import tempfile
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form

from app.schemas.data import (
    ChunkLawResponse, IngestLawResponse,
    IngestChunkFileResponse, IngestQACsvResponse,
    LawDocumentForm, UploadedLawsResponse,
)
from app.dependencies import get_law_ingest_service, get_qdrant, get_qdrant_qa_service
from app.services.law_ingest_service import LawIngestionService
from app.services.qdrant_service import QdrantManager
from app.services.qdrant_qa_service import QdrantQAService
from app.config.settings import get_settings
from app.core.logger import logger

router = APIRouter(prefix="/data", tags=["data_management"])
settings = get_settings()


# ==================== Law Document Endpoints ====================

def _save_temp_file(file: UploadFile, content: bytes) -> str:
    """Write uploaded bytes to a temp file and return the path."""
    suffix = Path(file.filename).suffix
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(content)
        return tmp.name


def _remove_temp_file(path: str) -> None:
    try:
        os.unlink(path)
    except Exception:
        pass


@router.post("/chunk-law", response_model=ChunkLawResponse)
async def chunk_law_document(
    file: UploadFile = File(..., description="Law document (.docx)"),
    form: LawDocumentForm = Depends(),
    pipeline: LawIngestionService = Depends(get_law_ingest_service),
) -> ChunkLawResponse:
    """
    Upload a .docx law file → parse → return structured chunks.

    Does NOT upload to Qdrant. Use /ingest-law for the full pipeline.
    """
    if not file.filename.endswith(('.docx', '.doc')):
        raise HTTPException(status_code=400, detail="Only .docx / .doc files are supported")

    tmp_path: Optional[str] = None
    try:
        content = await file.read()
        tmp_path = _save_temp_file(file, content)

        chunks, stats = pipeline.chunk(
            file_path=tmp_path,
            law_id=form.law_id,
            law_no=form.law_no,
            law_title=form.law_title,
            issued_date=form.issued_date,
            effective_date=form.effective_date,
            expiry_date=form.expiry_date,
            signer=form.signer,
            verbose=True,
        )
        saved_file = pipeline.save_chunks(chunks, form.law_id, output_dir=settings.law_chunks_dir)

        return ChunkLawResponse(
            status="success",
            filename=file.filename,
            law_id=form.law_id,
            total_chunks=len(chunks),
            saved_file=saved_file,
            stats=stats,
            chunks=chunks,
        )

    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Error chunking law document: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if tmp_path:
            _remove_temp_file(tmp_path)


@router.post("/ingest-law", response_model=IngestLawResponse)
async def ingest_law_document(
    file: UploadFile = File(..., description="Law document (.docx)"),
    form: LawDocumentForm = Depends(),
    collection_name: Optional[str] = Form(None, description="Target Qdrant collection"),
    pipeline: LawIngestionService = Depends(get_law_ingest_service),
) -> IngestLawResponse:
    """
    Full pipeline: Upload .docx → chunk → embed (768-dim) → upload to Qdrant.
    """
    if not file.filename.endswith(('.docx', '.doc')):
        raise HTTPException(status_code=400, detail="Only .docx / .doc files are supported")

    tmp_path: Optional[str] = None
    try:
        content = await file.read()
        tmp_path = _save_temp_file(file, content)

        # Step 1: chunk
        chunks, stats = pipeline.chunk(
            file_path=tmp_path,
            law_id=form.law_id,
            law_no=form.law_no,
            law_title=form.law_title, 
            issued_date=form.issued_date,
            effective_date=form.effective_date,
            expiry_date=form.expiry_date,
            signer=form.signer,
        )

        # Step 1.5: persist chunks to disk
        saved_file = pipeline.save_chunks(chunks, form.law_id, output_dir=settings.data_dir)

        # Step 2: embed + upload
        target_col, total_points = pipeline.upload(chunks, collection_name)

        return IngestLawResponse(
            status="success",
            filename=file.filename,
            law_id=form.law_id,
            saved_file=saved_file,
            collection=target_col,
            chunks_indexed=len(chunks),
            chunking_stats=stats,
            collection_total_points=total_points,
        )

    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Error ingesting law document: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if tmp_path:
            _remove_temp_file(tmp_path)


@router.post("/ingest-chunks-file", response_model=IngestChunkFileResponse)
async def ingest_chunk_file(
    file: UploadFile = File(..., description="Chunk JSON file"),
    collection_name: Optional[str] = Form(None, description="Target Qdrant collection"),
    pipeline: LawIngestionService = Depends(get_law_ingest_service),
) -> IngestChunkFileResponse:
    """
    Upload chunk JSON file -> upload chunks to Qdrant.
    This endpoint skips DOCX chunking and ingests pre-chunked data directly.
    """
    if not file.filename.endswith(".json"):
        raise HTTPException(status_code=400, detail="Only .json chunk files are supported")

    try:
        content = await file.read()
        payload = json.loads(content.decode("utf-8"))
        if not isinstance(payload, list):
            raise HTTPException(status_code=400, detail="Chunk JSON must be a list of chunk objects")
        if not payload:
            raise HTTPException(status_code=400, detail="Chunk JSON is empty")

        first = payload[0]
        metadata = first.get("metadata", {}) if isinstance(first, dict) else {}
        law_id = metadata.get("law_id") or first.get("id", "UNKNOWN").split("-")[0]

        target_col, total_points = pipeline.upload(payload, collection_name)
        return IngestChunkFileResponse(
            status="success",
            filename=file.filename,
            law_id=law_id,
            collection=target_col,
            chunks_indexed=len(payload),
            collection_total_points=total_points,
        )
    except HTTPException:
        raise
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid JSON file")
    except Exception as e:
        logger.error(f"Error ingesting chunk file: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/ingest-qa-csv", response_model=IngestQACsvResponse)
async def ingest_qa_csv(
    file: UploadFile = File(..., description="QA CSV file with 'Câu Hỏi' column"),
    svc: QdrantQAService = Depends(get_qdrant_qa_service),
) -> IngestQACsvResponse:
    """Upload a QA CSV file -> embed 'Câu Hỏi' column -> index into Qdrant QA collection."""
    if not file.filename.endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only .csv files are supported")

    tmp_path: Optional[str] = None
    try:
        content = await file.read()
        tmp_path = _save_temp_file(file, content)
        svc.index_csv(tmp_path)
        info = svc.client.get_collection(svc.collection_name)
        return IngestQACsvResponse(
            status="success",
            filename=file.filename,
            collection=svc.collection_name,
            rows_indexed=info.points_count,
        )
    except Exception as e:
        logger.error(f"Error ingesting QA CSV: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if tmp_path:
            _remove_temp_file(tmp_path)


@router.delete("/reset-qa-collection")
async def reset_qa_collection(
    svc: QdrantQAService = Depends(get_qdrant_qa_service),
):
    """Drop and recreate the QA collection."""
    try:
        svc.client.delete_collection(collection_name=svc.collection_name)
        svc._ensure_collection()
        return {"status": "success", "collection": svc.collection_name}
    except Exception as e:
        logger.error(f"Error resetting QA collection: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/uploaded-laws", response_model=UploadedLawsResponse)
async def get_uploaded_laws(
    qdrant: QdrantManager = Depends(get_qdrant),
    collection_name: Optional[str] = None
) -> UploadedLawsResponse:
    """
    Get statistics of all laws uploaded to Qdrant grouped by law_title.
    """
    try:
        col = collection_name or settings.QDRANT_COLLECTION
        stats = qdrant.get_uploaded_laws_stats(collection_name=col)
        
        total_laws = len(stats)
        total_chunks = sum(stat["chunk_count"] for stat in stats)
        
        return UploadedLawsResponse(
            status="success",
            total_laws=total_laws,
            total_chunks=total_chunks,
            collection_name=col,
            laws=stats
        )
    except Exception as e:
        logger.error(f"Error fetching uploaded laws from Qdrant: {e}")
        raise HTTPException(status_code=500, detail=str(e))
