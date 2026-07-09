"""
Custom LangGraph StateGraph for the CCMG Exam Prep Agent.

Optimized flow with LLM summarization memory:

  extract_query → classify_query ─── greeting ──► generate_greeting → finalize → END
                                  │
                                  └── mcq/lookup/concept
                                          │
                                          ▼
                                      retrieve → grade_documents (heuristic, no LLM)
                                                        │
                                           relevant ────┤──── irrelevant + retry<1
                                              │                     │
                                              ▼                     ▼
                                   summarize_history       rewrite_query (LLM)
                                          (LLM)                    │
                                              │                    │
                                              ▼                    └──► retrieve (loop)
                                          generate
                                              │                     │
                                              ▼
                                          finalize
                                              │
                                              ▼
                                             END

Classification: cascaded regex → LLM fallback
  - greeting / mcq / lookup / legal-keyword concept: regex only (0 LLM calls)
  - ambiguous query (no regex match): 1 small LLM call to classify concept vs general_chat

LLM calls per request:
  - Happy path (MCQ/concept with good docs): 1-2 calls (summarize if needed + generate)
  - Ambiguous query: +1 classify call
  - Greeting: 1 call (generate_greeting)
  - Off-topic: 1 call (classify only, no retrieval)
  - Bad retrieval: 2 calls (rewrite_query + generate)
"""

import logging
import json
import re
import threading
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from typing import TypedDict, Annotated, Literal, Any, Optional

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
# pyrefly: ignore [missing-import]
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages

from langchain_core.retrievers import BaseRetriever
from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document as LangchainDocument
from langchain_classic.retrievers.document_compressors import CrossEncoderReranker
from qdrant_client import QdrantClient
from qdrant_client import models

from app.agents.prompts import CCMG_SYSTEM_PROMPT
from app.config.settings import get_settings
from app.services.search_service import get_search_service
from app.services.web_search_service import get_web_search_service
from app.utils.collection_profiles import get_search_profile
from app.utils.query_retrieval_filters import extract_law_no_from_query

logger = logging.getLogger(__name__)

# ─── Retrieval & scoring constants ─────────────────────────────────────────────
CHAT_SEARCH_TYPE = "hybrid"
CHAT_TOP_K = 8
SCORE_DROP_MARGIN_COSINE = 0.20
SCORE_DROP_MARGIN_RERANK = 1.5
ABSOLUTE_MIN_SCORE = 0.55
MIN_KEEP_DOCS = 5
GRADE_TOP1_MIN_COSINE = 0.70
GRADE_TOP1_MIN_RERANK = 4.5
# Cross-encoder rerank scores are typically >> 1; Qdrant cosine/RRF stay in [0, 1].
RERANK_SCORE_DOMAIN_MIN = 2.0
COSINE_THRESHOLD_CAP = 0.99
FOLLOWUP_PENALTY_COSINE = 0.10
FOLLOWUP_PENALTY_RERANK = 0.5
HISTORY_MAX_MESSAGES = 6
HISTORY_SUMMARY_TRIGGER = 12
HISTORY_SUMMARY_ITEMS = 6
HISTORY_SUMMARY_MAX_LINE_CHARS = 200
WEB_MAX_TEXT_BLOCKS = 4
WEB_MAX_BLOCK_CHARS = 320
MAX_CONTEXT_DOCS_BY_TYPE = {
    "lookup": 4,
    "concept": 4,
    "qa": 5,
}
MAX_DOC_CHARS_BY_TYPE = {
    "lookup": 900,
    "concept": 750,
    "qa": 1100,
}
MAX_WEB_CONTEXT_CHARS = 1200
PROMPT_TRACE_FILE = Path("logs/prompt_traces.json")
PROMPT_TRACE_MAX_ITEMS = 1000
_PROMPT_TRACE_LOCK = threading.Lock()

# ─── Global Model Singletons (load once at import) ────────────────────────────
_hybrid_lock = threading.Lock()


def _select_device() -> str:
    try:
        import torch

        if torch.cuda.is_available():
            return "cuda"
        if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            return "mps"
    except Exception:
        pass
    return "cpu"


def _init_hybrid_resources() -> tuple[QdrantClient, Any, Any, Any, Any]:
    settings = get_settings()
    qdrant_client = QdrantClient(
        url=settings.qdrant_url,
        api_key=settings.qdrant_api_key,
        timeout=getattr(settings, "qdrant_timeout_seconds", 60),
    )

    from sentence_transformers import SentenceTransformer
    from fastembed import SparseTextEmbedding, LateInteractionTextEmbedding

    device = _select_device()
    dense_model = SentenceTransformer("BAAI/bge-m3", device=device)
    sparse_model = SparseTextEmbedding(model_name="Qdrant/bm25")
    colbert_model = LateInteractionTextEmbedding(model_name="colbert-ir/colbertv2.0")
    return qdrant_client, dense_model, sparse_model, colbert_model, device


try:
    _hybrid_qdrant_client, _hybrid_dense_model, _hybrid_sparse_model, _hybrid_colbert_model, _hybrid_device = _init_hybrid_resources()
    logger.info("Hybrid search resources initialized (device=%s).", _hybrid_device)
except Exception as exc:
    logger.exception("Failed to initialize hybrid search resources at import time: %s", exc)
    _hybrid_qdrant_client = None
    _hybrid_dense_model = None
    _hybrid_sparse_model = None
    _hybrid_colbert_model = None
    _hybrid_device = "cpu"


_reranker_model = None


def _init_reranker():
    device = _select_device()
    logger.info("Initializing BAAI/bge-reranker-v2-m3 on %s...", device)
    from sentence_transformers import CrossEncoder
    return CrossEncoder("BAAI/bge-reranker-v2-m3", max_length=512, device=device)


try:
    _reranker_model = _init_reranker()
except Exception as exc:
    logger.exception("Failed to initialize reranker at import time: %s", exc)
    _reranker_model = None


def _get_hybrid_search_resources() -> tuple[QdrantClient, Any, Any, Any]:
    if _hybrid_qdrant_client and _hybrid_dense_model and _hybrid_sparse_model and _hybrid_colbert_model:
        return _hybrid_qdrant_client, _hybrid_dense_model, _hybrid_sparse_model, _hybrid_colbert_model
    raise RuntimeError("Hybrid search resources failed to initialize at import time.")


# ─── Law ID extraction patterns ───────────────────────────────────────────────
# Year is optional — CCMG database chỉ có 1 version mỗi luật.
# Patterns ordered most-specific first to avoid false matches.

_LAW_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("LCC2024", re.compile(
        r"(?:Luật\s+)?Công\s+chứng(?:\s*2024)?|LCC2024",
        re.IGNORECASE
    )),
    ("LKDBDS2023", re.compile(
        r"(?:Luật\s+)?[Kk]inh\s+doanh\s+[Bb]ất\s+động\s+sản(?:\s*2023)?|LKDBDS2023",
        re.IGNORECASE
    )),
    ("LNO2023", re.compile(
        r"(?:Luật\s+)?[Nn]hà\s+ở(?:\s*2023)?|LNO2023",
        re.IGNORECASE
    )),
    # Distinguish Đất đai gốc vs SĐBS (hyphen in chunk metadata).
    ("LDD2024-SDBS", re.compile(
        r"(?:Luật\s+)?[Đđ]ất\s+đai(?:\s*2024)?(?:\s*[,;-]?\s*(?:sửa\s*đổi|bổ\s*sung|sửa\s*đổi,\s*bổ\s*sung))+"
        r"|LDD2024[-_]SDBS",
        re.IGNORECASE
    )),
    ("LDD2024", re.compile(
        r"(?:Luật\s+)?[Đđ]ất\s+đai(?:\s*2024)?|LDD2024",
        re.IGNORECASE
    )),
    ("LDS2015", re.compile(
        r"(?:Bộ\s+luật\s+|[Ll]uật\s+)[Dd]ân\s+sự(?:\s*2015)?|LDS2015",
        re.IGNORECASE
    )),
    ("LDT", re.compile(
        r"(?:Luật\s+)?[Đđ]ầu\s+tư(?:\s*2025)?|LDT\b|LDT2025",
        re.IGNORECASE
    )),
    ("LXD2014", re.compile(
        r"(?:Luật\s+)?[Xx]ây\s+dựng(?:\s*2014)?|LXD2014",
        re.IGNORECASE
    )),
    ("LCRT2022", re.compile(
        r"(?:Luật\s+)?[Pp]hòng(?:\s*,)?\s*chống\s+rửa\s+tiền(?:\s*2022)?|LCRT2022",
        re.IGNORECASE
    )),
    ("LTHUETNCN-SDBS", re.compile(
        r"(?:Luật\s+)?[Tt]huế\s+[Tt]hu\s+nhập\s+cá\s+nhân(?:\s*[,;-]?\s*(?:sửa\s*đổi|bổ\s*sung|sửa\s*đổi,\s*bổ\s*sung))+"
        r"|LTHUETNCN[-_]SDBS",
        re.IGNORECASE
    )),
    ("LTHUETNCN2007", re.compile(
        r"(?:Luật\s+)?[Tt]huế\s+[Tt]hu\s+nhập\s+cá\s+nhân(?:\s*2007)?|LTHUETNCN2007",
        re.IGNORECASE
    )),
    ("LTHUETNDN", re.compile(
        r"(?:Luật\s+)?[Tt]huế\s+[Tt]hu\s+nhập\s+doanh\s+nghiệp|LTHUETNDN",
        re.IGNORECASE
    )),
    ("LTHUE-SDBS", re.compile(
        r"(?:Luật\s+)?[Tt]huế\s+sửa\s*đổi\s*bổ\s*sung|LTHUE[-_]SDBS",
        re.IGNORECASE
    )),
    ("LTHUEGTGT2024", re.compile(
        r"(?:Luật\s+)?[Tt]huế\s+[Gg]iá\s+trị\s+gia\s+tăng(?:\s*2024)?|LTHUEGTGT2024",
        re.IGNORECASE
    )),
    ("LTHUESDDPHINONGNGHIEP2024", re.compile(
        r"(?:Luật\s+)?[Tt]huế\s+sử\s+dụng\s+đất\s+phi\s+nông\s+nghiệp(?:\s*2024)?|LTHUESDDPHINONGNGHIEP2024",
        re.IGNORECASE
    )),
    ("LTHUESDDNONGNGHIEP1993", re.compile(
        r"(?:Luật\s+)?[Tt]huế\s+sử\s+dụng\s+đất\s+nông\s+nghiệp(?:\s*1993)?|LTHUESDDNONGNGHIEP1993",
        re.IGNORECASE
    )),
]

