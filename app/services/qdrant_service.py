"""Qdrant service for vector database operations."""
from typing import List, Dict, Any, Optional
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    VectorParams,
    PointStruct,
    Filter,
    FieldCondition,
    MatchValue,
    PayloadSchemaType
)
from app.config.settings import get_settings
from app.services.embedding_service import EmbeddingService
from app.core.logger import logger
import uuid

LAW_CHUNK_NAMESPACE = uuid.UUID(get_settings().LAW_CHUNK_NAMESPACE)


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
            self.client = QdrantClient(
                url=self.url,
                api_key=self.api_key,
                timeout=60
            )
            logger.info(f"Connected to Qdrant at {self.url}")
        except Exception as e:
            logger.error(f"Failed to connect to Qdrant: {e}")
            raise e

        # Delegate embedding sang EmbeddingService (minhquan6203, 768-dim)
        self._embedding_service: Optional[EmbeddingService] = None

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

    def _ensure_collection(self, collection_name: Optional[str] = None):
        """Create collection if it doesn't exist."""
        col = collection_name or self.collection_name
        collections = self.client.get_collections().collections
        collection_names = [c.name for c in collections]

        if col not in collection_names:
            logger.info(f"Creating collection: {col} (dim={self.vector_size})")
            self.client.create_collection(
                collection_name=col,
                vectors_config=VectorParams(
                    size=self.vector_size,
                    distance=Distance.COSINE
                )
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

        for i in range(0, total, batch_size):
            batch = documents[i:i + batch_size]
            texts = [doc['content'] for doc in batch]
            embeddings = self.embed_batch(texts)

            points = []
            for doc, embedding in zip(batch, embeddings):
                point_id = str(uuid.uuid4())
                points.append(
                    PointStruct(
                        id=point_id,
                        vector=embedding,
                        payload=doc
                    )
                )

            self.client.upsert(
                collection_name=self.collection_name,
                points=points
            )
            logger.info(f"Indexed {min(i + batch_size, total)}/{total} documents")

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

        for i in range(0, total, batch_size):
            batch = chunks[i:i + batch_size]
            texts = [chunk['content'] for chunk in batch]
            embeddings = self.embed_batch(texts)

            points = []
            for chunk, embedding in zip(batch, embeddings):
                # Giữ chunk_id trong payload để phục vụ nghiệp vụ,
                # nhưng dùng UUID ổn định từ chunk_id cho Qdrant point id.
                raw_id = chunk.get('id', str(uuid.uuid4()))
                point_id = self._build_law_point_id(raw_id)

                # Payload = content + metadata + chunk_id gốc
                payload = {
                    'content': chunk['content'],
                    'chunk_id': raw_id,
                    **chunk.get('metadata', {})
                }

                points.append(
                    PointStruct(
                        id=point_id,
                        vector=embedding,
                        payload=payload
                    )
                )

            self.client.upsert(collection_name=col, points=points)
            logger.info(f"Indexed {min(i + batch_size, total)}/{total} law chunks")

        logger.info(f"Law chunks indexed successfully into '{col}'")

    def _create_law_payload_indexes(self, collection_name: str):
        """Tạo payload indexes để tối ưu search theo metadata pháp điển."""
        keyword_fields = ['law_id', 'law_no', 'law_title', 'chapter', 'section',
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
        filter_conditions: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        """
        Search for similar documents.

        Args:
            query: Search query text
            top_k: Number of results to return
            filter_conditions: Optional metadata filters (VD: {"law_id": "LDAT2024"})

        Returns:
            List of search results with content and metadata
        """
        if top_k is None:
            top_k = self.settings.top_k

        query_vector = self.embed_text(query)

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

        response = self.client.query_points(
            collection_name=self.collection_name,
            query=query_vector,
            query_filter=search_filter,
            limit=top_k,
            with_payload=True,
        )

        return [
            {
                'id': str(point.id),
                'score': point.score,
                'content': point.payload.get('content', ''),
                'metadata': {k: v for k, v in point.payload.items() if k != 'content'}
            }
            for point in response.points
        ]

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
