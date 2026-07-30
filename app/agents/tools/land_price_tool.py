from typing import Optional

from langchain_core.tools import tool

from app.services.land_price_service import LandPriceService


@tool("lookup_land_price")
def lookup_land_price(
    land_type: str,
    province: Optional[str] = None,
    ward: Optional[str] = None,
    street_name: Optional[str] = None,
    segment_raw: Optional[str] = None,
    limit: int = 5,
) -> str:
    """Tra cứu giá đất theo Nghị quyết 87/2025/NQ-HĐND.

    Sử dụng khi người dùng hỏi về giá đất, bảng giá đất, hoặc muốn tra cứu
    giá đất ở / thương mại dịch vụ / sản xuất kinh doanh tại một vị trí cụ thể.

    Args:
        land_type: Loại đất. Một trong: "Đất ở", "Thương mại Dịch vụ", "Sản xuất Kinh doanh".
        province: Tỉnh/thành phố (vd: "TP Hồ Chí Minh", "Bình Dương", "Bà Rịa - Vũng Tàu").
        ward: Phường/xã (vd: "PHƯỜNG AN PHÚ ĐÔNG", "XÃ BÌNH CHÁNH").
        street_name: Tên đường (vd: "AN PHÚ ĐÔNG 03", "ĐỒNG KHỞI").
        segment_raw: Đoạn đường (vd: "ĐỖ MƯỜI - AN PHÚ ĐÔNG 10").
        limit: Số kết quả tối đa trả về.

    Returns:
        Chuỗi thông tin giá đất tìm được.
    """
    try:
        svc = LandPriceService()
        results = svc.lookup_price(
            land_type=land_type,
            province=province,
            ward=ward,
            street_name=street_name,
            segment_raw=segment_raw,
            limit=limit,
        )
        svc.close()
    except Exception as e:
        return f"Lỗi tra cứu giá đất: {e}"

    if not results:
        return "Không tìm thấy kết quả phù hợp."

    lines = []
    for r in results:
        rec = r["record"]
        wr = rec.ward_region
        si = rec.street_info
        seg = r["segment_display"]
        lines.append(
            f"- {wr.ward}, {si.street_name}"
            + (f" (đoạn {seg})" if seg else "")
            + f": {r['land_type']} = **{r['price_display']}** 1.000 đồng/m²"
        )

    return "\n".join(lines)
