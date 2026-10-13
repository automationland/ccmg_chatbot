"""Search service — wraps QdrantManager and returns typed schema responses."""
import time
from functools import lru_cache
from typing import Optional, Dict, Any, List, Set

from app.core.exceptions import ChatRetrievalError
from app.schemas.chat import DocumentChunk, CrossRefChunk
from app.schemas.data import SearchResponse
from app.services.qdrant_service import QdrantManager
from app.core.logger import logger


# Cross-reference fetch limits — tránh bùng nổ context LLM
MAX_CROSS_REFS_PER_CHUNK = 3   # Tối đa 3 điều dẫn chiếu / chunk
MAX_TOTAL_REFS = 6             # Tổng dẫn chiếu tối đa cho cả batch kết quả


class SearchService:
    """Handles document retrieval and maps results to SearchResponse."""

    def __init__(self):
        self.qdrant = QdrantManager()

    def search(
        self,
        query: str,
        top_k: Optional[int] = None,
        filters: Optional[Dict[str, Any]] = None,
        search_type: str = "hybrid",
        dense_candidates: Optional[int] = None,
        sparse_candidates: Optional[int] = None,
        rrf_candidates: Optional[int] = None,
        enrich_cross_refs: bool = True,
        collection_name: Optional[str] = None,
        vector_name: Optional[str] = None,
        sparse_vector_name: Optional[str] = None,
        use_colbert: Optional[bool] = None,
    ) -> SearchResponse:
        """
        Search for relevant documents and return a typed SearchResponse.

        Args:
            query: User's search query.
            top_k: Max number of results to return.
            filters: Optional metadata filters.
            search_type: Strategy – hybrid | dense | sparse | colbert
            dense_candidates: Stage-1 dense pool size (hybrid only)
            sparse_candidates: Stage-1 sparse pool size (hybrid only)
            rrf_candidates: Stage-2 RRF output size (hybrid only)
            enrich_cross_refs: Auto-fetch cross-referenced Điều and attach to chunks.

        Returns:
            SearchResponse with typed DocumentChunk list.
        """
        try:
            logger.info(f"Searching for: {query}")
            start_time = time.perf_counter()
            raw = self.qdrant.search(
                query=query,
                top_k=top_k,
                filter_conditions=filters,
                search_type=search_type,
                dense_candidates=dense_candidates,
                sparse_candidates=sparse_candidates,
                rrf_candidates=rrf_candidates,
                collection_name=collection_name,
                vector_name=vector_name,
                sparse_vector_name=sparse_vector_name,
                use_colbert=use_colbert,
            )
            chunks = [
                DocumentChunk(
                    id=str(doc["id"]),
                    content=doc["content"],
                    score=doc["score"],
                    metadata=doc["metadata"],
                )
                for doc in raw
            ]

            if enrich_cross_refs and chunks:
                self._enrich_with_cross_refs(chunks)

            execution_time = round(time.perf_counter() - start_time, 4)
            ref_count = sum(len(c.references or []) for c in chunks)
            logger.info(
                f"Search done: {len(chunks)} chunks, "
                f"search_type={search_type}, collection={collection_name or self.qdrant.collection_name}, "
                f"vector={vector_name or '-'}, refs={ref_count}, time={execution_time}s"
            )
            return SearchResponse(
                query=query,
                results=chunks,
                execution_time=execution_time,
                search_type=search_type,
            )
        except ChatRetrievalError:
            raise
        except Exception as exc:
            raise ChatRetrievalError(f"Search service failed: {exc}") from exc

    def _enrich_with_cross_refs(self, chunks: List[DocumentChunk]) -> None:
        """
        In-place: fetch cross_references cho tất cả chunks trong một batch call.

        Chiến lược:
          - Gom tất cả chunk_id cần fetch từ mọi chunk (có giới hạn)
          - Một lần gọi fetch_by_chunk_ids() duy nhất → tối thiểu latency
          - Phân phát kết quả lại cho từng chunk
        """
        ref_to_chunks: Dict[str, List[int]] = {}
        seen_ids: Set[str] = {c.id for c in chunks}

        for idx, chunk in enumerate(chunks):
            cross_refs: List[str] = chunk.metadata.get("cross_references") or []
            added = 0
            for ref_id in cross_refs:
                if added >= MAX_CROSS_REFS_PER_CHUNK:
                    break
                if ref_id in seen_ids:
                    continue
                ref_to_chunks.setdefault(ref_id, []).append(idx)
                seen_ids.add(ref_id)
                added += 1

        all_ref_ids = list(ref_to_chunks.keys())[:MAX_TOTAL_REFS]
        if not all_ref_ids:
            return

        fetched: Dict[str, Dict[str, Any]] = self.qdrant.fetch_by_chunk_ids(all_ref_ids)

        for ref_id in all_ref_ids:
            doc = fetched.get(ref_id)  # fetched keyed by chunk_id
            if not doc:
                continue
            ref_chunk = CrossRefChunk(
                id=ref_id,
                citation=doc["metadata"].get("exact_citation") or ref_id,
                content=doc["content"],
            )
            for chunk_idx in ref_to_chunks[ref_id]:
                chunk = chunks[chunk_idx]
                if chunk.references is None:
                    chunk.references = []
                chunk.references.append(ref_chunk)


    def lookup_by_filter(
        self,
        filters: Dict[str, Any],
        limit: int = 10,
        collection_name: Optional[str] = None,
    ) -> SearchResponse:
        """
        Exact payload lookup — no vector search, no embedding.

        Use for specific article lookups (e.g. Điều 158 LDS2015).
        Returns documents with score=1.0 (exact match).
        """
        try:
            logger.info(f"Lookup by filter: {filters}")
            start_time = time.perf_counter()
            raw = self.qdrant.scroll_by_filter(
                filter_conditions=filters,
                limit=limit,
                collection_name=collection_name,
            )
            execution_time = round(time.perf_counter() - start_time, 4)
            chunks = [
                DocumentChunk(
                    id=str(doc["id"]),
                    content=doc["content"],
                    score=doc["score"],
                    metadata=doc["metadata"],
                )
                for doc in raw
            ]
            return SearchResponse(
                query=f"lookup:{filters}",
                results=chunks,
                execution_time=execution_time,
                search_type="payload_filter",
            )
        except Exception as exc:
            raise ChatRetrievalError(f"Lookup by filter failed: {exc}") from exc


@lru_cache(maxsize=1)
def get_search_service() -> SearchService:
    """Singleton SearchService — use as FastAPI dependency."""
    return SearchService()