_GREETING_PATTERNS = re.compile(
    r"^(xin\s+chào|chào|hello|hi|hey|xin\s+lỗi|cảm\s+ơn|thanks|thank\s+you"
    r"|bạn\s+(là\s+)?ai|bạn\s+tên\s+gì|giới\s+thiệu"
    r"|help|hướng\s+dẫn|bạn\s+làm\s+được\s+gì"
    r"|ok|oke|ừ|vâng|dạ|được)\b",
    re.IGNORECASE,
)

_LEGAL_KEYWORDS = re.compile(
    r"(?:lu[aâậ]t|[dđ]i[eêề]u|kho[aả]n|[dđ]i[eể]m|ngh[iị]\s*[dđ][iị]nh|th[oô]ng\s*t[uư]"
    r"|b[aấ]t\s*[dđ][oộ]ng\s*s[aả]n|[dđ][aấ]t\s*[dđ]ai"
    r"|nh[aà]\s*[oở]|x[aâ]y\s*d[uự]ng|m[oô]i\s*gi[oớ]i|kinh\s*doanh|thu[eế]|d[aâ]n\s*s[uự]|[dđ][aầ]u\s*t[uư]"
    r"|r[uử]a\s*ti[eề]n|ch[uứ]ng\s*ch[iỉ]|h[aà]nh\s*ngh[eề]|ccmg|s[aá]t\s*h[aạ]ch|[oô]n\s*thi"
    r"|quy[eề]n\s*s[uử]\s*d[uụ]ng|s[oở]\s*h[uữ]u|chuy[eể]n\s*nh[uượ]ng|cho\s*thu[eê]|th[eế]\s*ch[aấ]p"
    r"|gi[aấ]y\s*ch[uứ]ng\s*nh[aậ]n|quy\s*ho[aạ]ch|b[oồ]i\s*th[uườ]ng|gi[aả]i\s*ph[oó]ng|t[aá]i\s*[dđ][iị]nh\s*c[uư]"
    r"|[dđ][aă]ng\s*k[yý]|c[aấ]p\s*ph[eé]p|h[oợ]p\s*[dđ][oồ]ng|giao\s*d[iị]ch|c[oô]ng\s*ch[uứ]ng"
    r"|s[aà]n\s*giao\s*d[iị]ch|d[uự]\s*[aá]n|ph[aâ]n\s*l[oô]|t[aá]ch\s*th[uử]a"
    r"|tr[aắ]c\s*nghi[eệ]m|c[aâ]u\s*h[oỏ]i\s*thi|[dđ][eề]\s*thi|[dđ][aá]p\s*[aá]n"
    r"|b[aả]ng\s*gi[aá]\s*[dđ][aấ]t|gi[aá]\s*[dđ][aấ]t|[dđ][iị]nh\s*gi[aá]|thu\s*h[oồ]i"
    r"|ph[aá]p\s*lu[aậ]t|ph[aá]p\s*l[yý]|quy\s*[dđ][iị]nh|v[aă]n\s*b[aả]n"
    r"|t[oổ]\s*ch[uứ]c|c[aá]\s*nh[aâ]n|doanh\s*nghi[eệ]p|ng[uườ]i\s*n[uướ]c\s*ngo[aà]i"
    r"|th[uừ]a\s*k[eế]|di\s*ch[uú]c|t[aặ]ng\s*cho|mua\s*b[aá]n"
    r"|ban\s*h[aà]nh|[aá]p\s*d[uụ]ng|th[oờ]i\s*gian|hi[eệ]u\s*l[uực]|th[oờ]i\s*h[aạ]n"
    r"|th[uủ]\s*t[uục]|h[oồ]\s*s[oơ]|tr[aá]ch\s*nhi[eệ]m|ngh[iĩ]a\s*v[uụ]"
    r"|LKDBDS|LNO|LDD|LDS|LDT|LXD|LCRT|LTHUE"
    r"|[dđ][oộ]ng\s*s[aả]n|t[aà]i\s*s[aả]n)",
    re.IGNORECASE,
)

_QA_OPTION_PATTERN = re.compile(
    r'\b([A-D])[\.\)]\s+(?:\S)',  # A. or A) followed by non-space
    re.IGNORECASE,
)

_FOLLOWUP_REF_PATTERNS = re.compile(
    r"\b("
    r"nó|đó|này|kia|ấy|như vậy|vậy|trên|dưới|tiếp theo|còn lại|thế còn|"
    r"ý trước|nội dung trên|quy định này|trường hợp này|trường hợp đó|"
    r"họ|ông ấy|bà ấy|việc đó|điều đó"
    r")\b",
    re.IGNORECASE,
)


# ─── State ─────────────────────────────────────────────────────────────────────

class CCMGState(TypedDict):
    messages: Annotated[list, add_messages]
    query: str
    query_type: str                # "greeting" | "qa" | "lookup" | "concept" | "general_chat"
    search_params: dict
    retrieved_docs: list[dict]
    generation: str
    docs_relevant: bool
    retrieval_retry: int
    request_filters: dict          # metadata filters passed from ChatRequest
    web_provider: str              # "serpapi" or "tavily"
    web_text_blocks: list[str]     # external context from web search
    web_markdown: str              # merged web context markdown
    web_references: list[dict[str, str]]  # compact web reference list for UI
    conversation_summary: str      # rolling LLM-generated summary
    is_followup: bool              # force rewrite for follow-up context


# ─── Helpers ───────────────────────────────────────────────────────────────────

# Regex patterns for query sanitization
_EMOJI_PATTERN = re.compile(
    r'[\U0001F600-\U0001F64F'  # emoticons
    r'\U0001F300-\U0001F5FF'   # symbols & pictographs
    r'\U0001F680-\U0001F6FF'   # transport & map symbols
    r'\U0001F1E0-\U0001F1FF'   # flags
    r'\U00002702-\U000027B0'   # dingbatsp
    r'\U0001F900-\U0001F9FF'   # supplemental symbols
    r'\U0001FA00-\U0001FA6F'   # chess symbols
    r'\U0001FA70-\U0001FAFF'   # symbols extended-A
    r'\U00002600-\U000026FF'   # misc symbols
    r'\U0001F700-\U0001F77F]', # alchemical symbols
    re.UNICODE
)
_ZERO_WIDTH_PATTERN = re.compile(r'[\u200b\u200c\u200d\u200e\u200f\ufeff\u00ad]')
_MULTI_WHITESPACE_PATTERN = re.compile(r'\s+')
_REPEATED_PUNCT_PATTERN = re.compile(r'([.?!,;:])\1+')


