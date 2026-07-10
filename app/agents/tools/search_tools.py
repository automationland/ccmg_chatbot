"""Tools for searching law documents in the CCMG exam prep knowledge base.

Chat tools use dense-only semantic search with score_threshold=0.8 and top_k=10
to ensure high-precision results for exam prep answers.
The /search/ endpoint (SearchService) remains unchanged (hybrid search).
"""

from langchain_core.tools import tool
from langchain_core.runnables import RunnableConfig
from typing import Optional, Dict, Any

from app.core.exceptions import ChatRetrievalError
from app.services.search_service import get_search_service
from app.utils.query_retrieval_filters import extract_law_no_from_query
from app.agents.helpers.retrieval import _extract_law_id

CHAT_SEARCH_TYPE = "dense"
CHAT_TOP_K = 10
CHAT_SCORE_THRESHOLD = 0.8


def _format_source_label(metadata: Dict[str, Any]) -> str:
    law_title = metadata.get("law_title") or metadata.get("law_no") or metadata.get("law_id") or "Không rõ văn bản"
    exact_citation = metadata.get("exact_citation")
    if exact_citation:
        return f"{law_title} - {exact_citation}"
    return str(law_title)


@tool(response_format="content_and_artifact")
def search_law_documents(
    query: str,
    law_id_filter: Optional[str] = None,
    config: RunnableConfig = None
) -> tuple[str, list[dict[str, Any]]]:
    """
    Tìm kiếm các quy định pháp luật liên quan trong cơ sở dữ liệu ôn thi CCMG.

    Sử dụng khi cần tra cứu nội dung luật, tìm căn cứ pháp lý cho câu hỏi trắc nghiệm,
    hoặc giải thích thuật ngữ bất động sản. Hỗ trợ tìm theo chủ đề, từ khóa,
    hoặc nội dung câu hỏi.

    Args:
        query: Câu truy vấn chi tiết (VD: "điều kiện cấp chứng chỉ hành nghề môi giới",
               "quyền sở hữu nhà ở của người nước ngoài",
               "thời hạn sở hữu nhà ở của cá nhân nước ngoài").
        law_id_filter: Lọc theo mã văn bản luật cụ thể nếu cần
               (VD: "LKDBDS2023", "LNO2023", "LDD2024_SDBS", "LDS2015").
        config: RunnableConfig chứa context từ cấp ứng dụng.

    Returns:
        Danh sách các phần tài liệu pháp luật phù hợp kèm trích dẫn và điểm liên quan.
    """
    try:
        search_service = get_search_service()

        # Trích law_id / law_no từ query (regex, không có LLM — tool được gọi bên trong LLM)
        actual_filters: dict[str, Any] = {}
        lid = _extract_law_id(query)
        if lid:
            actual_filters["law_id"] = lid
        lno = extract_law_no_from_query(query)
        if lno:
            actual_filters["law_no"] = lno
        if law_id_filter:
            actual_filters["law_id"] = law_id_filter

        if config and "configurable" in config:
            configurable = config["configurable"]
            if "filters" in configurable and configurable["filters"]:
                actual_filters.update(configurable["filters"])

        final_filters = actual_filters if actual_filters else None

        response = search_service.search(
            query=query,
            top_k=CHAT_TOP_K,
            filters=final_filters,
            search_type=CHAT_SEARCH_TYPE,
        )

        if not response.results:
            return "Không tìm thấy quy định nào phù hợp với yêu cầu trong cơ sở dữ liệu ôn thi.", []

        response_lines = ["Tìm thấy các quy định pháp luật sau:"]
        artifacts: list[dict[str, Any]] = []
        count = 0
        for chunk in response.results:
            if chunk.score is not None and chunk.score < CHAT_SCORE_THRESHOLD:
                continue
            count += 1
            score_str = f"{chunk.score:.2f}" if chunk.score is not None else "N/A"
            meta = chunk.metadata or {}
            source = _format_source_label(meta)

            line = (
                f"[{count}] {source} (Độ liên quan: {score_str})\n"
                f"Trích lục: {chunk.content[:500]}...\n"
            )
            response_lines.append(line)
            artifacts.append(chunk.model_dump())

        if count == 0:
            return "Không tìm thấy quy định nào đủ độ liên quan với yêu cầu trong cơ sở dữ liệu ôn thi.", []

        return "\n".join(response_lines), artifacts

    except Exception as e:
        raise ChatRetrievalError(f"Search tool failed: {e}") from e


