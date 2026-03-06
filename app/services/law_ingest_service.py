"""Pipeline service: law chunking + Qdrant ingest, separated for independent testing."""
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import json

from app.utils.law_chunker import LawChunker
from app.services.qdrant_service import QdrantManager
from app.core.logger import logger


class LawIngestionService:
    """
    Orchestrates the full law-document pipeline in two isolated steps:
      1. chunk()  — parse .docx → structured chunks + stats (no Qdrant needed)
      2. ingest() — embed chunks → upload to Qdrant
    """

    # ---------------------------------------------------------------------------
    # Step 1: Chunk only
    # ---------------------------------------------------------------------------

    def chunk(
        self,
        file_path: str,
        law_id: str,
        law_no: str = "",
        law_title: str = "",
        issued_date: str = "",
        effective_date: str = "",
        expiry_date: Optional[str] = None,
        signer: str = "",
        verbose: bool = True,
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """
        Parse a .docx law file and return structured chunks + stats.

        Returns:
            (chunks, stats) where chunks is a list of dicts with 'id', 'content', 'metadata'.
        """
        logger.info(f"Chunking law file: {file_path} (law_id={law_id})")
        chunker = LawChunker()
        chunks, stats = chunker.chunk_from_file(
            file_path=file_path,
            law_id=law_id,
            law_no=law_no,
            law_title=law_title,
            issued_date=issued_date,
            effective_date=effective_date,
            expiry_date=expiry_date,
            signer=signer,
            verbose=verbose,
        )
        logger.info(f"Chunked {len(chunks)} chunks for '{law_id}'")
        return chunks, stats

    # ---------------------------------------------------------------------------
    # Step 2: Upload to Qdrant
    # ---------------------------------------------------------------------------

    def upload(
        self,
        chunks: List[Dict[str, Any]],
        collection_name: Optional[str] = None,
    ) -> Tuple[str, int]:
        """
        Embed and upload chunks to Qdrant.

        Returns:
            (resolved_collection_name, total_points_in_collection)
        """
        qdrant = QdrantManager()
        target = collection_name.strip() if collection_name and collection_name.strip() else qdrant.collection_name
        logger.info(f"Uploading {len(chunks)} chunks to collection '{target}'")
        qdrant.index_law_chunks(chunks=chunks, collection_name=target)
        info = qdrant.get_collection_info(target)
        return target, info.get("points_count", 0)

    # ---------------------------------------------------------------------------
    # Utility: save chunks to JSON
    # ---------------------------------------------------------------------------

    def save_chunks(
        self,
        chunks: List[Dict[str, Any]],
        law_id: str,
        output_dir: str = "data",
    ) -> str:
        """
        Persist chunks to <output_dir>/<safe_law_id>_chunks.json.

        Returns:
            Absolute path string of the saved file.
        """
        data_dir = Path(output_dir)
        data_dir.mkdir(parents=True, exist_ok=True)
        safe_id = "".join(c if c.isalnum() else "_" for c in law_id)
        out_path = data_dir / f"{safe_id}_chunks.json"

        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(chunks, f, ensure_ascii=False, indent=2)

        logger.info(f"Saved {len(chunks)} chunks → {out_path}")
        return str(out_path)