def _sanitize_query(query: str) -> str:
    """
    Làm sạch query đầu vào trước khi xử lý.

    - Chuẩn hóa Unicode (NFC)
    - Loại bỏ emoji và ký tự đặc biệt
    - Loại bỏ zero-width characters
    - Chuẩn hóa whitespace
    - Loại bỏ dấu câu lặp
    """
    if not query:
        return ""

    # 1. Normalize Unicode (NFC - composed form cho tiếng Việt)
    text = unicodedata.normalize("NFC", query)

    # 2. Loại bỏ emoji
    text = _EMOJI_PATTERN.sub('', text)

    # 3. Loại bỏ zero-width characters
    text = _ZERO_WIDTH_PATTERN.sub('', text)

    # 4. Chuẩn hóa whitespace (multiple spaces/tabs/newlines → single space)
    text = _MULTI_WHITESPACE_PATTERN.sub(' ', text)

    # 5. Loại bỏ dấu câu lặp (??? → ?, !!! → !, ... → .)
    text = _REPEATED_PUNCT_PATTERN.sub(r'\1', text)

    return text.strip()


def _extract_law_id(text: str) -> Optional[str]:
    for law_id, pattern in _LAW_PATTERNS:
        if pattern.search(text):
            return law_id
    return None


def _retrieval_filters_from_query(query: str) -> dict[str, Any]:
    """
    Lọc Qdrant từ câu hỏi: law_id (tên luật / mã) + law_no (31/2024/QH15).

    Dùng cho concept/mcq để không lấy nhầm văn bản luật khác trong collection.
    """
    out: dict[str, Any] = {}
    law_id = _extract_law_id(query)
    if law_id:
        out["law_id"] = law_id
    law_no = extract_law_no_from_query(query)
    if law_no:
        out["law_no"] = law_no
    return out


def _format_mcq_collection_content(raw_content: str, metadata: dict[str, Any], query_type: str) -> str:
    """Format ccmg_mcq payload differently for MCQ vs concept retrieval."""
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


def _log_llm_usage(response: Any, node_name: str) -> None:
    """
    Log token usage if provider returns usage metadata.

    For Gemini via LangChain, usage is often in:
      - response.usage_metadata, or
      - response.response_metadata["usage_metadata"].
    """
    usage = getattr(response, "usage_metadata", None)
    if not usage:
        response_metadata = getattr(response, "response_metadata", None) or {}
        usage = response_metadata.get("usage_metadata")
    if usage:
        logger.info(f"[{node_name}] usage={usage}")


def _dump_prompt_trace(node_name: str, query: str, messages: list[dict[str, str]]) -> None:
    """Append full prompt payload to a local JSON trace file for debugging."""
    if not logger.isEnabledFor(logging.DEBUG):
        return

    trace_item = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "node": node_name,
        "query": query,
        "messages": messages,
    }

    try:
        with _PROMPT_TRACE_LOCK:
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
    """
    Normalize LangChain/dict message to (role, text).
    role: "user" | "assistant" | None
    """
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


def _sanitize_web_source_phrasing(answer: str) -> str:
    """Remove web-source wording from model output while preserving legal citations."""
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

    # Collapse horizontal whitespace only — preserve newlines for markdown structure.
    sanitized = re.sub(r"[ \t]{2,}", " ", sanitized)
    sanitized = re.sub(r"[ \t]+([,.;:!?])", r"\1", sanitized)
    return sanitized.strip()


def _postprocess_generated_answer(answer: str, query_type: str) -> str:
    """
    Normalize model output for chat UI: remove external links/URLs and fix glued blocks.

    Models sometimes concatenate 📌 / --- / section headers on one line; downstream
    renderers then show a "wall of text". They also sometimes prepend "1." / "1\n" etc.
    """
    if not answer:
        return answer

    text = answer

    # Strip leading bare list-number prefix (LLM artifact: "1.\n\n**Trả lời ngắn gọn:**")
    text = re.sub(r"^\s*\d+\.\s*\n+(?=\*\*)", "", text)
    # Also handle "1.\n\n" with no bold immediately after
    text = re.sub(r"^\s*\d+\.\s*\n+(?=\S)", "", text)

    # Markdown links pointing to http(s): keep anchor text only
    text = re.sub(r"\[([^\]]*)\]\(\s*https?://[^)]+\)", r"\1", text)
    # Empty markdown links often copied from citation UIs
    text = re.sub(r"\[\s*\]\(\s*https?://[^)]+\)", "", text)
    # Bare URLs
    text = re.sub(r"https?://[^\s)\]>\"']+", "", text)

    # Pin / note markers must start on a new paragraph
    text = re.sub(r"([^\n])📌", r"\1\n\n📌", text)
    text = re.sub(r"([^\n])💡", r"\1\n\n💡", text)

    # Horizontal rule on its own line
    text = re.sub(r"(?<!\n)---(?=\s)", r"\n\n---", text)
    text = re.sub(r"---\s*([^\n\r])", r"---\n\n\1", text)

    # MCQ: force section breaks (model often glues Giải thích / Tại sao... into citation block)
    if query_type == "qa":
        text = re.sub(
            r"(\[[A-D]\])\s*(\*\*Căn cứ pháp lý:\*\*|Căn cứ pháp lý:)",
            r"\1\n\n\2",
            text,
            flags=re.IGNORECASE,
        )
        text = re.sub(
            r"(\*\*Căn cứ pháp lý:\*\*|Căn cứ pháp lý:)\s*📌",
            r"\1\n\n📌",
            text,
            flags=re.IGNORECASE,
        )
        text = re.sub(
            r"([^\n])\s*(\*\*Giải thích:\*\*)",
            r"\1\n\n\2",
            text,
            flags=re.IGNORECASE,
        )
        text = re.sub(
            r"([\.\!\?])\s+(Giải thích:)",
            r"\1\n\n\2",
            text,
            flags=re.IGNORECASE,
        )
        text = re.sub(
            r"([^\n])\s*(\*\*Tại sao các đáp án khác sai:\*\*)",
            r"\1\n\n\2",
            text,
            flags=re.IGNORECASE,
        )
        text = re.sub(
            r"([\.\!\?])\s+(Tại sao các đáp án khác sai:)",
            r"\1\n\n\2",
            text,
            flags=re.IGNORECASE,
        )

    # LEX-style bold section headers (lookup / concept)
    if query_type in {"lookup", "concept"}:
        text = re.sub(
            r"([^\n])\s*(\*\*(?:Trả lời ngắn gọn|Chi tiết phân tích|Quyền cụ thể|Nghĩa vụ cụ thể|"
            r"Phân tích thực tiễn|Khuyến nghị)\b[^*\n]*\*\*)",
            r"\1\n\n\2",
            text,
            flags=re.IGNORECASE,
        )

    text = re.sub(r"\n{3,}", "\n\n", text)
    # Trim spaces left when URLs were stripped
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def _append_disclaimer(answer: str, query_type: str) -> str:
    """Append legal disclaimer for law-related query types."""
    if not answer or query_type in {"greeting", "general_chat"}:
        return answer

    if "QBroker AI" in answer:
        return answer  # already present — LLM may have added it itself

    disclaimer = (
        "\n\n---\n\n"
        "Trên đây là kết quả tra cứu của Q-Broker AI để bạn tham khảo. "
        "Xin lưu ý rằng nội dung này không phải là tư vấn pháp lý, "
        "không thay thế tư vấn của luật sư."
    )
    return answer + disclaimer


def _invoke_llm_with_limit(llm: BaseChatModel, messages: list[dict[str, str]], max_tokens: int):
    """Best-effort output cap across supported chat providers."""
    llm_to_call = llm
    class_name = llm.__class__.__name__.lower()

    try:
        if "google" in class_name or "gemini" in class_name:
            llm_to_call = llm.bind(max_output_tokens=max_tokens)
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
        return 120
    if query_type == "lookup":
        return 320
    if query_type == "concept":
        return 420
    if query_type == "qa":
        return 650
    return 320


def _build_history_context(messages: list, current_query: str) -> tuple[str, list[tuple[str, str]]]:
    """
    Build a lightweight history window from persisted thread messages.

    Returns:
      - summary text for old messages (may be empty)
      - recent messages list[(role, content)] capped by HISTORY_MAX_MESSAGES

    Summary history is disabled — we only keep a short recent window for rewrite_query.
    ───────────────────────────────────────────────────────
    To re-enable conversation history:
      1. Change return below to:
           recent = normalized[-HISTORY_MAX_MESSAGES:]
           return "", recent
      2. In _build_generate(): uncomment history_section in user_content
      3. Uncomment the two lines in build_ccmg_graph() that add summarize_history
      4. Restore route_after_grading to return "summarize_history" instead of "generate"
    """
    # Keep only a short local window to resolve follow-up pronouns without
    # reintroducing full-history token growth.
    normalized: list[tuple[str, str]] = []
    for msg in messages:
        role, content = _normalize_message(msg)
        if role and content:
            normalized.append((role, content))

    if normalized and normalized[-1][0] == "user" and normalized[-1][1] == (current_query or "").strip():
        normalized = normalized[:-1]

    recent = normalized[-HISTORY_MAX_MESSAGES:]
    return "", recent


