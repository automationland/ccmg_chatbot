"""Search service — wraps QdrantManager and returns typed schema responses."""
import time
from functools import lru_cache
from typing import Optional, Dict, Any, List

from app.core.exceptions import ChatRetrievalError
from app.schemas.chat import DocumentChunk
from app.schemas.data import SearchResponse
from app.services.qdrant_service import QdrantManager
from app.core.logger import logger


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
                query=query,
                results=chunks,
                execution_time=execution_time,
                search_type=search_type,
            )
        except ChatRetrievalError:
            raise
        except Exception as exc:
            raise ChatRetrievalError(f"Search service failed: {exc}") from exc


    def lookup_by_filter(
        self,
        filters: Dict[str, Any],
        limit: int = 10,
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
