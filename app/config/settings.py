"""Application configuration settings."""
from functools import lru_cache
from typing import List, Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # LLM Provider — đổi giá trị này để swap toàn bộ LLM:
    #   "gemini"  → Google Gemini (mặc định)
    #   "openai"  → OpenAI ChatGPT
    #   "ollama"  → Ollama local model
    llm_provider: str = "gemini"

    # API Keys
    gemini_api_key: str = ""
    openai_api_key: str = ""
    serpapi_api_key: str = ""
    serpapi_api_keys: List[str] = []
    ollama_base_url: str = "http://localhost:11434"

    llm_model: str = "gemini-2.5-flash"

    # Qdrant Configuration
    # Tên biến pydantic phải khớp với key trong file .env (không biệt hoa thường)
    qdrant_url: Optional[str] = None
    qdrant_api_key: Optional[str] = None

    QDRANT_COLLECTION: str = "ccmg"

    # MongoDB Configuration
    mongodb_url: Optional[str] = None
    mongodb_database: str = None
    mongodb_chat_collection: str = "chat_sessions"
    mongodb_timeout_ms: int = 5000

    # Application Settings
    app_name: str = "RAG Chatbot"
    app_version: str = "1.0.0"
    debug: bool = True
    host: str = "0.0.0.0"
    port: int = 8000
    root_path: str = ""

    # CORS — dùng ["*"] cho local dev; đặt origin cụ thể khi production
    allowed_origins: List[str] = ["*"]

    # Model Settings
    embedding_model: str = "minhquan6203/paraphrase-vietnamese-law"
    embedding_device: str = "cpu"
    embedding_batch_size: int = 16
    # Hybrid retrieval settings (dense + sparse BM25 + ColBERT)
    enable_dense_vector: bool = True
    enable_sparse_vector: bool = True
    enable_colbert_vector: bool = True
    dense_vector_name: str = "dense"
    sparse_vector_name: str = "bm25"
    colbert_vector_name: str = "colbertv2.0"
    sparse_model: str = "Qdrant/bm25"
    colbert_model: str = "colbert-ir/colbertv2.0"

    # Multi-stage hybrid pipeline:
    # Stage 1 - parallel dense + sparse retrieval candidates
    hybrid_dense_candidates: int = 20
    hybrid_sparse_candidates: int = 20
    # Stage 2 - RRF fusion result (input to ColBERT reranker)
    hybrid_rrf_candidates: int = 15
    # Stage 3 - ColBERT reranks → final top_k (uses settings.top_k)

    # (Deprecated) Legacy multiplier — no longer used by multi-stage pipeline
    hybrid_prefetch_limit_multiplier: int = 3
    top_k: int = 5
    max_tokens: int = 1000
    temperature: float = 0.15

    # Output directories
    data_dir: str = "data"
    law_chunks_dir: str = "data/law_chunks"

    # Logging
    log_level: str = "INFO"
    
    LAW_CHUNK_NAMESPACE: str = "12345678-1234-5678-1234-567812345678"

    # Tự động đọc file .env ở thư mục gốc và map vào các fields ở trên
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )


@lru_cache()
def get_settings() -> Settings:
    """Get cached application settings."""
    return Settings()