def _should_use_web_search(state: CCMGState) -> bool:
    """Use web only on queries that are more likely to benefit from extra context."""
    query_type = state.get("query_type", "")
    query = (state.get("query") or "").lower()

    if query_type == "qa":
        return True
    if query_type != "concept":
        return False

    dynamic_markers = (
        "moi nhat",
        "mới nhất",
        "thuc te",
        "thực tế",
        "cap nhat",
        "cập nhật",
        "huong dan",
        "hướng dẫn",
    )
    return any(marker in query for marker in dynamic_markers)


def _trim_text_block(text: str, limit: int) -> str:
    value = str(text or "").strip()
    if len(value) <= limit:
        return value
    trimmed = value[:limit].rstrip()
    if " " in trimmed:
        trimmed = trimmed.rsplit(" ", 1)[0].rstrip()
    return trimmed + "..."


def _prepare_docs_for_generation(docs: list[dict], query_type: str) -> list[dict]:
    """Deduplicate and trim docs before injecting them into the final prompt."""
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


def _prepare_web_context(state: CCMGState) -> str:
    """Build a compact optional web context block."""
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


# ─── Node 1: extract_query (no LLM) ──────────────────────────────────────────

def extract_query(state: CCMGState) -> dict:
    """Pull and sanitize the user query from the latest message."""
    messages = state.get("messages", [])
    raw_query = ""
    for msg in reversed(messages):
        if hasattr(msg, "content") and getattr(msg, "type", None) == "human":
            raw_query = msg.content
            break
        if isinstance(msg, dict) and msg.get("role") == "user":
            raw_query = msg["content"]
            break

    # Sanitize query: normalize Unicode, remove emoji, zero-width chars, etc.
    query = _sanitize_query(raw_query)

    if query != raw_query:
        logger.info(f"[extract_query] sanitized: '{raw_query[:50]}' → '{query[:50]}'")
    logger.info(f"[extract_query] query='{query[:100]}'")
    return {"query": query, "retrieval_retry": 0}


# ─── Node 2: classify_query (cascaded: regex → LLM fallback) ─────────────────

_CLASSIFY_PROMPT = (
    "Bạn là bộ phân loại intent cho chatbot ôn thi Chứng chỉ Hành nghề Môi giới BĐS (CCMG).\n"
    "Phạm vi chatbot: pháp luật bất động sản, đất đai, nhà ở, xây dựng, thuế BĐS, "
    "kinh doanh BĐS, môi giới, rửa tiền, dân sự liên quan BĐS, đầu tư, "
    "và ôn thi/trắc nghiệm sát hạch CCMG.\n\n"
    "Phân loại câu hỏi sau thành MỘT trong hai loại:\n"
    "- concept: câu hỏi thuộc phạm vi pháp luật/BĐS/ôn thi dù không chứa từ khóa rõ ràng\n"
    "- general_chat: câu hỏi ngoài phạm vi (thời tiết, nấu ăn, lập trình, giải trí, ...)\n\n"
    "Chỉ trả về DUY NHẤT một từ: concept hoặc general_chat\n\n"
    "Câu hỏi: {query}"
)


def _build_classify_query(llm: BaseChatModel):
    def classify_query(state: CCMGState) -> dict:
        """Cascaded classifier: regex for clear patterns, LLM for ambiguous queries."""
        query = state["query"]
        query_stripped = query.strip()

        # ── Tầng 1: Regex — greeting ─────────────────────────────────────
        if len(query_stripped) < 50 and _GREETING_PATTERNS.search(query_stripped):
            logger.info(f"[classify:regex] type=greeting | query='{query_stripped}'")
            return {"query_type": "greeting", "search_params": {}}

        # ── Tầng 1: Regex — qa (trắc nghiệm từ bộ đề CCMG) ───────────────────
        # Detect format như CSV QA: câu hỏi luật + options A. ... B. ... C. ... D. ...
        # User chat: "Luật KDBDS 2023 ...? A. Tối thiểu 20%. B. ... C. ... D. ..."
        qa_matches = _QA_OPTION_PATTERN.findall(query_stripped)
        qa_option_count = len(set(qa_matches))
        qa_has_options = qa_option_count >= 3
        qa_has_law_context = bool(_LEGAL_KEYWORDS.search(query_stripped))
        qa_has_exam_keyword = bool(re.search(
            r'(?:trắc\s*nghiệm|câu\s+hỏi|đề\s+thi|sát\s+hạch|ccmg)',
            query_stripped, re.IGNORECASE,
        ))
        if qa_has_options and (qa_has_law_context or qa_has_exam_keyword):
            logger.info(
                f"[classify:regex] type=qa | options={qa_option_count} "
                f"| query='{query[:80]}'"
            )
            return {"query_type": "qa", "search_params": {}}

        # ── Tầng 1: Regex — lookup (Điều/Khoản/Điểm) ────────────────────
        lookup_match = re.search(r'[Đđ]iều\s+(\d+)', query, re.IGNORECASE)
        if lookup_match:
            article_no = int(lookup_match.group(1))
            law_id = _extract_law_id(query)
            params: dict[str, Any] = {"article_no": article_no}
            if law_id:
                params["law_id"] = law_id
            clause_match = re.search(r'[Kk]hoản\s+(\d+)', query)
            if clause_match:
                params["clause_no"] = int(clause_match.group(1))
            point_match = re.search(r'[Đđ]iểm\s+([a-zA-ZđĐ])\b', query)
            if point_match:
                params["point_letter"] = point_match.group(1).lower()
            logger.info(f"[classify:regex] type=lookup | params={params} | query='{query[:80]}'")
            return {"query_type": "lookup", "search_params": params}

        # ── Tầng 1: Regex — legal keywords → fast concept ────────────────
        has_legal_kw = bool(_LEGAL_KEYWORDS.search(query_stripped))
        has_history = len(state.get("messages", [])) > 1
        has_followup_ref = bool(_FOLLOWUP_REF_PATTERNS.search(query_stripped))
        is_context_dependent_followup = has_history and (has_followup_ref or not has_legal_kw)

        if has_legal_kw:
            logger.info(
                f"[classify:regex] type=concept | is_followup={is_context_dependent_followup} "
                f"| query='{query[:80]}'"
            )
            return {
                "query_type": "concept",
                "search_params": {},
                "is_followup": is_context_dependent_followup,
            }

        # ── Tầng 2: LLM fallback — concept vs general_chat ───────────────
        try:
            response = llm.invoke([{
                "role": "user",
                "content": _CLASSIFY_PROMPT.format(query=query_stripped[:200]),
            }])
            _log_llm_usage(response, "classify")
            raw = response.content if isinstance(response.content, str) else str(response.content)
            raw = raw.strip().lower()

            if "concept" in raw:
                llm_intent = "concept"
            elif "general_chat" in raw:
                llm_intent = "general_chat"
            else:
                llm_intent = "general_chat"

            logger.info(
                f"[classify:llm] type={llm_intent} | raw='{raw[:60]}' "
                f"| is_followup={is_context_dependent_followup} | query='{query[:80]}'"
            )

            if llm_intent == "concept":
                return {
                    "query_type": "concept",
                    "search_params": {},
                    "is_followup": is_context_dependent_followup,
                }
            return {"query_type": "general_chat", "search_params": {}}

        except Exception as exc:
            logger.warning(f"[classify:llm] failed ({exc}), defaulting to concept")
            return {
                "query_type": "concept",
                "search_params": {},
                "is_followup": is_context_dependent_followup,
            }

    return classify_query


# ─── Node 3: retrieve (no LLM) ───────────────────────────────────────────────

