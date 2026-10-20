import logging
import re
import unicodedata
from typing import Any

from langchain_core.language_models import BaseChatModel

from app.agents.state import CCMGState
from app.agents.helpers.patterns import (
    _GREETING_PATTERNS,
    _LEGAL_KEYWORDS,
    _LAW_PATTERNS,
    _QA_OPTION_PATTERN,
    _QA_BARE_OPTION_PATTERN,
    _FOLLOWUP_REF_PATTERNS,
    _HISTORY_RECALL_PATTERNS,
    _FINANCIAL_CALC_PATTERNS,
    _MATERIAL_CALC_PATTERNS,
    _LAND_PRICE_PATTERNS,
    _OVERVIEW_PATTERNS,
    _SPECIFIC_SIGNALS,
    _OVERVIEW_LAW_ID_ALIASES,
    _OVERVIEW_TOPICS,
    _OVERVIEW_DEFAULT_LAWS,
    _OVERVIEW_MAX_LAWS,
)
from app.agents.helpers.retrieval import _extract_law_id
from app.agents.helpers.llm_utils import _content_text, _log_llm_usage

logger = logging.getLogger(__name__)


def _fold_for_intent(text: str) -> str:
    normalized = unicodedata.normalize("NFD", text or "")
    without_marks = "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")
    return without_marks.replace("đ", "d").replace("Đ", "D").lower()


def _is_short_vague(query: str) -> bool:
    """A very short question naming no law ("Điều kiện thế nào?") leans on the previous turn."""
    return len(query.split()) <= 4 and not any(pattern.search(query) for _, pattern in _LAW_PATTERNS)


def _is_overview_query(query: str, query_folded: str) -> bool:
    if len(query) > 150:
        return False
    return bool(_OVERVIEW_PATTERNS.search(query_folded)) and not _SPECIFIC_SIGNALS.search(query_folded)


def _resolve_overview_laws(query: str) -> list[str]:
    """Explicitly named laws → topic keywords → core CCMG laws."""
    law_ids: list[str] = []

    def _add(law_id: str | None) -> None:
        if law_id and law_id not in law_ids:
            law_ids.append(law_id)

    for law_id, pattern in _LAW_PATTERNS:
        if pattern.search(query):
            _add(_OVERVIEW_LAW_ID_ALIASES.get(law_id, law_id))

    if not law_ids:
        for pattern, topic_laws in _OVERVIEW_TOPICS:
            if pattern.search(query):
                for law_id in topic_laws:
                    _add(law_id)

    if not law_ids:
        law_ids = list(_OVERVIEW_DEFAULT_LAWS)

    return law_ids[:_OVERVIEW_MAX_LAWS]


_CLASSIFY_PROMPT = (
    "Bạn là bộ phân loại intent cho chatbot ôn thi Chứng chỉ Hành nghề Môi giới BĐS (CCMG).\n"
    "Phạm vi chatbot: pháp luật bất động sản, đất đai, nhà ở, xây dựng, thuế BĐS, "
    "kinh doanh BĐS, môi giới, rửa tiền, dân sự liên quan BĐS, đầu tư, "
    "và ôn thi/trắc nghiệm sát hạch CCMG.\n\n"
    "Phân loại câu hỏi sau thành MỘT trong ba loại:\n"
    "- concept: câu hỏi cụ thể thuộc phạm vi pháp luật/BĐS/ôn thi dù không chứa từ khóa rõ ràng\n"
    "- overview: yêu cầu tư vấn chung / tổng quan / giới thiệu về một lĩnh vực hoặc các luật, "
    "không hỏi một quy định cụ thể\n"
    "- general_chat: câu hỏi ngoài phạm vi (thời tiết, nấu ăn, lập trình, giải trí, ...)\n\n"
    "Chỉ trả về DUY NHẤT một từ: concept, overview hoặc general_chat\n\n"
    "Câu hỏi: {query}"
)


