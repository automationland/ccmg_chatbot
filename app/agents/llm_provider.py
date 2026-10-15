"""
LLM Provider Factory — builds a LangChain BaseChatModel from settings.

Để đổi LLM provider, chỉ cần thay LLM_PROVIDER trong .env:
    LLM_PROVIDER=gemini   → Google Gemini  (mặc định)
    LLM_PROVIDER=openai   → OpenAI
    LLM_PROVIDER=ollama   → Ollama local
"""
import logging
from langchain_core.language_models import BaseChatModel

from app.config.settings import Settings, get_settings

logger = logging.getLogger(__name__)


def build_llm(settings: Settings | None = None, thinking_budget: int | None = None) -> BaseChatModel:
    """
    Factory: trả về BaseChatModel tương ứng với settings.llm_provider.
    Nhận settings từ ngoài để dễ test/mock.
    thinking_budget: chỉ áp dụng cho Gemini (None = mặc định của model).
    """
    if settings is None:
        settings = get_settings()

    provider = settings.llm_provider.lower().strip()
    logger.info(f"Building LLM: provider={provider}, model={settings.llm_model}")

    if provider == "gemini":
        return _build_gemini(settings, thinking_budget)
    if provider == "openai":
        return _build_openai(settings)
    if provider == "ollama":
        return _build_ollama(settings)
    if provider == "9router":
        return _build_9router(settings)


    raise ValueError(
        f"Unknown llm_provider='{provider}'. "
        "Supported values: 'gemini', 'openai', 'ollama', '9router."
    )


def _build_gemini(settings: Settings, thinking_budget: int | None = None) -> BaseChatModel:
    try:
        from langchain_google_genai import ChatGoogleGenerativeAI
    except ImportError as e:
        raise ImportError("Install langchain-google-genai: pip install langchain-google-genai") from e

    if not settings.gemini_api_key:
        raise ValueError("GEMINI_API_KEY is not set in .env")

    return ChatGoogleGenerativeAI(
        model=settings.llm_model,
        google_api_key=settings.gemini_api_key,
        temperature=settings.temperature,
        timeout=settings.llm_timeout,
        max_retries=settings.llm_max_retries,
        **({"thinking_budget": thinking_budget} if thinking_budget is not None else {}),
    )


def _build_openai(settings: Settings) -> BaseChatModel:
    try:
        from langchain_openai import ChatOpenAI
    except ImportError as e:
        raise ImportError("Install langchain-openai: pip install langchain-openai") from e

    if not settings.openai_api_key:
        raise ValueError("OPENAI_API_KEY is not set in .env")

    return ChatOpenAI(
        model=settings.llm_model,
        api_key=settings.openai_api_key,
        temperature=settings.temperature,
    )


def _build_ollama(settings: Settings) -> BaseChatModel:
    try:
        from langchain_ollama import ChatOllama
    except ImportError as e:
        raise ImportError("Install langchain-ollama: pip install langchain-ollama") from e

    return ChatOllama(
        model=settings.llm_model,
        base_url=settings.ollama_base_url,
        temperature=settings.temperature,
    )

def _build_9router(settings: Settings) -> BaseChatModel:
    try:
        from langchain_openai import ChatOpenAI
    except ImportError as e:
        raise ImportError("Install langchain-openai: pip install langchain-openai") from e

    if not settings.router_api_key:
        raise ValueError("ROUTER_API_KEY is not set in .env")

    return ChatOpenAI(
        model=settings.router_combo,
        base_url=settings.router_url,
        api_key=settings.router_api_key,
        temperature=settings.temperature
    )