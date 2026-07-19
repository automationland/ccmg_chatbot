from datetime import date
from pydantic import BaseModel, Field


# ── Ward ── province mapping ──────────────────────────────────────────
# Dùng cho parser: không thể map 1-1 từ KHU VỰC vì cùng số hiệu
# khu vực xuất hiện ở nhiều tỉnh khác nhau (vd: KHU VỰC II có ở
# TP HCM và Bà Rịa-Vũng Tàu; KHU VỰC III có ở TP HCM, Bình Dương
# và Bà Rịa-Vũng Tàu).
WARD_PROVINCE_MAP: dict[str, str] = {
    # ── KHU VỰC I — 100% TP Hồ Chí Minh ──
    "PHƯỜNG SÀI GÒN": "TP Hồ Chí Minh",
    "PHƯỜNG TÂN ĐỊNH": "TP Hồ Chí Minh",
    "PHƯỜNG BẾN THÀNH": "TP Hồ Chí Minh",
    "PHƯỜNG CẦU ÔNG LÃNH": "TP Hồ Chí Minh",
    "PHƯỜNG BÀN CỜ": "TP Hồ Chí Minh",
    "PHƯỜNG XUÂN HOÀ": "TP Hồ Chí Minh",
    "PHƯỜNG NHIÊU LỘC": "TP Hồ Chí Minh",
    "PHƯỜNG XÓM CHIẾU": "TP Hồ Chí Minh",
    "PHƯỜNG KHÁNH HỘI": "TP Hồ Chí Minh",
    "PHƯỜNG VĨNH HỘI": "TP Hồ Chí Minh",
    "PHƯỜNG CHỢ QUÁN": "TP Hồ Chí Minh",
    "PHƯỜNG AN ĐÔNG": "TP Hồ Chí Minh",
    "PHƯỜNG CHỢ LỚN": "TP Hồ Chí Minh",
    "PHƯỜNG BÌNH TÂY": "TP Hồ Chí Minh",
    "PHƯỜNG BÌNH TIÊN": "TP Hồ Chí Minh",
    "PHƯỜNG BÌNH PHÚ": "TP Hồ Chí Minh",
    "PHƯỜNG PHÚ LÂM": "TP Hồ Chí Minh",
    "PHƯỜNG DIÊN HỒNG": "TP Hồ Chí Minh",
    "PHƯỜNG VƯỜN LÀI": "TP Hồ Chí Minh",
    "PHƯỜNG HÒA HƯNG": "TP Hồ Chí Minh",
    "PHƯỜNG MINH PHỤNG": "TP Hồ Chí Minh",
    "PHƯỜNG BÌNH THỚI": "TP Hồ Chí Minh",
    "PHƯỜNG HÒA BÌNH": "TP Hồ Chí Minh",
    "PHƯỜNG PHÚ THỌ": "TP Hồ Chí Minh",
    "PHƯỜNG GIA ĐỊNH": "TP Hồ Chí Minh",
    "PHƯỜNG BÌNH THẠNH": "TP Hồ Chí Minh",
    "PHƯỜNG BÌNH LỢI TRUNG": "TP Hồ Chí Minh",
    "PHƯỜNG THẠNH MỸ TÂY": "TP Hồ Chí Minh",
    "PHƯỜNG BÌNH QUỚI": "TP Hồ Chí Minh",
    "PHƯỜNG ĐỨC NHUẬN": "TP Hồ Chí Minh",
    "PHƯỜNG CẦU KIỆU": "TP Hồ Chí Minh",
    "PHƯỜNG PHÚ NHUẬN": "TP Hồ Chí Minh",
    # ── KHU VỰC II (HCM part) ──
    "PHƯỜNG TÂN THUẬN": "TP Hồ Chí Minh",
    "PHƯỜNG PHÚ THUẬN": "TP Hồ Chí Minh",
    "PHƯỜNG CHÁNH HƯNG": "TP Hồ Chí Minh",
    "PHƯỜNG PHÚ ĐỊNH": "TP Hồ Chí Minh",
    "PHƯỜNG ĐÔNG HƯNG THUẬN": "TP Hồ Chí Minh",
    "PHƯỜNG TÂN SƠN HÒA": "TP Hồ Chí Minh",
    "PHƯỜNG BÌNH TRỊ ĐÔNG": "TP Hồ Chí Minh",
    "PHƯỜNG AN KHÁNH": "TP Hồ Chí Minh",
    "PHƯỜNG CÁT LÁI": "TP Hồ Chí Minh",
    "PHƯỜNG TÂN MỸ": "TP Hồ Chí Minh",
    "PHƯỜNG TÂN HƯNG": "TP Hồ Chí Minh",
    "PHƯỜNG BÌNH ĐÔNG": "TP Hồ Chí Minh",
    "PHƯỜNG TRUNG MỸ TÂY": "TP Hồ Chí Minh",
    "PHƯỜNG TÂN THỚI HIỆP": "TP Hồ Chí Minh",
    "PHƯỜNG THỚI AN": "TP Hồ Chí Minh",
    "PHƯỜNG AN PHÚ ĐÔNG": "TP Hồ Chí Minh",
    "PHƯỜNG TÂN SƠN NHẤT": "TP Hồ Chí Minh",
    "PHƯỜNG TÂN HÒA": "TP Hồ Chí Minh",
    "PHƯỜNG BẢY HIỀN": "TP Hồ Chí Minh",
    "PHƯỜNG TÂN BÌNH": "TP Hồ Chí Minh",
    "PHƯỜNG TÂN SƠN": "TP Hồ Chí Minh",
    "PHƯỜNG TÂY THẠNH": "TP Hồ Chí Minh",
    "PHƯỜNG TÂN SƠN NHÌ": "TP Hồ Chí Minh",
    "PHƯỜNG PHÚ THỌ HÒA": "TP Hồ Chí Minh",
    "PHƯỜNG TÂN PHÚ": "TP Hồ Chí Minh",
    "PHƯỜNG PHÚ THẠNH": "TP Hồ Chí Minh",
    "PHƯỜNG AN LẠC": "TP Hồ Chí Minh",
    "PHƯỜNG TÂN TẠO": "TP Hồ Chí Minh",
    "PHƯỜNG BÌNH TÂN": "TP Hồ Chí Minh",
    "PHƯỜNG BÌNH HƯNG HÒA": "TP Hồ Chí Minh",
    "PHƯỜNG HẠNH THÔNG": "TP Hồ Chí Minh",
    "PHƯỜNG AN NHƠN": "TP Hồ Chí Minh",
    "PHƯỜNG GÒ VẤP": "TP Hồ Chí Minh",
    "PHƯỜNG AN HỘI ĐÔNG": "TP Hồ Chí Minh",
    "PHƯỜNG THÔNG TÂY HỘI": "TP Hồ Chí Minh",
    "PHƯỜNG AN HỘI TÂY": "TP Hồ Chí Minh",
    "PHƯỜNG BÌNH TRƯNG": "TP Hồ Chí Minh",
    "PHƯỜNG PHƯỚC LONG": "TP Hồ Chí Minh",
    "PHƯỜNG TĂNG NHƠN PHÚ": "TP Hồ Chí Minh",
    "PHƯỜNG LONG BÌNH": "TP Hồ Chí Minh",
    "PHƯỜNG LONG PHƯỚC": "TP Hồ Chí Minh",
    "PHƯỜNG LONG TRƯỜNG": "TP Hồ Chí Minh",
    "PHƯỜNG HIỆP BÌNH": "TP Hồ Chí Minh",
    "PHƯỜNG LINH XUÂN": "TP Hồ Chí Minh",
    "PHƯỜNG THỦ ĐỨC": "TP Hồ Chí Minh",
    "PHƯỜNG TAM BÌNH": "TP Hồ Chí Minh",
    # ── KHU VỰC III (HCM part — rural districts) ──
    "XÃ VĨNH LỘC": "TP Hồ Chí Minh",
    "XÃ TÂN VĨNH LỘC": "TP Hồ Chí Minh",
    "XÃ BÌNH LỢI": "TP Hồ Chí Minh",
    "XÃ TÂN NHỰT": "TP Hồ Chí Minh",
    "XÃ BÌNH CHÁNH": "TP Hồ Chí Minh",
    "XÃ HƯNG LONG": "TP Hồ Chí Minh",
    "XÃ BÌNH HƯNG": "TP Hồ Chí Minh",
    "XÃ ĐÔNG THẠNH": "TP Hồ Chí Minh",
    "XÃ HÓC MÔN": "TP Hồ Chí Minh",
    "XÃ XUÂN THỚI SƠN": "TP Hồ Chí Minh",
    "XÃ BÀ ĐIỂM": "TP Hồ Chí Minh",
    "XÃ CỦ CHI": "TP Hồ Chí Minh",
    "XÃ TÂN AN HỘI": "TP Hồ Chí Minh",
    "XÃ THÁI MỸ": "TP Hồ Chí Minh",
    "XÃ AN NHƠN TÂY": "TP Hồ Chí Minh",
    "XÃ NHUẬN ĐỨC": "TP Hồ Chí Minh",
    "XÃ PHÚ HÒA ĐÔNG": "TP Hồ Chí Minh",
    "XÃ NHÀ BÈ": "TP Hồ Chí Minh",
    "XÃ HIỆP PHƯỚC": "TP Hồ Chí Minh",
    "XÃ BÌNH KHÁNH": "TP Hồ Chí Minh",
    "XÃ AN THỚI ĐÔNG": "TP Hồ Chí Minh",
    "XÃ THẠNH AN": "TP Hồ Chí Minh",
    "XÃ CẦN GIỜ": "TP Hồ Chí Minh",
    "XÃ PHÚ BÌNH MỸ": "TP Hồ Chí Minh",
    # ── KHU VỰC III (Bình Dương part) ──
    "PHƯỜNG THỦ DẦU MỘT": "Bình Dương",
    "PHƯỜNG PHÚ LỢI": "Bình Dương",
    "PHƯỜNG CHÁNH HIỆP": "Bình Dương",
    "PHƯỜNG BÌNH DƯƠNG": "Bình Dương",
    "PHƯỜNG AN PHÚ": "Bình Dương",
    "PHƯỜNG LÁI THIÊU": "Bình Dương",
    "PHƯỜNG THUẬN AN": "Bình Dương",
    "PHƯỜNG THUẬN GIAO": "Bình Dương",
    "PHƯỜNG ĐÔNG HÒA": "Bình Dương",
    "PHƯỜNG DĨ AN": "Bình Dương",
    "PHƯỜNG TÂN ĐÔNG HIỆP": "Bình Dương",
    "PHƯỜNG HÒA LỢI": "Bình Dương",
    "PHƯỜNG BÌNH HÒA": "Bình Dương",
    "PHƯỜNG PHÚ AN": "Bình Dương",
    "PHƯỜNG TÂY NAM": "Bình Dương",
    "PHƯỜNG BẾN CÁT": "Bình Dương",
    "PHƯỜNG CHÁNH PHÚ HÒA": "Bình Dương",
    "PHƯỜNG LONG NGUYÊN": "Bình Dương",
    "PHƯỜNG THỚI HÒA": "Bình Dương",
    "PHƯỜNG VĨNH TÂN": "Bình Dương",
    "PHƯỜNG BÌNH CƠ": "Bình Dương",
    "PHƯỜNG TÂN HIỆP": "Bình Dương",
    "PHƯỜNG TÂN UYÊN": "Bình Dương",
    "PHƯỜNG TÂN KHÁNH": "Bình Dương",
    "XÃ TRỪ VĂN THỐ": "Bình Dương",
    "XÃ BÀU BÀNG": "Bình Dương",
    "XÃ THƯỜNG TÂN": "Bình Dương",
    "XÃ BẮC TÂN UYÊN": "Bình Dương",
    "XÃ PHÚ GIÁO": "Bình Dương",
    "XÃ PHƯỚC HÒA": "Bình Dương",
    "XÃ PHƯỚC THÀNH": "Bình Dương",
    "XÃ AN LONG": "Bình Dương",
    "XÃ LONG HÒA": "Bình Dương",
    "XÃ THANH AN": "Bình Dương",
    "XÃ DẦU TIẾNG": "Bình Dương",
    "XÃ MINH THẠNH": "Bình Dương",
    # ── KHU VỰC II (Vũng Tàu part) ──
    "PHƯỜNG VŨNG TÀU": "Bà Rịa - Vũng Tàu",
    "PHƯỜNG RẠCH DỪA": "Bà Rịa - Vũng Tàu",
    "PHƯỜNG TAM THẮNG": "Bà Rịa - Vũng Tàu",
    "PHƯỜNG PHƯỚC THẮNG": "Bà Rịa - Vũng Tàu",
    # ── KHU VỰC III (Bà Rịa part) ──
    "PHƯỜNG BÀ RỊA": "Bà Rịa - Vũng Tàu",
    "PHƯỜNG TAM LONG": "Bà Rịa - Vũng Tàu",
    "PHƯỜNG LONG HƯƠNG": "Bà Rịa - Vũng Tàu",
    "PHƯỜNG PHÚ MỸ": "Bà Rịa - Vũng Tàu",
    "PHƯỜNG TÂN HẢI": "Bà Rịa - Vũng Tàu",
    "PHƯỜNG TÂN PHƯỚC": "Bà Rịa - Vũng Tàu",
    "PHƯỜNG TÂN THÀNH": "Bà Rịa - Vũng Tàu",
    # ── KHU VỰC IV — 100% Bà Rịa-Vũng Tàu ──
    "XÃ NGÃI GIAO": "Bà Rịa - Vũng Tàu",
    "XÃ KIM LONG": "Bà Rịa - Vũng Tàu",
    "XÃ CHÂU ĐỨC": "Bà Rịa - Vũng Tàu",
    "XÃ XUÂN SƠN": "Bà Rịa - Vũng Tàu",
    "XÃ NGHĨA THÀNH": "Bà Rịa - Vũng Tàu",
    "XÃ BÌNH GIÃ": "Bà Rịa - Vũng Tàu",
    "XÃ ĐẤT ĐỎ": "Bà Rịa - Vũng Tàu",
    "XÃ LONG ĐIỀN": "Bà Rịa - Vũng Tàu",
    "XÃ PHƯỚC HẢI": "Bà Rịa - Vũng Tàu",
    "XÃ LONG HẢI": "Bà Rịa - Vũng Tàu",
    "XÃ HỒ TRÀM": "Bà Rịa - Vũng Tàu",
    "XÃ XUYÊN MỘC": "Bà Rịa - Vũng Tàu",
    "XÃ HÒA HIỆP": "Bà Rịa - Vũng Tàu",
    "XÃ HÒA HỘI": "Bà Rịa - Vũng Tàu",
    "XÃ BÌNH CHÂU": "Bà Rịa - Vũng Tàu",
    "XÃ BÀU LÂM": "Bà Rịa - Vũng Tàu",
    "XÃ LONG SƠN": "Bà Rịa - Vũng Tàu",
    "XÃ CHÂU PHA": "Bà Rịa - Vũng Tàu",
}

