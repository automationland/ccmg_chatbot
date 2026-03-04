"""Application configuration settings."""
import os
from dotenv import load_dotenv
from pydantic_settings import BaseSettings
from functools import lru_cache
from typing import Optional

# Load environment variables
load_dotenv()

# ==================== API Keys ====================

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL_NAME = os.getenv("GEMINI_MODEL_NAME", "gemini-2.5-flash")


# ==================== Qdrant Configuration ====================

QDRANT_CONFIG = {
    "url": os.getenv("QDRANT_URL", None),
    "api_key": os.getenv("QDRANT_API_KEY", None),
    "collection_name": os.getenv("QDRANT_COLLECTION", "ccmg")
}



class Settings(BaseSettings):
    """Application settings loaded from environment variables."""
    # API Keys
    gemini_api_key: str = GEMINI_API_KEY
    llm_model: str = GEMINI_MODEL_NAME

    # Qdrant Configuration (backwards compatible)
    qdrant_url: str = QDRANT_CONFIG["url"]
    qdrant_api_key: Optional[str] = QDRANT_CONFIG["api_key"]
    qdrant_collection_name: str = QDRANT_CONFIG["collection_name"]

    # Application Settings
    app_name: str = "RAG Chatbot"
    app_version: str = "1.0.0"
    debug: bool = True
    host: str = "0.0.0.0"
    port: int = 8000

    # Model Settings
    embedding_model: str = "minhquan6203/paraphrase-vietnamese-law"
    embedding_device: str = "cpu"         # "cuda" nếu có GPU
    embedding_batch_size: int = 16
    chunk_size: int = 512
    chunk_overlap: int = 50
    top_k: int = 5
    max_tokens: int = 1000
    temperature: float = 0.7

    # Logging
    log_level: str = "INFO"

    @property
    def QDRANT_CONFIG(self) -> dict:
        return QDRANT_CONFIG

    class Config:
        case_sensitive = False


@lru_cache()
def get_settings() -> Settings:
    """Get cached application settings."""
    return Settings()
