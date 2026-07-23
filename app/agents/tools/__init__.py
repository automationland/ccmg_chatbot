from typing import List

from app.agents.tools.search_tools import search_law_documents, lookup_exact_article
from app.agents.tools.financial_tools import calculate_bank_interest
from app.agents.tools.material_tools import estimate_materials

def get_tools_list() -> List:
    """
    Trả về danh sách các công cụ (tools) mà Agent có thể gọi.

    Tools:
        - search_law_documents: Tìm kiếm semantic các quy định pháp luật theo chủ đề/từ khóa.
        - lookup_exact_article: Tra cứu chính xác Điều/Khoản/Điểm theo mã luật.
        - calculate_bank_interest: Tính lãi vay ngân hàng.
        - estimate_materials: Dự trù vật tư phòng/sàn/tường.
    """
    return [
        search_law_documents,
        lookup_exact_article,
        calculate_bank_interest,
        estimate_materials,
    ]
