from typing import List

from app.agents.tools.search_tools import search_law_documents, lookup_exact_article

def get_tools_list() -> List:
    """
    Trả về danh sách các công cụ (tools) mà Agent có thể gọi.

    Tools:
        - search_law_documents: Tìm kiếm semantic các quy định pháp luật theo chủ đề/từ khóa.
        - lookup_exact_article: Tra cứu chính xác Điều/Khoản/Điểm theo mã luật.
    """
    return [
        search_law_documents,
        lookup_exact_article,
    ]
