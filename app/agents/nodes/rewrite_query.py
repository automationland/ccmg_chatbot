import logging

from langchain_core.language_models import BaseChatModel

from app.agents.state import CCMGState
from app.agents.helpers.history import _build_history_context
from app.agents.helpers.llm_utils import _invoke_llm_with_limit, _log_llm_usage, _dump_prompt_trace

logger = logging.getLogger(__name__)


def _build_rewrite_query(llm: BaseChatModel):
    def rewrite_query(state: CCMGState) -> dict:
        """LLM rewrites the query for better retrieval."""
        query = state["query"]

        messages = state.get("messages", [])
        summary, history = _build_history_context(messages, query)
        # Câu trả lời cần dài hơn để hiểu "ý thứ 2", "điều kiện thứ ba"...
        history_block = "\n".join([f"{r}: {c[:200] if r == 'user' else c[:800]}" for r, c in history])

        prompt = (
            "Bạn là chuyên gia tối ưu câu hỏi truy vấn pháp luật cho hệ thống trả lời về Chứng chỉ Hành nghề Môi giới Bất động sản. "
            "Nhiệm vụ: Viết lại câu hỏi thành 1 câu truy vấn độc lập, rõ nghĩa để tìm kiếm.\n\n"
            "QUY TẮC:\n"
            "1. Tự động mở rộng các từ viết tắt pháp luật thông dụng nếu bạn biết.\n"
            "2. Thay thế đại từ (nó, đó, luật này...) bằng chủ thể cụ thể từ lịch sử.\n"
            "3. Giữ nguyên thuật ngữ, tên luật, số hiệu (VD: Nghị định 15/2021/NĐ-CP).\n"
            "4. KHÔNG giải thích, KHÔNG thêm tiền tố.\n"
            "5. 'Ý thứ N' / 'điều thứ N' = gạch đầu dòng hoặc mục đánh số thứ N trong câu trả lời gần nhất "
            "của assistant (đếm từ 1, bỏ qua câu dẫn); chép nội dung ý đó vào câu hỏi.\n"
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
