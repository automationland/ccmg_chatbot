"""API routes for data management — document upload and indexing."""
import os
import tempfile
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form

from app.schemas.data import (
    ChunkLawResponse, IngestLawResponse,
    LawDocumentForm,
)
from app.dependencies import get_law_ingest_service
from app.services.law_ingest_service import LawIngestionService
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
