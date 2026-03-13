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

LLM calls per request:
  - Happy path (MCQ/concept with good docs): 1-2 calls (summarize if needed + generate)
  - Greeting: 1 call (generate_greeting)
  - Bad retrieval: 2 calls (rewrite_query + generate)
"""

import logging
import re
from typing import TypedDict, Annotated, Literal, Any, Optional

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages

from app.agents.prompts import CCMG_SYSTEM_PROMPT
from app.services.search_service import get_search_service

logger = logging.getLogger(__name__)

# ─── Retrieval & scoring constants ─────────────────────────────────────────────
CHAT_SEARCH_TYPE = "dense"
CHAT_TOP_K = 10
SCORE_DROP_MARGIN = 0.10
ABSOLUTE_MIN_SCORE = 0.55
MIN_KEEP_DOCS = 3
GRADE_TOP1_MIN = 0.75
HISTORY_MAX_MESSAGES = 6
HISTORY_SUMMARY_TRIGGER = 12
HISTORY_SUMMARY_ITEMS = 6
HISTORY_SUMMARY_MAX_LINE_CHARS = 200

# ─── Law ID extraction patterns ───────────────────────────────────────────────
# Year is optional — CCMG database chỉ có 1 version mỗi luật.
# Patterns ordered most-specific first to avoid false matches.

_LAW_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("LKDBDS2023", re.compile(
        r"(?:Luật\s+)?[Kk]inh\s+doanh\s+[Bb]ất\s+động\s+sản(?:\s*2023)?|LKDBDS2023",
        re.IGNORECASE
    )),
    ("LNO2023", re.compile(
        r"(?:Luật\s+)?[Nn]hà\s+ở(?:\s*2023)?|LNO2023",
        re.IGNORECASE
    )),
    # Distinguish Đất đai gốc vs SĐBS (law_id in dataset uses hyphen).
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
    # Dataset contains both LDT2025 and legacy alias LDT.
    ("LDT2025", re.compile(
        r"(?:Luật\s+)?[Đđ]ầu\s+tư(?:\s*2025)?|LDT2025",
        re.IGNORECASE
    )),
    ("LDT", re.compile(
        r"\bLDT\b",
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
        r"(?:Luật\s+)?[Tt]huế\s+sửa\s*đổi\s*bổ\s*sung(?:\s*2014)?|LTHUE[-_]SDBS",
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


# ─── State ─────────────────────────────────────────────────────────────────────

class CCMGState(TypedDict):
    messages: Annotated[list, add_messages]
    query: str
    query_type: str                # "greeting" | "mcq" | "lookup" | "concept"
    search_params: dict
    retrieved_docs: list[dict]
    generation: str
    docs_relevant: bool
    retrieval_retry: int
    request_filters: dict          # metadata filters passed from ChatRequest
    conversation_summary: str      # rolling LLM-generated summary


# ─── Helpers ───────────────────────────────────────────────────────────────────

def _extract_law_id(text: str) -> Optional[str]:
    for law_id, pattern in _LAW_PATTERNS:
        if pattern.search(text):
            return law_id
    return None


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


def _build_history_context(messages: list, current_query: str) -> tuple[str, list[tuple[str, str]]]:
    """
    Build compact conversation memory from persisted thread messages.

    Returns:
      - summary text for old messages (may be empty)
      - recent messages list[(role, content)] capped by HISTORY_MAX_MESSAGES
    """
    normalized: list[tuple[str, str]] = []
    for msg in messages:
        role, content = _normalize_message(msg)
        if role and content:
            normalized.append((role, content))

    # Exclude current user query if it is the last message in state
    if normalized and normalized[-1][0] == "user" and normalized[-1][1] == (current_query or "").strip():
        normalized = normalized[:-1]

    if not normalized:
        return "", []

    recent = normalized[-HISTORY_MAX_MESSAGES:]
    return "", recent


# ─── Node 1: extract_query (no LLM) ──────────────────────────────────────────

def extract_query(state: CCMGState) -> dict:
    """Pull the user query from the latest message."""
    messages = state.get("messages", [])
    query = ""
    for msg in reversed(messages):
        if hasattr(msg, "content") and getattr(msg, "type", None) == "human":
            query = msg.content
            break
        if isinstance(msg, dict) and msg.get("role") == "user":
            query = msg["content"]
            break
    logger.info(f"[extract_query] query='{query[:100]}'")
    return {"query": query, "retrieval_retry": 0}


# ─── Node 2: classify_query (no LLM — heuristic) ─────────────────────────────

def classify_query(state: CCMGState) -> dict:
    """Classify query type: greeting / mcq / lookup / concept."""
    query = state["query"]
    query_stripped = query.strip()

    if len(query_stripped) < 50 and _GREETING_PATTERNS.search(query_stripped):
        logger.info(f"[classify] type=greeting | query='{query_stripped}'")
        return {"query_type": "greeting", "search_params": {}}

    if re.search(r'(?:[Cc]âu)\s*\d+', query) or re.search(r'[A-D]\.\s', query):
        logger.info(f"[classify] type=mcq | query='{query[:80]}'")
        return {"query_type": "mcq", "search_params": {}}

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
        logger.info(f"[classify] type=lookup | params={params} | query='{query[:80]}'")
        return {"query_type": "lookup", "search_params": params}

    logger.info(f"[classify] type=concept | query='{query[:80]}'")
    return {"query_type": "concept", "search_params": {}}


# ─── Node 3: retrieve (no LLM — Qdrant) ──────────────────────────────────────

def retrieve(state: CCMGState) -> dict:
    """Retrieve documents — filtered dense for lookup, adaptive dense for others."""
    query = state["query"]
    query_type = state["query_type"]
    search_params = state.get("search_params", {})
    request_filters = state.get("request_filters") or {}

    search_service = get_search_service()

    merged_filters = {**request_filters, **search_params}
    if not merged_filters:
        merged_filters = None

    def _log_top(docs, n=3):
        for i, d in enumerate(docs[:n]):
            meta = d["metadata"]
            s = d.get("score")
            score_s = f"{s:.3f}" if s is not None else "N/A"
            logger.info(f"  [{i+1}] score={score_s} | "
                        f"{meta.get('law_id','')} {meta.get('exact_citation','')} | "
                        f"content='{d['content'][:80]}...'")

    # ── Lookup: filtered dense search → scroll fallback ───────────────────
    if query_type == "lookup" and search_params.get("article_no"):
        logger.info(f"[retrieve:lookup] query='{query[:100]}' | filters={merged_filters}")

        response = search_service.search(
            query=query,
            top_k=CHAT_TOP_K,
            filters=merged_filters,
            search_type=CHAT_SEARCH_TYPE,
        )

        if not response.results:
            logger.info("[retrieve:lookup] dense empty → scroll fallback")
            response = search_service.lookup_by_filter(
                filters=search_params,
                limit=CHAT_TOP_K,
            )

        docs = [
            {
                "id": str(chunk.id),
                "content": chunk.content,
                "score": chunk.score,
                "metadata": chunk.metadata or {},
            }
            for chunk in response.results
        ]
        logger.info(f"[retrieve:lookup] {len(docs)} results")
        _log_top(docs)
        return {"retrieved_docs": docs}

    # ── Semantic: dense + adaptive score filtering ────────────────────────
    logger.info(f"[retrieve:dense] query='{query[:100]}' | top_k={CHAT_TOP_K} | "
                f"filters={merged_filters}")

    response = search_service.search(
        query=query,
        top_k=CHAT_TOP_K,
        filters=merged_filters,
        search_type=CHAT_SEARCH_TYPE,
    )

    if not response.results:
        logger.info("[retrieve:dense] no results")
        return {"retrieved_docs": []}

    raw_scores = [c.score for c in response.results if c.score is not None]
    if raw_scores:
        logger.info(f"[retrieve:dense] raw={len(response.results)} | "
                    f"scores: min={min(raw_scores):.3f} max={max(raw_scores):.3f} "
                    f"avg={sum(raw_scores)/len(raw_scores):.3f}")

    sorted_results = sorted(response.results, key=lambda c: c.score or 0, reverse=True)
    top1_score = sorted_results[0].score or 0
    adaptive_threshold = max(top1_score - SCORE_DROP_MARGIN, ABSOLUTE_MIN_SCORE)

    docs = []
    for chunk in sorted_results:
        score = chunk.score or 0
        if score >= adaptive_threshold or len(docs) < MIN_KEEP_DOCS:
            docs.append({
                "id": str(chunk.id),
                "content": chunk.content,
                "score": chunk.score,
                "metadata": chunk.metadata or {},
            })

    logger.info(f"[retrieve:dense] adaptive (threshold={adaptive_threshold:.3f}): "
                f"{len(docs)} docs kept")
    _log_top(docs)
    return {"retrieved_docs": docs}


# ─── Node 4: grade_documents (heuristic — no LLM) ────────────────────────────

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
    is_relevant = top1_score >= GRADE_TOP1_MIN

    logger.info(f"[grade] {len(docs)} docs | top1={top1_score:.3f} | "
                f"threshold={GRADE_TOP1_MIN} → {'relevant' if is_relevant else 'irrelevant'}")
    return {"docs_relevant": is_relevant}


# ─── Node 5: rewrite_query (LLM — rare path) ─────────────────────────────────

def _build_rewrite_query(llm: BaseChatModel):
    def rewrite_query(state: CCMGState) -> dict:
        """LLM rewrites the query for better retrieval."""
        query = state["query"]

        prompt = (
            "Viết lại câu hỏi sau để tối ưu cho việc tìm kiếm trong cơ sở dữ liệu "
            "pháp luật bất động sản Việt Nam. Tập trung vào từ khóa pháp lý chính. "
            "LƯU Ý QUAN TRỌNG: Hãy dịch/mở rộng tất cả các từ viết tắt phổ biến trong ngành luật thành từ đầy đủ "
            "(ví dụ: GCN -> Giấy chứng nhận, SDĐ -> sử dụng đất, BĐS -> bất động sản, NĐ -> Nghị định, "
            "TT -> Thông tư, UBND -> Ủy ban nhân dân, HĐND -> Hội đồng nhân dân, DN -> doanh nghiệp, v.v.) "
            "vì cơ sở dữ liệu lưu toàn văn từ đầy đủ.\n"
            "Chỉ trả về câu hỏi đã viết lại, không giải thích.\n\n"
            f"Câu hỏi gốc: {query}"
        )

        response = llm.invoke([{"role": "user", "content": prompt}])
        _log_llm_usage(response, "rewrite")
        rewritten = response.content if isinstance(response.content, str) else str(response.content)
        rewritten = rewritten.strip()

        original_params = state.get("search_params", {})
        preserved_params = {}
        if original_params.get("law_id"):
            preserved_params["law_id"] = original_params["law_id"]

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

        response = llm.invoke([{"role": "user", "content": prompt}])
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
        """LLM generates the answer using retrieved context + CCMG prompt."""
        query = state["query"]
        docs = state.get("retrieved_docs", [])
        messages = state.get("messages", [])
        conversation_summary = (state.get("conversation_summary") or "").strip()

        _, recent_history = _build_history_context(messages, query)
        logger.info(
            f"[generate] query='{query[:80]}' | context_docs={len(docs)} "
            f"| history_recent={len(recent_history)} | has_history_summary={bool(conversation_summary)}"
        )

        context_parts = []
        for i, doc in enumerate(docs):
            meta = doc.get("metadata", {})
            citation = meta.get("exact_citation", "")
            law_title = meta.get("law_title", "")
            label = f"{law_title} — {citation}" if citation else law_title
            context_parts.append(f"[{i+1}] {label}\n{doc['content']}")

        context = "\n\n".join(context_parts) if context_parts else "(Không tìm thấy tài liệu liên quan)"

        history_lines = []
        for role, content in recent_history:
            prefix = "User" if role == "user" else "Assistant"
            history_lines.append(f"{prefix}: {content}")
        history_text = "\n".join(history_lines) if history_lines else "(Không có ngữ cảnh trước đó)"

        history_section = ""
        if conversation_summary:
            history_section += f"Tóm tắt ngữ cảnh trước đó:\n{conversation_summary}\n\n"
        history_section += f"Ngữ cảnh hội thoại gần đây:\n{history_text}"

        user_content = (
            f"{history_section}\n\n"
            f"Tài liệu pháp luật liên quan:\n{context}\n\n"
            f"---\nCâu hỏi của học viên: {query}"
        )

        response = llm.invoke([
            {"role": "system", "content": CCMG_SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ])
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

        logger.info(f"[generate] answer length={len(answer)} chars")
        return {"generation": answer}

    return generate


# ─── Node 7: generate_greeting (LLM — lightweight) ───────────────────────────

def _build_generate_greeting(llm: BaseChatModel):
    def generate_greeting(state: CCMGState) -> dict:
        """Handle greetings/chitchat without retrieval."""
        query = state["query"]
        logger.info(f"[generate_greeting] query='{query}'")

        response = llm.invoke([
            {"role": "system", "content": CCMG_SYSTEM_PROMPT},
            {"role": "user", "content": query},
        ])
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

        logger.info(f"[generate_greeting] answer length={len(answer)} chars")
        return {"generation": answer}

    return generate_greeting


# ─── Node 8: finalize (no LLM) ───────────────────────────────────────────────

def finalize(state: CCMGState) -> dict:
    """Add the final answer as an AI message for checkpointer history."""
    generation = state.get("generation") or "Xin lỗi, tôi không thể trả lời câu hỏi này."
    logger.info(f"[finalize] generation length={len(generation)} chars")
    return {"messages": [AIMessage(content=generation)]}


# ─── Conditional edges ────────────────────────────────────────────────────────

def route_after_classify(state: CCMGState) -> Literal["retrieve", "generate_greeting"]:
    target = "generate_greeting" if state.get("query_type") == "greeting" else "retrieve"
    logger.info(f"[route] classify → {target}")
    return target


def route_after_grading(state: CCMGState) -> Literal["summarize_history", "rewrite_query"]:
    if state.get("docs_relevant", False):
        logger.info("[route] grade → summarize_history (docs relevant)")
        return "summarize_history"
    if state.get("retrieval_retry", 0) >= 1:
        logger.info("[route] grade → summarize_history (max retries reached)")
        return "summarize_history"
    logger.info("[route] grade → rewrite_query (docs irrelevant, will retry)")
    return "rewrite_query"


# ─── Graph builder ────────────────────────────────────────────────────────────

def build_ccmg_graph(llm: BaseChatModel, checkpointer=None):
    """Build and compile the CCMG exam prep StateGraph."""

    graph = StateGraph(CCMGState)

    graph.add_node("extract_query", extract_query)
    graph.add_node("classify_query", classify_query)
    graph.add_node("retrieve", retrieve)
    graph.add_node("grade_documents", grade_documents)
    graph.add_node("rewrite_query", _build_rewrite_query(llm))
    graph.add_node("summarize_history", _build_summarize_history(llm))
    graph.add_node("generate", _build_generate(llm))
    graph.add_node("generate_greeting", _build_generate_greeting(llm))
    graph.add_node("finalize", finalize)

    graph.add_edge(START, "extract_query")
    graph.add_edge("extract_query", "classify_query")
    graph.add_conditional_edges("classify_query", route_after_classify)
    graph.add_edge("retrieve", "grade_documents")
    graph.add_conditional_edges("grade_documents", route_after_grading)
    graph.add_edge("rewrite_query", "retrieve")
    graph.add_edge("summarize_history", "generate")
    graph.add_edge("generate", "finalize")
    graph.add_edge("generate_greeting", "finalize")
    graph.add_edge("finalize", END)

    compiled = graph.compile(checkpointer=checkpointer)
    logger.info("CCMG StateGraph compiled successfully")
    return compiled
