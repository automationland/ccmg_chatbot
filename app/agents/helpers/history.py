from typing import Any

from app.agents.helpers.constants import HISTORY_MAX_MESSAGES
from app.agents.helpers.llm_utils import _normalize_message


def _build_history_context(messages: list, current_query: str) -> tuple[str, list[tuple[str, str]]]:
    normalized: list[tuple[str, str]] = []
    for msg in messages:
        role, content = _normalize_message(msg)
        if role and content:
            normalized.append((role, content))

    if normalized and normalized[-1][0] == "user" and normalized[-1][1] == (current_query or "").strip():
        normalized = normalized[:-1]

    recent = normalized[-HISTORY_MAX_MESSAGES:]
    return "", recent
