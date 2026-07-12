"""Service for indexing and searching QA pairs in Qdrant."""
import csv
import re
import uuid
from functools import lru_cache
from typing import Any, Dict, List, Optional

import numpy as np
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    VectorParams,
    PointStruct,
)

from app.schemas.qa import QAData, QAQueryV2, QASearchResult
from app.config.settings import get_settings
from app.services.embedding_service import EmbeddingService
from app.core.logger import logger


class QdrantQAService:
    """Index and search QA pairs from CSV into a dedicated Qdrant collection."""

    def __init__(self):
        self.settings = get_settings()
        s = self.settings
        self.collection_name = s.qdrant_qa_collection
        self.dense_vector_name = s.dense_vector_name
        self.qa_top_k = s.qa_top_k
        self.qa_score_threshold = s.qa_score_threshold

        self.client = QdrantClient(
            url=s.qdrant_url,
            api_key=s.qdrant_api_key,
            timeout=120,
        )
        self._embedding_service: Optional[EmbeddingService] = None

    @property
    def embedding_service(self) -> EmbeddingService:
        if self._embedding_service is None:
            self._embedding_service = EmbeddingService()
        return self._embedding_service

    @property
    def vector_size(self) -> int:
        return self.embedding_service.dimension

    def _ensure_collection(self):
        collections = self.client.get_collections().collections
        if self.collection_name not in [c.name for c in collections]:
            self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config={
                    self.dense_vector_name: VectorParams(
                        size=self.vector_size,
                        distance=Distance.COSINE,
                    ),
                },
            )
            logger.info(f"Created QA collection '{self.collection_name}'")

    def index_csv(self, csv_path: str, batch_size: int = 50):
        """Read CSV, parse into QAData objects, and delegate to index_rows."""
        with open(csv_path, "r", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            rows = list(reader)

        if not rows:
            logger.warning(f"No data rows found in {csv_path}")
            return

        qa_data = []
        for row in rows:
            try:
                qa_data.append(QAData.model_validate(row, by_alias=True))
            except Exception as e:
                logger.warning(f"Skipping CSV row due to validation error: {e}")

        qa_data = [r for r in qa_data if r.question.strip()]

        if not qa_data:
            logger.warning("No valid QA rows found after parsing CSV")
            return

        logger.info(f"Indexing {len(qa_data)} QA rows from {csv_path}")
        self.index_rows(qa_data, batch_size)

    def index_rows(self, rows: List[QAData], batch_size: int = 50):
        """Index a list of QAData objects into Qdrant QA collection."""
        self._ensure_collection()

        valid = [r for r in rows if r.question.strip()]
        if not valid:
            logger.warning("No valid QAData objects to index")
            return

        logger.info(f"Indexing {len(valid)} QAData objects")

        for i in range(0, len(valid), batch_size):
            batch = valid[i : i + batch_size]
            questions = [r.question for r in batch]
            payloads = [r.model_dump(by_alias=True) for r in batch]

            dense_embeddings = self.embedding_service.encode(questions)

            points = []
            for j in range(len(batch)):
                points.append(
                    PointStruct(
                        id=str(uuid.uuid4()),
                        vector={self.dense_vector_name: dense_embeddings[j]},
                        payload=payloads[j],
                    )
                )

            self.client.upsert(collection_name=self.collection_name, points=points)
            logger.info(f"Indexed {min(i + batch_size, len(valid))}/{len(valid)} QAData objects")

        logger.info(f"Finished indexing {len(valid)} QAData objects into '{self.collection_name}'")

    def index_single_qa(self, qa_data: QAData) -> str:
        """Index a single QAData object into Qdrant and return the point ID."""
        if not qa_data.question.strip():
            raise ValueError("Cannot index QAData with empty question")

        self._ensure_collection()

        point_id = str(uuid.uuid4())
        dense_embedding = self.embedding_service.encode_single(qa_data.question)
        payload = qa_data.model_dump(by_alias=True)

        self.client.upsert(
            collection_name=self.collection_name,
            points=[
                PointStruct(
                    id=point_id,
                    vector={self.dense_vector_name: dense_embedding},
                    payload=payload,
                )
            ],
        )
        logger.info(f"Indexed single QA to Qdrant: point_id={point_id}")
        return point_id

    @staticmethod
    def _parse_options(options: Dict[str, str]) -> List[Dict[str, Any]]:
        """Convert options dict (letter → text) into list format with score slot."""
        return [
            {"letter": letter, "text": text, "score": 0.0}
            for letter, text in options.items()
            if text.strip()
        ]

    @staticmethod
    def _cosine_similarity(a: List[float], b: List[float]) -> float:
        a_np = np.array(a)
        b_np = np.array(b)
        denom = float(np.linalg.norm(a_np) * np.linalg.norm(b_np))
        if denom == 0:
            return 0.0
        return float(np.dot(a_np, b_np)) / denom

    def search(self, q: QAQueryV2) -> List[QASearchResult]:
        """Search QA pairs in Qdrant.

        Flow:
          1. Dense search trên Question → top 1
          2. Parse user options → lấy Correct Answer từ payload top 1
          3. Embed Correct Answer, embed từng option → cosine similarity
          4. Trả về option có highest score

        Returns:
            List of QASearchResult (top 1 với thông tin đáp án)
        """
        top_k = q.top_k or self.qa_top_k

        dense_raw = self._search_dense(q.question, top_k, self.qa_score_threshold)
        if not dense_raw:
            return []

        top = dense_raw[0]
        correct_answer = top["payload"].get("Correct Answer", "")
        options = self._parse_options(q.options)

        if not options or not correct_answer:
            return self._to_results([top], "")

        ca_clean = re.sub(r'^[A-DĐE][\.\)]\s*', '', correct_answer).strip()
        ca_embed = self.embedding_service.encode_single(ca_clean)
        option_texts = [o["text"] for o in options]
        option_embeds = self.embedding_service.encode(option_texts)

        best_score = -1.0
        best_idx = 0
        for i, opt_embed in enumerate(option_embeds):
            score = self._cosine_similarity(ca_embed, opt_embed)
            options[i]["score"] = score
            if score > best_score:
                best_score = score
                best_idx = i

        best_option = options[best_idx]
        return self._to_results([top], best_option["text"], best_option["letter"], options)

    def _to_results(
        self,
        raw: List[Dict[str, Any]],
        correct_answer: str = "",
        correct_letter: str = "",
        choices: Optional[List[Dict[str, Any]]] = None,
    ) -> List[QASearchResult]:
        return [
            QASearchResult(
                id=r["id"],
                score=r["score"],
                payload=r["payload"],
                question=r["payload"].get("Question", ""),
                correct_answer=correct_answer,
                correct_letter=correct_letter,
                explanation=r["payload"].get("Explanation", ""),
                choices=choices or [],
            )
            for r in raw
        ]

    def _search_dense(
        self, query: str, top_k: int, score_threshold: float
    ) -> List[Dict[str, Any]]:
        query_vector = self.embedding_service.encode_single(query)
        response = self.client.query_points(
            collection_name=self.collection_name,
            query=query_vector,
            using=self.dense_vector_name,
            limit=top_k,
            with_payload=True,
            score_threshold=score_threshold,
        )
        return [
            {"id": str(point.id), "score": point.score, "payload": point.payload or {}}
            for point in response.points
        ]


@lru_cache(maxsize=1)
def get_qa_service() -> QdrantQAService:
    """Singleton QdrantQAService."""
    return QdrantQAService()