class CustomSearchServiceRetriever(BaseRetriever):
    search_service: Any
    query_type: str
    search_params: dict
    
    def _build_filter(self) -> Optional[models.Filter]:
        conditions = [
            models.FieldCondition(key=key, match=models.MatchValue(value=value))
            for key, value in (self.search_params or {}).items()
            if isinstance(value, (bool, int, str))
        ]
        return models.Filter(must=conditions) if conditions else None

    def _hybrid_query_points(self, query: str) -> list[LangchainDocument]:
        profile = get_search_profile(self.query_type)
        settings = get_settings()
        collection_name = profile.collection_name or settings.QDRANT_COLLECTION
        client, dense_model, sparse_model, colbert_model = _get_hybrid_search_resources()

        dense_vector = dense_model.encode([query], show_progress_bar=False)[0].tolist()
        sparse_raw = list(sparse_model.embed([query]))[0]
        colbert_vector = list(colbert_model.embed([query]))[0].tolist()

        sparse_vector = models.SparseVector(
            indices=sparse_raw.indices.tolist() if hasattr(sparse_raw.indices, "tolist") else list(sparse_raw.indices),
            values=sparse_raw.values.tolist() if hasattr(sparse_raw.values, "tolist") else list(sparse_raw.values),
        )

        query_filter = self._build_filter()
        dense_limit = max(settings.hybrid_dense_candidates, CHAT_TOP_K)
        sparse_limit = max(settings.hybrid_sparse_candidates, CHAT_TOP_K)
        colbert_limit = max(settings.hybrid_rrf_candidates, CHAT_TOP_K)

        response = client.query_points(
            collection_name=collection_name,
            prefetch=[
                models.Prefetch(
                    query=dense_vector,
                    using="dense",
                    limit=dense_limit,
                    filter=query_filter,
                ),
                models.Prefetch(
                    query=sparse_vector,
                    using="bm25",
                    limit=sparse_limit,
                    filter=query_filter,
                ),
                models.Prefetch(
                    query=colbert_vector,
                    using="colbertv2.0",
                    limit=colbert_limit,
                    filter=query_filter,
                ),
            ],
            query=models.FusionQuery(fusion=models.Fusion.RRF),
            limit=CHAT_TOP_K,
            with_payload=True,
        )

        docs: list[LangchainDocument] = []
        for point in response.points:
            payload = point.payload or {}
            meta = {k: v for k, v in payload.items() if k != "content"}
            meta["id"] = payload.get("id") or str(point.id)
            meta["score"] = point.score
            raw_content = str(payload.get("content") or payload.get("page_content") or "")
            content_str = _format_mcq_collection_content(raw_content, meta, self.query_type)
            docs.append(LangchainDocument(page_content=content_str or raw_content, metadata=meta))
        return docs

    def _get_relevant_documents(self, query: str, *, run_manager: CallbackManagerForRetrieverRun) -> list[LangchainDocument]:
        try:
            return self._hybrid_query_points(query)
        except Exception as exc:
            logger.warning(f"[retrieve:hybrid3] query_points failed, fallback to search_service: {exc}")

        profile = get_search_profile(self.query_type)
        settings = get_settings()

        enrich_cross_refs = self.query_type == "lookup"

        response = self.search_service.search(
            query=query,
            top_k=CHAT_TOP_K,
            filters=self.search_params or None,
            search_type=profile.search_type,
            collection_name=profile.collection_name,
            sparse_vector_name=profile.sparse_vector_name,
            use_colbert=profile.use_colbert,
            dense_candidates=settings.hybrid_dense_candidates,
            sparse_candidates=settings.hybrid_sparse_candidates,
            rrf_candidates=settings.hybrid_rrf_candidates,
            enrich_cross_refs=enrich_cross_refs,
        )

        if not response.results and self.query_type == "lookup" and self.search_params.get("article_no"):
            logger.info("[retrieve:lookup] search empty → scroll fallback")
            response = self.search_service.lookup_by_filter(
                filters=self.search_params,
                limit=CHAT_TOP_K,
                collection_name=profile.collection_name,
            )

        docs = []
        for chunk in response.results:
            meta = chunk.metadata or {}
            meta["id"] = chunk.id
            meta["score"] = chunk.score
            content_str = _format_mcq_collection_content(chunk.content, meta, self.query_type)
            docs.append(LangchainDocument(page_content=content_str, metadata=meta))
            
        return docs

def retrieve(state: CCMGState) -> dict:
    """Retrieve documents using hybrid search and direct batch reranking."""
    query = state["query"]
    query_type = state["query_type"]
    search_params = state.get("search_params", {})
    request_filters = state.get("request_filters") or {}

    search_service = get_search_service()

    merged_filters = {**request_filters, **search_params}
    if not merged_filters:
        merged_filters = None

    def _log_top(docs, n=5):
        for i, d in enumerate(docs[:n]):
            meta = d["metadata"]
            s = meta.get("relevance_score") or meta.get("score")
            score_s = f"{s:.3f}" if s is not None else "N/A"
            logger.info(
                f"  [{i+1}] score={score_s} | "
                f"{meta.get('law_id','')} {meta.get('exact_citation','')} | "
                f"content='{d['content'][:80]}...'"
            )

    logger.info(f"[retrieve] query='{query[:100]}' | query_type={query_type} | filters={merged_filters}")

    retrieval_start = datetime.now(timezone.utc)
    base_retriever = CustomSearchServiceRetriever(
        search_service=search_service,
        query_type=query_type,
        search_params=merged_filters or {}
    )

    try:
        raw_docs = base_retriever._get_relevant_documents(query, run_manager=None)
    except Exception as exc:
        logger.error(f"[retrieve] base retrieval failed: {exc}")
        raw_docs = []

    retrieve_elapsed = (datetime.now(timezone.utc) - retrieval_start).total_seconds()
    logger.info(f"[retrieve] raw retrieval docs={len(raw_docs)} time={retrieve_elapsed:.3f}s")

    reranker_model = _reranker_model
    if reranker_model is None or not raw_docs:
        if reranker_model is None:
            logger.warning("[retrieve] reranker unavailable, returning raw docs")
        docs = []
        for doc in raw_docs:
            meta = doc.metadata.copy()
            docs.append({
                "id": str(meta.get("id", "")),
                "content": doc.page_content,
                "score": meta.get("score"),
                "metadata": meta,
            })
        logger.info(f"[retrieve] finalized {len(docs)} docs without rerank")
        _log_top(docs)
        return {"retrieved_docs": docs}

    rerank_start = datetime.now(timezone.utc)
    try:
        pairs = [[query, doc.page_content] for doc in raw_docs]
        scores = reranker_model.predict(pairs)
        if hasattr(scores, "tolist"):
            scores = scores.tolist()
        scores = list(scores)

        reranked = []
        for doc, score in zip(raw_docs, scores):
            score_val = float(score)
            if score_val >= ABSOLUTE_MIN_SCORE:
                reranked.append((score_val, doc))

        if not reranked:
            logger.warning("[retrieve] reranker filtered everything out, returning raw docs")
            docs = []
            for doc in raw_docs:
                meta = doc.metadata.copy()
                docs.append({
                    "id": str(meta.get("id", "")),
                    "content": doc.page_content,
                    "score": meta.get("score"),
                    "metadata": meta,
                })
            _log_top(docs)
            return {"retrieved_docs": docs}

        reranked.sort(key=lambda item: item[0], reverse=True)
        docs = []
        for score_val, doc in reranked:
            meta = doc.metadata.copy()
            meta["relevance_score"] = score_val
            docs.append({
                "id": str(meta.get("id", "")),
                "content": doc.page_content,
                "score": score_val,
                "metadata": meta,
            })

        rerank_elapsed = (datetime.now(timezone.utc) - rerank_start).total_seconds()
        logger.info(f"[retrieve] rerank time={rerank_elapsed:.3f}s | kept={len(docs)}/{len(raw_docs)}")
        logger.info(f"[retrieve] finalized {len(docs)} reranked docs")
        _log_top(docs)
        return {"retrieved_docs": docs}
    except Exception as exc:
        logger.error(f"[retrieve] direct rerank failed: {exc}")
        docs = []
        for doc in raw_docs:
            meta = doc.metadata.copy()
            docs.append({
                "id": str(meta.get("id", "")),
                "content": doc.page_content,
                "score": meta.get("score"),
                "metadata": meta,
            })
        logger.info(f"[retrieve] finalized {len(docs)} docs after rerank fallback")
        _log_top(docs)
        return {"retrieved_docs": docs}