# ── Models ────────────────────────────────────────────────────────────


class WardRegion(BaseModel):
    province: str = Field(description="Tỉnh/thành phố: TP Hồ Chí Minh, Bình Dương, Bà Rịa - Vũng Tàu")
    region: str | None = Field(default=None, description="KHU VỰC I, II, III, IV (có thể null nếu CSV thiếu)")
    district: str | None = Field(default=None, description="Quận/huyện (cần map riêng, hiện chưa có)")
    ward: str = Field(description="Tên phường/xã (vd: PHƯỜNG SÀI GÒN, XÃ BÌNH CHÁNH)")


class StreetInfo(BaseModel):
    street_name: str = Field(description="Tên đường (vd: ĐỒNG KHỞI, BÌNH CHUẨN 29)")
    segment_from: str | None = Field(default=None, description="Đầu đoạn đường (vd: LÊ DUẪN)")
    segment_to: str | None = Field(default=None, description="Cuối đoạn đường (vd: NGUYỄN ĐÌNH CHIỂU)")
    is_entire_street: bool = Field(default=False, description="True nếu là TRỌN ĐƯỜNG")
    parcel_number: str | None = Field(default=None, description="Số thửa đất (nếu có, vd: 74)")
    map_sheet_number: str | None = Field(default=None, description="Số tờ bản đồ (nếu có, vd: 213)")


