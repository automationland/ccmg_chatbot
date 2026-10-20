import logging
import re
from datetime import datetime, timezone

from langchain_core.language_models import BaseChatModel

from app.schemas.qa import QAAnswer, QAData, QAMetadata, QARecord
from app.agents.state import CCMGState
from app.agents.prompts import CCMG_SYSTEM_PROMPT
from app.agents.tools.land_price_tool import lookup_land_price
from app.agents.helpers.retrieval import _prepare_docs_for_generation, _prepare_web_context
from app.agents.helpers.llm_utils import _content_text, _invoke_llm_with_limit, _answer_token_limit, _log_llm_usage, _dump_prompt_trace
from app.agents.helpers.sanitize import _sanitize_web_source_phrasing, _postprocess_generated_answer, _append_disclaimer
from app.agents.helpers.citation_check import flag_unverified_citations
from app.agents.helpers.history import _build_history_context
from app.agents.helpers.patterns import _HISTORY_RECALL_PATTERNS
from app.agents.nodes.classify_query import _fold_for_intent
from app.agents.helpers.article_fetch import expand_top_articles
from app.config.settings import get_settings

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
        content = _content_text(response.content)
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
    content = _content_text(final.content)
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

        # 1. Đáp án đúng
        m = re.search(r"(?:🎯\s*)?\*?\*?Đáp án đúng\*?\*?[^:]*:\s*(.*)", stripped, re.IGNORECASE)
        if m and m.group(1).strip():
            flush_section()
            current_section = "correct_answer"
            section_buf = [m.group(1).strip().lstrip("*").rstrip("*").strip()]
            continue

        # 2. Căn cứ pháp lý
        if re.search(r"(?:📌\s*)?\*?\*?(?:Căn cứ pháp lý|Cơ sở pháp lý)\*?\*?", stripped, re.IGNORECASE):
            flush_section()
            current_section = "term"
            section_buf = []
            continue

        # 3. Phân tích chuyên sâu
        if re.search(r"(?:💡\s*)?\*?\*?(?:Phân tích chuyên sâu|Phân tích chiều sâu pháp lý|Phân tích trọng tâm|Phân tích pháp lý|Giải thích)\b", stripped, re.IGNORECASE):
            flush_section()
            current_section = "explanation"
            # Mẫu mới viết nội dung cùng dòng: "💡 **Giải thích:** ..."
            inline = re.search(r"(?:Phân tích[^:*]*|Giải thích)\s*\**\s*:\s*\**\s*(.+)", stripped, re.IGNORECASE)
            section_buf = [inline.group(1)] if inline else []
            continue

        # 4. Lưu ý thực tiễn & Bẫy thi / Tại sao đáp án khác sai
        if re.search(r"(?:⚠️\s*)?\*?\*?(?:Lưu ý thực tiễn & Bẫy thi|Tại sao các đáp án khác sai|Tại sao các phương án khác sai|Vì sao các phương án khác sai|Vì sao các đáp án khác sai|Lưu ý bẫy thi & Điểm nhớ|Điểm bẫy cần nhớ|Lưu ý bẫy thi)\b", stripped, re.IGNORECASE):
            flush_section()
            current_section = "why_others_wrong"
            section_buf = []
            continue

        # 5. Kết luận trọng tâm (cho câu hỏi tra cứu/khái niệm khi không có "Đáp án đúng")
        if re.search(r"(?:🎯\s*)?\*?\*?(?:Kết luận trọng tâm|Trả lời trọng tâm)\*?\*?", stripped, re.IGNORECASE):
            flush_section()
            current_section = "correct_answer"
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