def retrieve_rag_and_web_context(state: CCMGState) -> dict:
    """Run RAG retrieval and web search in parallel, then merge outputs."""
    query = state["query"]
    web_service = get_web_search_service()

    use_web = _should_use_web_search(state)

    with ThreadPoolExecutor(max_workers=2) as executor:
        rag_future = executor.submit(retrieve, state)
        web_future = None

        if use_web:
            web_future = executor.submit(web_service.search_context, query)

        try:
            rag_payload = rag_future.result()
        except Exception as exc:
            logger.warning(f"[retrieve:rag] failed: {exc}")
            rag_payload = {"retrieved_docs": []}

        web_provider = "serpapi"
        web_blocks: list[str] = []
        web_markdown = ""
        web_references: list[dict[str, str]] = []
        if web_future is not None:
            try:
                web_payload = web_future.result() or {}
                web_provider = web_payload.get("provider", "serpapi")

                if web_provider == "tavily":
                    # Tavily returns answer and results
                    answer = str(web_payload.get("answer", "") or "").strip()
                    results = web_payload.get("results", [])
                    
                    # Build blocks from answer + content from results
                    if answer:
                        web_blocks.append(answer)
                    
                    for result in results:
                        if isinstance(result, dict) and len(web_blocks) < WEB_MAX_TEXT_BLOCKS:
                            content = str(result.get("content", "") or "").strip()
                            if content:
                                web_blocks.append(content)
                            
                            # Build references from results
                            url = str(result.get("url", "") or "").strip()
                            title = str(result.get("title", "") or "").strip()
                            if url:
                                web_references.append({
                                    "index": str(len(web_references) + 1),
                                    "title": title,
                                    "source": "web",
                                    "link": url,
                                })
                else:
                    # SerpAPI returns text_blocks, markdown, references
                    raw_blocks = web_payload.get("text_blocks", [])
                    web_markdown = str(web_payload.get("markdown", "") or "").strip()
                    raw_refs = web_payload.get("references", [])
                    web_blocks = [
                        block.strip()[:WEB_MAX_BLOCK_CHARS]
                        for block in raw_blocks[:WEB_MAX_TEXT_BLOCKS]
                        if isinstance(block, str) and block.strip()
                    ]
                    if isinstance(raw_refs, list):
                        for ref in raw_refs[:20]:
                            if not isinstance(ref, dict):
                                continue
                            link = str(ref.get("link", "") or "").strip()
                            if not link:
                                continue
                            web_references.append(
                                {
                                    "index": str(ref.get("index", "") or "").strip(),
                                    "title": str(ref.get("title", "") or "").strip(),
                                    "source": str(ref.get("source", "") or "").strip(),
                                    "link": link,
                                }
                            )
            except Exception as exc:
                logger.warning(f"[retrieve:web] failed: {exc}")

    logger.info(
        f"[retrieve:parallel] rag_docs={len(rag_payload.get('retrieved_docs', []))} "
        f"| web_blocks={len(web_blocks)} | provider={web_provider}"
    )
    return {
        "retrieved_docs": rag_payload.get("retrieved_docs", []),
        "web_provider": web_provider,
        "web_text_blocks": web_blocks,
        "web_markdown": web_markdown,
        "web_references": web_references,
    }


# ─── Node 4: grade_documents (heuristic — no LLM) ────────────────────────────

def _compute_grade_threshold(
    top1_score: float,
    *,
    is_followup_initial: bool = False,
) -> tuple[float, str]:
    """
    Compute relevance threshold with separate follow-up penalties per score domain.

    Cosine / RRF / hybrid scores live in [0, 1] — threshold is capped at COSINE_THRESHOLD_CAP.
    Cross-encoder rerank scores are on a higher scale (often > 2) — separate base + penalty.

    Returns:
        (threshold, score_domain) where score_domain is ``cosine`` or ``rerank``.
    """
    if top1_score > RERANK_SCORE_DOMAIN_MIN:
        base = GRADE_TOP1_MIN_RERANK
        penalty = FOLLOWUP_PENALTY_RERANK if is_followup_initial else 0.0
        return base + penalty, "rerank"

    base = GRADE_TOP1_MIN_COSINE
    penalty = FOLLOWUP_PENALTY_COSINE if is_followup_initial else 0.0
    return min(base + penalty, COSINE_THRESHOLD_CAP), "cosine"


def grade_documents(state: CCMGState) -> dict:
    """Relevance check based on top-1 score — no LLM call needed."""
    docs = state.get("retrieved_docs", [])

    if not docs:
        logger.info("[grade] no docs → irrelevant")
        return {"docs_relevant": False}

    scores = [d["score"] for d in docs if d.get("score") is not None]
    if not scores:
        logger.info("[grade] no scored docs → irrelevant")
        return {"docs_relevant": False}

    top1_score = max(scores)

    # Stricter threshold only for concept follow-ups (aligned with route_after_grading)
    is_followup_initial = (
        bool(state.get("is_followup"))
        and state.get("retrieval_retry", 0) == 0
        and state.get("query_type") == "concept"
    )
    threshold, score_domain = _compute_grade_threshold(
        top1_score,
        is_followup_initial=is_followup_initial,
    )
    is_relevant = top1_score >= threshold

    logger.info(
        f"[grade] {len(docs)} docs | top1={top1_score:.3f} | "
        f"threshold={threshold:.3f} domain={score_domain} "
        f"followup_penalty={is_followup_initial} -> "
        f"{'relevant' if is_relevant else 'irrelevant'}"
    )
    return {"docs_relevant": is_relevant}


# ─── Node 5: rewrite_query (LLM — rare path) ─────────────────────────────────

def _build_rewrite_query(llm: BaseChatModel):
    def rewrite_query(state: CCMGState) -> dict:
        """LLM rewrites the query for better retrieval."""
        query = state["query"]

        messages = state.get("messages", [])
        summary, history = _build_history_context(messages, query)
        history_block = "\n".join([f"{r}: {c[:200]}" for r, c in history])
        
        prompt = (
            "Bạn là chuyên gia tối ưu câu hỏi truy vấn pháp luật cho hệ thống trả lời về Chứng chỉ Hành nghề Môi giới Bất động sản. "
            "Nhiệm vụ: Viết lại câu hỏi thành 1 câu truy vấn độc lập, rõ nghĩa để tìm kiếm.\n\n"
            "QUY TẮC:\n"
            "1. Tự động mở rộng các từ viết tắt pháp luật thông dụng nếu bạn biết.\n"
            "2. Thay thế đại từ (nó, đó, luật này...) bằng chủ thể cụ thể từ lịch sử.\n"
            "3. Giữ nguyên thuật ngữ, tên luật, số hiệu (VD: Nghị định 15/2021/NĐ-CP).\n"
            "4. KHÔNG giải thích, KHÔNG thêm tiền tố."
            f"Tóm tắt ngữ cảnh: {summary or 'Không có'}\n"
            f"Lịch sử gần đây:\n{history_block}\n\n"
            f"Câu hỏi hiện tại: {query}\n\n"
            "Chỉ trả về DUY NHẤT một câu hỏi đã được tối ưu hóa bằng tiếng Việt, không giải thích, không thêm tiền tố."
        )

        prompt_messages = [{"role": "user", "content": prompt}]
        _dump_prompt_trace("rewrite", query, prompt_messages)
        response = _invoke_llm_with_limit(llm, prompt_messages, 220)
        _log_llm_usage(response, "rewrite")
        rewritten = response.content if isinstance(response.content, str) else str(response.content)
        rewritten = rewritten.strip()

        original_params = state.get("search_params", {})
        # Giữ tất cả các trường cấu trúc khi rewrite (law_id, law_no, article_no…)
        preserved_params = {
            k: v for k, v in original_params.items()
            if k in ("law_id", "law_no", "article_no", "clause_no", "point_letter")
        }

        new_retry = state.get("retrieval_retry", 0) + 1
        logger.info(f"[rewrite] '{query[:80]}' → '{rewritten[:80]}' | "
                    f"retry={new_retry} | kept={preserved_params}")
        return {
            "query": rewritten,
            "query_type": "concept",
            "search_params": preserved_params,
            "retrieval_retry": new_retry,
        }

    return rewrite_query


# ─── Node 6: summarize_history (LLM) ─────────────────────────────────────────

