from typing import List
from langchain_core.tools import tool

from app.agents.tools.search_tools import search_law_documents

def get_tools_list() -> List:
    """
    Trả về danh sách các công cụ (tools) mà Agent có thể gọi.
    """
    return [
        search_law_documents,
    ]
