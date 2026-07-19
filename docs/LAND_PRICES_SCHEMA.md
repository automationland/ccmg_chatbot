# LandPriceRecord Schema & Dataset

## Overview

Bảng giá đất theo Nghị quyết 87/2025/NQ-HĐND (hiệu lực 2025-12-26) của 3 tỉnh:
TP Hồ Chí Minh, Bình Dương, Bà Rịa - Vũng Tàu. Gồm 10.439 bản ghi được parse từ
CSV 10.736 dòng (bỏ qua 297 dòng không parse được giá).

### Phân bố theo tỉnh

| Tỉnh | Số lượng |
|------|----------|
| TP Hồ Chí Minh | 8.513 |
| Bình Dương | 1.213 |
| Bà Rịa - Vũng Tàu | 713 |

## Schema — `LandPriceRecord`

```python
class LandPriceRecord(BaseModel):
    id: str
    ward_region: WardRegion
    street_info: StreetInfo
    price_info: PriceInfo
    metadata: Metadata
    text_for_embedding: str
```

### `id`

ID duy nhất theo format `lp_{row_index}` (vd: `lp_2`). Dùng làm `_id` trong MongoDB.

### `WardRegion` — Thông tin hành chính

```python
class WardRegion(BaseModel):
    province: str       # TP Hồ Chí Minh | Bình Dương | Bà Rịa - Vũng Tàu
    region: str | None  # KHU VỰC I / II / III / IV (fill-forward từ CSV)
    district: str | None  # null (chưa map)
    ward: str             # PHƯỜNG SÀI GÒN, XÃ BÌNH CHÁNH, ...
```

**Lưu ý về KHU VỰC**: Số hiệu khu vực không unique giữa các tỉnh:
- KHU VỰC II: TP HCM + Bà Rịa - Vũng Tàu
- KHU VỰC III: TP HCM + Bình Dương + Bà Rịa - Vũng Tàu

Tỉnh được xác định qua `WARD_PROVINCE_MAP` (167 phường/xã → 3 tỉnh) thay vì dùng KHU VỰC.

### `StreetInfo` — Thông tin đường/thửa đất

```python
class StreetInfo(BaseModel):
    street_name: str         # Tên đường (vd: ĐỒNG KHỞI)
    segment_from: str | None # Đầu đoạn đường (vd: LÊ DUẪN)
    segment_to: str | None   # Cuối đoạn đường (vd: NGUYỄN ĐÌNH CHIỂU)
    is_entire_street: bool   # True nếu là TRỌN ĐƯỜNG
    parcel_number: str | None  # Số thửa đất (vd: 74)
    map_sheet_number: str | None  # Số tờ bản đồ (vd: 213)
```

Giải thích đoạn đường:
- `TRỌN ĐƯỜNG` → `is_entire_street = True`, `segment_from`/`segment_to` = None
- `LÊ DUẪN - NGUYỄN ĐÌNH CHIỂU` → `segment_from = "LÊ DUẪN"`, `segment_to = "NGUYỄN ĐÌNH CHIỂU"`
- Trống → cả 3 đều None/false

Thửa đất được trích xuất bằng regex từ cột Tên_đường + Đoạn_đường, pattern:
`THỬA ĐẤT SỐ (\d+)\s*[,;]?\s*TỜ\s*(BẢN ĐỒ\s*)?(SỐ\s+)?(\d+)`

### `PriceInfo` — Giá đất

```python
class PriceInfo(BaseModel):
    residential: int | None          # Giá đất ở (1.000 đồng/m²)
    commercial_service: int          # Giá đất thương mại dịch vụ
    non_agricultural_business: int   # Giá đất SXKD phi nông nghiệp
```

- Đơn vị: **1.000 đồng/m²** (giá trị trong CSV đã nhân 1.000)
- `residential` = None nếu là đất KCN Cao (không có giá đất ở)
- `commercial_service` và `non_agricultural_business` fallback về 0 nếu parse failed

### `Metadata` — Văn bản pháp lý

```python
class Metadata(BaseModel):
    resolution_number: str  # "87/2025/NQ-HĐND"
    effective_date: date    # 2025-12-26
    unit: str               # "1.000 đồng/m²"
```

### `text_for_embedding`

Text ghép từ các trường để tạo vector search trên Qdrant:

```
"{street_name} {ward} {region} {province}"
# vd: "ĐỒNG KHỞI PHƯỜNG SÀI GÒN KHU VỰC I TP Hồ Chí Minh"
```

## Nguồn dữ liệu

- File gốc: `data/land_price/Real_estate_prices_Final.csv` (10.736 rows × 8 columns)
- File PDF gốc: `data/land_price/Bang-gia-dat-TPHCM.pdf` (1.251 trang)
- Resolution: 87/2025/NQ-HĐND, effective 2025-12-26

## Xử lý khi parse

| Behaviour | Mô tả |
|-----------|-------|
| BOM | File có BOM → đọc với `utf-8-sig` |
| Fill-forward region | Nếu cột Khu_Vực trống, dùng giá trị từ dòng trước |
| Fill-forward ward | Nếu cột Tên_Phường_Xã trống, dùng giá trị từ dòng trước |
| Price parsing | Strip `.`, loại bỏ dòng không parse được cả 3 cột giá |
| Province lookup | Map ward → province qua `WARD_PROVINCE_MAP` (skip nếu không tìm thấy) |

## Lưu trữ

- **MongoDB**: Collection `land_prices`, dùng `id` làm `_id`, có index trên
  `ward_region.province`, `ward_region.ward`, `ward_region.region`
- **Qdrant**: *(chưa implement)*
