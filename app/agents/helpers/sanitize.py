import re
import unicodedata

from app.agents.helpers.patterns import (
    _EMOJI_PATTERN,
    _ZERO_WIDTH_PATTERN,
    _MULTI_WHITESPACE_PATTERN,
    _REPEATED_PUNCT_PATTERN,
)


def _sanitize_query(query: str) -> str:
    if not query:
        return ""

    text = unicodedata.normalize("NFC", query)
    text = _EMOJI_PATTERN.sub('', text)
    text = _ZERO_WIDTH_PATTERN.sub('', text)
    text = _MULTI_WHITESPACE_PATTERN.sub(' ', text)
    text = _REPEATED_PUNCT_PATTERN.sub(r'\1', text)

    return text.strip()


def _sanitize_web_source_phrasing(answer: str) -> str:
    if not answer:
        return answer

    sanitized = answer
    substitutions = [
        (r"(?i)\bdựa trên\s+(?:thông tin\s+)?(?:tham khảo\s+)?từ\s+web\s*[,:\-]?\s*", "Dựa trên "),
        (r"(?i)\btheo\s+(?:thông tin\s+)?(?:tham khảo\s+)?từ\s+web\s*[,:\-]?\s*", "Theo "),
        (r"(?i)\btheo\s+nguồn\s+web\s*[,:\-]?\s*", "Theo "),
        (r"(?i)\bdựa trên\s+nguồn\s+web\s*[,:\-]?\s*", "Dựa trên "),
        (r"(?i)\btham khảo\s+từ\s+web\b", ""),
        (r"(?i)\btừ\s+web\b", ""),
    ]

    for pattern, repl in substitutions:
        sanitized = re.sub(pattern, repl, sanitized)

    sanitized = re.sub(r"[ \t]{2,}", " ", sanitized)
    sanitized = re.sub(r"[ \t]+([,.;:!?])", r"\1", sanitized)
    return sanitized.strip()


def _postprocess_generated_answer(answer: str, query_type: str) -> str:
    if not answer:
        return answer

    text = answer

    text = re.sub(r"^\s*\d+\.\s*\n+(?=\*\*)", "", text)
    text = re.sub(r"^\s*\d+\.\s*\n+(?=\S)", "", text)

    text = re.sub(r"\[([^\]]*)\]\(\s*https?://[^)]+\)", r"\1", text)
    text = re.sub(r"\[\s*\]\(\s*https?://[^)]+\)", "", text)
    text = re.sub(r"https?://[^\s)\]>\"']+", "", text)

    text = re.sub(r"([^\n])📌", r"\1\n\n📌", text)
    text = re.sub(r"([^\n])💡", r"\1\n\n💡", text)

    text = re.sub(r"(?<!\n)---(?=\s)", r"\n\n---", text)
    text = re.sub(r"---\s*([^\n\r])", r"---\n\n\1", text)

    if query_type == "qa":
        text = re.sub(
            r"(\[[A-D]\])\s*(\*\*Căn cứ pháp lý:\*\*|Căn cứ pháp lý:)",
            r"\1\n\n\2", text, flags=re.IGNORECASE,
        )
        text = re.sub(
            r"(\*\*Căn cứ pháp lý:\*\*|Căn cứ pháp lý:)\s*📌",
            r"\1\n\n📌", text, flags=re.IGNORECASE,
        )
        text = re.sub(
            r"([^\n])\s*(\*\*Giải thích:\*\*)",
            r"\1\n\n\2", text, flags=re.IGNORECASE,
        )
        text = re.sub(
            r"([\.\!\?])\s+(Giải thích:)",
            r"\1\n\n\2", text, flags=re.IGNORECASE,
        )
        text = re.sub(
            r"([^\n])\s*(\*\*Tại sao các đáp án khác sai:\*\*)",
            r"\1\n\n\2", text, flags=re.IGNORECASE,
        )
        text = re.sub(
            r"([\.\!\?])\s+(Tại sao các đáp án khác sai:)",
            r"\1\n\n\2", text, flags=re.IGNORECASE,
        )

    if query_type in {"lookup", "concept"}:
        text = re.sub(
            r"([^\n])\s*(\*\*(?:Trả lời ngắn gọn|Chi tiết phân tích|Quyền cụ thể|Nghĩa vụ cụ thể|"
            r"Phân tích thực tiễn|Khuyến nghị)\b[^*\n]*\*\*)",
            r"\1\n\n\2", text, flags=re.IGNORECASE,
        )

    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def _append_disclaimer(answer: str, query_type: str) -> str:
    if not answer or query_type in {"greeting", "general_chat"}:
        return answer

    if "QBroker AI" in answer:
        return answer

    disclaimer = (
        "\n\n---\n\n"
        "Trên đây là kết quả tra cứu của Q-Broker AI để bạn tham khảo. "
        "Xin lưu ý rằng nội dung này không phải là tư vấn pháp lý, "
        "không thay thế tư vấn của luật sư."
    )
    return answer + disclaimer