def _build_classify_query(llm: BaseChatModel):
    def classify_query(state: CCMGState) -> dict:
        """Cascaded classifier: regex for clear patterns, LLM for ambiguous queries."""
        query = state["query"]
        query_stripped = query.strip()
        query_folded = _fold_for_intent(query_stripped)

        # ── Tầng 1: Regex — greeting ─────────────────────────────────────
        # "giới thiệu về luật đất đai" bắt đầu giống greeting nhưng là câu hỏi pháp lý
        if (
            len(query_stripped) < 50
            and _GREETING_PATTERNS.search(query_stripped)
            and not _LEGAL_KEYWORDS.search(query_stripped)
        ):
            logger.info(f"[classify:regex] type=greeting | query='{query_stripped}'")
            return {"query_type": "greeting", "search_params": {}}

        # ── Tầng 1: Regex — hỏi lại lịch sử ("nãy tôi hỏi gì") ──────────
        if len(query_stripped) < 80 and _HISTORY_RECALL_PATTERNS.search(query_folded):
            logger.info(f"[classify:regex] type=history_recall | query='{query_stripped}'")
            return {"query_type": "history_recall", "search_params": {}}

        # ── Tầng 1: Regex — qa (trắc nghiệm từ bộ đề CCMG) ───────────────────
        qa_matches = (
            _QA_OPTION_PATTERN.findall(query_stripped)
            or _QA_BARE_OPTION_PATTERN.findall(query_stripped)
        )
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

        if _MATERIAL_CALC_PATTERNS.search(query_folded):
            logger.info(f"[classify:regex] type=calculation tool=estimate_materials | query='{query[:80]}'")
            return {"query_type": "calculation", "search_params": {"tool": "estimate_materials"}}

        if _FINANCIAL_CALC_PATTERNS.search(query_folded):
            logger.info(f"[classify:regex] type=calculation tool=calculate_bank_interest | query='{query[:80]}'")
            return {"query_type": "calculation", "search_params": {"tool": "calculate_bank_interest"}}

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

        # ── Tầng 1: Regex — land price ──────────────────────────────────
        if _LAND_PRICE_PATTERNS.search(query_stripped):
            logger.info(f"[classify:regex] type=land_price | query='{query[:80]}'")
            return {"query_type": "land_price", "search_params": {"tool": "lookup_land_price"}}

        # ── Tầng 1: Regex — overview (tư vấn chung / tổng quan các luật) ──
        if _is_overview_query(query_stripped, query_folded):
            law_ids = _resolve_overview_laws(query_stripped)
            logger.info(f"[classify:regex] type=overview | law_ids={law_ids} | query='{query[:80]}'")
            return {"query_type": "overview", "search_params": {"law_ids": law_ids}}

        # ── Tầng 1: Regex — legal keywords → fast concept ────────────────
        has_legal_kw = bool(_LEGAL_KEYWORDS.search(query_stripped))
        has_history = len(state.get("messages", [])) > 1
        has_followup_ref = bool(_FOLLOWUP_REF_PATTERNS.search(query_stripped))
        is_context_dependent_followup = has_history and (
            has_followup_ref or not has_legal_kw or _is_short_vague(query_stripped)
        )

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

        # Câu nối tiếp ("giải thích rõ hơn ý thứ 2") không có từ khóa luật — LLM không thấy
        # lịch sử nên hay xếp nhầm general_chat; giữ ở concept để rewrite_query dùng ngữ cảnh.
        if has_history and has_followup_ref:
            logger.info(f"[classify:regex] type=concept | is_followup=True (followup ref) | query='{query[:80]}'")
            return {"query_type": "concept", "search_params": {}, "is_followup": True}

        # ── Tầng 2: LLM fallback — concept vs general_chat ───────────────
        try:
            response = llm.invoke([{
                "role": "user",
                "content": _CLASSIFY_PROMPT.format(query=query_stripped[:200]),
            }])
            _log_llm_usage(response, "classify")
            raw = _content_text(response.content)
            raw = raw.strip().lower()

            if "overview" in raw:
                llm_intent = "overview"
            elif "concept" in raw:
                llm_intent = "concept"
            elif "general_chat" in raw:
                llm_intent = "general_chat"
            else:
                llm_intent = "general_chat"

            logger.info(
                f"[classify:llm] type={llm_intent} | raw='{raw[:60]}' "
                f"| is_followup={is_context_dependent_followup} | query='{query[:80]}'"
            )

            if llm_intent == "overview":
                return {
                    "query_type": "overview",
                    "search_params": {"law_ids": _resolve_overview_laws(query_stripped)},
                }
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
