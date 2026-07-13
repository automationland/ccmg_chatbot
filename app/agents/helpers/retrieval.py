import re
from typing import Any, Optional

from app.agents.helpers.constants import (
    MAX_CONTEXT_DOCS_BY_TYPE,
    MAX_DOC_CHARS_BY_TYPE,
    MAX_WEB_CONTEXT_CHARS,
    WEB_MAX_TEXT_BLOCKS,
    WEB_MAX_BLOCK_CHARS,
)
from app.agents.helpers.patterns import _LAW_PATTERNS, _LEGAL_KEYWORDS
from app.utils.query_retrieval_filters import extract_law_no_from_query


def _extract_law_id(text: str) -> Optional[str]:
    for law_id, pattern in _LAW_PATTERNS:
        if pattern.search(text):
            return law_id
    return None


def _retrieval_filters_from_query(query: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    law_id = _extract_law_id(query)
    if law_id:
        out["law_id"] = law_id
    law_no = extract_law_no_from_query(query)
    if law_no:
        out["law_no"] = law_no
    return out


def _format_mcq_collection_content(raw_content: str, metadata: dict[str, Any], query_type: str) -> str:
    if query_type not in {"qa", "concept"}:
        return raw_content

    question = str(metadata.get("question") or "").strip()
    options = metadata.get("options")
    correct_answer = str(metadata.get("correct_answer") or "").strip()
    answer_text = str(metadata.get("answer_text") or "").strip()
    explanation = str(metadata.get("explanation") or "").strip()
    law_reference = str(metadata.get("law_reference") or "").strip()

    if query_type == "concept":
        parts = []
        if explanation:
            parts.append(f"Giải thích:\n{explanation}")
        if law_reference:
            parts.append(f"Căn cứ pháp lý:\n{law_reference}")
        return "\n\n".join(parts) if parts else raw_content

    parts = []
    if question:
        parts.append(f"Câu hỏi:\n{question}")

    if isinstance(options, dict):
        option_lines = [
            f"{letter}. {options.get(letter)}"
            for letter in ("A", "B", "C", "D", "E")
            if options.get(letter)
        ]
        if option_lines:
            parts.append("Phương án:\n" + "\n".join(option_lines))

    if answer_text:
        parts.append(f"Đáp án:\n{answer_text}")
    elif correct_answer:
        parts.append(f"Đáp án đúng:\n{correct_answer}")

    if explanation:
        parts.append(f"Giải thích:\n{explanation}")
    if law_reference:
        parts.append(f"Căn cứ pháp lý:\n{law_reference}")

    return "\n\n".join(parts) if parts else raw_content


def _trim_text_block(text: str, limit: int) -> str:
    value = str(text or "").strip()
    if len(value) <= limit:
        return value
    trimmed = value[:limit].rstrip()
    if " " in trimmed:
        trimmed = trimmed.rsplit(" ", 1)[0].rstrip()
    return trimmed + "..."


def _prepare_docs_for_generation(docs: list[dict], query_type: str) -> list[dict]:
    limit = MAX_CONTEXT_DOCS_BY_TYPE.get(query_type, 4)
    char_limit = MAX_DOC_CHARS_BY_TYPE.get(query_type, 800)
    prepared: list[dict] = []
    seen_keys: set[tuple[str, str, str]] = set()

    for doc in docs:
        meta = doc.get("metadata", {})
        key = (
            str(meta.get("law_id") or ""),
            str(meta.get("exact_citation") or ""),
            str(doc.get("content") or "")[:180],
        )
        if key in seen_keys:
            continue
        seen_keys.add(key)

        item = dict(doc)
        item["content"] = _trim_text_block(doc.get("content", ""), char_limit)
        prepared.append(item)
        if len(prepared) >= limit:
            break

    return prepared


def _prepare_web_context(state: Any) -> str:
    web_markdown = (state.get("web_markdown") or "").strip()
    if web_markdown:
        return _trim_text_block(web_markdown, MAX_WEB_CONTEXT_CHARS)

    blocks = state.get("web_text_blocks", []) or []
    if not blocks:
        return ""

    compact_blocks = [
        f"- {_trim_text_block(block, WEB_MAX_BLOCK_CHARS)}"
        for block in blocks[:WEB_MAX_TEXT_BLOCKS]
        if str(block).strip()
    ]
    return _trim_text_block("\n\n".join(compact_blocks), MAX_WEB_CONTEXT_CHARS)


def _should_use_web_search(state: Any) -> bool:
    query_type = state.get("query_type", "")
    query = (state.get("query") or "").lower()

    if query_type == "qa":
        return True
    if query_type != "concept":
        return False

    dynamic_markers = (
        "moi nhat", "mới nhất", "thuc te", "thực tế",
        "cap nhat", "cập nhật", "huong dan", "hướng dẫn",
    )
    return any(marker in query for marker in dynamic_markers)
