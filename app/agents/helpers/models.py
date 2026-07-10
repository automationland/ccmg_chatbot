"""Global model singletons for hybrid search and reranking."""

import logging
import threading
from typing import Any

from qdrant_client import QdrantClient

from app.config.settings import get_settings


logger = logging.getLogger(__name__)

_hybrid_lock = threading.Lock()


def _select_device() -> str:
    try:
        import torch
        if torch.cuda.is_available():
            return "cuda"
        if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            return "mps"
    except Exception:
        pass
    return "cpu"


def _init_hybrid_resources() -> tuple[QdrantClient, Any, Any, Any, Any]:
    settings = get_settings()
    qdrant_client = QdrantClient(
        url=settings.qdrant_url,
        api_key=settings.qdrant_api_key,
        timeout=getattr(settings, "qdrant_timeout_seconds", 60),
    )

    from sentence_transformers import SentenceTransformer
    from fastembed import SparseTextEmbedding, LateInteractionTextEmbedding

    device = _select_device()
    dense_model = SentenceTransformer("BAAI/bge-m3", device=device)
    sparse_model = SparseTextEmbedding(model_name="Qdrant/bm25")
    colbert_model = LateInteractionTextEmbedding(model_name="colbert-ir/colbertv2.0")
    return qdrant_client, dense_model, sparse_model, colbert_model, device


try:
    _hybrid_qdrant_client, _hybrid_dense_model, _hybrid_sparse_model, _hybrid_colbert_model, _hybrid_device = _init_hybrid_resources()
    logger.info("Hybrid search resources initialized (device=%s).", _hybrid_device)
except Exception as exc:
    logger.exception("Failed to initialize hybrid search resources at import time: %s", exc)
    _hybrid_qdrant_client = None
    _hybrid_dense_model = None
    _hybrid_sparse_model = None
    _hybrid_colbert_model = None
    _hybrid_device = "cpu"


_reranker_model = None


def _init_reranker():
    device = _select_device()
    logger.info("Initializing BAAI/bge-reranker-v2-m3 on %s...", device)
    from sentence_transformers import CrossEncoder
    return CrossEncoder("BAAI/bge-reranker-v2-m3", max_length=512, device=device)


try:
    _reranker_model = _init_reranker()
except Exception as exc:
    logger.exception("Failed to initialize reranker at import time: %s", exc)
    _reranker_model = None


def _get_hybrid_search_resources() -> tuple[QdrantClient, Any, Any, Any]:
    if _hybrid_qdrant_client and _hybrid_dense_model and _hybrid_sparse_model and _hybrid_colbert_model:
        return _hybrid_qdrant_client, _hybrid_dense_model, _hybrid_sparse_model, _hybrid_colbert_model
    raise RuntimeError("Hybrid search resources failed to initialize at import time.")
