"""Application configuration settings."""
from functools import lru_cache
from typing import Any, List, Optional, Union

import pydantic
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic_settings.sources import DotEnvSettingsSource, EnvSettingsSource


def _split_comma(val: Union[str, List[str]]) -> List[str]:
    """Parse a comma-separated string or a JSON array into a list of strings."""
    if isinstance(val, list):
        return val
    if isinstance(val, str):
        stripped = val.strip()
        if not stripped:
            return []
        if stripped.startswith("["):
            import json
            return json.loads(stripped)
        return [k.strip() for k in stripped.split(",") if k.strip()]
    return val


class CommaListDotEnvSettingsSource(DotEnvSettingsSource):
    """DotEnv source that handles comma-separated list fields without json.loads."""

    def decode_complex_value(self, field_name: str, field: Any, value: Any) -> Any:
        if isinstance(value, str) and not value.startswith("["):
            # Don't json.loads comma-separated strings; let the field_validator handle it.
            return value
        return super().decode_complex_value(field_name, field, value)


class CommaListEnvSettingsSource(EnvSettingsSource):
    """Env source that handles comma-separated list fields without json.loads."""

    def decode_complex_value(self, field_name: str, field: Any, value: Any) -> Any:
        if isinstance(value, str) and not value.startswith("["):
            # Don't json.loads comma-separated strings; let the field_validator handle it.
            return value
        return super().decode_complex_value(field_name, field, value)


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # LLM Provider
    llm_provider: str = "gemini"

    # API Keys
    gemini_api_key: str = ""
    openai_api_key: str = ""
    serpapi_api_key: str = ""
    serpapi_api_keys: List[str] = []
    tavily_api_key: str = ""
    tavily_api_keys: List[str] = []
    web_search_provider: str = "serpapi"
    groq_api_key: str = ""
    ollama_base_url: str = "http://localhost:11434"

    llm_model: str = "gemini-2.5-flash"

    # Qdrant Configuration
    qdrant_url: Optional[str] = None
    qdrant_api_key: Optional[str] = None
    QDRANT_COLLECTION: str = "ccmg"

    # MongoDB Configuration
    mongodb_url: Optional[str] = None
    mongodb_database: str = None
    mongodb_chat_collection: str = "chat_sessions"
    mongodb_timeout_ms: int = 5000
    mongodb_qa_collection: str = "qa_collection"
    mongodb_query_log_collection: str = "query_log"

    # QA Search
    qdrant_qa_collection: str = "ccmg_qa"
    qa_top_k: int = 3
    qa_score_threshold: float = 0.92
    qa_context_threshold: float = 0.75

    # Application Settings
    app_name: str = "RAG Chatbot"
    app_version: str = "1.0.0"
    debug: bool = True
    host: str = "0.0.0.0"
    port: int = 8000
    root_path: str = ""

    # CORS
    allowed_origins: List[str] = ["*"]

    # Model Settings
    embedding_model: str = ""
    embedding_device: str = "cpu"
    embedding_batch_size: int = 16
    enable_dense_vector: bool = True
    enable_sparse_vector: bool = True
    enable_colbert_vector: bool = True
    dense_vector_name: str = "dense"
    sparse_vector_name: str = "bm25"
    colbert_vector_name: str = "colbertv2.0"
    sparse_model: str = "Qdrant/bm25"
    colbert_model: str = "colbert-ir/colbertv2.0"

    # Multi-stage hybrid pipeline
    hybrid_dense_candidates: int = 20
    hybrid_sparse_candidates: int = 20
    hybrid_rrf_candidates: int = 15
    hybrid_prefetch_limit_multiplier: int = 3
    top_k: int = 5
    max_tokens: int = 1000
    temperature: float = 0.15

    # Output directories
    data_dir: str = "data"
    law_chunks_dir: str = "data/law_chunks"

    # Mem0 Memory Layer
    mem0_enabled: bool = True
    mem0_qdrant_collection: str = "mem0_memories"
    mem0_llm_provider: str = "groq"
    mem0_llm_model: str = "llama-3.3-70b-versatile"
    mem0_summary_interval: int = 5
    mem0_buffer_collection: str = "mem0_buffer"

    # Logging
    log_level: str = "INFO"
    LAW_CHUNK_NAMESPACE: str = "12345678-1234-5678-1234-567812345678"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    @staticmethod
    def settings_customise_sources(
        settings_cls,
        init_settings,
        env_settings,
        dotenv_settings,
        file_secret_settings,
    ):
        """Replace default env and dotenv sources with comma-list-aware sources."""
        return (
            init_settings,
            CommaListEnvSettingsSource(
                settings_cls,
            ),
            CommaListDotEnvSettingsSource(
                settings_cls,
                env_file=dotenv_settings.env_file,
                env_file_encoding=dotenv_settings.env_file_encoding,
            ),
            file_secret_settings,
        )

    @field_validator("serpapi_api_keys", mode="before")
    @classmethod
    def _parse_serpapi_api_keys(cls, v):
        return _split_comma(v)

    @field_validator("tavily_api_keys", mode="before")
    @classmethod
    def _parse_tavily_api_keys(cls, v):
        return _split_comma(v)

    @field_validator("web_search_provider", mode="before")
    @classmethod
    def _normalize_web_search_provider(cls, v):
        if v is None:
            return "serpapi"
        value = str(v).strip().lower()
        return value or "serpapi"

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def _parse_allowed_origins(cls, v):
        return _split_comma(v)


@lru_cache()
def get_settings() -> Settings:
    """Get cached application settings."""
    return Settings()
