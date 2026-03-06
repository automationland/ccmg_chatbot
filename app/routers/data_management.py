"""API routes for data management — document upload and indexing."""
from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from typing import Optional
import tempfile
import os
from pathlib import Path

from app.models.data_models import IndexRequest, IndexResponse
from app.services.qdrant_service import QdrantManager
from app.services.law_chunker_service import LawChunkerService
from scripts.text_processor import TextProcessor
from app.config.settings import get_settings
from app.core.logger import logger
import json

router = APIRouter(prefix="/data", tags=["data_management"])
settings = get_settings()


def get_qdrant():
    return QdrantManager()


# ==================== EXISTING ENDPOINT ====================

@router.post("/index", response_model=IndexResponse)
async def index_documents(request: IndexRequest) -> IndexResponse:
    """
    Index documents into Qdrant (generic text chunking).

    Args:
        request: Index request with documents to index

    Returns:
        Index response with status and count
    """
    try:
        logger.info(f"Received index request for {len(request.documents)} documents")

        processor = TextProcessor(
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap
        )

        all_chunks = []
        for doc in request.documents:
            chunks = processor.process_document(doc)
            all_chunks.extend(chunks)

        get_qdrant().index_documents(all_chunks)

        return IndexResponse(status="success", indexed_count=len(all_chunks))

    except Exception as e:
        logger.error(f"Error in index endpoint: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ==================== LAW CHUNKING ENDPOINTS ====================

@router.post("/chunk-law")
async def chunk_law_document(
    file: UploadFile = File(..., description="File .docx văn bản luật"),
    law_id: str = Form(..., description="ID tự đặt (VD: 'Luật hôn nhân gia đình 2014')"),
    law_no: str = Form("", description="Số hiệu luật (VD: '52/2014/QH13')"),
    law_title: str = Form("", description="Tên đầy đủ của luật"),
    issued_date: str = Form("", description="Ngày ban hành (YYYY-MM-DD)"),
    effective_date: str = Form("", description="Ngày hiệu lực (YYYY-MM-DD)"),
    expiry_date: Optional[str] = Form(None, description="Ngày hết hiệu lực (optional)"),
    signer: str = Form("", description="Người ký"),
):
    """
    Upload file .docx và chunk thành các chunks theo cấu trúc pháp điển.

    Trả về danh sách chunks với metadata đầy đủ:
    Chương → Mục → Điều → Khoản → Điểm + exact_citation

    Returns:
        JSON với chunks và statistics
    """
    if not file.filename.endswith(('.docx', '.doc')):
        raise HTTPException(
            status_code=400,
            detail="Chỉ hỗ trợ file .docx hoặc .doc"
        )

    try:
        # Lưu file tạm
        suffix = Path(file.filename).suffix
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            content = await file.read()
            tmp.write(content)
            tmp_path = tmp.name

        logger.info(f"Processing law file: {file.filename} (law_id={law_id})")

        # Chunk document
        chunker = LawChunkerService()
        chunks, stats = chunker.chunk_from_file(
            file_path=tmp_path,
            law_id=law_id,
            law_no=law_no,
            law_title=law_title,
            issued_date=issued_date,
            effective_date=effective_date,
            expiry_date=expiry_date,
            signer=signer,
            verbose=True
        )

        # Save parsed chunks to data/law_chunks folder
        data_dir = Path("data/law_chunks")
        data_dir.mkdir(exist_ok=True)
        # Handle special characters in filename
        safe_law_id = "".join(c if c.isalnum() else "_" for c in law_id)
        out_filepath = data_dir / f"{safe_law_id}_chunks.json"
        
        with open(out_filepath, "w", encoding="utf-8") as f:
            json.dump(chunks, f, ensure_ascii=False, indent=2)
            
        logger.info(f"Saved {len(chunks)} chunks to {out_filepath}")

        return {
            "status": "success",
            "filename": file.filename,
            "law_id": law_id,
            "total_chunks": len(chunks),
            "stats": stats,
            "saved_file": str(out_filepath),
            "chunks": chunks
        }

    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Error chunking law document: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        # Xóa file tạm
        if 'tmp_path' in locals():
            try:
                os.unlink(tmp_path)
            except Exception:
                pass


@router.post("/ingest-law")
async def ingest_law_document(
    file: UploadFile = File(..., description="File .docx văn bản luật"),
    law_id: str = Form(..., description="ID tự đặt (VD: 'Luật hôn nhân gia đình 2014')"),
    law_no: str = Form("", description="Số hiệu luật"),
    law_title: str = Form("", description="Tên đầy đủ của luật"),
    issued_date: str = Form("", description="Ngày ban hành (YYYY-MM-DD)"),
    effective_date: str = Form("", description="Ngày hiệu lực (YYYY-MM-DD)"),
    expiry_date: Optional[str] = Form(None, description="Ngày hết hiệu lực"),
    signer: str = Form("", description="Người ký"),
    collection_name: Optional[str] = Form(None, description="Collection Qdrant (mặc định từ settings)")
):
    """
    Pipeline đầy đủ: Upload .docx → chunk theo pháp điển → embed (768-dim) → upload Qdrant.

    Chunk ID có cấu trúc: {law_id}-D{article_no}-K{clause_no}-{point_letter}
    VD: "Luật hôn nhân gia đình 2014-D5-K2-a"

    Returns:
        JSON với kết quả ingest
    """
    if not file.filename.endswith(('.docx', '.doc')):
        raise HTTPException(
            status_code=400,
            detail="Chỉ hỗ trợ file .docx hoặc .doc"
        )

    try:
        # Lưu file tạm
        suffix = Path(file.filename).suffix
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            content = await file.read()
            tmp.write(content)
            tmp_path = tmp.name

        logger.info(f"Ingesting law file: {file.filename} (law_id={law_id})")

        # Bước 1: Chunk
        chunker = LawChunkerService()
        chunks, stats = chunker.chunk_from_file(
            file_path=tmp_path,
            law_id=law_id,
            law_no=law_no,
            law_title=law_title,
            issued_date=issued_date,
            effective_date=effective_date,
            expiry_date=expiry_date,
            signer=signer
        )
        # Bước 1.5: Lưu parsed chunks ra file JSON
        data_dir = Path("data")
        data_dir.mkdir(exist_ok=True)
        safe_law_id = "".join(c if c.isalnum() else "_" for c in law_id)
        out_filepath = data_dir / f"{safe_law_id}_chunks.json"
        
        with open(out_filepath, "w", encoding="utf-8") as f:
            json.dump(chunks, f, ensure_ascii=False, indent=2)
        logger.info(f"Saved {len(chunks)} chunks to {out_filepath}")

        # Bước 2: Embed + Upload Qdrant
        qdrant = get_qdrant()
        
        # Dùng collection mặc định nếu không truyền hoặc truyền rỗng
        target_col = collection_name if collection_name and collection_name.strip() else qdrant.collection_name

        qdrant.index_law_chunks(
            chunks=chunks,
            collection_name=target_col
        )

        # Bước 3: Lấy thống kê collection
        col_info = qdrant.get_collection_info(target_col)

        return {
            "status": "success",
            "filename": file.filename,
            "law_id": law_id,
            "saved_file": str(out_filepath),
            "collection": target_col,
            "chunks_indexed": len(chunks),
            "chunking_stats": stats,
            "collection_total_points": col_info.get("points_count")
        }

    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Error ingesting law document: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if 'tmp_path' in locals():
            try:
                os.unlink(tmp_path)
            except Exception:
                pass
