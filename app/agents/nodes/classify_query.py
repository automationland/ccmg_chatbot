import logging
import re
import unicodedata
from typing import Any

from langchain_core.language_models import BaseChatModel

from app.agents.state import CCMGState
from app.agents.helpers.patterns import (
    _GREETING_PATTERNS,
    _LEGAL_KEYWORDS,
    _QA_OPTION_PATTERN,
    _FOLLOWUP_REF_PATTERNS,
    _FINANCIAL_CALC_PATTERNS,
    _MATERIAL_CALC_PATTERNS,
    _LAND_PRICE_PATTERNS,
)
from app.agents.helpers.retrieval import _extract_law_id
from app.agents.helpers.llm_utils import _log_llm_usage

logger = logging.getLogger(__name__)


def _fold_for_intent(text: str) -> str:
    normalized = unicodedata.normalize("NFD", text or "")
    without_marks = "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")
    return without_marks.replace("đ", "d").replace("Đ", "D").lower()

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
        query_folded = _fold_for_intent(query_stripped)

        # ── Tầng 1: Regex — greeting ─────────────────────────────────────
        if len(query_stripped) < 50 and _GREETING_PATTERNS.search(query_stripped):
            logger.info(f"[classify:regex] type=greeting | query='{query_stripped}'")
            return {"query_type": "greeting", "search_params": {}}

        # ── Tầng 1: Regex — qa (trắc nghiệm từ bộ đề CCMG) ───────────────────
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
