import math
import unicodedata

from langchain_core.tools import tool
from pydantic import BaseModel, Field


def _fold(text: str) -> str:
    normalized = unicodedata.normalize("NFD", text or "")
    without_marks = "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")
    return without_marks.replace("đ", "d").replace("Đ", "D").lower()


# ---------------------------------------------------------------------------
# Định mức vật liệu (theo tiêu chuẩn xây dựng Việt Nam)
# ---------------------------------------------------------------------------
# Vữa xi măng mác 50 (trát trần/tường dày 1.5cm): tỉ lệ XM:Cát = 1:3.5
#   - xi măng  : 360 kg/m³ vữa
#   - cát      : 1.05 m³/m³ vữa
#   - nước     : 0.2 m³/m³ vữa
# Vữa xi măng mác 75 (láng sàn dày 2cm): tỉ lệ XM:Cát = 1:3
#   - xi măng  : 360 kg/m³ vữa
#   - cát      : 1.05 m³/m³ vữa
#   - nước     : 0.2 m³/m³ vữa
MORTAR_PLASTER_THICK_CM = 1.5      # độ dày trát trần/tường (cm)
MORTAR_FLOOR_THICK_CM   = 2.0      # độ dày láng sàn (cm)
MORTAR_CEMENT_KG_PER_M3 = 360.0   # kg xi măng / m³ vữa
MORTAR_SAND_M3_PER_M3   = 1.05    # m³ cát / m³ vữa
MORTAR_WATER_M3_PER_M3  = 0.20    # m³ nước / m³ vữa
CEMENT_BAG_KG            = 50.0    # kg/bao xi măng PC30

# Sơn bả matit: 0.4 kg/m² mỗi lượt (3 lượt)
PASTE_KG_PER_M2_PER_COAT = 0.4
PASTE_COATS               = 3
# Sơn nước: 0.156 kg/m² mỗi lượt (3 lượt)
PAINT_KG_PER_M2_PER_COAT  = 0.156
PAINT_COATS                = 3


class MaterialEstimatorInput(BaseModel):
    width: float  = Field(default=10.0, description="Chiều rộng của căn phòng (m)")
    length: float = Field(default=10.0, description="Chiều dài của căn phòng (m)")
    height: float = Field(default=4.0,  description="Chiều cao của căn phòng (m)")
    tile_width_cm: float  = Field(default=40.0, description="Chiều rộng 1 viên gạch lát sàn (cm), mặc định 40cm")
    tile_length_cm: float = Field(default=40.0, description="Chiều dài 1 viên gạch lát sàn (cm), mặc định 40cm")
    door_area_m2: float  = Field(default=4.0, description="Tổng diện tích cửa (m²) trừ khỏi tường + trần")
    window_area_m2: float = Field(default=2.0, description="Tổng diện tích cửa sổ (m²) trừ khỏi tường")


def _mortar_breakdown(volume_m3: float) -> dict:
    """Quy đổi m³ vữa → xi măng (kg, bao) + cát (m³) + nước (m³)."""
    cement_kg   = volume_m3 * MORTAR_CEMENT_KG_PER_M3
    cement_bags = cement_kg / CEMENT_BAG_KG
    sand_m3     = volume_m3 * MORTAR_SAND_M3_PER_M3
    water_m3    = volume_m3 * MORTAR_WATER_M3_PER_M3
    return {
        "cement_kg":   cement_kg,
        "cement_bags": cement_bags,
        "sand_m3":     sand_m3,
        "water_m3":    water_m3,
    }


