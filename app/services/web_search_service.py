"""Web search service using pluggable external providers (SerpAPI/Tavily)."""

from __future__ import annotations

import re
import threading
import time
from collections import deque
from functools import lru_cache
from typing import Any, Deque

import serpapi
try:
    from tavily import TavilyClient 
except Exception:  # pragma: no cover - optional dependency at runtime
    TavilyClient = None

from app.config.settings import get_settings
from app.core.logger import logger

_SERPAPI_429_PATTERNS = (
    "429",
    "Too Many Requests",
    "rate limit",
    "quota exceeded",
    "monthly search limit",
)

_TAVILY_429_PATTERNS = (
    "rate limit",
    "429",
    "usage limit exceeded",
    "quota",
)

_TAVILY_MAX_QUERY_CHARS = 400
_TAVILY_MAX_RESULTS = 4

_SUPPORTED_WEB_SEARCH_PROVIDERS = {"serpapi", "tavily"}


def _timestamp_s() -> float:
    """Return current monotonic time in seconds (float)."""
    return time.monotonic()


_ARABIC_INDIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
_EASTERN_ARABIC_INDIC_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")
_BIDI_CONTROL_PATTERN = re.compile(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]")
_REFERENCES_HEADER_PATTERN = re.compile(r"(?im)^\s*#{1,6}\s*references\b")


def _normalize_web_text(text: str) -> str:
    """Normalize RTL artifacts from web snippets for stable UI rendering."""
    if not text:
        return ""

    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    normalized = normalized.translate(_ARABIC_INDIC_DIGITS)
    normalized = normalized.translate(_EASTERN_ARABIC_INDIC_DIGITS)
    normalized = _BIDI_CONTROL_PATTERN.sub("", normalized)
    # Keep markdown newlines while compressing repeated spaces/tabs.
    normalized = re.sub(r"[ \t\f\v]{2,}", " ", normalized)
    normalized = re.sub(r"\n{3,}", "\n\n", normalized)
    return normalized.strip()


def _strip_references_section(markdown_text: str) -> str:
    """Drop trailing References section from SerpAPI reconstructed markdown."""
    if not markdown_text:
        return ""

    match = _REFERENCES_HEADER_PATTERN.search(markdown_text)
    if match:
        return markdown_text[: match.start()].rstrip()

    inline_marker = "### References"
    if inline_marker in markdown_text:
        return markdown_text.split(inline_marker, 1)[0].rstrip()

    return markdown_text.strip()