class PriceInfo(BaseModel):
    residential: int | None = Field(default=None, description="Giá đất ở (1.000 đồng/m²; null nếu KCN Cao)")
    commercial_service: int = Field(description="Giá đất thương mại dịch vụ (1.000 đồng/m²)")
    non_agricultural_business: int = Field(description="Giá đất SXKD phi nông nghiệp (1.000 đồng/m²)")


class Metadata(BaseModel):
    resolution_number: str = Field(description="Số nghị quyết (vd: 87/2025/NQ-HĐND)")
    effective_date: date = Field(description="Ngày hiệu lực (vd: 2025-12-26)")
    unit: str = Field(default="1.000 đồng/m²", description="Đơn vị tính")


class LandPriceRecord(BaseModel):
    id: str = Field(description="ID duy nhất (vd: hcm_kv1_001)")
    ward_region: WardRegion = Field(description="Thông tin hành chính (tỉnh, khu vực, phường)")
    street_info: StreetInfo = Field(description="Thông tin đường/thửa đất")
    price_info: PriceInfo = Field(description="Giá đất theo 3 loại")
    metadata: Metadata = Field(description="Thông tin văn bản pháp lý")
    text_for_embedding: str = Field(description="Text đã ghép để tạo vector search (Qdrant)")


class IngestLandPriceResponse(BaseModel):
    status: str = Field(description="success hoặc error")
    filename: str = Field(description="Tên file đã upload")
    total_parsed: int = Field(description="Tổng số dòng parse được từ CSV")
    total_skipped: int = Field(description="Số dòng bị bỏ qua")
    total_inserted: int = Field(description="Số record đã insert vào MongoDB")
