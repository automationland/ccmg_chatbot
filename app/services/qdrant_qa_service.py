"""Service for indexing and searching QA pairs in Qdrant."""
import csv
import uuid
from functools import lru_cache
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
    Filter as QdrantFilter,
    FieldCondition,
    MatchValue,
)

from app.config.settings import get_settings
from app.services.embedding_service import EmbeddingService
from app.core.logger import logger


QUESTION_COLUMN = "Question"


class QdrantQAService:
    """Index and search QA pairs from CSV into a dedicated Qdrant collection."""

    def __init__(self):
        self.settings = get_settings()
        self.collection_name = self.settings.qdrant_qa_collection

        self.client = QdrantClient(
            url=self.settings.qdrant_url,
            api_key=self.settings.qdrant_api_key,
        )
        self._embedding_service: Optional[EmbeddingService] = None
        self._sparse_embedder = None
        self._colbert_embedder = None

    @property
    def embedding_service(self) -> EmbeddingService:
        if self._embedding_service is None:
            self._embedding_service = EmbeddingService()
        return self._embedding_service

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
        if self._sparse_embedder is None:
            try:
                from fastembed import SparseTextEmbedding
            except ImportError as exc:
                raise ImportError(
                    "fastembed is required for sparse vectors. Install with: pip install fastembed"
                ) from exc
            self._sparse_embedder = SparseTextEmbedding(model_name=self.settings.sparse_model)
        return self._sparse_embedder

    def _load_colbert_embedder(self):
        if self._colbert_embedder is None:
            try:
                from fastembed import LateInteractionTextEmbedding
            except ImportError as exc:
                raise ImportError(
                    "fastembed is required for ColBERT vectors. Install with: pip install fastembed"
                ) from exc
            self._colbert_embedder = LateInteractionTextEmbedding(model_name=self.settings.colbert_model)
        return self._colbert_embedder

    def _embed_sparse_batch(self, texts: List[str]) -> List[Dict[str, List[float]]]:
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
        embedder = self._load_colbert_embedder()
        colbert_vectors: List[List[List[float]]] = []
        for colbert_vec in embedder.embed(texts):
            colbert_vectors.append(colbert_vec.tolist())
        return colbert_vectors

    def _ensure_collection(self):
        collections = self.client.get_collections().collections
        if self.collection_name not in [c.name for c in collections]:
            vectors_config: Dict[str, VectorParams] = {}
            sparse_vectors_config = {}

            if self.dense_enabled:
                vectors_config[self.settings.dense_vector_name] = VectorParams(
                    size=self.embedding_service.dimension,
                    distance=Distance.COSINE,
                )

            if self.colbert_enabled:
                colbert_dim = len(self._embed_colbert_batch(["test colbert"])[0][0])
                vectors_config[self.settings.colbert_vector_name] = VectorParams(
                    size=colbert_dim,
                    distance=Distance.COSINE,
                    multivector_config=MultiVectorConfig(
                        comparator=MultiVectorComparator.MAX_SIM
                    ),
                    hnsw_config=HnswConfigDiff(m=0),
                )

            if self.sparse_enabled:
                sparse_vectors_config[self.settings.sparse_vector_name] = SparseVectorParams(
                    modifier=Modifier.IDF
                )

            self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config=vectors_config if vectors_config else None,
                sparse_vectors_config=sparse_vectors_config if sparse_vectors_config else None,
            )
            logger.info(
                f"Created QA collection '{self.collection_name}' "
                f"(dense={self.dense_enabled}, sparse={self.sparse_enabled}, colbert={self.colbert_enabled})"
            )

    @staticmethod
    def _detect_question_column(headers: List[str]) -> Optional[str]:
        if QUESTION_COLUMN in headers:
            return QUESTION_COLUMN
        return None

    def index_csv(self, csv_path: str, batch_size: int = 50):
        """Read CSV, embed question column, and index into Qdrant QA collection."""
        self._ensure_collection()

        with open(csv_path, "r", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            rows = list(reader)

        if not rows:
            logger.warning(f"No data rows found in {csv_path}")
            return

        question_col = self._detect_question_column(list(rows[0].keys()))
        if not question_col:
            raise ValueError(
                f"'{QUESTION_COLUMN}' column not found in CSV. "
                f"Got: {list(rows[0].keys())}"
            )

        logger.info(f"Indexing {len(rows)} QA rows from {csv_path} (question column: '{question_col}')")
        effective_batch_size = min(batch_size, 20) if self.colbert_enabled else batch_size

        for i in range(0, len(rows), effective_batch_size):
            batch = rows[i : i + effective_batch_size]
            questions = []
            payloads = []
            for row in batch:
                question = row.get(question_col, "").strip()
                if not question:
                    continue
                questions.append(question)
                payloads.append(
                    {k: v for k, v in row.items() if k != question_col and v and str(v).strip()}
                )

            if not questions:
                continue

            dense_embeddings = self.embedding_service.encode(questions) if self.dense_enabled else None
            sparse_embeddings = self._embed_sparse_batch(questions) if self.sparse_enabled else None
            colbert_embeddings = self._embed_colbert_batch(questions) if self.colbert_enabled else None

            points = []
            for j in range(len(questions)):
                vector_payload: Dict[str, Any] = {}
                if self.dense_enabled and dense_embeddings is not None:
                    vector_payload[self.settings.dense_vector_name] = dense_embeddings[j]
                if self.sparse_enabled and sparse_embeddings is not None:
                    vector_payload[self.settings.sparse_vector_name] = SparseVector(
                        indices=sparse_embeddings[j]["indices"],
                        values=sparse_embeddings[j]["values"],
                    )
                if self.colbert_enabled and colbert_embeddings is not None:
                    vector_payload[self.settings.colbert_vector_name] = colbert_embeddings[j]

                points.append(
                    PointStruct(
                        id=str(uuid.uuid4()),
                        vector=vector_payload,
                        payload={question_col: questions[j], **payloads[j]},
                    )
                )

            self.client.upsert(collection_name=self.collection_name, points=points)
            logger.info(f"Indexed {min(i + effective_batch_size, len(rows))}/{len(rows)} QA pairs")

        logger.info(f"Finished indexing {len(rows)} QA pairs into '{self.collection_name}'")

    def search(
        self,
        query: str,
        top_k: Optional[int] = None,
        score_threshold: Optional[float] = None,
        search_type: str = "hybrid",
    ) -> List[Dict[str, Any]]:
        """Search QA pairs using hybrid or single-stage retrieval."""
        if top_k is None:
            top_k = self.settings.qa_top_k
        if score_threshold is None:
            score_threshold = self.settings.qa_score_threshold

        use_dense = self.dense_enabled and search_type in ("hybrid", "hybrid_rrf", "dense")
        use_sparse = self.sparse_enabled and search_type in ("hybrid", "hybrid_rrf", "sparse")
        use_colbert = self.colbert_enabled and search_type in ("hybrid", "colbert")

        dense_query_vector = self.embedding_service.encode_single(query) if use_dense else None
        n_dense = max(self.settings.hybrid_dense_candidates, top_k)
        n_sparse = max(self.settings.hybrid_sparse_candidates, top_k)
        n_rrf = max(self.settings.hybrid_rrf_candidates, top_k)

        search_filter = QdrantFilter(
            must=[FieldCondition(key="score", match=MatchValue(value=score_threshold))]
        ) if score_threshold else None

        if search_type == "dense" and use_dense and dense_query_vector is not None:
            response = self.client.query_points(
                collection_name=self.collection_name,
                query=dense_query_vector,
                using=self.settings.dense_vector_name,
                limit=top_k,
                with_payload=True,
                score_threshold=score_threshold,
            )

        elif search_type == "sparse" and use_sparse:
            sparse_query = self._embed_sparse_batch([query])[0]
            response = self.client.query_points(
                collection_name=self.collection_name,
                query=SparseVector(
                    indices=sparse_query["indices"],
                    values=sparse_query["values"],
                ),
                using=self.settings.sparse_vector_name,
                limit=top_k,
                with_payload=True,
                score_threshold=score_threshold,
            )

        elif search_type in ("hybrid", "hybrid_rrf"):
            has_dense = use_dense and dense_query_vector is not None
            has_sparse = use_sparse
            has_colbert = use_colbert

            prefetches: List[Prefetch] = []
            if has_dense:
                prefetches.append(
                    Prefetch(
                        query=dense_query_vector,
                        using=self.settings.dense_vector_name,
                        limit=n_dense,
                    )
                )
            if has_sparse:
                sparse_query = self._embed_sparse_batch([query])[0]
                prefetches.append(
                    Prefetch(
                        query=SparseVector(
                            indices=sparse_query["indices"],
                            values=sparse_query["values"],
                        ),
                        using=self.settings.sparse_vector_name,
                        limit=n_sparse,
                    )
                )

            if has_colbert and prefetches:
                colbert_query = self._embed_colbert_batch([query])[0]
                if len(prefetches) == 1:
                    response = self.client.query_points(
                        collection_name=self.collection_name,
                        prefetch=prefetches,
                        query=colbert_query,
                        using=self.settings.colbert_vector_name,
                        limit=top_k,
                        with_payload=True,
                    )
                else:
                    response = self.client.query_points(
                        collection_name=self.collection_name,
                        prefetch=[
                            Prefetch(
                                prefetch=prefetches,
                                query=FusionQuery(fusion=Fusion.RRF),
                                limit=n_rrf,
                            )
                        ],
                        query=colbert_query,
                        using=self.settings.colbert_vector_name,
                        limit=top_k,
                        with_payload=True,
                    )
            elif len(prefetches) >= 2:
                response = self.client.query_points(
                    collection_name=self.collection_name,
                    prefetch=prefetches,
                    query=FusionQuery(fusion=Fusion.RRF),
                    limit=n_rrf,
                    with_payload=True,
                )
            elif prefetches:
                pf = prefetches[0]
                response = self.client.query_points(
                    collection_name=self.collection_name,
                    query=pf.query,
                    using=pf.using,
                    limit=top_k,
                    with_payload=True,
                )
            else:
                return []

        else:
            raise ValueError(f"Unknown search_type: {search_type}")

        return [
            {
                "id": str(point.id),
                "score": point.score,
                "payload": point.payload or {},
            }
            for point in response.points
        ]


@lru_cache(maxsize=1)
def get_qa_service() -> QdrantQAService:
    """Singleton QdrantQAService."""
    return QdrantQAService()