def _build_summarize_history(llm: BaseChatModel):
    def summarize_history(state: CCMGState) -> dict:
        """
        Build/update rolling conversation summary using LLM.

        Triggered before generation. If history is short, keep existing summary unchanged.
        """
        query = state.get("query", "")
        messages = state.get("messages", [])
        existing_summary = (state.get("conversation_summary") or "").strip()

        _, recent_history = _build_history_context(messages, query)

        normalized: list[tuple[str, str]] = []
        for msg in messages:
            role, content = _normalize_message(msg)
            if role and content:
                normalized.append((role, content))

        if normalized and normalized[-1][0] == "user" and normalized[-1][1] == (query or "").strip():
            normalized = normalized[:-1]

        if len(normalized) <= HISTORY_SUMMARY_TRIGGER:
            logger.info("[summarize] skipped (history below trigger)")
            return {}

        older = normalized[:-HISTORY_MAX_MESSAGES]
        brief = older[-HISTORY_SUMMARY_ITEMS:]
        if not brief:
            logger.info("[summarize] skipped (no older turns to summarize)")
            return {}

        lines = [
            f"- {'User' if role == 'user' else 'Assistant'}: {content[:HISTORY_SUMMARY_MAX_LINE_CHARS]}"
            for role, content in brief
        ]
        history_block = "\n".join(lines)

        prompt = (
            "Bạn đang làm nhiệm vụ tóm tắt hội thoại để duy trì ngữ cảnh cho chatbot pháp lý.\n"
            "Hãy tạo tóm tắt ngắn gọn (3-6 bullet), giữ lại:\n"
            "- Văn bản luật/điều khoản đã tra cứu\n"
            "- Sở thích yêu cầu của người học (ví dụ: giải thích dễ hiểu)\n"
            "- Các kết luận pháp lý đã nêu\n"
            "- Câu hỏi đang theo dõi dở\n"
            "Không thêm thông tin mới, không suy diễn.\n\n"
            f"Tóm tắt hiện có (nếu có):\n{existing_summary or '(chưa có)'}\n\n"
            f"Hội thoại cũ cần gộp thêm:\n{history_block}\n\n"
            "Trả về duy nhất phần tóm tắt cập nhật bằng tiếng Việt."
        )

        prompt_messages = [{"role": "user", "content": prompt}]
        _dump_prompt_trace("summarize", query, prompt_messages)
        response = _invoke_llm_with_limit(llm, prompt_messages, 500)
        _log_llm_usage(response, "summarize")
        new_summary = response.content if isinstance(response.content, str) else str(response.content)
        new_summary = new_summary.strip()

        if not new_summary:
            logger.info("[summarize] empty summary from model, keep existing")
            return {}

        logger.info(f"[summarize] updated summary length={len(new_summary)} chars")
        return {"conversation_summary": new_summary}

    return summarize_history


# ─── Node 7: generate (LLM — main call) ──────────────────────────────────────

