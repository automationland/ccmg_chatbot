"""
Embedding service sử dụng BAAI/bge-m3 or BAAI/bge-m3.

Model này là sentence-transformers fine-tuned cho văn bản luật Việt Nam:
- Architecture: XLM-RoBERTa (paraphrase-multilingual-mpnet-base-v2)
- Output: 768-dim dense vectors
- Similarity: Cosine
- Max tokens: 300

Usage:
    from app.services.embedding_service import EmbeddingService
    svc = EmbeddingService()
    vectors = svc.encode(["Điều 5 khoản 2..."])
"""

from typing import List
from functools import lru_cache
from app.core.logger import logger
from app.config.settings import get_settings


class EmbeddingService:
    """Sentence-Transformers embedding service cho luật VN."""

    def __init__(self):
        self.settings = get_settings()
        self._model = None

    @property
    def model(self):
        """Lazy load model — chỉ load khi cần."""
        if self._model is None:
            self._model = self._load_model()
        return self._model

    def _resolve_device(self) -> str:
        """Xác định device thực tế dựa vào cấu hình và khả năng phần cứng."""
        import torch

        requested = self.settings.embedding_device.lower().strip()

        if requested == "cuda":
            if torch.cuda.is_available():
                gpu_name = torch.cuda.get_device_name(0)
                logger.info(f"CUDA available — using GPU: {gpu_name}")
                return "cuda"
            else:
                logger.warning(
                    "EMBEDDING_DEVICE=cuda but CUDA is not available "
                    "(torch.cuda.is_available()=False). Falling back to CPU."
                )
                return "cpu"

        if requested == "cpu":
            logger.info("Using CPU for embeddings (EMBEDDING_DEVICE=cpu)")
            return "cpu"

        logger.warning(f"Unknown EMBEDDING_DEVICE='{requested}', falling back to CPU.")
        return "cpu"

    def _load_model(self):
        """Load SentenceTransformer model or GeminiEmbedder."""
        if self.settings.embedding_model == "gemini-api":
            try:
                from app.services.gemini_embedder import GeminiEmbedder
                logger.info("Using GeminiEmbedder (768-dim API) for EmbeddingService")
                return GeminiEmbedder()
            except Exception as e:
                logger.error(f"Failed to load GeminiEmbedder: {e}")
                raise

        try:
            from sentence_transformers import SentenceTransformer

            device = self._resolve_device()
            logger.info(f"Loading embedding model: {self.settings.embedding_model} on {device}")
            model = SentenceTransformer(
                self.settings.embedding_model,
                device=device,
            )
            logger.info(
                f"Model loaded on {device}. "
                f"Dimension: {model.get_sentence_embedding_dimension()}"
            )
            return model
        except Exception as e:
            logger.error(f"Failed to load embedding model: {e}")
            raise

    def encode(self, texts: List[str]) -> List[List[float]]:
        """
        Encode một list texts thành vectors.

        Args:
            texts: Danh sách texts cần encode

        Returns:
            List vectors (mỗi vector là List[float], 768-dim)
        """
        if not texts:
            return []

        logger.info(f"Encoding {len(texts)} texts...")
        embeddings = self.model.encode(
            texts,
            batch_size=self.settings.embedding_batch_size,
            show_progress_bar=len(texts) > 50,
            normalize_embeddings=True
        )
        if hasattr(embeddings, "tolist"):
            return embeddings.tolist()
        return list(embeddings)

    def encode_single(self, text: str) -> List[float]:
        """
        Encode một text đơn lẻ.

        Args:
            text: Text cần encode

        Returns:
            Vector 768-dim
        """
        return self.encode([text])[0]

    @property
    def dimension(self) -> int:
        """Vector dimension của model (768)."""
        return self.model.get_sentence_embedding_dimension()


@lru_cache(maxsize=1)
def get_embedding_service() -> EmbeddingService:
    """Singleton EmbeddingService — dùng làm FastAPI dependency."""
    return EmbeddingService()
