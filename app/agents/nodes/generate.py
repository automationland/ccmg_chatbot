import logging
import re
from datetime import datetime, timezone

from langchain_core.language_models import BaseChatModel

from app.schemas.qa import QAAnswer, QAData, QAMetadata, QARecord
from app.agents.state import CCMGState
from app.agents.prompts import CCMG_SYSTEM_PROMPT
from app.agents.tools.land_price_tool import lookup_land_price
from app.agents.helpers.retrieval import _prepare_docs_for_generation, _prepare_web_context
from app.agents.helpers.llm_utils import _invoke_llm_with_limit, _answer_token_limit, _log_llm_usage, _dump_prompt_trace
from app.agents.helpers.sanitize import _sanitize_web_source_phrasing, _postprocess_generated_answer, _append_disclaimer

logger = logging.getLogger(__name__)


_LAND_PRICE_GENERATE_PROMPT = (
    "Bạn là trợ lý tra cứu giá đất. Trả lời câu hỏi của người dùng dựa trên kết quả từ công cụ lookup_land_price.\n\n"
    "QUY TẮC:\n"
    "- Chỉ gọi lookup_land_price với các tham số bạn trích xuất được từ câu hỏi.\n"
    "- Nếu thiếu thông tin (vd: không rõ phường/xã), hãy hỏi người dùng bổ sung.\n"
    "- Kết quả trả về có đơn vị 1.000 đồng/m². Trình bày dễ đọc.\n"
    "- Nếu công cụ trả về nhiều kết quả, liệt kê tất cả.\n\n"
    "Câu hỏi: {query}"
)


def _handle_land_price(query: str, llm: BaseChatModel) -> dict:
    logger.info(f"[land_price] tool-calling generate | query='{query[:100]}'")
    llm_with_tools = llm.bind_tools([lookup_land_price])

    messages = [
        {"role": "system", "content": CCMG_SYSTEM_PROMPT},
        {"role": "user", "content": _LAND_PRICE_GENERATE_PROMPT.format(query=query)},
    ]
    response = llm_with_tools.invoke(messages)

    tool_calls = getattr(response, "tool_calls", None)
    if not tool_calls:
        content = response.content if isinstance(response.content, str) else str(response.content)
        return {"generation": content}

    messages.append(response)
    for tc in tool_calls:
        result = lookup_land_price.invoke(tc["args"])
        messages.append({
            "role": "tool",
            "tool_call_id": tc["id"],
            "name": tc["name"],
            "content": result,
        })

    final = llm_with_tools.invoke(messages)
    content = final.content if isinstance(final.content, str) else str(final.content)
    return {"generation": content}


def _parse_markdown_to_qa_answer(text: str) -> QAAnswer:
    correct_answer = ""
    explanation = ""
    term = ""
    why_others_wrong = ""

    lines = text.split("\n")
    current_section = None
    section_buf: list[str] = []

    def flush_section():
        nonlocal correct_answer, explanation, term, why_others_wrong
        content = "\n".join(section_buf).strip()
        if not content:
            return
        if current_section == "correct_answer":
            correct_answer = content
        elif current_section == "explanation":
            explanation = content
        elif current_section == "term":
            term = content
        elif current_section == "why_others_wrong":
            why_others_wrong = content

    for line in lines:
        stripped = line.strip()

        m = re.match(r"\*\*Đáp án đúng[^:]*:(.*)", stripped)
        if m:
            flush_section()
            current_section = "correct_answer"
            section_buf = [m.group(1).strip().lstrip("**").strip()]
            continue

        if re.match(r"\*\*Giải thích\s*\*{0,2}\s*:?\s*\*{0,2}", stripped):
            flush_section()
            current_section = "explanation"
            section_buf = []
            continue

        if re.match(r"\*\*Căn cứ pháp lý\s*\*{0,2}\s*:?\s*\*{0,2}", stripped):
            flush_section()
            current_section = "term"
            section_buf = []
            continue

        if re.match(r"\*\*Tại sao các đáp án khác sai\s*\*{0,2}\s*:?\s*\*{0,2}", stripped):
            flush_section()
            current_section = "why_others_wrong"
            section_buf = []
            continue

        if current_section:
            section_buf.append(line)

    flush_section()

    correct_answer = correct_answer.rstrip("*").strip()
    if correct_answer.startswith(":"):
        correct_answer = correct_answer[1:].strip()
    # normalize [X]: text → X. text, and X: text → X. text
    correct_answer = re.sub(r"^\[?([A-ZĐ])\]?:\s*", r"\1. ", correct_answer)

    term_lines = [l for l in term.split("\n") if l.strip() and not l.strip().startswith("*")]
    term = "\n".join(term_lines).strip()

    return QAAnswer(
        correct_answer=correct_answer,
        term=term,
        explanation=explanation,
        why_others_wrong=why_others_wrong,
    )