def _previous_turn_block(state: CCMGState) -> str:
    """Lượt hỏi–đáp ngay trước, chỉ cho câu nối tiếp (giữ prompt ngắn cho câu độc lập)."""
    if not state.get("is_followup"):
        return ""
    _, history = _build_history_context(state.get("messages", []), "")
    if history and history[-1][0] == "user":
        history = history[:-1]  # câu hỏi hiện tại
    previous = history[-2:]
    if not previous:
        return ""
    lines = "\n".join(
        f"{'Học viên' if role == 'user' else 'Trợ lý'}: {content[:1200]}" for role, content in previous
    )
    return f"Ngữ cảnh hội thoại trước (để hiểu câu hỏi nối tiếp, không trích làm căn cứ):\n{lines}\n\n"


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
        # Grade threshold is only a weak relevance signal → still answer from weak context, with a caveat.
        # An exam question answered from weak context is not persisted as a QARecord (see below):
        # refusing it outright left learners with no answer on ~8% of the eval set.
        weak_context = bool(docs) and not docs_relevant

        if not docs:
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

        # Chọn top-N theo thứ tự liên quan TRƯỚC, rồi mới sắp theo luật/điều cho dễ đọc
        # (sắp theo law_id trước khi cắt làm rơi tài liệu đúng: 64% → 35% câu có căn cứ đúng)
        settings = get_settings()
        docs = expand_top_articles(
            _prepare_docs_for_generation(docs, query_type),
            settings.expand_top_articles,
            settings.expanded_article_max_chars,
        )
        docs = sorted(docs, key=_doc_sort_key)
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
        # ── Build user prompt — format depends on question type ─────────────────
        if query_type == "qa":
            intent_block = (
                "CÁCH TRÌNH BÀY (CÂU HỎI TRẮC NGHIỆM) — đúng mẫu, không mở bài, không lặp lại câu hỏi:\n\n"
                "**Đáp án đúng: [chữ cái]. [Nội dung phương án đúng]**\n\n"
                "**Căn cứ pháp lý:**\n"
                "- [điểm x], khoản [y], Điều [z] - [Tên luật]\n"
                "> \"[Trích 1 câu then chốt của điều luật từ tài liệu RAG]\"\n\n"
                "**Giải thích:** [1–2 câu vì sao đáp án đúng]\n\n"
                "**Vì sao các phương án khác sai:**\n"
                "- [chữ cái]. [lý do sai trong 1 câu: sai số liệu / sai thẩm quyền / nhầm đối tượng]\n\n"
                "⚠️ **Bẫy thi:** [1 câu, chỉ khi có điểm dễ nhầm]\n\n"
            )
        else:
            intent_block = (
                "CÁCH TRÌNH BÀY (TRA CỨU / KHÁI NIỆM / TÌNH HUỐNG) — theo mẫu LOẠI 2 trong hướng dẫn hệ thống:\n"
                "- Không tiêu đề mục, không 'Đáp án đúng', không 'Kết luận trọng tâm' / 'Phân tích chuyên sâu'. "
                "Câu đầu tiên là câu trả lời.\n"
                "- Chọn MỘT mẫu: (a) Có/Không → bắt đầu bằng 'Có.'/'Không.'; (b) số liệu, thời hạn, mức tiền → "
                "IN ĐẬM con số ngay câu đầu; (c) liệt kê → câu dẫn nêu số lượng + mỗi ý một gạch đầu dòng "
                "'**Tên ý**: tối đa 1 câu ngắn (chỉ khi tên ý chưa rõ nghĩa)', liệt kê ĐẦY ĐỦ mọi ý từ TẤT CẢ tài liệu RAG liên quan "
                "(văn bản khác nhau → tách nhóm in đậm), không gộp ý, không khái quát thay cho danh sách; "
                "CHỈ liệt kê ý có trong tài liệu RAG, không tự thêm ý từ hiểu biết riêng; "
                "(d) thủ tục → 'Gồm n bước:' + các bước đánh số; (e) so sánh → bảng nhỏ; "
                "(f) tình huống → kết luận 1 câu + 'Lý do:' 2–3 câu.\n"
                "- Sau phần trả lời: dòng `**Căn cứ pháp lý:**` rồi mỗi căn cứ một gạch đầu dòng "
                "`- [điểm x], khoản [y], Điều [z] - [Tên luật]`; chỉ trích "
                "nguyên văn (tối đa 1 câu, > \"...\") khi câu chữ quyết định đúng sai. Rồi `⚠️ **Bẫy thi:**` 1 câu, "
                "CHỈ khi có điểm thật sự dễ nhầm.\n"
                "- Mỗi ý chỉ nói MỘT lần. Độ dài: Có/Không, số liệu khoảng 60–150 chữ; liệt kê / nhiều ý / "
                "tình huống khoảng 120–250 chữ — gọn nhưng không bỏ ý.\n\n"
            )

        weak_context_note = (
            "LƯU Ý: Tài liệu RAG tìm được có thể không khớp hoàn toàn với câu hỏi. "
            "Chỉ khẳng định những gì tài liệu nêu rõ; phần nào không có căn cứ trong tài liệu thì nói rõ "
            "là chưa đủ căn cứ và gợi ý học viên hỏi cụ thể hơn. Không bịa số Điều/khoản.\n\n"
            if weak_context else ""
        )
        if weak_context:
            logger.info("[generate] weak context (grade=irrelevant) → answering with caveat")

        # Asked from a test: the exam's own answer is authoritative — explain it, don't pick another one
        official = state.get("exam_correct_answer") if query_type == "qa" else ""
        official_note = (
            f"ĐÁP ÁN CHÍNH THỨC CỦA ĐỀ: phương án {official}. Dòng 'Đáp án đúng' BẮT BUỘC là phương án {official}, "
            "không tự chọn phương án khác. Giải thích vì sao phương án này đúng và vì sao các phương án khác sai "
            "dựa trên tài liệu RAG; phần nào tài liệu chưa có căn cứ thì nói rõ, nhưng vẫn giữ đáp án chính thức.\n\n"
            if official else ""
        )
        if official:
            logger.info(f"[generate] official exam answer {official} → explaining it")

        user_content = (
            f"{official_note}"
            f"{weak_context_note}"
            f"{intent_block}"
            "Yêu cầu nguồn tham khảo:\n"
            "0) ĐỌC KỸ tài liệu RAG trước khi viết. Câu trả lời PHẢI đồng nhất 100% với con số, thời hạn trong tài liệu RAG.\n"
            "1) Ưu tiên tuyệt đối tài liệu RAG nội bộ; web chỉ dùng khi thực sự cần.\n"
            "2) Khi RAG và web nhất quán: tổng hợp ngắn gọn, trích căn cứ pháp lý từ RAG.\n"
            "3) Khi RAG và web có dấu hiệu mâu thuẫn: nêu ngắn gọn điểm khác biệt, "
            "ưu tiên phần có căn cứ điều-khoản rõ ràng.\n"
            "5) TUYỆT ĐỐI không nói 'dựa trên thông tin tham khảo từ web' hoặc cách diễn đạt nào "
            "cho thấy câu trả lời lấy từ web.\n"
            "6) Nêu trực tiếp căn cứ pháp lý (tên luật/số luật/điều-khoản).\n"
            "7) Không nhắc ký hiệu block, nguồn kỹ thuật, SerpAPI trong câu trả lời.\n"
            "8) CẤM URL và cấm markdown link dạng [text](URL); mọi căn cứ phải là tên văn bản + "
            "điều/khoản và trích nội dung từ RAG.\n"
            "9) BẮT BUỘC chỉ xuất DUY NHẤT MỘT câu trả lời hoàn chỉnh theo đúng cách trình bày ở trên. "
            "Tuyệt đối không xuất nhiều phiên bản, không tự tranh luận mâu thuẫn hay viết 'Cập nhật lại', 'Phân tích lại'.\n"
            "10) Không sao chép dài điều luật; không nhắc lại cùng một nội dung ở nhiều chỗ.\n"
            "11) Khi liệt kê: mỗi ý phải có trong tài liệu RAG bên dưới; không tự thêm giấy tờ/điều kiện/khoản "
            "nào từ hiểu biết riêng; chỉ trích căn cứ đúng điểm/khoản/Điều có trong tài liệu RAG.\n"
            "12) KHÔNG dùng emoji/icon trang trí (🎯 📌 💡 ✅ …); ngoại lệ duy nhất: ⚠️ trước **Bẫy thi**.\n\n"
            f"Tài liệu pháp luật nội bộ (RAG):\n{context}\n\n"
            f"Ngữ liệu bổ sung để đối chiếu (chỉ dùng nội bộ, không nêu nguồn này trong câu trả lời):\n{web_context}\n\n"
            f"{_previous_turn_block(state)}"
            f"---\nCâu hỏi của học viên: {query}"
        )
        if weak_context:
            user_content += (
                "\n\nBẮT BUỘC (tài liệu RAG chưa khớp hoàn toàn với câu hỏi): ở cuối câu trả lời, thêm khối\n"
                "⚠️ **Chưa đủ căn cứ:**\n"
                "- [Phần nào của câu hỏi tài liệu RAG KHÔNG quy định trực tiếp; gợi ý học viên hỏi cụ thể hơn]\n"
                "Chỉ trích Điều/khoản có trong tài liệu RAG."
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
        answer, _ = flag_unverified_citations(answer, docs)
        answer = _append_disclaimer(answer, query_type)
        qa_answer = _parse_markdown_to_qa_answer(answer)

        logger.info(f"[generate] answer length={len(answer)} chars | answer_content={answer}")
        logger.info(f"[generate] qa_answer={qa_answer.dict()}")

        result = {"generation": answer, "qa_answer": qa_answer}
        if query_type == "qa" and weak_context:
            logger.info("[generate] qa answered from weak context → not persisted as QARecord")
        elif query_type == "qa":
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
        "- Giải thích câu hỏi trắc nghiệm từ bộ đề thi sát hạch\n"
        "- Tra cứu điều khoản luật (VD: *Điều 61 Luật Kinh doanh BĐS 2023*)\n"
        "- Giải thích khái niệm pháp lý (VD: *Bất động sản là gì?*, *Quyền sử dụng đất*)\n\n"
        "Vui lòng đặt câu hỏi liên quan đến các nội dung trên!"
    )

    return {"generation": answer}

def answer_history_recall(state: CCMGState) -> dict:
    """Answer "what did I ask?" from this session's own messages."""
    query = state["query"]
    _, history = _build_history_context(state.get("messages", []), query)
    # Bỏ các câu "nãy tôi hỏi gì" trước đó khỏi danh sách
    asked = [
        content for role, content in history
        if role == "user" and not _HISTORY_RECALL_PATTERNS.search(_fold_for_intent(content))
    ]
    logger.info(f"[answer_history_recall] previous_questions={len(asked)}")

    if not asked:
        answer = (
            "Trong phiên này bạn chưa hỏi câu nào trước đó. "
            "Bạn cứ đặt câu hỏi về pháp luật bất động sản hoặc ôn thi CCMG nhé!"
        )
    elif len(asked) == 1:
        answer = f"Câu bạn vừa hỏi là:\n\n> {asked[0]}"
    else:
        lines = "\n".join(f"{i}. {q}" for i, q in enumerate(asked, 1))
        answer = f"Các câu bạn đã hỏi gần đây (cũ → mới):\n\n{lines}"
    return {"generation": answer}
