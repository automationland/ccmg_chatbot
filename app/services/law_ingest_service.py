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
        use_parent_child: bool = False,
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """
        Parse a .docx law file and return structured chunks + stats.
        Supports both single-tier and 2-tier (parent-child) chunking.

        Returns:
            (chunks, stats) where chunks is a list of dicts with 'id', 'content', 'metadata'.
        """
        logger.info(f"Chunking law file: {file_path} (law_id={law_id}, 2-tier={use_parent_child})")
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

        if use_parent_child:
            from app.services.chunker import chunk_article_to_parent_child
            # Group existing chunks by article to build parent-child structure
            article_map: Dict[str, List[Dict[str, Any]]] = {}
            for ch in chunks:
                art = str(ch.get("metadata", {}).get("article_no", ""))
                article_map.setdefault(art, []).append(ch)

            hierarchical_chunks: List[Dict[str, Any]] = []
            for art, art_chunks in article_map.items():
                combined_text = "\n".join(c.get("content", "") for c in art_chunks)
                first_meta = art_chunks[0].get("metadata", {})
                parent = chunk_article_to_parent_child(
                    raw_article_text=combined_text,
                    law_id=law_id,
                    article_no=art,
                    article_title=first_meta.get("article_title", ""),
                    chapter_title=first_meta.get("chapter_title", ""),
                    law_title=law_title or first_meta.get("law_title", ""),
                )
                for child in parent.children:
                    hierarchical_chunks.append(child.to_dict())

            if hierarchical_chunks:
                logger.info(f"2-Tier chunking produced {len(hierarchical_chunks)} child chunks with parent linkage")
                stats["hierarchical_child_count"] = len(hierarchical_chunks)
                stats["parent_article_count"] = len(article_map)
                chunks = hierarchical_chunks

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
