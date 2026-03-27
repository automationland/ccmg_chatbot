"""Web search service using SerpAPI Google AI Mode."""

from __future__ import annotations

from functools import lru_cache
import re
from typing import Any

import serpapi

from app.config.settings import get_settings
from app.core.logger import logger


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
    """Wraps SerpAPI client for external AI-mode search context."""

    def __init__(self) -> None:
        settings = get_settings()
        self.api_key = getattr(settings, "serpapi_api_key", "") or ""
        self.client = serpapi.Client(api_key=self.api_key) if self.api_key else None

    @property
    def enabled(self) -> bool:
        """True when SerpAPI key exists and client is initialized."""
        return self.client is not None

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

    def search_context(self, query: str) -> dict[str, Any]:
        """Run Google AI Mode and return both text blocks and merged markdown."""
        if not self.enabled:
            logger.info("[web_search] skipped: SERPAPI key missing")
            return {"text_blocks": [], "markdown": "", "references": []}

        try:
            results: dict[str, Any] = self.client.search(
                {
                    "engine": "google_ai_mode",
                    "q": query,
                }
            )
            blocks = self._extract_text_blocks(results)
            markdown = self._extract_markdown(results, blocks)
            references = self._extract_references(results)

            logger.info(f"[web_search] got {len(blocks)} text blocks")
            return {
                "text_blocks": blocks,
                "markdown": markdown,
                "references": references,
            }
        except Exception as exc:
            logger.warning(f"[web_search] failed: {exc}")
            return {"text_blocks": [], "markdown": "", "references": []}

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