@tool(response_format="content_and_artifact")
def lookup_exact_article(
    law_id: str,
    article_no: int,
    clause_no: Optional[int] = None,
    point_letter: Optional[str] = None,
    config: RunnableConfig = None
) -> tuple[str, list[dict[str, Any]]]:
    """
    Tra cứu chính xác một điều luật cụ thể theo mã luật và số điều.

    Sử dụng khi học viên hỏi về một điều khoản cụ thể hoặc khi cần trích dẫn chính xác
    căn cứ pháp lý cho câu trắc nghiệm.

    Args:
        law_id: Mã định danh văn bản luật (VD: "LKDBDS2023", "LNO2023", "LDD2024_SDBS",
                "LDS2015", "LXD2014", "LCRT2022", "LTHUETNCN2007").
        article_no: Số điều cần tra (VD: 5, 19, 76).
        clause_no: Số khoản cụ thể nếu cần (VD: 1, 2, 3). Bỏ trống để lấy toàn bộ điều.
        point_letter: Ký hiệu điểm nếu cần (VD: "a", "b", "c", "đ"). Bỏ trống để lấy toàn bộ khoản.
        config: RunnableConfig context.

    Returns:
        Nội dung điều luật tìm thấy kèm metadata trích dẫn đầy đủ.
    """
    try:
        search_service = get_search_service()

        filters: dict[str, Any] = {"law_id": law_id, "article_no": article_no}
        if clause_no is not None:
            filters["clause_no"] = clause_no
        if point_letter is not None:
            filters["point_letter"] = point_letter

        response = search_service.lookup_by_filter(
            filters=filters,
            limit=CHAT_TOP_K,
        )

        if not response.results:
            filter_desc = f"Điều {article_no}"
            if clause_no is not None:
                filter_desc += f" Khoản {clause_no}"
            if point_letter is not None:
                filter_desc += f" Điểm {point_letter}"
            return f"Không tìm thấy {filter_desc} trong văn bản {law_id}.", []

        law_title = ""
        response_lines = []
        artifacts: list[dict[str, Any]] = []

        count = 0
        for chunk in response.results:
            if chunk.score is not None and chunk.score < CHAT_SCORE_THRESHOLD:
                continue
            count += 1
            meta = chunk.metadata or {}
            if not law_title:
                law_title = meta.get("law_title", law_id)
            citation = meta.get("exact_citation", f"Điều {article_no}")

            line = (
                f"[{count}] {law_title} — {citation}\n"
                f"{chunk.content}\n"
            )
            response_lines.append(line)
            artifacts.append(chunk.model_dump())

        if count == 0:
            filter_desc = f"Điều {article_no}"
            if clause_no is not None:
                filter_desc += f" Khoản {clause_no}"
            if point_letter is not None:
                filter_desc += f" Điểm {point_letter}"
            return f"Không tìm thấy {filter_desc} đủ độ liên quan trong văn bản {law_id}.", []

        header = f"Kết quả tra cứu {law_title or law_id} — Điều {article_no}"
        if clause_no is not None:
            header += f", Khoản {clause_no}"
        if point_letter is not None:
            header += f", Điểm {point_letter}"
        header += ":"

        return "\n".join([header] + response_lines), artifacts

    except Exception as e:
        raise ChatRetrievalError(f"Lookup tool failed: {e}") from e
