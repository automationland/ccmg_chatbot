"""
GeminiEmbedder — wrapper gọi Gemini Embedding API thay vì load local model.
Dùng models/text-embedding-004, output 768-dim (cosine), khớp collection 'ccmg'.
"""

from __future__ import annotations

import logging
import time
from typing import List

from google import genai
from google.genai import types as genai_types

from app.config.settings import get_settings

logger = logging.getLogger(__name__)

_GEMINI_EMBEDDING_MODEL = "models/gemini-embedding-001"
_TASK_TYPE_RETRIEVAL_DOCUMENT = "RETRIEVAL_DOCUMENT"
_TASK_TYPE_RETRIEVAL_QUERY = "RETRIEVAL_QUERY"
_MAX_BATCH = 20          # Gemini cho phép batch ≤ 100; dùng 20 để tránh timeout
_RETRY_MAX = 3
_RETRY_DELAY = 1.5


class GeminiEmbedder:
    """
    Drop-in replacement cho SentenceTransformer.encode() — gọi Gemini Embedding API.

    Interface tương thích với SentenceTransformer:
        embedder.encode([text, ...], show_progress_bar=False)  → List[List[float]]
    """

    def __init__(self):
        settings = get_settings()
        api_key = settings.gemini_api_key
        if not api_key:
            raise ValueError("GEMINI_API_KEY chưa được cấu hình trong .env")
        self._client = genai.Client(api_key=api_key)
        self._model = _GEMINI_EMBEDDING_MODEL
        logger.info("GeminiEmbedder khởi tạo với model=%s (768-dim)", self._model)

    def encode(
        self,
        texts: List[str],
        show_progress_bar: bool = False,
        task_type: str = _TASK_TYPE_RETRIEVAL_QUERY,
        **kwargs,
    ) -> List[List[float]]:
        """
        Encode danh sách texts thành dense vectors qua Gemini API.
        Tự động chia batch và retry khi gặp lỗi tạm thời.
        """
        if not texts:
            return []

        results: List[List[float]] = []

        for batch_start in range(0, len(texts), _MAX_BATCH):
            batch = texts[batch_start : batch_start + _MAX_BATCH]
            attempt = 0
            while attempt < _RETRY_MAX:
                try:
                    response = self._client.models.embed_content(
                        model=self._model,
                        contents=batch,
                        config=genai_types.EmbedContentConfig(
                            task_type=task_type,
                            output_dimensionality=768,
                        ),
                    )
                    embeddings = [e.values for e in response.embeddings]
                    results.extend(embeddings)
                    break
                except Exception as exc:
                    attempt += 1
                    logger.warning(
                        "GeminiEmbedder batch=%d attempt=%d lỗi: %s",
                        batch_start, attempt, exc,
                    )
                    if attempt >= _RETRY_MAX:
                        raise
                    time.sleep(_RETRY_DELAY * attempt)

        return results

    def get_sentence_embedding_dimension(self) -> int:
        return 768