def _build_generate(llm: BaseChatModel):
    def generate(state: CCMGState) -> dict:
        """LLM generates the answer using RAG context + SerpAPI web context."""
        query = state["query"]
        query_type = state.get("query_type", "concept")
        docs = state.get("retrieved_docs", [])
        docs_relevant = state.get("docs_relevant", True)
        
        if not docs or not docs_relevant:
            logger.info("[generate] fallback triggered due to empty or irrelevant context")
            return {"generation": "xin lỗi hiện tại tôi chưa có đủ dữ liệu để trả lời câu hỏi của bạn"}
            
        def _doc_sort_key(doc: dict) -> tuple:
            meta = doc.get("metadata", {})
            law_id = meta.get("law_id", "")
            article = meta.get("article_no")
            clause = meta.get("clause_no")
            point = meta.get("point_letter", "")
            return (
                law_id,
                int(article) if article is not None else 9999,
                int(clause) if clause is not None else 9999,
                point or "",
            )

        docs = _prepare_docs_for_generation(sorted(docs, key=_doc_sort_key), query_type)
        web_text_blocks: list[str] = []
        web_markdown = _prepare_web_context(state)

        logger.info(
            f"[generate] query_type={query_type} | query='{query[:80]}' | "
            f"context_docs={len(docs)} | web_context={'yes' if web_markdown else 'no'}"
        )

        context_parts = []
        for i, doc in enumerate(docs):
            meta = doc.get("metadata", {})
            citation = meta.get("exact_citation", "")
            law_title = meta.get("law_title", "")
            label = f"{law_title} — {citation}" if citation else law_title
            context_parts.append(f"[{i+1}] {label}\n{doc['content']}")

        context = "\n\n".join(context_parts) if context_parts else "(Không tìm thấy tài liệu liên quan)"
        if web_markdown:
            web_context = web_markdown
        else:
            web_context_parts = [
                f"- {block}"
                for block in web_text_blocks
            ]
            web_context = (
                "\n\n".join(web_context_parts)
                if web_context_parts
                else "(Không có dữ liệu tham khảo web)"
            )

        # ── Build user prompt — conditionally include MCQ steps ───────────────────
        if query_type == "qa":
            intent_block = (
                "QUY TRÌNH BẮT BUỘC KHI TRẢ LỜI TRẮC NGHIỆM:\n"
                "   Bước 1 — Xác định LUẬT CHÍNH XÁC nhất cho từng phương án: "
                "Đọc tài liệu RAG, tìm điều/khoản/điểm tương ứng với NỘI DUNG CỦA PHƯƠNG ÁN (không phải từ khóa).\n"
                "   Bước 2 — ƯU TIÊN KHOẢN 1 khi câu hỏi hỏi về thẩm quyền/giải quyết/cấp phép: "
                "Khoản 1 = thẩm quyền CHÍNH; khoản 2+ = ủy quyền/ủy kiểm. "
                "Khi câu hỏi hỏi 'thẩm quyền thuộc về ai/cơ quan nào', đáp án phải ở khoản 1, "
                "KHÔNG phải khoản 2+. "
                "Tổ chức đăng ký đất đai thường là cơ quan được ỦY QUYỀN (khoản 2+), không phải thẩm quyền chính.\n"
                "   Bước 3 — Xác định PHƯƠNG ÁN ĐÚNG: "
                "Chọn phương án TRÙNG KHỚP nhất với quy định luật. "
                "Nếu nhiều phương án đều có căn cứ, ưu tiên phương án có điều kiện ÍT HẠN CHẾ NHẤT.\n"
                "   Bước 4 — LOẠI TRỪ phương án còn lại: "
                "CHỈ loại khi luật NÓI THẲNG phương án sai — không suy luận ngược từ các phương án khác.\n"
                "   LƯU Ý: Khi câu hỏi hỏi đối tượng 'được' làm gì, mỗi phương án mô tả MỘT nhóm — "
                "luật liệt kê nhiều nhóm ≠ nhóm nào bị loại.\n"
                "   ĐỊNH DẠNG XUẤT (bắt buộc): **Đáp án đúng** → dòng trống → **Căn cứ pháp lý** → 📌 + blockquote "
                "(CHỈ nội dung luật trong `>`) → dòng trống → **Giải thích** → dòng trống → "
                "**Tại sao các đáp án khác sai**. CẤM ghép **Giải thích** hoặc **Tại sao...** "
                "trên cùng dòng với nội dung blockquote hoặc với nhau.\n"
                "   - Giữ toàn bộ câu trả lời thật gọn, tối đa khoảng 10-12 dòng.\n\n"
            )
        else:
            # lookup / concept: keep it clean, no MCQ steps, no self-intro, no closing suggestion
            intent_block = (
                "Hướng dẫn trả lời:\n"
                "   - Câu hỏi này KHÔNG PHẢI trắc nghiệm. KHÔNG dùng định dạng 'Đáp án đúng: X'.\n"
                "   - Nếu context lấy từ ngân hàng câu hỏi, chỉ dùng phần giải thích và căn cứ pháp lý; "
                "KHÔNG nhắc phương án A/B/C/D, KHÔNG viết 'Tại sao các đáp án khác sai'.\n"
                "   - KHÔNG giới thiệu bản thân ở đầu câu trả lời.\n"
                "   - KHÔNG kết thúc bằng câu gợi ý hỏi thêm.\n"
                "   - Trả lời ĐÚNG TRỌNG TÂM câu hỏi rồi dừng.\n"
                "   - Giữ toàn bộ câu trả lời thật gọn, tối đa khoảng 8-10 dòng.\n"
                "   - Nếu câu hỏi liệt kê nhiều nội dung (VD: 'quyền VÀ nghĩa vụ'), "
                "tách thành 2 phần rõ ràng, mỗi phần có trích dẫn riêng.\n"
                "   - ƯU TIÊN khoản 1 khi câu hỏi hỏi thẩm quyền/cơ quan nào (khoản 1 = thẩm quyền CHÍNH, "
                "khoản 2+ = ủy quyền).\n"
                "   - Khi trả lời lookup/concept: trích luật xong → XUỐNG DÒNG → rồi mới viết "
                "diễn giải. KHÔNG ghép diễn giải ngay sau dấu chấm cuối câu luật trên cùng dòng.\n\n"
            )

        user_content = (
            f"{intent_block}"
            "Yêu cầu nguồn tham khảo:\n"
            "1) Ưu tiên tuyệt đối tài liệu RAG nội bộ; web chỉ dùng khi thực sự cần.\n"
            "2) Khi RAG và web nhất quán: tổng hợp ngắn gọn, trích căn cứ pháp lý từ RAG.\n"
            "3) Khi RAG và web có dấu hiệu mâu thuẫn: nêu ngắn gọn điểm khác biệt, "
            "ưu tiên phần có căn cứ điều-khoản rõ ràng.\n"
            "5) TUYỆT ĐỐI không nói 'dựa trên thông tin tham khảo từ web' hoặc cách diễn đạt nào "
            "cho thấy câu trả lời lấy từ web.\n"
            "6) Nêu trực tiếp căn cứ pháp lý (tên luật/số luật/điều-khoản).\n"
            "7) Không nhắc ký hiệu block, nguồn kỹ thuật, SerpAPI trong câu trả lời.\n"
            "8) CẤM URL và cấm markdown link dạng [text](URL); mọi căn cứ phải là tên văn bản + "
            "điều/khoản và trích nội dung từ RAG.\n\n"
            f"Tài liệu pháp luật nội bộ (RAG):\n{context}\n\n"
            f"Ngữ liệu bổ sung để đối chiếu (chỉ dùng nội bộ, không nêu nguồn này trong câu trả lời):\n{web_context}\n\n"
            f"---\nCâu hỏi của học viên: {query}"
        )

        prompt_messages = [
            {"role": "system", "content": CCMG_SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ]
        _dump_prompt_trace("generate", query, prompt_messages)
        response = _invoke_llm_with_limit(llm, prompt_messages, _answer_token_limit(query_type))
        _log_llm_usage(response, "generate")

        content = response.content
        if isinstance(content, list):
            answer = "".join(
                block.get("text", "")
                for block in content
                if isinstance(block, dict) and block.get("type") == "text"
            )
        else:
            answer = str(content)

        answer = _sanitize_web_source_phrasing(answer)
        answer = _postprocess_generated_answer(answer, query_type)
        answer = _append_disclaimer(answer, query_type)

        logger.info(f"[generate] answer length={len(answer)} chars")
        return {"generation": answer}

    return generate


# ─── Node 7b: generate_greeting (LLM — lightweight) ──────────────────────────

def _build_generate_greeting(llm: BaseChatModel):
    def generate_greeting(state: CCMGState) -> dict:
        """Handle greetings/chitchat without retrieval."""
        query = state["query"]
        logger.info(f"[generate_greeting] query='{query}'")

        prompt_messages = [
            {"role": "system", "content": CCMG_SYSTEM_PROMPT},
            {"role": "user", "content": query},
        ]
        _dump_prompt_trace("generate_greeting", query, prompt_messages)
        response = _invoke_llm_with_limit(llm, prompt_messages, _answer_token_limit("greeting"))
        _log_llm_usage(response, "generate_greeting")

        content = response.content
        if isinstance(content, list):
            answer = "".join(
                block.get("text", "")
                for block in content
                if isinstance(block, dict) and block.get("type") == "text"
            )
        else:
            answer = str(content)

        answer = _sanitize_web_source_phrasing(answer)
        answer = _postprocess_generated_answer(answer, "greeting")

        logger.info(f"[generate_greeting] answer length={len(answer)} chars")
        return {"generation": answer}

    return generate_greeting


# ─── Node 7c: generate_general_chat (no retrieval, polite refusal) ────────────

def generate_general_chat(state: CCMGState) -> dict:
    """Handle off-topic / vague questions with a polite refusal."""
    query = state["query"]
    logger.info(f"[generate_general_chat] off-topic query='{query[:100]}'")

    answer = (
        "Xin lỗi, tôi là **Trợ lý Ôn thi CCMG** — chỉ hỗ trợ các câu hỏi liên quan đến "
        "pháp luật bất động sản và ôn thi Chứng chỉ Hành nghề Môi giới Bất động sản.\n\n"
        "Tôi có thể giúp bạn:\n"
        "- 📝 Giải thích câu hỏi trắc nghiệm từ bộ đề thi sát hạch\n"
        "- 📖 Tra cứu điều khoản luật (VD: *Điều 61 Luật Kinh doanh BĐS 2023*)\n"
        "- 💡 Giải thích khái niệm pháp lý (VD: *Bất động sản là gì?*, *Quyền sử dụng đất*)\n\n"
        "Vui lòng đặt câu hỏi liên quan đến các nội dung trên!"
    )

    return {"generation": answer}


# ─── Node 8: finalize (no LLM) ───────────────────────────────────────────────

def finalize(state: CCMGState) -> dict:
    """Add the final answer as an AI message for checkpointer history."""
    generation = state.get("generation") or "Xin lỗi, tôi không thể trả lời câu hỏi này."
    logger.info(f"[finalize] generation length={len(generation)} chars")
    return {"messages": [AIMessage(content=generation)]}


# ─── Conditional edges ────────────────────────────────────────────────────────

def route_after_classify(state: CCMGState) -> Literal["retrieve", "generate_greeting", "generate_general_chat"]:
    query_type = state.get("query_type", "")
    if query_type == "greeting":
        target = "generate_greeting"
    elif query_type == "general_chat":
        target = "generate_general_chat"
    else:
        # qa, mcq, lookup, concept → retrieve
        target = "retrieve"
    logger.info(f"[route] classify → {target}")
    return target


def route_after_grading(state: CCMGState) -> Literal["generate", "rewrite_query"]:
    """
    Routing sau grade_documents.

    TEMPORARILY DISABLED: summarize_history
    ─────────────────────────────────────────
    Node summarize_history (LLM call) đã bị comment tạm thời vì:
      - Mỗi cuộc hội thoại dài → summarize_history chạy liên tục
      - LLM gọi tóm tắt nhiều lần → tốn token rất lớn
      - Cuộc hội thoại CCMG thiên về trả lời độc lập (1 câu hỏi), không cần memory phức tạp

    Khi cần re-enable: đổi "generate" → "summarize_history" và uncomment
    summarize_history trong build_ccmg_graph().

    Flow hiện tại (summarize bị skip):
      docs_relevant=True  → generate (trực tiếp, không tóm tắt)
      docs_relevant=False + retry<1 → rewrite_query → retrieve
      docs_relevant=False + retry>=1 → generate (force generate dù relevance thấp)
    """
    # Force rewrite for follow-ups ONLY if they are semantic/concept queries.
    is_initial_concept_followup = (
        state.get("is_followup") and
        state.get("query_type") == "concept" and
        state.get("retrieval_retry", 0) == 0
    )

    if is_initial_concept_followup:
        logger.info("[route] grade → rewrite_query (forced for concept follow-up context)")
        return "rewrite_query"

    if state.get("docs_relevant", False):
        # SKIPPED: summarize_history (LLM summarization disabled for token savings)
        logger.info("[route] grade → generate (summarize_history DISABLED)")
        return "generate"

    if state.get("retrieval_retry", 0) >= 1:
        logger.info("[route] grade → generate (max retries reached, force generate)")
        return "generate"

    logger.info("[route] grade → rewrite_query (docs irrelevant, will retry)")
    return "rewrite_query"


# ─── Graph builder ────────────────────────────────────────────────────────────

def build_ccmg_graph(llm: BaseChatModel, checkpointer=None):
    """Build and compile the CCMG exam prep StateGraph."""

    graph = StateGraph(CCMGState)

    graph.add_node("extract_query", extract_query)
    graph.add_node("classify_query", _build_classify_query(llm))
    graph.add_node("retrieve", retrieve_rag_and_web_context)
    graph.add_node("grade_documents", grade_documents)
    graph.add_node("rewrite_query", _build_rewrite_query(llm))
    # graph.add_node("summarize_history", _build_summarize_history(llm))
    # NOTE: summarize_history temporarily disabled — see route_after_grading docstring.
    graph.add_node("generate", _build_generate(llm))
    graph.add_node("generate_greeting", _build_generate_greeting(llm))
    graph.add_node("generate_general_chat", generate_general_chat)
    graph.add_node("finalize", finalize)

    graph.add_edge(START, "extract_query")
    graph.add_edge("extract_query", "classify_query")
    graph.add_conditional_edges("classify_query", route_after_classify)
    graph.add_edge("retrieve", "grade_documents")
    graph.add_conditional_edges("grade_documents", route_after_grading)
    graph.add_edge("rewrite_query", "retrieve")
    # graph.add_edge("summarize_history", "generate")  # DISABLED: summarize_history temporarily off
    graph.add_edge("generate", "finalize")
    graph.add_edge("generate_greeting", "finalize")
    graph.add_edge("generate_general_chat", "finalize")
    graph.add_edge("finalize", END)

    compiled = graph.compile(checkpointer=checkpointer)
    logger.info("CCMG StateGraph compiled successfully")
    return compiled
