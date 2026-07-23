import logging
import re
import unicodedata
from typing import Any

from app.agents.state import CCMGState
from app.agents.tools.financial_tools import calculate_bank_interest
from app.agents.tools.material_tools import estimate_materials

logger = logging.getLogger(__name__)


def _fold(text: str) -> str:
    normalized = unicodedata.normalize("NFD", text or "")
    without_marks = "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")
    return without_marks.replace("đ", "d").replace("Đ", "D").lower()


def _parse_float(value: str) -> float:
    return float(value.replace(",", "."))


def _parse_money(query: str, folded: str) -> float:
    patterns = [
        (r"(\d+(?:[\.,]\d+)?)\s*(?:ty|ti)\b", 1_000_000_000),
        (r"(\d+(?:[\.,]\d+)?)\s*(?:trieu|tr)\b", 1_000_000),
        (r"(\d+(?:[\.,]\d+)?)\s*(?:nghin|k)\b", 1_000),
        (r"(\d[\d\.,]{5,})\s*(?:vnd|dong|vnđ|d)?\b", 1),
    ]
    for pattern, multiplier in patterns:
        match = re.search(pattern, folded)
        if match:
            raw = match.group(1)
            if multiplier == 1:
                raw = raw.replace(".", "").replace(",", "")
                return float(raw)
            return _parse_float(raw) * multiplier
    return 1_000_000_000.0


def _parse_duration_months(folded: str) -> int:
    year_match = re.search(r"(\d+)\s*(?:nam|year|years)\b", folded)
    if year_match:
        return max(int(year_match.group(1)) * 12, 1)

    month_match = re.search(r"(\d+)\s*(?:thang|month|months)\b", folded)
    if month_match:
        return max(int(month_match.group(1)), 1)

    return 12


def _parse_interest_rate(folded: str) -> float:
    match = re.search(r"(\d+(?:[\.,]\d+)?)\s*%", folded)
    if match:
        return _parse_float(match.group(1))
    return 8.5


def _parse_bank_name(folded: str) -> str:
    known_banks = [
        "standardchartered", "vietcombank", "techcombank", "vietinbank",
        "sacombank", "agribank", "eximbank", "seabank", "lienviet",
        "mbbank", "hdbank", "vpbank", "tpbank", "bidv", "acb", "vib",
        "ocb", "shb", "msb", "lpbank", "shinhan", "hsbc", "uob", "woori",
    ]
    compact = folded.replace(" ", "")
    for bank in known_banks:
        if bank in compact:
            return bank

    if re.search(r"(?:^|[^a-z])mb(?:[^a-z]|$)", folded):
        return "mbbank"
    return ""


def _parse_dimensions(folded: str) -> tuple[float, float, float]:
    dimension_match = re.search(
        r"(\d+(?:[\.,]\d+)?)\s*m?\s*[x×]\s*"
        r"(\d+(?:[\.,]\d+)?)\s*m?"
        r"(?:\s*[x×]\s*(\d+(?:[\.,]\d+)?)\s*m?)?",
        folded,
    )
    if dimension_match:
        width = _parse_float(dimension_match.group(1))
        length = _parse_float(dimension_match.group(2))
        height = _parse_float(dimension_match.group(3)) if dimension_match.group(3) else 3.0
        return width, length, height

    width = _extract_dimension_by_label(folded, ("rong", "ngang", "width")) or 4.0
    length = _extract_dimension_by_label(folded, ("dai", "length")) or 5.0
    height = _extract_dimension_by_label(folded, ("cao", "height")) or 3.0
    return width, length, height


def _extract_dimension_by_label(folded: str, labels: tuple[str, ...]) -> float | None:
    for label in labels:
        patterns = [
            rf"{label}\s*(\d+(?:[\.,]\d+)?)\s*m?\b",
            rf"(\d+(?:[\.,]\d+)?)\s*m?\s*{label}\b",
        ]
        for pattern in patterns:
            match = re.search(pattern, folded)
            if match:
                return _parse_float(match.group(1))
    return None


def _parse_tile_size(folded: str) -> tuple[float, float]:
    """Trả về (tile_width_cm, tile_length_cm). Mặc định 40x40."""
    m = re.search(r"gach\s*(\d{2,3})\s*[x×]\s*(\d{2,3})", folded)
    if m:
        return float(m.group(1)), float(m.group(2))
    return 40.0, 40.0


def _parse_door_area(folded: str) -> float:
    m = re.search(r"(?:cua|door)\s*(\d+(?:[\.,]\d+)?)\s*m2?", folded)
    if m:
        return _parse_float(m.group(1))
    return 4.0


def _parse_window_area(folded: str) -> float:
    m = re.search(r"(?:cua\s*so|window)\s*(\d+(?:[\.,]\d+)?)\s*m2?", folded)
    if m:
        return _parse_float(m.group(1))
    return 2.0


def _call_tool(tool: Any, payload: dict[str, Any]) -> str:
    result = tool.invoke(payload)
    return str(result)


def execute_calculation_tool(state: CCMGState) -> dict:
    """Execute deterministic calculation tools for finance/material queries."""
    query = state.get("query", "")
    folded = _fold(query)
    tool_name = (state.get("search_params") or {}).get("tool", "")

    if tool_name == "estimate_materials":
        width, length, height = _parse_dimensions(folded)
        tile_w, tile_l = _parse_tile_size(folded)
        door_area   = _parse_door_area(folded)
        window_area = _parse_window_area(folded)
        payload = {
            "width": width,
            "length": length,
            "height": height,
            "tile_width_cm": tile_w,
            "tile_length_cm": tile_l,
            "door_area_m2": door_area,
            "window_area_m2": window_area,
        }
        logger.info(f"[calculation_tool] execute estimate_materials payload={payload}")
        return {"generation": _call_tool(estimate_materials, payload)}

    payload = {
        "loan_amount": _parse_money(query, folded),
        "duration_months": _parse_duration_months(folded),
        "interest_rate_annual": _parse_interest_rate(folded),
        "bank_name": _parse_bank_name(folded),
        "interest_calc_method": (
            "initial_balance"
            if "du no ban dau" in folded or "lai chia deu" in folded
            else "remaining_balance"
        ),
        "principal_payment_freq": "quarterly" if "hang quy" in folded or "theo quy" in folded else "monthly",
    }
    logger.info(f"[calculation_tool] execute calculate_bank_interest payload={payload}")
    return {"generation": _call_tool(calculate_bank_interest, payload)}