def _build_qa_record(state: CCMGState, qa_answer: QAAnswer) -> QARecord | None:
    """Build a QARecord from available state after generation."""
    qa_query = state.get("qa_query_v2")
    qa_result = state.get("qa_search_result")
    docs = state.get("retrieved_docs", [])

    if not qa_query:
        logger.warning("[generate] cannot build QARecord: missing qa_query_v2 in state")
        return None

    if not qa_answer.correct_answer and not qa_answer.term:
        logger.warning("[generate] LLM parse failed, building fallback QARecord from qa_query_v2")
        data = QAData(question=qa_query.question, options=qa_query.options)
        return QARecord(data=data, ai_answer=None, metadata=None, legal_ai_answered=False)

    law_id = ""
    article_no = None
    clause_no = None
    for doc in docs:
        meta = doc.get("metadata", {})
        lid = meta.get("law_id")
        if lid:
            law_id = lid
            article_no = meta.get("article_no")
            clause_no = meta.get("clause_no")
            break

    now_str = datetime.now(timezone.utc).isoformat()

    qa_data = QAData(
        question=qa_query.question,
        options=qa_query.options,
        correct_answer=qa_answer.correct_answer,
        explanation=qa_answer.explanation,
        term=qa_answer.term,
        reference=qa_result.payload.get("Reference", "") if qa_result else "",
        term_content=qa_result.payload.get("Term Content", "") if qa_result else "",
    )

    metadata = QAMetadata(
        law_id=law_id or "UNKNOWN",
        article_no=str(article_no) if article_no else None,
        clause_no=str(clause_no) if clause_no else None,
        effective_date=None,
        expiry_date=None,
        topic=qa_result.payload.get("Topic", "") if qa_result else None,
        reference=qa_result.payload.get("Reference", "") if qa_result else None,
        tags=None,
        created_at=now_str,
        updated_at=now_str,
        created_by=None,
    )

    return QARecord(
        data=qa_data,
        ai_answer=qa_answer,
        metadata=metadata,
        legal_ai_answered=True,
    )


def _build_generate(llm: BaseChatModel):
    def generate(state: CCMGState) -> dict:
        """LLM generates the answer using RAG context + web context."""
        query = state["query"]
        query_type = state.get("query_type", "concept")

        if query_type == "land_price":
            return _handle_land_price(query, llm)

        if query_type == "qa":
            qa_query = state.get("qa_query_v2")
            if qa_query:
                options_str = "\n".join(f"{k}. {v}" for k, v in qa_query.options.items())
                query = f"{qa_query.question}\n\nCác phương án:\n{options_str}"
        docs = state.get("retrieved_docs", [])
        docs_relevant = state.get("docs_relevant", True)

        if not docs or not docs_relevant:
            logger.info("[generate] fallback triggered due to empty or irrelevant context")
            result = {"generation": "xin lỗi hiện tại tôi chưa có đủ dữ liệu để trả lời câu hỏi của bạn"}
            if query_type == "qa":
                qa_answer = QAAnswer(correct_answer="", term="", explanation="", why_others_wrong="")
                result["qa_answer"] = qa_answer
                qa_record = _build_qa_record(state, qa_answer)
                result["qa_record"] = qa_record
                if qa_record:
                    logger.info("[generate] qa_record created (fallback path)")
            return result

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
            web_context_parts = [f"- {block}" for block in web_text_blocks]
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
                "   ĐỊNH DẠNG XUẤT (bắt buộc):\n"
                "   **Đáp án đúng: [chữ cái] : Nội dung đáp án đúng**\n\n"
                "   **Căn cứ pháp lý**\n"
                "   📌 [điểm x], khoản [y], Điều [z] - [Tên luật]\n\n"
                "   **Giải thích**\n"
                "   [Giải thích tại sao đáp án đúng]\n\n"
                "   **Tại sao các đáp án khác sai**\n"
                "   [Phân tích từng phương án sai]\n\n"
            )
        else:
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
        qa_answer = _parse_markdown_to_qa_answer(answer)

        logger.info(f"[generate] answer length={len(answer)} chars | answer_content={answer}")
        logger.info(f"[generate] qa_answer={qa_answer.dict()}")

        result = {"generation": answer, "qa_answer": qa_answer}
        if query_type == "qa":
            qa_record = _build_qa_record(state, qa_answer)
            result["qa_record"] = qa_record
            
            if qa_record:
                law_id = qa_record.metadata.law_id if qa_record.metadata else "N/A"
                logger.info(f"[generate] qa_record created: law_id={law_id}")
        return result

    return generate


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