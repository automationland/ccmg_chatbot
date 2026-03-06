"""
Law Chunker Service — wrapper service cho thuật toán chunking pháp điển.

Expose interface sạch để routers và scripts sử dụng:
    - chunk_from_file(): Chunk từ file .docx
    - chunk_from_text(): Chunk từ raw text
"""

from typing import List, Dict, Any, Optional, Tuple
from pathlib import Path
from app.core.logger import logger

from scripts.law.law_chunker import chunk_law_document
from scripts.law.docx_reader import read_docx


class LawChunkerService:
    """Service wrapper cho 2-pass law chunking algorithm."""

    def chunk_from_file(
        self,
        file_path: str,
        law_id: str,
        law_no: str = "",
        law_title: str = "",
        issued_date: str = "",
        effective_date: str = "",
        expiry_date: Optional[str] = None,
        signer: str = "",
        verbose: bool = False
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """
        Đọc file .docx và chunk thành texts theo cấu trúc pháp điển.

        Args:
            file_path: Đường dẫn đến file .docx
            law_id: ID tự đặt của văn bản (VD: "Luật hôn nhân gia đình 2014")
            law_no: Số hiệu luật (VD: "52/2014/QH13")
            law_title: Tên đầy đủ
            issued_date: Ngày ban hành (YYYY-MM-DD)
            effective_date: Ngày hiệu lực (YYYY-MM-DD)
            expiry_date: Ngày hết hiệu lực (optional)
            signer: Người ký
            verbose: In log chi tiết

        Returns:
            Tuple (chunks, stats)
        """
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")
        if path.suffix.lower() not in ['.docx', '.doc']:
            raise ValueError(f"Unsupported format: {path.suffix}. Only .docx/.doc allowed.")

        logger.info(f"Chunking file: {path.name}")
        text = read_docx(file_path, verbose=verbose)
        return self._chunk(
            text, law_id, law_no, law_title,
            issued_date, effective_date, expiry_date, signer, verbose
        )

    def chunk_from_text(
        self,
        text: str,
        law_id: str,
        law_no: str = "",
        law_title: str = "",
        issued_date: str = "",
        effective_date: str = "",
        expiry_date: Optional[str] = None,
        signer: str = "",
        verbose: bool = False
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """
        Chunk từ raw text.

        Args:
            text: Raw text văn bản luật
            law_id: ID tự đặt của văn bản
            (các params còn lại giống chunk_from_file)

        Returns:
            Tuple (chunks, stats)
        """
        if not text or not text.strip():
            raise ValueError("Text content is empty")

        logger.info(f"Chunking text (law_id={law_id}, {len(text):,} chars)")
        return self._chunk(
            text, law_id, law_no, law_title,
            issued_date, effective_date, expiry_date, signer, verbose
        )

    def _chunk(
        self,
        text: str,
        law_id: str,
        law_no: str,
        law_title: str,
        issued_date: str,
        effective_date: str,
        expiry_date: Optional[str],
        signer: str,
        verbose: bool
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """Internal: gọi thuật toán chunking."""
        chunks, stats = chunk_law_document(
            text=text,
            law_id=law_id,
            law_no=law_no,
            law_title=law_title,
            issued_date=issued_date,
            effective_date=effective_date,
            expiry_date=expiry_date,
            signer=signer,
            verbose=verbose
        )
        logger.info(
            f"Chunking complete: {stats['total_chunks']} chunks "
            f"(articles={stats['articles']}, clauses={stats['clauses']}, points={stats['points']})"
        )
        return chunks, stats


def get_law_chunker_service() -> LawChunkerService:
    """FastAPI dependency — trả về LawChunkerService instance."""
    return LawChunkerService()