@tool("estimate_materials", args_schema=MaterialEstimatorInput)
def estimate_materials(
    width: float,
    length: float,
    height: float,
    tile_width_cm: float,
    tile_length_cm: float,
    door_area_m2: float,
    window_area_m2: float,
) -> str:
    """Sử dụng công cụ này để lập báo cáo định mức vật tư (vữa xi măng, gạch, sơn) cho một căn phòng theo tiêu chuẩn xây dựng Việt Nam."""

    # ── Diện tích cơ bản ──────────────────────────────────────────────────
    floor_area   = width * length
    ceiling_area = floor_area
    wall_area    = 2 * height * (width + length)
    wall_net     = max(wall_area - door_area_m2 - window_area_m2, 0.0)
    ceiling_net  = max(ceiling_area - door_area_m2 * 0, ceiling_area)  # trần trừ ô mở nếu có

    # ── Thể tích vữa ─────────────────────────────────────────────────────
    # Trát trần (dày 1.5 cm)
    v_ceiling = ceiling_net * (MORTAR_PLASTER_THICK_CM / 100)
    # Láng sàn (dày 2 cm)
    v_floor   = floor_area * (MORTAR_FLOOR_THICK_CM / 100)
    # Trát tường (dày 1.5 cm)
    v_wall    = wall_net * (MORTAR_PLASTER_THICK_CM / 100)

    ceiling_mat = _mortar_breakdown(v_ceiling)
    floor_mat   = _mortar_breakdown(v_floor)
    wall_mat    = _mortar_breakdown(v_wall)

    # ── Lát gạch sàn ─────────────────────────────────────────────────────
    tile_w_m = tile_width_cm / 100
    tile_l_m = tile_length_cm / 100
    tiles_w  = math.ceil(width  / tile_w_m)
    tiles_l  = math.ceil(length / tile_l_m)
    tiles_total = tiles_w * tiles_l

    # ── Sơn bả ────────────────────────────────────────────────────────────
    paste_kg = wall_net * PASTE_KG_PER_M2_PER_COAT * PASTE_COATS
    paint_kg = wall_net * PAINT_KG_PER_M2_PER_COAT * PAINT_COATS

    # ── Định dạng output ──────────────────────────────────────────────────
    def fmt_kg(v: float)  -> str: return f"{v:.2f}"
    def fmt_bag(v: float) -> str: return f"{v:.2f}"
    def fmt_m3(v: float)  -> str: return f"{v:.2f}"
    def fmt_m2(v: float)  -> str: return f"{v:.2f}"

    lines = []
    lines.append("=" * 60)
    lines.append("   ĐỊNH MỨC CẤP PHỐI VẬT LIỆU CHO CĂN PHÒNG")
    lines.append("=" * 60)
    lines.append(f"  - Chiều rộng phòng : {width} (m)")
    lines.append(f"  - Chiều dài phòng  : {length} (m)")
    lines.append(f"  - Chiều cao phòng  : {height} (m)")
    lines.append(f"  - Diện tích sàn    : {fmt_m2(floor_area)} m²")
    lines.append(f"  - Diện tích tường  : {fmt_m2(wall_net)} m² (đã trừ cửa/cửa sổ)")
    lines.append("")

    # Trát trần
    lines.append("─" * 60)
    lines.append("📌 ĐỊNH MỨC VỮA XI MĂNG TRÁT TRẦN")
    lines.append(f"  Vữa xi măng mác 50, dày {MORTAR_PLASTER_THICK_CM}cm")
    lines.append(f"  Trát trên diện tích {fmt_m2(ceiling_net)} m²")
    lines.append(f"  → Thể tích vữa cần: {fmt_m3(v_ceiling)} m³")
    lines.append("  Để trộn được khối lượng vữa này cần:")
    lines.append(f"    • {fmt_kg(ceiling_mat['cement_kg'])} kg xi măng"
                 f" (~{fmt_bag(ceiling_mat['cement_bags'])} bao PC30 loại {int(CEMENT_BAG_KG)}kg)")
    lines.append(f"    • {fmt_m3(ceiling_mat['sand_m3'])} m³ cát (modul độ lớn 1.5–2)")
    lines.append(f"    • {fmt_m3(ceiling_mat['water_m3'])} m³ nước sạch")
    lines.append("")

    # Láng sàn
    lines.append("─" * 60)
    lines.append("📌 ĐỊNH MỨC VỮA XI MĂNG LÁNG SÀN")
    lines.append(f"  Vữa xi măng mác 75, dày {MORTAR_FLOOR_THICK_CM}cm")
    lines.append(f"  Láng trên diện tích {fmt_m2(floor_area)} m²")
    lines.append(f"  → Thể tích vữa cần: {fmt_m3(v_floor)} m³")
    lines.append("  Để trộn được khối lượng vữa này cần:")
    lines.append(f"    • {fmt_kg(floor_mat['cement_kg'])} kg xi măng"
                 f" (~{fmt_bag(floor_mat['cement_bags'])} bao PC30 loại {int(CEMENT_BAG_KG)}kg)")
    lines.append(f"    • {fmt_m3(floor_mat['sand_m3'])} m³ cát (modul độ lớn 1.5–2)")
    lines.append(f"    • {fmt_m3(floor_mat['water_m3'])} m³ nước sạch")
    lines.append("")

    # Trát tường
    lines.append("─" * 60)
    lines.append("📌 ĐỊNH MỨC VỮA XI MĂNG TRÁT TƯỜNG")
    lines.append(f"  Vữa xi măng mác 50, dày {MORTAR_PLASTER_THICK_CM}cm")
    lines.append(f"  Trát trên diện tích {fmt_m2(wall_net)} m²")
    lines.append(f"  → Thể tích vữa cần: {fmt_m3(v_wall)} m³")
    lines.append("  Để trộn được khối lượng vữa này cần:")
    lines.append(f"    • {fmt_kg(wall_mat['cement_kg'])} kg xi măng"
                 f" (~{fmt_bag(wall_mat['cement_bags'])} bao PC30 loại {int(CEMENT_BAG_KG)}kg)")
    lines.append(f"    • {fmt_m3(wall_mat['sand_m3'])} m³ cát (modul độ lớn 1.5–2)")
    lines.append(f"    • {fmt_m3(wall_mat['water_m3'])} m³ nước sạch")
    lines.append("")

    # Lát gạch
    lines.append("─" * 60)
    lines.append("📌 ĐỊNH MỨC LÁT SÀN")
    lines.append(f"  Kích thước gạch: {int(tile_width_cm)}×{int(tile_length_cm)} cm")
    lines.append(f"  Diện tích sàn cần lát: {fmt_m2(floor_area)} m²")
    lines.append(f"  → Tổng số viên gạch cần: {tiles_total} viên (đã cộng hao hụt)")
    lines.append(f"    • Theo chiều rộng {width}m : {tiles_w} viên")
    lines.append(f"    • Theo chiều dài  {length}m : {tiles_l} viên")
    lines.append("")

    # Sơn bả
    lines.append("─" * 60)
    lines.append("📌 ĐỊNH MỨC SƠN BẢ")
    lines.append(f"  Diện tích tường cần sơn: {fmt_m2(wall_net)} m²")
    lines.append(f"  → Bột bả matit ({PASTE_COATS} lượt, {PASTE_KG_PER_M2_PER_COAT} kg/m²/lượt):")
    lines.append(f"    • {fmt_kg(paste_kg)} kg bột bả matit")
    lines.append(f"  → Sơn nước ({PAINT_COATS} lượt, {PAINT_KG_PER_M2_PER_COAT} kg/m²/lượt):")
    lines.append(f"    • {fmt_kg(paint_kg)} kg sơn nước")
    lines.append("=" * 60)

    return "\n".join(lines)
