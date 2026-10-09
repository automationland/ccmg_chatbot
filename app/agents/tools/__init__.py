from typing import List

from app.agents.tools.search_tools import search_law_documents, lookup_exact_article
from app.agents.tools.financial_tools import calculate_bank_interest
from app.agents.tools.material_tools import estimate_materials
from app.agents.tools.land_price_tool import lookup_land_price

def get_tools_list() -> List:
    """
    Trả về danh sách các công cụ (tools) mà Agent có thể gọi.

    Tools:
        - search_law_documents: Tìm kiếm semantic các quy định pháp luật theo chủ đề/từ khóa.
        - lookup_exact_article: Tra cứu chính xác Điều/Khoản/Điểm theo mã luật.
<<<<<<< Updated upstream
        - calculate_bank_interest: Tính lãi vay ngân hàng.
        - estimate_materials: Dự trù vật tư phòng/sàn/tường.
        - lookup_land_price: Tra cứu giá đất theo Nghị quyết 87/2025/NQ-HĐND.
=======
        - calculate_bank_interest: Tính toán số tiền phải trả khi vay ngân hàng.
        - estimate_materials: Dự trù vật liệu cơ bản cho phòng.
>>>>>>> Stashed changes
    """
    return [
        search_law_documents,
        lookup_exact_article,
        calculate_bank_interest,
        estimate_materials,
        lookup_land_price,
    ]
