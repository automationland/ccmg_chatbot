"""In-memory cache of answers to stand-alone questions.

Exam-prep questions repeat a lot across learners; a hit skips retrieval + LLM (~5–15s → <1s).
Exact match after light normalization only — two legal questions differing by one number can
have different answers, so no fuzzy/semantic matching here.
"""
import json
import re
import threading
import time
import unicodedata
from collections import OrderedDict
from typing import Any, Optional


def make_cache_key(query: str, filters: Optional[dict] = None) -> str:
    text = unicodedata.normalize("NFC", query or "").lower()
    text = re.sub(r"\s+", " ", text).strip().rstrip("?.!… ").strip()
    return text + "|" + json.dumps(filters or {}, sort_keys=True, ensure_ascii=False)


class AnswerCache:
    def __init__(self, max_items: int, ttl_seconds: float):
        self.max_items = max_items
        self.ttl_seconds = ttl_seconds
        self._data: "OrderedDict[str, tuple[float, Any]]" = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str) -> Optional[Any]:
        with self._lock:
            item = self._data.get(key)
            if item is None:
                return None
            stored_at, value = item
            if time.monotonic() - stored_at > self.ttl_seconds:
                del self._data[key]
                return None
            self._data.move_to_end(key)
            return value

    def set(self, key: str, value: Any) -> None:
        with self._lock:
            self._data[key] = (time.monotonic(), value)
            self._data.move_to_end(key)
            while len(self._data) > self.max_items:
                self._data.popitem(last=False)

    def __len__(self) -> int:
        return len(self._data)
