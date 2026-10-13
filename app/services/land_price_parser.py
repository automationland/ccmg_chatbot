"""Parse CSV land-price table into structured LandPriceRecord objects."""
from datetime import date
from pathlib import Path
import csv
import re

from app.schemas.land_price import (
    WARD_PROVINCE_MAP,
    LandPriceRecord,
    WardRegion,
    StreetInfo,
    PriceInfo,
    Metadata,
)


RESOLUTION_NUMBER = "87/2025/NQ-HĐND"
EFFECTIVE_DATE = date(2025, 12, 26)

_PARCEL_RE = re.compile(
    r"THỬA ĐẤT SỐ\s+([\d]+)"
    r"(?:\s*[,;]?\s*TỜ\s*(?:BẢN ĐỒ\s*)?(?:SỐ\s+)?([\d]+))?"
)

_SEGMENT_SPLIT_RE = re.compile(r"\s*[-–—]\s*")


def _parse_price(raw: str) -> int | None:
    raw = raw.strip()
    if not raw:
        return None
    cleaned = raw.replace(".", "").replace(",", "").strip()
    if not cleaned.isdigit():
        return None
    return int(cleaned)


def _parse_segment(raw: str) -> tuple[str | None, str | None, bool]:
    raw = raw.strip()
    if not raw:
        return None, None, False
    if "TRỌN ĐƯỜNG" in raw:
        return None, None, True
    parts = _SEGMENT_SPLIT_RE.split(raw, maxsplit=1)
    fr = parts[0].strip() if parts[0].strip() else None
    to = parts[1].strip() if len(parts) > 1 and parts[1].strip() else None
    return fr, to, False


def _extract_parcel(text: str) -> tuple[str | None, str | None]:
    match = _PARCEL_RE.search(text)
    if not match:
        return None, None
    parcel = match.group(1).strip()
    sheet = match.group(2).strip() if match.group(2) else None
    return parcel, sheet


def _build_text_for_embedding(
    street_name: str,
    ward: str,
    region: str | None,
    province: str,
) -> str:
    parts = [street_name, ward]
    if region:
        parts.append(region)
    parts.append(province)
    return " ".join(parts)


def parse_csv(file_path: str | Path) -> list[LandPriceRecord]:

    records: list[LandPriceRecord] = []
    last_region: str | None = None
    last_ward: str = ""

    with open(file_path, encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)

        for row_idx, row in enumerate(reader, start=2):
            region_raw = row.get("\ufeffKhu_Vực_Tương_Ứng", "") or row.get("Khu_Vực_Tương_Ứng", "")
            ward = row.get("Tên_Phường_Xã", "").strip()
            stt = row.get("STT", "").strip()
            street_name = row.get("Tên_đường", "").strip()
            segment_raw = row.get("Đoạn_đường", "").strip()
            price_res = row.get("Giá_đất_ở", "").strip()
            price_tm = row.get("Giá_đất_TM_DV", "").strip()
            price_sx = row.get("Giá_đất_SXKD", "").strip()

            if not region_raw.strip():
                region = last_region
            else:
                region = region_raw.strip()

            if ward:
                last_ward = ward
            else:
                ward = last_ward

            last_region = region

            province = WARD_PROVINCE_MAP.get(ward)
            if not province:
                continue

            segment_from, segment_to, is_entire = _parse_segment(segment_raw)

            parcel_number, map_sheet_number = _extract_parcel(
                f"{street_name} {segment_raw}"
            )

            rec_id = f"lp_{row_idx}"

            p_res = _parse_price(price_res)
            p_tm = _parse_price(price_tm)
            p_sx = _parse_price(price_sx)
            if p_res is None and p_tm is None and p_sx is None:
                continue

            record = LandPriceRecord(
                id=rec_id,
                ward_region=WardRegion(
                    province=province,
                    region=region if region else None,
                    ward=ward,
                ),
                street_info=StreetInfo(
                    street_name=street_name,
                    segment_from=segment_from,
                    segment_to=segment_to,
                    is_entire_street=is_entire,
                    parcel_number=parcel_number,
                    map_sheet_number=map_sheet_number,
                ),
                price_info=PriceInfo(
                    residential=p_res,
                    commercial_service=p_tm or 0,
                    non_agricultural_business=p_sx or 0,
                ),
                metadata=Metadata(
                    resolution_number=RESOLUTION_NUMBER,
                    effective_date=EFFECTIVE_DATE,
                ),
                text_for_embedding=_build_text_for_embedding(
                    street_name, ward, region, province
                ),
            )

            records.append(record)

    return records
