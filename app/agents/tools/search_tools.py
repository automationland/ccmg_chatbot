from langchain_core.tools import tool
from langchain_core.runnables import RunnableConfig
from typing import Optional, Dict, Any

from app.core.exceptions import ChatRetrievalError
from app.services.search_service import get_search_service


def _format_source_label(metadata: Dict[str, Any]) -> str:
    law_title = metadata.get("law_title") or metadata.get("law_no") or metadata.get("law_id") or "Không rõ văn bản"
    exact_citation = metadata.get("exact_citation")
    if exact_citation:
        return f"{law_title} - {exact_citation}"
    return str(law_title)


@tool(response_format="content_and_artifact")
def search_law_documents(
    query: str,
    top_k: Optional[int] = 5,
    domain_filter: Optional[str] = None,
    config: RunnableConfig = None
) -> tuple[str, list[dict[str, Any]]]:
    """
    Tìm kiếm các điều luật, quy định pháp lý liên quan đến truy vấn của người dùng.
    Sử dụng tool này khi cần trích xuất luật, văn bản pháp quy từ cơ sở dữ liệu.

    Args:
        query: Câu truy vấn chi tiết của người dùng (VD: "Luật đất đai mới nhất về bồi thường").
        top_k: Số lượng tài liệu trả về tối đa, mặc định là 5.
        domain_filter: Lọc theo lĩnh vực luật nếu cần (VD: "Đất đai", "Dân sự").
        config: RunnableConfig chứa context từ cấp ứng dụng truyền xuống.

    Returns:
        Danh sách các phần tài liệu pháp luật phù hợp kèm điểm số liên quan.
    """
    try:
        search_service = get_search_service()

        # Merge config values if provided natively through invocation context
        actual_top_k = top_k
        actual_filters = {"domain": domain_filter} if domain_filter else {}

        if config and "configurable" in config:
            configurable = config["configurable"]
            if "top_k" in configurable and configurable["top_k"] is not None:
                actual_top_k = configurable["top_k"]
            if "filters" in configurable and configurable["filters"]:
                actual_filters.update(configurable["filters"])

        # Only pass filters dict if it's not empty
        final_filters = actual_filters if actual_filters else None

        response = search_service.search(query=query, top_k=actual_top_k, filters=final_filters)

        if not response.results:
            return "Không tìm thấy điều luật nào phù hợp với yêu cầu của bạn.", []

        response_lines = ["Tìm thấy các tài liệu pháp luật sau:"]
        artifacts: list[dict[str, Any]] = []
        for idx, chunk in enumerate(response.results, 1):
            score_str = f"{chunk.score:.2f}" if chunk.score is not None else "N/A"
            meta = chunk.metadata or {}
            source = _format_source_label(meta)

            line = (
                f"[{idx}] {source} (Độ liên quan: {score_str})\n"
                f"Trích lục: {chunk.content[:500]}...\n"
            )
            response_lines.append(line)
            artifacts.append(chunk.model_dump())

        return "\n".join(response_lines), artifacts

    except Exception as e:
        raise ChatRetrievalError(f"Search tool failed: {e}") from e