class WebSearchService:
    """
    Wrap external web-search providers for additional context.

    Manages a pool of API keys with round-robin dispatch and per-key 429 fallback.
    Keys that hit rate limits are skipped for the remainder of their cooldown
    window (30 s), then automatically re-enabled.
    """

    def __init__(self) -> None:
        settings = get_settings()

        provider = (settings.web_search_provider or "serpapi").strip().lower()
        if provider not in _SUPPORTED_WEB_SEARCH_PROVIDERS:
            logger.warning(
                f"[web_search] unsupported provider='{provider}', fallback='serpapi'"
            )
            provider = "serpapi"
        self._provider = provider

        # Provider-specific key pools. List field takes priority over legacy single key.
        raw_keys: list[str] = []
        if self._provider == "tavily":
            raw_keys = settings.tavily_api_keys
            if not raw_keys and settings.tavily_api_key:
                raw_keys = [settings.tavily_api_key]
        else:
            raw_keys = settings.serpapi_api_keys
            if not raw_keys and settings.serpapi_api_key:
                raw_keys = [settings.serpapi_api_key]

        self._pool: Deque[str] = deque(k for k in raw_keys if k)
        self._cursor = 0
        self._lock = threading.Lock()
        self._cooldown_until: dict[str, float] = {}
        self._rewrite_llm = None
        self._rewrite_llm_init_attempted = False

        if self._pool:
            logger.info(
                f"[web_search] provider={self._provider} pool initialized with {len(self._pool)} key(s)"
            )
        else:
            logger.warning(f"[web_search] provider={self._provider} has no API keys configured")

    # ------------------------------------------------------------------ #
    # Internal helpers                                                     #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _contains_any(msg: str, patterns: tuple[str, ...]) -> bool:
        return any(pat.lower() in msg for pat in patterns)

    def _is_rate_limit(self, exc: Exception) -> bool:
        """Return True when exc likely signals a 429 Too-Many-Requests."""
        msg = str(exc).lower()
        if self._provider == "tavily":
            return self._contains_any(msg, _TAVILY_429_PATTERNS)
        return self._contains_any(msg, _SERPAPI_429_PATTERNS)

    def _get_key(self) -> str | None:
        """Return the next available key, or None when the pool is exhausted."""
        now = _timestamp_s()

        with self._lock:
            if not self._pool:
                return None

            pool = list(self._pool)
            pool_len = len(pool)
            for offset in range(pool_len):
                idx = (self._cursor + offset) % pool_len
                key = pool[idx]
                if self._cooldown_until.get(key, 0) <= now:
                    self._cursor = (idx + 1) % pool_len
                    return key

            return None

    def _mark_rate_limited(self, key: str) -> None:
        """Penalise a key for 30 s after a 429 response."""
        cooldown_until = _timestamp_s() + 30.0
        with self._lock:
            self._cooldown_until[key] = cooldown_until
        logger.warning(
            f"[web_search] provider={self._provider} key {key[:8]}... rate-limited until {cooldown_until:.0f}s"
        )

    # ------------------------------------------------------------------ #
    # Public API                                                           #
    # ------------------------------------------------------------------ #

    @property
    def enabled(self) -> bool:
        """True when at least one non-cooldown key is available."""
        return self._get_key() is not None

    def _build_reference_map(self, references: Any) -> dict[int, dict[str, str]]:
        """Create index -> reference metadata map from SerpAPI response."""
        if not isinstance(references, list):
            return {}

        ref_map: dict[int, dict[str, str]] = {}
        for ref in references:
            if not isinstance(ref, dict):
                continue

            index = ref.get("index")
            if not isinstance(index, int):
                continue

            ref_map[index] = {
                "title": _normalize_web_text(str(ref.get("title", "")).strip()),
                "source": _normalize_web_text(str(ref.get("source", "")).strip()),
                "link": str(ref.get("link", "")).strip(),
            }
        return ref_map

    def _extract_references(self, payload: dict[str, Any]) -> list[dict[str, str]]:
        """Extract compact web references for UI rendering."""
        ref_map = self._build_reference_map(payload.get("references"))
        if not ref_map:
            return []

        refs: list[dict[str, str]] = []
        for idx in sorted(ref_map.keys()):
            ref = ref_map[idx]
            link = (ref.get("link") or "").strip()
            if not link:
                continue
            refs.append(
                {
                    "index": str(idx),
                    "title": (ref.get("title") or "").strip(),
                    "source": (ref.get("source") or "").strip(),
                    "link": link,
                }
            )

        return refs

    def _format_ref_suffix(self, ref_indexes: Any, ref_map: dict[int, dict[str, str]]) -> str:
        """Format compact source suffix from reference indexes."""
        if not isinstance(ref_indexes, list):
            return ""

        labels: list[str] = []
        for idx in ref_indexes:
            if not isinstance(idx, int):
                continue
            ref = ref_map.get(idx)
            if not ref:
                continue

            source = ref.get("source") or "Nguon khac"
            title = ref.get("title") or ""
            title_short = title[:90] + "..." if len(title) > 90 else title
            label = f"[{idx}] {source}: {title_short}" if title_short else f"[{idx}] {source}"
            labels.append(label)

            if len(labels) >= 2:
                break

        if not labels:
            return ""
        return " | Nguon: " + " ; ".join(labels)

    def _extract_text_blocks(self, payload: dict[str, Any]) -> list[str]:
        """Extract normalized context blocks from structured SerpAPI payload."""
        raw_blocks = payload.get("text_blocks") or []
        ref_map = self._build_reference_map(payload.get("references"))

        normalized: list[str] = []

        if isinstance(raw_blocks, list):
            for block in raw_blocks:
                if isinstance(block, str):
                    text = _normalize_web_text(block.strip())
                    if text:
                        normalized.append(text)
                    continue

                if not isinstance(block, dict):
                    continue

                block_type = str(block.get("type", "")).strip().lower()
                snippet = _normalize_web_text(str(block.get("snippet", "")).strip())
                ref_suffix = self._format_ref_suffix(block.get("reference_indexes"), ref_map)

                if block_type in {"paragraph", "heading"} and snippet:
                    normalized.append(f"{snippet}{ref_suffix}")
                    continue

                if block_type == "list":
                    items = block.get("list")
                    if isinstance(items, list):
                        for item in items:
                            if isinstance(item, dict):
                                item_text = _normalize_web_text(str(item.get("snippet", "")).strip())
                            else:
                                item_text = _normalize_web_text(str(item).strip())
                            if item_text:
                                normalized.append(f"- {item_text}{ref_suffix}")
                    continue

                if snippet:
                    normalized.append(f"{snippet}{ref_suffix}")

        if normalized:
            return normalized

        reconstructed_markdown = payload.get("reconstructed_markdown")
        if isinstance(reconstructed_markdown, str):
            for line in reconstructed_markdown.splitlines():
                text = _normalize_web_text(line.strip())
                if not text:
                    continue
                if text.startswith("### References"):
                    break
                normalized.append(text)

        return normalized

    def _extract_markdown(self, payload: dict[str, Any], blocks: list[str]) -> str:
        """Return markdown-form web context (prefer SerpAPI reconstructed_markdown)."""
        reconstructed_markdown = payload.get("reconstructed_markdown")
        if isinstance(reconstructed_markdown, str) and reconstructed_markdown.strip():
            normalized_md = _normalize_web_text(reconstructed_markdown.strip())
            cleaned_md = _strip_references_section(normalized_md)
            if cleaned_md:
                return cleaned_md

        if not blocks:
            return ""

        return "\n\n".join(blocks)

    def _search_serpapi(self, query: str, key: str) -> dict[str, Any]:
        """Call SerpAPI Google AI mode."""
        client = serpapi.Client(api_key=key)
        return client.search(
            {
                "engine": "google_ai_mode",
                "q": query,
            }
        )

    def _extract_tavily_context(self, payload: dict[str, Any]) -> dict[str, Any]:
        """
        Map Tavily payload into the Tavily-specific response contract.

        Return only:
          - answer: Tavily's AI-generated summary
          - results: list of {url, title, content}
        
        Normalize whitespace/RTL artifacts only (no truncation).
        """
        normalized_results: list[dict[str, str]] = []

        answer = _normalize_web_text(str(payload.get("answer", "")).strip())

        results = payload.get("results")
        if isinstance(results, list):
            for item in results:
                if not isinstance(item, dict):
                    continue

                title = _normalize_web_text(str(item.get("title", "")).strip())
                url = str(item.get("url", "")).strip()
                content = _normalize_web_text(str(item.get("content", "")).strip())

                normalized_results.append(
                    {
                        "url": url,
                        "title": title,
                        "content": content,
                    }
                )

        return {
            "answer": answer,
            "results": normalized_results,
        }

    def _search_tavily(self, query: str, key: str) -> dict[str, Any]:
        """Call Tavily search API and normalize response shape."""
        if TavilyClient is None:
            raise RuntimeError("tavily-python package is not installed")

        rewritten_query = self._rewrite_tavily_query(query)
        client = TavilyClient(api_key=key)
        payload = client.search(
            query=rewritten_query,
            search_depth="basic",
            topic="general",
            max_results=_TAVILY_MAX_RESULTS,
            include_answer="advanced",
            include_raw_content=None,
            chunks_per_source=4,
        )
        if not isinstance(payload, dict):
            return {"answer": "", "results": []}
        return self._extract_tavily_context(payload)

    @staticmethod
    def _normalize_query_whitespace(query: str) -> str:
        """Collapse whitespace to reduce query length noise."""
        return re.sub(r"\s+", " ", str(query or "")).strip()

    @staticmethod
    def _hard_trim_to_limit(text: str, limit: int) -> str:
        """Trim text to limit with best-effort word-boundary preservation."""
        value = str(text or "").strip()
        if len(value) <= limit:
            return value

        shortened = value[:limit].rstrip()
        if " " in shortened:
            shortened = shortened.rsplit(" ", 1)[0].rstrip()
        if shortened:
            return shortened
        return value[:limit].rstrip()

    def _get_rewrite_llm(self):
        """Lazily initialize LLM for query rewrite fallback."""
        if self._rewrite_llm_init_attempted:
            return self._rewrite_llm

        self._rewrite_llm_init_attempted = True
        try:
            from app.agents.llm_provider import build_llm

            self._rewrite_llm = build_llm(get_settings())
            logger.info("[web_search] tavily rewrite LLM initialized")
        except Exception as exc:  # noqa: BLE-001
            logger.warning(f"[web_search] tavily rewrite LLM unavailable: {exc}")
            self._rewrite_llm = None

        return self._rewrite_llm

    def _rewrite_query_with_llm(self, query: str) -> str:
        """Rewrite long query using LLM while preserving core legal meaning."""
        llm = self._get_rewrite_llm()
        if llm is None:
            return self._hard_trim_to_limit(query, _TAVILY_MAX_QUERY_CHARS)

        prompt = (
            "Bạn là bộ rút gọn truy vấn cho web search pháp lý.\n"
            f"Hãy viết lại câu hỏi dưới {_TAVILY_MAX_QUERY_CHARS} ký tự, rõ nghĩa, giữ các từ khóa pháp lý chính, số điều/khoản/số văn bản nếu có.\n"
            "Không thêm giải thích. Chỉ trả về truy vấn đã rút gọn.\n\n"
            f"Câu hỏi gốc:\n{query}"
        )

        try:
            response = llm.invoke([{"role": "user", "content": prompt}])
            content = response.content
            if isinstance(content, list):
                rewritten = "".join(
                    block.get("text", "")
                    for block in content
                    if isinstance(block, dict)
                )
            else:
                rewritten = str(content)

            rewritten = self._normalize_query_whitespace(rewritten)
            if not rewritten:
                return self._hard_trim_to_limit(query, _TAVILY_MAX_QUERY_CHARS)

            return self._hard_trim_to_limit(rewritten, _TAVILY_MAX_QUERY_CHARS)
        except Exception as exc:  # noqa: BLE-001
            logger.warning(f"[web_search] tavily rewrite LLM failed: {exc}")
            return self._hard_trim_to_limit(query, _TAVILY_MAX_QUERY_CHARS)

    def _rewrite_tavily_query(self, query: str) -> str:
        """
        3-stage Tavily query handling:
        1) pass-through when <= 400 chars,
        2) normalize whitespace and retry,
        3) LLM rewrite fallback when still over limit.
        """
        original = str(query or "").strip()
        if len(original) <= _TAVILY_MAX_QUERY_CHARS:
            return original

        normalized_query = self._normalize_query_whitespace(original)
        if len(normalized_query) <= _TAVILY_MAX_QUERY_CHARS:
            logger.info(
                "[web_search] provider=tavily query normalized to fit limit (%s -> %s)",
                len(original),
                len(normalized_query),
            )
            return normalized_query

        logger.info(
            "[web_search] provider=tavily query still over limit after normalization (%s -> %s), calling rewrite LLM",
            len(original),
            len(normalized_query),
        )
        rewritten = self._rewrite_query_with_llm(normalized_query)
        logger.info(
            "[web_search] provider=tavily rewritten query length=%s",
            len(rewritten),
        )
        return rewritten

    def search_context(self, query: str) -> dict[str, Any]:
        """
        Run web search using the next available key and return provider-specific fields.

        On 429 the offending key is cooldowned and the call retried with the
        next key.  Returns empty result only when all keys are exhausted.
        
        For Tavily: returns {provider, answer, results}
        For SerpAPI: returns {provider, text_blocks, markdown, references}
        """
        if not self.enabled:
            logger.info("[web_search] skipped: no available keys")
            if self._provider == "tavily":
                return {
                    "provider": self._provider,
                    "answer": "",
                    "results": [],
                }
            else:
                return {
                    "provider": self._provider,
                    "text_blocks": [],
                    "markdown": "",
                    "references": [],
                }

        used_keys: list[str] = []
        while True:
            key = self._get_key()
            if not key:
                # Every key has been rate-limited — wait and retry once.
                time.sleep(1.0)
                if self._get_key() is None:
                    logger.warning("[web_search] all keys are rate-limited")
                    if self._provider == "tavily":
                        return {
                            "provider": self._provider,
                            "answer": "",
                            "results": [],
                        }
                    else:
                        return {
                            "provider": self._provider,
                            "text_blocks": [],
                            "markdown": "",
                            "references": [],
                        }
                continue

            if key in used_keys:
                # We've already tried every key once.
                logger.warning("[web_search] all keys exhausted after one attempt each")
                if self._provider == "tavily":
                    return {
                        "provider": self._provider,
                        "answer": "",
                        "results": [],
                    }
                else:
                    return {
                        "provider": self._provider,
                        "text_blocks": [],
                        "markdown": "",
                        "references": [],
                    }
            used_keys.append(key)

            try:
                if self._provider == "tavily":
                    normalized = self._search_tavily(query, key)
                    answer = normalized.get("answer", "")
                    results = normalized.get("results", [])

                    logger.info(
                        f"[web_search] provider={self._provider} got {len(results)} results with answer"
                    )
                    return {
                        "provider": self._provider,
                        "answer": answer,
                        "results": results,
                    }
                else:
                    search_results = self._search_serpapi(query, key)
                    blocks = self._extract_text_blocks(search_results)
                    markdown = self._extract_markdown(search_results, blocks)
                    references = self._extract_references(search_results)

                    logger.info(
                        f"[web_search] provider={self._provider} got {len(blocks)} text blocks"
                    )
                    return {
                        "provider": self._provider,
                        "text_blocks": blocks,
                        "markdown": markdown,
                        "references": references,
                    }
            except Exception as exc:  # noqa: BLE-001
                if self._is_rate_limit(exc):
                    self._mark_rate_limited(key)
                    logger.warning(
                        f"[web_search] provider={self._provider} 429 on key {key[:8]}... trying next key"
                    )
                    continue
                logger.warning(f"[web_search] provider={self._provider} non-rate-limit error: {exc}")
                if self._provider == "tavily":
                    return {
                        "provider": self._provider,
                        "answer": "",
                        "results": [],
                    }
                else:
                    return {
                        "provider": self._provider,
                        "text_blocks": [],
                        "markdown": "",
                        "references": [],
                    }

    def search_text_blocks(self, query: str) -> list[str]:
        """
        Run Google AI Mode search and return normalized text blocks.

        Returns empty list on disabled mode or any recoverable error.
        """
        return self.search_context(query).get("text_blocks", [])


@lru_cache(maxsize=1)
def get_web_search_service() -> WebSearchService:
    """Singleton accessor for web search service."""
    return WebSearchService()
