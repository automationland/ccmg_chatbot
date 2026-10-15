import json
import logging
from datetime import datetime, timezone
from typing import Any, Optional

from langchain_core.language_models import BaseChatModel

from app.agents.helpers.constants import PROMPT_TRACE_FILE, PROMPT_TRACE_MAX_ITEMS, PROMPT_TRACE_LOCK
from app.config.settings import get_settings


logger = logging.getLogger(__name__)


def _content_text(content: Any) -> str:
    """LLM message content as plain text — gemini-3.x returns a list of blocks, not a string."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            block if isinstance(block, str) else block.get("text", "")
            for block in content
            if isinstance(block, str) or (isinstance(block, dict) and block.get("type", "text") == "text")
        )
    return str(content)


_fallback_llm: Optional[BaseChatModel] = None


def _get_fallback_llm() -> Optional[BaseChatModel]:
    """Different Gemini model used when the primary times out or is overloaded (built once)."""
    global _fallback_llm

    settings = get_settings()
    if not settings.llm_fallback_model or settings.llm_provider.lower().strip() != "gemini":
        return None
    if _fallback_llm is None:
        from app.agents.llm_provider import build_llm

        _fallback_llm = build_llm(
            settings.model_copy(update={
                "llm_model": settings.llm_fallback_model,
                "llm_timeout": settings.llm_fallback_timeout,
            }),
            thinking_budget=0,
        )
    return _fallback_llm


def _invoke_llm_with_limit(llm: BaseChatModel, messages: list[dict[str, str]], max_tokens: int):
    from google.api_core.exceptions import GoogleAPIError

    try:
        return _invoke_bound(llm, messages, max_tokens)
    except GoogleAPIError as exc:
        logger.warning(f"[llm] primary failed ({type(exc).__name__})")

    fallback = _get_fallback_llm()
    if fallback is not None and fallback is not llm:
        try:
            logger.warning("[llm] retrying with fallback model")
            return _invoke_bound(fallback, messages, max_tokens)
        except GoogleAPIError as exc:
            logger.warning(f"[llm] fallback failed ({type(exc).__name__})")

    logger.warning("[llm] last attempt on primary model with extended timeout")
    return _invoke_bound(llm, messages, max_tokens, timeout=get_settings().llm_last_attempt_timeout)


def _invoke_bound(llm: BaseChatModel, messages: list[dict[str, str]], max_tokens: int, timeout: float | None = None):
    llm_to_call = llm
    class_name = llm.__class__.__name__.lower()

    try:
        if "google" in class_name or "gemini" in class_name:
            # Gemini counts thinking tokens in max_output_tokens: add the thinking budget so the
            # answer itself is not cut off (gemini-3.x with 1200 tokens returned ~190 chars).
            thinking = getattr(llm, "thinking_budget", None) or 0
            llm_to_call = llm.bind(
                max_output_tokens=max_tokens + max(thinking, 0),
                **({"timeout": timeout} if timeout else {}),
            )
        elif "openai" in class_name:
            llm_to_call = llm.bind(max_tokens=max_tokens)
        elif "ollama" in class_name:
            llm_to_call = llm.bind(num_predict=max_tokens)
    except Exception as exc:
        logger.debug(f"[llm] could not bind output limit for {class_name}: {exc}")
        llm_to_call = llm

    return llm_to_call.invoke(messages)


def _answer_token_limit(query_type: str) -> int:
    if query_type == "greeting":
        return 200
    if query_type in {"lookup", "concept"}:
        return 2000  # câu liệt kê đầy đủ ~450 chữ tiếng Việt; 1200 dễ bị cắt giữa chừng
    if query_type in {"qa", "overview"}:
        return 1500
    return 1024


def _log_llm_usage(response: Any, node_name: str) -> None:
    usage = getattr(response, "usage_metadata", None)
    if not usage:
        response_metadata = getattr(response, "response_metadata", None) or {}
        usage = response_metadata.get("usage_metadata")
    if usage:
        logger.info(f"[{node_name}] usage={usage}")


def _dump_prompt_trace(node_name: str, query: str, messages: list[dict[str, str]]) -> None:
    if not logger.isEnabledFor(logging.DEBUG):
        return

    trace_item = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "node": node_name,
        "query": query,
        "messages": messages,
    }

    try:
        with PROMPT_TRACE_LOCK:
            PROMPT_TRACE_FILE.parent.mkdir(parents=True, exist_ok=True)

            existing: list[dict[str, Any]] = []
            if PROMPT_TRACE_FILE.exists():
                raw = PROMPT_TRACE_FILE.read_text(encoding="utf-8").strip()
                if raw:
                    loaded = json.loads(raw)
                    if isinstance(loaded, list):
                        existing = loaded

            existing.append(trace_item)
            if len(existing) > PROMPT_TRACE_MAX_ITEMS:
                existing = existing[-PROMPT_TRACE_MAX_ITEMS:]

            PROMPT_TRACE_FILE.write_text(
                json.dumps(existing, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
    except Exception as exc:
        logger.warning(f"[prompt_trace] failed to write trace: {exc}")


def _normalize_message(msg: Any) -> tuple[Optional[str], str]:
    role = None
    content = ""

    if hasattr(msg, "content"):
        content = str(getattr(msg, "content", "") or "")
        msg_type = str(getattr(msg, "type", "") or "").lower()
        if msg_type == "human":
            role = "user"
        elif msg_type == "ai":
            role = "assistant"
    elif isinstance(msg, dict):
        content = str(msg.get("content", "") or "")
        msg_role = str(msg.get("role", "") or "").lower()
        if msg_role == "user":
            role = "user"
        elif msg_role == "assistant":
            role = "assistant"

    return role, content.strip()

def _llm_structured_output(llm: BaseChatModel, messages: list[dict[str, str]], output_schema: Any) -> Any:
    structured_llm = llm.with_structured_output(output_schema)
    return structured_llm.invoke(messages)