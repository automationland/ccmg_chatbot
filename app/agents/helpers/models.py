"""Global model singletons for hybrid search and reranking."""

import os
os.environ["HF_HOME"] = r"D:\hf_cache"
os.environ["HUGGINGFACE_HUB_CACHE"] = r"D:\hf_cache\hub"
os.environ["TORCH_HOME"] = r"D:\hf_cache\torch"
os.environ["FASTEMBED_CACHE_PATH"] = r"D:\hf_cache\fastembed"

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
    """
    Khởi tạo hybrid search resources:
    - dense_model: GeminiEmbedder (gọi Gemini Embedding API, 768-dim, KHÔNG load local model)
    - sparse_model: BM25 (fastembed ONNX, nhẹ ~50MB)
    - colbert_model: ColBERTv2 (fastembed ONNX, nhẹ ~50MB)
    """
    settings = get_settings()
    qdrant_client = QdrantClient(
        url=settings.qdrant_url,
        api_key=settings.qdrant_api_key,
        timeout=getattr(settings, "qdrant_timeout_seconds", 60),
    )

    from app.services.gemini_embedder import GeminiEmbedder

    # Dense: Gemini API (không load model cục bộ, không tốn RAM)
    dense_model = GeminiEmbedder()

    # BM25 / ColBERT chỉ load khi được bật trong CHAT_SEARCH_BRANCHES (ColBERT ~440MB RAM)
    branches = chat_search_branches()
    sparse_model = colbert_model = None
    if "bm25" in branches:
        from fastembed import SparseTextEmbedding
        sparse_model = SparseTextEmbedding(model_name="Qdrant/bm25")
    if "colbert" in branches:
        from fastembed import LateInteractionTextEmbedding
        colbert_model = LateInteractionTextEmbedding(model_name="colbert-ir/colbertv2.0")

    logger.info("Search resources: branches=%s (dense=GeminiAPI 768-dim)", sorted(branches))
    return qdrant_client, dense_model, sparse_model, colbert_model, "api"


def chat_search_branches() -> set[str]:
    """Enabled chat retrieval branches; dense is always on (query embedding for every branch mix)."""
    raw = get_settings().chat_search_branches
    branches = {b.strip().lower() for b in raw.split(",") if b.strip()}
    unknown = branches - {"dense", "bm25", "colbert"}
    if unknown:
        raise ValueError(f"CHAT_SEARCH_BRANCHES has unknown branch(es): {sorted(unknown)}")
    return branches | {"dense"}


_hybrid_qdrant_client = None
_hybrid_dense_model = None
_hybrid_sparse_model = None
_hybrid_colbert_model = None
_hybrid_device = None
_reranker_model = None
_reranker_lock = threading.Lock()
_reranker_initialized = False


def _init_reranker():
    """
    Reranker: dùng CrossEncoder local (BAAI/bge-reranker-v2-m3).
    Nếu load thất bại do RAM thấp hoặc không bật ENABLE_LOCAL_RERANKER thì trả về None —
    retrieval vẫn chạy bình thường nhờ RRF score từ hybrid search.
    """
    if os.getenv("ENABLE_LOCAL_RERANKER", "false").lower() not in ("true", "1", "yes"):
        logger.info("Local reranker disabled (ENABLE_LOCAL_RERANKER!=true). Using Hybrid RRF rank.")
        return None

    device = _select_device()
    logger.info("Initializing BAAI/bge-reranker-v2-m3 on %s...", device)
    from sentence_transformers import CrossEncoder
    return CrossEncoder(
        "BAAI/bge-reranker-v2-m3",
        max_length=512,
        device=device,
        cache_folder=r"D:\hf_cache",
    )


def get_reranker_model():
    """Lazy load reranker model only on first demand."""
    global _reranker_model, _reranker_initialized
    if not _reranker_initialized:
        with _reranker_lock:
            if not _reranker_initialized:
                try:
                    _reranker_model = _init_reranker()
                except Exception as exc:
                    logger.warning(
                        "Reranker không thể load (RAM thấp?): %s — tiếp tục không rerank.", exc
                    )
                    _reranker_model = None
                _reranker_initialized = True
    return _reranker_model


def _get_hybrid_search_resources() -> tuple[QdrantClient, Any, Any, Any]:
    """Lazy load hybrid search resources only on first demand."""
    global _hybrid_qdrant_client, _hybrid_dense_model, _hybrid_sparse_model, _hybrid_colbert_model, _hybrid_device
    if _hybrid_qdrant_client is None:
        with _hybrid_lock:
            if _hybrid_qdrant_client is None:
                try:
                    _hybrid_qdrant_client, _hybrid_dense_model, _hybrid_sparse_model, _hybrid_colbert_model, _hybrid_device = _init_hybrid_resources()
                    logger.info("Hybrid search resources initialized (device=%s).", _hybrid_device)
                except Exception as exc:
                    logger.exception("Failed to initialize hybrid search resources: %s", exc)
                    raise RuntimeError(f"Hybrid search resources failed to initialize: {exc}") from exc

    if _hybrid_qdrant_client and _hybrid_dense_model:
        # sparse / colbert models are None when their branch is disabled
        return _hybrid_qdrant_client, _hybrid_dense_model, _hybrid_sparse_model, _hybrid_colbert_model
    raise RuntimeError("Hybrid search resources failed to initialize.")


DENSE_CONSISTENCY_MIN_COSINE = 0.9


def check_dense_index_consistency() -> float | None:
    """Re-embed one stored chunk and compare with its stored dense vector.

    A low cosine means the collection was indexed with a different embedding model than the one
    used for queries — the dense branch then returns random results.
    """
    import numpy as np
    from app.utils.embed_text import law_chunk_embed_text

    client, dense_model, _, _ = _get_hybrid_search_resources()
    collection = get_settings().QDRANT_COLLECTION
    points, _ = client.scroll(collection, limit=1, with_payload=True, with_vectors=["dense"])
    if not points:
        logger.warning("[dense_check] collection '%s' is empty", collection)
        return None

    payload = points[0].payload or {}
    stored = np.asarray(points[0].vector["dense"], dtype=float)
    text = law_chunk_embed_text(str(payload.get("content") or ""), payload.get("law_title"))
    fresh = np.asarray(dense_model.encode([text], task_type="RETRIEVAL_DOCUMENT")[0], dtype=float)
    cosine = float(stored @ fresh / (np.linalg.norm(stored) * np.linalg.norm(fresh)))

    if cosine < DENSE_CONSISTENCY_MIN_COSINE:
        logger.warning(
            "[dense_check] collection '%s': cosine(stored, re-embedded)=%.3f < %.2f — dense vectors were "
            "indexed with a different model than queries; dense retrieval is unreliable. Re-index the collection.",
            collection, cosine, DENSE_CONSISTENCY_MIN_COSINE,
        )
    else:
        logger.info("[dense_check] collection '%s' consistent (cosine=%.3f)", collection, cosine)
    return cosine
