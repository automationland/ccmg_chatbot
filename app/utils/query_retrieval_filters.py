"""Trích số hiệu luật (law_no) từ câu hỏi tự nhiên — dùng lọc Qdrant."""

from __future__ import annotations

import re
from typing import Optional

# Ví dụ: 31/2024/QH15, 52/2014/QH13 (QH không phân biệt hoa thường)
_LAW_NO_PATTERN = re.compile(
    r"\b(\d{1,3}/\d{4}/QH\d{1,3})\b",
    re.IGNORECASE,
)


def extract_law_no_from_query(text: str) -> Optional[str]:
    """
    Tìm số hiệu luật dạng XX/YYYY/QHZZ trong câu hỏi.

    Chuẩn hóa phần QH... thành chữ hoa để khớp metadata upload.
    """
    if not text:
        return None
    m = _LAW_NO_PATTERN.search(text)
    if not m:
        return None
    raw = m.group(1)
    parts = raw.split("/")
    if len(parts) != 3:
        return raw
    return f"{parts[0]}/{parts[1]}/{parts[2].upper()}"
