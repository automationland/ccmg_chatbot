"""Qdrant service for vector database operations."""
from typing import List, Dict, Any, Optional, Tuple
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    VectorParams,
    PointStruct,
    SparseVector,
    SparseVectorParams,
    MultiVectorConfig,
    MultiVectorComparator,
    HnswConfigDiff,
    Modifier,
    Prefetch,
    Fusion,
    FusionQuery,
    Filter,
    FieldCondition,
    MatchValue,
    MatchAny,
    PayloadSchemaType
)
from app.config.settings import get_settings
from app.services.embedding_service import EmbeddingService
from app.core.logger import logger
import uuid
import time

LAW_CHUNK_NAMESPACE = uuid.UUID(get_settings().LAW_CHUNK_NAMESPACE)
ALLOWED_SEARCH_TYPES = {"hybrid", "hybrid_rrf", "dense", "sparse", "colbert"}


class QdrantManager:
    """Manager for Qdrant vector database operations."""

    def __init__(self):
        """Initialize Qdrant client and embedding service."""
        self.settings = get_settings()

        # Load Qdrant connection info from Settings
        self.url = self.settings.qdrant_url
        self.api_key = self.settings.qdrant_api_key
        self.collection_name = self.settings.QDRANT_COLLECTION

        try:
            # Keep backward compatibility if timeout is not added in settings yet.
            timeout = getattr(self.settings, "qdrant_timeout_seconds", 60)
            self.client = QdrantClient(
                url=self.url,
                api_key=self.api_key,
                timeout=timeout
            )
            logger.info(f"Connected to Qdrant at {self.url}")
        except Exception as e:
            logger.error(f"Failed to connect to Qdrant: {e}")
            raise e

        # Delegate embedding sang EmbeddingService (minhquan6203, 768-dim)
        self._embedding_service: Optional[EmbeddingService] = None
        self._sparse_embedder = None
        self._colbert_embedder = None

    @property
    def embedding_service(self) -> EmbeddingService:
        """Lazy load embedding service."""
        if self._embedding_service is None:
            self._embedding_service = EmbeddingService()
        return self._embedding_service

    @property
    def vector_size(self) -> int:
        """Vector dimension từ embedding model (768)."""
        return self.embedding_service.dimension

    @property
    def dense_enabled(self) -> bool:
        return self.settings.enable_dense_vector

    @property
    def sparse_enabled(self) -> bool:
        return self.settings.enable_sparse_vector

    @property
    def colbert_enabled(self) -> bool:
        return self.settings.enable_colbert_vector

    def _load_sparse_embedder(self):
        """Lazy load sparse embedder (BM25)."""
        if self._sparse_embedder is None:
            try:
                from fastembed import SparseTextEmbedding  # pyright: ignore[reportMissingImports]
            except ImportError as exc:
                raise ImportError(
                    "fastembed is required for sparse vectors. Install with: pip install fastembed"
                ) from exc
            self._sparse_embedder = SparseTextEmbedding(model_name=self.settings.sparse_model)
        return self._sparse_embedder

    def _load_colbert_embedder(self):
        """Lazy load ColBERT embedder."""
        if self._colbert_embedder is None:
            try:
                from fastembed import LateInteractionTextEmbedding  # pyright: ignore[reportMissingImports]
            except ImportError as exc:
                raise ImportError(
                    "fastembed is required for ColBERT vectors. Install with: pip install fastembed"
                ) from exc
            self._colbert_embedder = LateInteractionTextEmbedding(model_name=self.settings.colbert_model)
        return self._colbert_embedder

    def _embed_sparse_batch(self, texts: List[str]) -> List[Dict[str, List[float]]]:
        """Encode texts to sparse BM25 vectors."""
        embedder = self._load_sparse_embedder()
        sparse_vectors = []
        for sparse_vec in embedder.embed(texts):
            sparse_vectors.append(
                {
                    "indices": sparse_vec.indices.tolist(),
                    "values": sparse_vec.values.tolist(),
                }
            )
        return sparse_vectors

    def _embed_colbert_batch(self, texts: List[str]) -> List[List[List[float]]]:
        """Encode texts to ColBERT token vectors."""
        embedder = self._load_colbert_embedder()
        colbert_vectors: List[List[List[float]]] = []
        for colbert_vec in embedder.embed(texts):
            colbert_vectors.append(colbert_vec.tolist())
        return colbert_vectors

    def _normalize_search_type(self, search_type: Optional[str]) -> str:
        """Normalize and validate search type."""
        normalized = (search_type or "hybrid").strip().lower()
        if normalized not in ALLOWED_SEARCH_TYPES:
            raise ValueError(
                f"Invalid search_type='{search_type}'. "
                f"Allowed values: {', '.join(sorted(ALLOWED_SEARCH_TYPES))}"
            )
        return normalized

    def _resolve_enabled_vectors(self, search_type: str) -> Tuple[bool, bool, bool]:
        """Resolve enabled vectors by search mode and global settings."""
        mode = self._normalize_search_type(search_type)
        use_dense = self.dense_enabled and mode in {"hybrid", "hybrid_rrf", "dense"}
        use_sparse = self.sparse_enabled and mode in {"hybrid", "hybrid_rrf", "sparse"}
        use_colbert = self.colbert_enabled and mode in {"hybrid", "colbert"}
        return use_dense, use_sparse, use_colbert

    def _build_vector_payload(
        self,
        idx: int,
        dense_embeddings: Optional[List[List[float]]],
        sparse_embeddings: Optional[List[Dict[str, List[float]]]],
        colbert_embeddings: Optional[List[List[List[float]]]],
    ) -> Dict[str, Any]:
        """Build Qdrant vector payload for one document/chunk."""
        vector_payload: Dict[str, Any] = {}
        if self.dense_enabled and dense_embeddings is not None:
            vector_payload[self.settings.dense_vector_name] = dense_embeddings[idx]
        if self.sparse_enabled and sparse_embeddings is not None:
            vector_payload[self.settings.sparse_vector_name] = SparseVector(
                indices=sparse_embeddings[idx]["indices"],
                values=sparse_embeddings[idx]["values"]
            )
        if self.colbert_enabled and colbert_embeddings is not None:
            vector_payload[self.settings.colbert_vector_name] = colbert_embeddings[idx]
        return vector_payload

    def _upsert_with_retry(
        self,
        collection_name: str,
        points: List[PointStruct],
        max_retries: int = 2
    ) -> None:
        """Upsert with lightweight retry for transient network timeouts."""
        for attempt in range(max_retries + 1):
            try:
                self.client.upsert(collection_name=collection_name, points=points)
                return
            except Exception as exc:
                if attempt >= max_retries:
                    raise
                wait_seconds = (attempt + 1) * 1.5
                logger.warning(
                    f"Upsert failed (attempt {attempt + 1}/{max_retries + 1}): {exc}. "
                    f"Retrying in {wait_seconds:.1f}s..."
                )
                time.sleep(wait_seconds)

    def _ensure_collection(self, collection_name: Optional[str] = None):
        """Create collection if it doesn't exist."""
        col = collection_name or self.collection_name
        collections = self.client.get_collections().collections
        collection_names = [c.name for c in collections]

        if col not in collection_names:
            vectors_config: Dict[str, VectorParams] = {}
            sparse_vectors_config = {}

            if self.dense_enabled:
                vectors_config[self.settings.dense_vector_name] = VectorParams(
                    size=self.vector_size,
                    distance=Distance.COSINE
                )

            if self.colbert_enabled:
                colbert_dim = len(self._embed_colbert_batch(["test colbert"])[0][0])
                vectors_config[self.settings.colbert_vector_name] = VectorParams(
                    size=colbert_dim,
                    distance=Distance.COSINE,
                    multivector_config=MultiVectorConfig(
                        comparator=MultiVectorComparator.MAX_SIM
                    ),
                    # ColBERT is primarily used for late interaction / rerank stage
                    hnsw_config=HnswConfigDiff(m=0),
                )

            if self.sparse_enabled:
                sparse_vectors_config[self.settings.sparse_vector_name] = SparseVectorParams(
                    modifier=Modifier.IDF
                )

            if not vectors_config and not sparse_vectors_config:
                raise ValueError("At least one vector type must be enabled.")

            logger.info(
                f"Creating collection: {col} "
                f"(dense={self.dense_enabled}, sparse={self.sparse_enabled}, colbert={self.colbert_enabled})"
            )
            self.client.create_collection(
                collection_name=col,
                vectors_config=vectors_config if vectors_config else None,
                sparse_vectors_config=sparse_vectors_config if sparse_vectors_config else None,
            )
            logger.info(f"Collection {col} created successfully")

    def _ensure_collection_on_init(self):
        """Gọi sau khi embedding service đã load (lazy)."""
        self._ensure_collection()

    def embed_text(self, text: str) -> List[float]:
        """Generate embedding for a single text."""
        return self.embedding_service.encode_single(text)

    def embed_batch(self, texts: List[str]) -> List[List[float]]:
        """Generate embeddings for multiple texts."""
        return self.embedding_service.encode(texts)

    def _build_law_point_id(self, chunk_id: Optional[str]) -> str:
        """Build a stable UUID string from chunk_id for idempotent upserts."""
        if not chunk_id:
            return str(uuid.uuid4())
        return str(uuid.uuid5(LAW_CHUNK_NAMESPACE, chunk_id))

    def index_documents(self, documents: List[Dict[str, Any]], batch_size: int = 100):
        """
        Index documents into Qdrant (generic format).

        Args:
            documents: List of dicts with 'content' field
            batch_size: Batch size for uploading
        """
        self._ensure_collection()
        total = len(documents)
        logger.info(f"Indexing {total} documents...")

        effective_batch_size = min(batch_size, 20) if self.colbert_enabled else batch_size
        for i in range(0, total, effective_batch_size):
            batch = documents[i:i + effective_batch_size]
            texts = [doc['content'] for doc in batch]
            dense_embeddings = self.embed_batch(texts) if self.dense_enabled else None
            sparse_embeddings = self._embed_sparse_batch(texts) if self.sparse_enabled else None
            colbert_embeddings = self._embed_colbert_batch(texts) if self.colbert_enabled else None

            points = []
            for idx, doc in enumerate(batch):
                point_id = str(uuid.uuid4())
                vector_payload = self._build_vector_payload(
                    idx=idx,
                    dense_embeddings=dense_embeddings,
                    sparse_embeddings=sparse_embeddings,
                    colbert_embeddings=colbert_embeddings,
                )
                if not vector_payload:
                    raise ValueError("No vectors produced for indexing. Check vector enable settings.")
                points.append(
                    PointStruct(
                        id=point_id,
                        vector=vector_payload,
                        payload=doc
                    )
                )

            self._upsert_with_retry(collection_name=self.collection_name, points=points)
            logger.info(f"Indexed {min(i + effective_batch_size, total)}/{total} documents")

    def index_law_chunks(
        self,
        chunks: List[Dict[str, Any]],
        collection_name: Optional[str] = None,
        batch_size: int = 50
    ):
        """
        Index law chunks với metadata pháp điển đầy đủ.

        Chunk format (từ law_chunker):
            {
                "id": "LDAT2024-D5-K2-a",
                "content": "...",
                "metadata": {
                    "law_no": "...", "law_id": "...", "chapter": "...",
                    "article_no": 5, "clause_no": 2, "point_letter": "a",
                    "exact_citation": "Điều 5 khoản 2 điểm a."
                }
            }

        Args:
            chunks: Danh sách chunks từ law_chunker
            collection_name: Collection đích (mặc định dùng settings)
            batch_size: Batch size
        """
        col = collection_name or self.collection_name
        self._ensure_collection(col)

        # Tạo payload indexes cho metadata pháp điển
        self._create_law_payload_indexes(col)

        total = len(chunks)
        logger.info(f"Indexing {total} law chunks into '{col}'...")

        effective_batch_size = min(batch_size, 20) if self.colbert_enabled else batch_size
        for i in range(0, total, effective_batch_size):
            batch = chunks[i:i + effective_batch_size]
            texts = [chunk['content'] for chunk in batch]
            dense_embeddings = self.embed_batch(texts) if self.dense_enabled else None
            sparse_embeddings = self._embed_sparse_batch(texts) if self.sparse_enabled else None
            colbert_embeddings = self._embed_colbert_batch(texts) if self.colbert_enabled else None

            points = []
            for idx, chunk in enumerate(batch):
                # Giữ chunk_id trong payload để phục vụ nghiệp vụ,
                # nhưng dùng UUID ổn định từ chunk_id cho Qdrant point id.
                raw_id = chunk.get('id', str(uuid.uuid4()))
                point_id = self._build_law_point_id(raw_id)
                vector_payload = self._build_vector_payload(
                    idx=idx,
                    dense_embeddings=dense_embeddings,
                    sparse_embeddings=sparse_embeddings,
                    colbert_embeddings=colbert_embeddings,
                )
                if not vector_payload:
                    raise ValueError("No vectors produced for indexing. Check vector enable settings.")

                # Payload = content + metadata + chunk_id gốc
                payload = {
                    'content': chunk['content'],
                    'chunk_id': raw_id,
                    **chunk.get('metadata', {})
                }

                points.append(
                    PointStruct(
                        id=point_id,
                        vector=vector_payload,
                        payload=payload
                    )
                )

            self._upsert_with_retry(collection_name=col, points=points)
            logger.info(f"Indexed {min(i + effective_batch_size, total)}/{total} law chunks")

        logger.info(f"Law chunks indexed successfully into '{col}'")

    def _create_law_payload_indexes(self, collection_name: str):
        """Tạo payload indexes để tối ưu search theo metadata pháp điển."""
        keyword_fields = ['chunk_id', 'law_id', 'law_no', 'law_title', 'chapter', 'section',
                          'article_title', 'point_letter', 'exact_citation', 'signer']
        integer_fields = ['article_no', 'clause_no', 'chapter_number']

        existing = self.client.get_collection(collection_name).payload_schema or {}

        for field in keyword_fields:
            if field not in existing:
                try:
                    self.client.create_payload_index(
                        collection_name=collection_name,
                        field_name=field,
                        field_schema=PayloadSchemaType.KEYWORD
                    )
                except Exception:
                    pass  # Index đã tồn tại

        for field in integer_fields:
            if field not in existing:
                try:
                    self.client.create_payload_index(
                        collection_name=collection_name,
                        field_name=field,
                        field_schema=PayloadSchemaType.INTEGER
                    )
                except Exception:
                    pass  # Index đã tồn tại

    def search(
        self,
        query: str,
        top_k: Optional[int] = None,
        filter_conditions: Optional[Dict[str, Any]] = None,
        search_type: str = "hybrid",
        dense_candidates: Optional[int] = None,
        sparse_candidates: Optional[int] = None,
        rrf_candidates: Optional[int] = None,
        collection_name: Optional[str] = None,
        vector_name: Optional[str] = None,
        sparse_vector_name: Optional[str] = None,
        use_colbert: Optional[bool] = None,
    ) -> List[Dict[str, Any]]:
        """
        Search for similar documents.

        Args:
            query: Search query text
            top_k: Final results to return
            filter_conditions: Optional metadata filters (VD: {"law_id": "LDAT2024"})
            search_type: Strategy – hybrid | dense | sparse | colbert
            dense_candidates: Stage-1 dense retrieval pool (hybrid only; default from settings)
            sparse_candidates: Stage-1 sparse retrieval pool (hybrid only; default from settings)
            rrf_candidates: Stage-2 RRF output passed to ColBERT (hybrid only; default from settings)
            sparse_vector_name: Override sparse vector name (e.g. "sparse" for MCQ/concept collections)
            use_colbert: Override ColBERT stage (False for collections without colbert vectors)

        Returns:
            List of search results with content and metadata
        """
        if top_k is None:
            top_k = self.settings.top_k
        col = collection_name or self.collection_name
        sparse_using = sparse_vector_name or self.settings.sparse_vector_name

        # Resolve pipeline sizes – caller overrides settings; fall back to settings defaults
        n_dense = dense_candidates if dense_candidates is not None else self.settings.hybrid_dense_candidates
        n_sparse = sparse_candidates if sparse_candidates is not None else self.settings.hybrid_sparse_candidates
        n_rrf = rrf_candidates if rrf_candidates is not None else self.settings.hybrid_rrf_candidates

        # Guards: each stage must produce at least top_k candidates
        n_dense = max(n_dense, top_k)
        n_sparse = max(n_sparse, top_k)
        n_rrf = max(n_rrf, top_k)

        # Determine which vectors to use based on search_type
        normalized_type = self._normalize_search_type(search_type)
        use_dense, use_sparse, use_colbert_resolved = self._resolve_enabled_vectors(normalized_type)
        if use_colbert is not None:
            use_colbert_resolved = use_colbert and self.colbert_enabled

        dense_query_vector = self.embed_text(query) if use_dense else None

        search_filter = None
        if filter_conditions:
            # MatchValue only accepts bool | int | str — skip nested dicts or None values
            conditions = [
                FieldCondition(key=key, match=MatchValue(value=value))
                for key, value in filter_conditions.items()
                if isinstance(value, (bool, int, str))
            ]
            if conditions:
                search_filter = Filter(must=conditions)
            else:
                logger.warning(f"All filter values were non-scalar, skipping filters: {filter_conditions}")

        # ── Multi-stage hybrid pipeline ───────────────────────────────────────
        # hybrid:
        #   Stage 1 – dense(N) + sparse(N) prefetch in parallel
        #   Stage 2 – RRF fusion → rrf_candidates (deduplication + ranking)
        #   Stage 3 – ColBERT rerank → final top_k
        #
        # dense / sparse / colbert – single-stage shortcut modes
        # ─────────────────────────────────────────────────────────────────────

        if vector_name:
            if dense_query_vector is None:
                dense_query_vector = self.embed_text(query)
            response = self.client.query_points(
                collection_name=col,
                query=dense_query_vector,
                using=vector_name,
                query_filter=search_filter,
                limit=top_k,
                with_payload=True,
            )

        elif normalized_type in ("hybrid", "hybrid_rrf"):
            # Determine which sub-stages are actually enabled
            has_dense = use_dense and dense_query_vector is not None
            has_sparse = use_sparse
            has_colbert = use_colbert_resolved

            if not has_dense and not has_sparse:
                raise ValueError(
                    "Hybrid search requires at least dense or sparse vectors to be enabled."
                )

            logger.debug(
                f"Hybrid search collection={col} dense={has_dense} sparse={has_sparse} "
                f"colbert={has_colbert} sparse_vector={sparse_using}"
            )

            # Stage 1 – build parallel retrieval prefetches
            stage1_prefetches: List[Prefetch] = []

            if has_dense:
                stage1_prefetches.append(
                    Prefetch(
                        query=dense_query_vector,
                        using=self.settings.dense_vector_name,
                        limit=n_dense,
                        filter=search_filter,
                    )
                )

            if has_sparse:
                sparse_query = self._embed_sparse_batch([query])[0]
                stage1_prefetches.append(
                    Prefetch(
                        query=SparseVector(
                            indices=sparse_query["indices"],
                            values=sparse_query["values"],
                        ),
                        using=sparse_using,
                        limit=n_sparse,
                        filter=search_filter,
                    )
                )

            if has_colbert and len(stage1_prefetches) >= 1:
                # Stage 2+3 – nested: RRF over stage1 → ColBERT rerank
                colbert_query = self._embed_colbert_batch([query])[0]

                if len(stage1_prefetches) == 1:
                    # Only one retriever, skip RRF, feed directly to ColBERT
                    response = self.client.query_points(
                        collection_name=col,
                        prefetch=stage1_prefetches,
                        query=colbert_query,
                        using=self.settings.colbert_vector_name,
                        limit=top_k,
                        with_payload=True,
                    )
                else:
                    # Stage 2: RRF fusion as inner prefetch, then ColBERT rerank
                    response = self.client.query_points(
                        collection_name=col,
                        prefetch=[
                            Prefetch(
                                prefetch=stage1_prefetches,
                                query=FusionQuery(fusion=Fusion.RRF),
                                limit=n_rrf,
                            )
                        ],
                        query=colbert_query,
                        using=self.settings.colbert_vector_name,
                        limit=top_k,
                        with_payload=True,
                    )
            elif len(stage1_prefetches) >= 2:
                # ColBERT disabled → Stage 1 + Stage 2 RRF (MCQ/concept collections)
                response = self.client.query_points(
                    collection_name=col,
                    prefetch=stage1_prefetches,
                    query=FusionQuery(fusion=Fusion.RRF),
                    limit=n_rrf,
                    with_payload=True,
                )
            else:
                # Single retriever, no ColBERT → direct query
                pf = stage1_prefetches[0]
                response = self.client.query_points(
                    collection_name=col,
                    query=pf.query,
                    using=pf.using,
                    query_filter=search_filter,
                    limit=top_k,
                    with_payload=True,
                )

        elif normalized_type == "dense":
            if not use_dense or dense_query_vector is None:
                raise ValueError("Dense search is disabled in settings.")
            response = self.client.query_points(
                collection_name=col,
                query=dense_query_vector,
                using=self.settings.dense_vector_name,
                query_filter=search_filter,
                limit=top_k,
                with_payload=True,
            )

        elif normalized_type == "sparse":
            if not use_sparse:
                raise ValueError("Sparse search is disabled in settings.")
            sparse_query = self._embed_sparse_batch([query])[0]
            response = self.client.query_points(
                collection_name=col,
                query=SparseVector(
                    indices=sparse_query["indices"],
                    values=sparse_query["values"],
                ),
                using=sparse_using,
                query_filter=search_filter,
                limit=top_k,
                with_payload=True,
            )

        else:  # colbert
            if not use_colbert_resolved:
                raise ValueError("ColBERT search is disabled in settings.")
            colbert_query = self._embed_colbert_batch([query])[0]
            response = self.client.query_points(
                collection_name=col,
                query=colbert_query,
                using=self.settings.colbert_vector_name,
                query_filter=search_filter,
                limit=top_k,
                with_payload=True,
            )

        return [
            {
                'id': str(point.id),
                'score': point.score,
                'content': self._payload_to_content(point.payload or {}),
                'metadata': {k: v for k, v in (point.payload or {}).items() if k != 'content'}
            }
            for point in response.points
        ]

    @staticmethod
    def _payload_to_content(payload: Dict[str, Any]) -> str:
        content = payload.get("content")
        if content:
            return str(content)

        question = payload.get("question")
        options = payload.get("options")
        answer_text = payload.get("answer_text")
        correct_answer = payload.get("correct_answer")
        explanation = payload.get("explanation")
        law_reference = payload.get("law_reference")

        parts: List[str] = []
        if question:
            parts.append(f"Question: {question}")

        if isinstance(options, dict):
            option_lines = [
                f"{letter}. {options.get(letter)}"
                for letter in ("A", "B", "C", "D", "E")
                if options.get(letter)
            ]
            if option_lines:
                parts.append("Options:\n" + "\n".join(option_lines))

        if answer_text:
            parts.append(f"Answer: {answer_text}")
        elif correct_answer:
            parts.append(f"Correct answer: {correct_answer}")

        if explanation:
            parts.append(f"Explanation: {explanation}")
        if law_reference:
            parts.append(f"Legal reference: {law_reference}")

        return "\n\n".join(parts)

    def scroll_by_filter(
        self,
        filter_conditions: Dict[str, Any],
        limit: int = 10,
        collection_name: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Retrieve documents by exact payload match (no vector search).

        Use for exact article lookups where we know law_id + article_no.
        Much faster than vector search — no embedding needed.

        Args:
            filter_conditions: Payload field matches (e.g. {"law_id": "LDS2015", "article_no": 158})
            limit: Max results to return.
            collection_name: Override collection name.

        Returns:
            List of matching documents with score=1.0 (exact match).
        """
        col = collection_name or self.collection_name

        conditions = [
            FieldCondition(key=key, match=MatchValue(value=value))
            for key, value in filter_conditions.items()
            if isinstance(value, (bool, int, str))
        ]
        if not conditions:
            logger.warning(f"scroll_by_filter: no valid filter conditions from {filter_conditions}")
            return []

        try:
            records, _ = self.client.scroll(
                collection_name=col,
                scroll_filter=Filter(must=conditions),
                limit=limit,
                with_payload=True,
                with_vectors=False,
            )
        except Exception as e:
            logger.error(f"Qdrant scroll failed: {e}")
            if hasattr(e, "status_code"):
                logger.error(f"Status code: {e.status_code}")
            if hasattr(e, "content"):
                logger.error(f"Response content: {e.content}")
            raise

        logger.info(f"scroll_by_filter: {len(records)} results for filters={filter_conditions}")
        return [
            {
                'id': str(record.id),
                'score': 1.0,
                'content': record.payload.get('content', ''),
                'metadata': {k: v for k, v in record.payload.items() if k != 'content'}
            }
            for record in records
        ]

    def fetch_by_chunk_ids(
        self,
        chunk_ids: List[str],
        collection_name: Optional[str] = None,
    ) -> Dict[str, Dict[str, Any]]:
        """
        Batch-fetch documents by their exact chunk IDs (no vector search).

        Used by _enrich_with_cross_refs to resolve cross-references
        without re-running semantic search.

        Args:
            chunk_ids: List of chunk IDs to retrieve.
            collection_name: Override collection name.

        Returns:
            Dict mapping chunk_id → doc dict. Missing IDs are simply absent.
        """
        col = collection_name or self.collection_name
        if not chunk_ids:
            return {}

        try:
            records, _ = self.client.scroll(
                collection_name=col,
                scroll_filter=Filter(
                    must=[
                        FieldCondition(key="chunk_id", match=MatchAny(any=chunk_ids))
                    ]
                ),
                limit=len(chunk_ids),
                with_payload=True,
                with_vectors=False,
            )
        except Exception as e:
            logger.error(f"Qdrant fetch_by_chunk_ids failed: {e}")
            return {}

        return {
            str(record.payload.get("chunk_id", str(record.id))): {
                'id': str(record.id),
                'score': 1.0,
                'content': record.payload.get('content', ''),
                'metadata': {k: v for k, v in record.payload.items() if k != 'content'},
            }
            for record in records
        }

    def delete_collection(self, collection_name: Optional[str] = None):
        """Delete the collection."""
        col = collection_name or self.collection_name
        self.client.delete_collection(collection_name=col)
        logger.info(f"Collection {col} deleted")

    def get_collection_info(self, collection_name: Optional[str] = None) -> Dict[str, Any]:
        """Get collection statistics."""
        col = collection_name or self.collection_name
        info = self.client.get_collection(collection_name=col)
        return {
            'name': col,
            'points_count': info.points_count,
            'status': str(info.status)
        }

    def get_uploaded_laws_stats(self, collection_name: Optional[str] = None) -> List[Dict[str, Any]]:
        """Get statistics of uploaded laws grouped by law_title."""
        col = collection_name or self.collection_name
        
        laws_stats = {}
        offset = None
        
        try:
            while True:
                # scroll returns a tuple: (records, next_page_offset)
                records, next_offset = self.client.scroll(
                    collection_name=col,
                    scroll_filter=None,
                    limit=1000,
                    with_payload=["law_title", "law_id"],
                    with_vectors=False,
                    offset=offset
                )
                
                for record in records:
                    payload = record.payload or {}
                    law_title = payload.get("law_title", "Unknown")
                    law_id = payload.get("law_id", "Unknown")
                    
                    if law_title not in laws_stats:
                        laws_stats[law_title] = {
                            "law_title": law_title,
                            "law_id": law_id,
                            "chunk_count": 0
                        }
                    laws_stats[law_title]["chunk_count"] += 1
                    
                if next_offset is None:
                    break
                offset = next_offset
                
            # Sort by law_title for consistent output
            return sorted(list(laws_stats.values()), key=lambda x: x["law_title"])
        except Exception as e:
            logger.error(f"Failed to get uploaded laws stats from Qdrant: {e}")
            return []
