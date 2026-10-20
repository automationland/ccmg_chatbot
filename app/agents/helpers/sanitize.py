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


# Section headers the answer templates use (prompts.py / generate.py); "Bẫy thi" keeps its ⚠️ prefix
_SECTION_HEADERS = (
    "Căn cứ pháp lý|Cơ sở pháp lý|Giải thích|Vì sao các phương án khác sai|Tại sao các đáp án khác sai"
    "|Trả lời ngắn gọn|Kết luận trọng tâm|Tổng quan|Các văn bản chính|Mối quan hệ giữa các luật"
    "|Bạn có thể hỏi tiếp|Chưa đủ căn cứ"
)


def _in_table_row(text: str, pos: int) -> bool:
    line_start = text.rfind("\n", 0, pos) + 1
    return text[line_start:pos].lstrip().startswith("|")


def _postprocess_generated_answer(answer: str, query_type: str) -> str:
    if not answer:
        return answer

    text = answer

    text = re.sub(r"^\s*\d+\.\s*\n+(?=\*\*)", "", text)
    text = re.sub(r"^\s*\d+\.\s*\n+(?=\S)", "", text)

    # LLM đôi khi chép tiêu đề mục "🔷 ..." của system prompt vào câu trả lời
    text = re.sub(r"^[ \t]*🔷[^\n]*\n*", "", text, flags=re.MULTILINE)

    text = re.sub(r"\[([^\]]*)\]\(\s*https?://[^)]+\)", r"\1", text)
    text = re.sub(r"\[\s*\]\(\s*https?://[^)]+\)", "", text)
    text = re.sub(r"https?://[^\s)\]>\"']+", "", text)

    # Đảm bảo emoji và tiêu đề khối chuẩn dính liền trên cùng 1 dòng
    text = re.sub(r"🎯\s*\n+\s*(\*\*Kết luận trọng tâm\b)", r"🎯 \1", text, flags=re.IGNORECASE)
    text = re.sub(r"📌\s*\n+\s*(\*\*Căn cứ pháp lý\b)", r"📌 \1", text, flags=re.IGNORECASE)
    text = re.sub(r"💡\s*\n+\s*(\*\*Phân tích chuyên sâu\b)", r"💡 \1", text, flags=re.IGNORECASE)
    text = re.sub(r"⚠️\s*\n+\s*(\*\*Lưu ý thực tiễn & Bẫy thi\b)", r"⚠️ \1", text, flags=re.IGNORECASE)

    # Đảm bảo trước mỗi khối có đúng khoảng cách 2 dòng trống (\n\n)
    text = re.sub(r"([^\n])\s*(🎯\s*\*\*Kết luận trọng tâm\b)", r"\1\n\n\2", text, flags=re.IGNORECASE)
    text = re.sub(r"([^\n])\s*(📌\s*\*\*Căn cứ pháp lý\b)", r"\1\n\n\2", text, flags=re.IGNORECASE)
    text = re.sub(r"([^\n])\s*(💡\s*\*\*Phân tích chuyên sâu\b)", r"\1\n\n\2", text, flags=re.IGNORECASE)
    text = re.sub(r"([^\n])\s*(⚠️\s*\*\*Lưu ý thực tiễn & Bẫy thi\b)", r"\1\n\n\2", text, flags=re.IGNORECASE)

    # Tiêu đề mục in đậm (không còn icon đứng trước) luôn bắt đầu một đoạn mới, kể cả khi model
    # viết dính vào câu trước: "…khác.**Giải thích:**" → "…khác.\n\n**Giải thích:**".
    # "**Đáp án: [B]**Căn cứ pháp lý:**" (thiếu ** mở) → giữ nguyên bold của dòng đáp án.
    text = re.sub(rf"(\*\*[^*\n]+\*\*)((?:{_SECTION_HEADERS})[^*\n]{{0,60}}:\*\*)", r"\1\n\n**\2", text, flags=re.IGNORECASE)
    # (an icon right before the header — "📌 **Căn cứ pháp lý:**" — stays attached to it)
    text = re.sub(rf"([^\s📌🎯💡⚠️])[ \t]*(\*\*(?:{_SECTION_HEADERS})[^*\n]{{0,60}}:\*\*)", r"\1\n\n\2", text, flags=re.IGNORECASE)
    # Dòng căn cứ kiểu cũ "📌 …" dính vào câu trước
    text = re.sub(r"([^\n])[ \t]*(📌)", r"\1\n\n\2", text)

    # Giữ bullet point và tiêu đề con cùng nằm trên 1 dòng
    # Chỉ nối khi dòng trên là ký hiệu bullet đứng một mình ("-", "*", "•"). Trước đây "[*-•]" là một
    # KHOẢNG ký tự (gần như mọi chữ) nên tiêu đề in đậm "**1. Quyền...**" bị dính vào cuối dòng trước.
    text = re.sub(r"(^[ \t]*[*\-•])[ \t]*\n+[ \t]*(\*\*)", r"\1 \2", text, flags=re.MULTILINE)

    # Tách đường kẻ ngang "---" thành khối riêng, trừ dòng phân cách của bảng markdown "|---|---|"
    text = re.sub(
        r"(?<!\n)---(?=\s)",
        lambda m: m.group(0) if _in_table_row(m.string, m.start()) else "\n\n---",
        text,
    )
    text = re.sub(
        r"---\s*([^\n\r])",
        lambda m: m.group(0) if _in_table_row(m.string, m.start()) else f"---\n\n{m.group(1)}",
        text,
    )

    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def _append_disclaimer(answer: str, query_type: str) -> str:
    if not answer or query_type in {"greeting", "general_chat"}:
        return answer

    if "Q-Broker AI" in answer or "QBroker AI" in answer:  # model or a cached answer already has it
        return answer

    disclaimer = "\n\n---\n\nThông tin tham khảo từ Q-Broker AI, không thay thế tư vấn của luật sư."
    return answer + disclaimer
