import logging
import re
from concurrent.futures import ThreadPoolExecutor

from langchain_core.language_models import BaseChatModel

from app.agents.state import CCMGState
from app.agents.prompts import CCMG_SYSTEM_PROMPT, OVERVIEW_INSTRUCTION
from app.agents.helpers.patterns import _OVERVIEW_DEFAULT_LAWS
from app.agents.helpers.llm_utils import _invoke_llm_with_limit, _answer_token_limit, _log_llm_usage, _dump_prompt_trace
from app.agents.helpers.sanitize import _sanitize_web_source_phrasing, _postprocess_generated_answer, _append_disclaimer
from app.agents.helpers.article_fetch import fetch_full_article

logger = logging.getLogger(__name__)

OVERVIEW_ARTICLES = (1, 2)
OVERVIEW_MAX_ARTICLE_CHARS = 1200
# Điều 2 chỉ dùng khi là "Đối tượng áp dụng" (một số luật Điều 2 là "Giải thích từ ngữ")
_SCOPE_ARTICLE_TITLE = re.compile(r"đối\s*tượng|người\s*nộp\s*thuế", re.IGNORECASE)


def _fetch_article(law_id: str, article_no: int) -> dict | None:
    """Exact payload lookup of one article; merges its clause chunks into one doc."""
    fetched = fetch_full_article(law_id, article_no, max_chars=OVERVIEW_MAX_ARTICLE_CHARS)
    if fetched is None:
        return None
    content, meta = fetched
    article_title = str(meta.get("article_title") or "").strip()
    if article_no != 1 and not _SCOPE_ARTICLE_TITLE.search(article_title):
        return None

    meta.update({
        "law_id": law_id,
        "article_no": article_no,
        "clause_no": None,
        "exact_citation": f"Điều {article_no}",
    })
    return {
        "id": f"{law_id}_D{article_no}",
        "content": content,
        "score": 1.0,
        "metadata": meta,
    }


def overview_retrieve(state: CCMGState) -> dict:
    """Fetch scope articles (Điều 1, Điều 2) of each target law — no vector search."""
    law_ids = (state.get("search_params") or {}).get("law_ids") or list(_OVERVIEW_DEFAULT_LAWS)
    targets = [(law_id, article_no) for law_id in law_ids for article_no in OVERVIEW_ARTICLES]

    with ThreadPoolExecutor(max_workers=min(len(targets), 8)) as executor:
        results = list(executor.map(lambda t: _fetch_article(*t), targets))

    docs = [doc for doc in results if doc]
    found = {doc["metadata"]["law_id"] for doc in docs}
    missing = [law_id for law_id in law_ids if law_id not in found]
    if missing:
        logger.warning(f"[overview_retrieve] laws not found in collection: {missing}")
    logger.info(f"[overview_retrieve] law_ids={law_ids} | docs={len(docs)}")

    return {
        "retrieved_docs": docs,
        "web_text_blocks": [],
        "web_markdown": "",
        "web_references": [],
    }


def _build_generate_overview(llm: BaseChatModel):
    def generate_overview(state: CCMGState) -> dict:
        """LLM writes a structured overview of the relevant laws from their scope articles."""
        query = state["query"]
        docs = state.get("retrieved_docs", [])

        if not docs:
            logger.info("[generate_overview] no scope articles found → fallback")
            return {"generation": "xin lỗi hiện tại tôi chưa có đủ dữ liệu để trả lời câu hỏi của bạn"}

        context_parts = []
        for i, doc in enumerate(docs):
            meta = doc.get("metadata", {})
            label = f"{meta.get('law_title', '')} ({meta.get('law_no', '')}) — {meta.get('exact_citation', '')}"
            context_parts.append(f"[{i+1}] {label}\n{doc['content']}")
        context = "\n\n".join(context_parts)

        user_content = (
            f"{OVERVIEW_INSTRUCTION}\n\n"
            f"Tài liệu pháp luật nội bộ (Phạm vi điều chỉnh / Đối tượng áp dụng của từng luật):\n{context}\n\n"
            f"---\nCâu hỏi của học viên: {query}"
        )
        prompt_messages = [
            {"role": "system", "content": CCMG_SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ]
        _dump_prompt_trace("generate_overview", query, prompt_messages)
        response = _invoke_llm_with_limit(llm, prompt_messages, _answer_token_limit("overview"))
        _log_llm_usage(response, "generate_overview")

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
        answer = _postprocess_generated_answer(answer, "overview")
        answer = _append_disclaimer(answer, "overview")

        logger.info(f"[generate_overview] answer length={len(answer)} chars | context_docs={len(docs)}")
        return {"generation": answer}

    return generate_overview
