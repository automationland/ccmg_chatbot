from typing import Any, Dict, List, Optional

from app.config.settings import get_settings
from app.core.logger import logger
from app.repositories.land_price_repository import LandPriceRepository
from app.schemas.land_price import LandPriceRecord


LAND_TYPE_MAP = {
    "Đất ở": "residential",
    "Thương mại Dịch vụ": "commercial_service",
    "Sản xuất Kinh doanh": "non_agricultural_business",
}


class LandPriceService:

    def __init__(self):
        s = get_settings()
        self.repo = LandPriceRepository(
            mongo_url=s.mongodb_url,
            database_name=s.mongodb_database,
            collection_name=s.mongodb_land_price_collection,
            timeout_ms=s.mongodb_timeout_ms,
        )
        logger.info("LandPriceService initialized")

    def close(self):
        self.repo.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    @staticmethod
    def parse_segment(raw: str) -> tuple[Optional[str], Optional[str]]:
        raw = raw.strip()
        if not raw or raw == "TRỌN ĐƯỜNG":
            return None, None
        if " - " in raw:
            parts = raw.split(" - ", 1)
            return parts[0].strip(), parts[1].strip()
        return raw.strip(), None

    @staticmethod
    def format_segment(rec: LandPriceRecord) -> str:
        si = rec.street_info
        if si.is_entire_street:
            return "TRỌN ĐƯỜNG"
        if si.segment_from and si.segment_to:
            return f"{si.segment_from} - {si.segment_to}"
        return si.segment_from or si.segment_to or ""

    def lookup(
        self,
        province: Optional[str] = None,
        ward: Optional[str] = None,
        street_name: Optional[str] = None,
        segment_from: Optional[str] = None,
        segment_to: Optional[str] = None,
        limit: int = 20,
    ) -> List[LandPriceRecord]:
        return self.repo.search(
            province=province,
            ward=ward,
            street_name=street_name,
            segment_from=segment_from,
            segment_to=segment_to,
            limit=limit,
        )

    def get_price(
        self,
        record: LandPriceRecord,
        land_type: str,
    ) -> Optional[int]:
        key = LAND_TYPE_MAP.get(land_type)
        if not key:
            raise ValueError(f"Invalid land type: {land_type}. Must be one of {list(LAND_TYPE_MAP.keys())}")
        return getattr(record.price_info, key, None)

    def lookup_price(
        self,
        land_type: str,
        province: Optional[str] = None,
        ward: Optional[str] = None,
        street_name: Optional[str] = None,
        segment_raw: Optional[str] = None,
        limit: int = 20,
    ) -> List[Dict[str, Any]]:
        seg_from, seg_to = self.parse_segment(segment_raw) if segment_raw else (None, None)
        records = self.lookup(
            province=province,
            ward=ward,
            street_name=street_name,
            segment_from=seg_from,
            segment_to=seg_to,
            limit=limit,
        )
        results = []
        for rec in records:
            price = self.get_price(rec, land_type)
            results.append({
                "record": rec,
                "price": price,
                "price_display": f"{price:,}" if price is not None else "—",
                "land_type": land_type,
                "segment_display": self.format_segment(rec),
            })
        return results

    # ── Distinct helpers ──

    def distinct_provinces(self) -> List[str]:
        return self.repo.distinct_provinces()

    def distinct_wards(self, province: Optional[str] = None) -> List[str]:
        return self.repo.distinct_wards(province=province)

    def distinct_streets(self, province: Optional[str] = None, ward: Optional[str] = None) -> List[str]:
        return self.repo.distinct_streets(province=province, ward=ward)

    def distinct_segments(
        self,
        province: Optional[str] = None,
        ward: Optional[str] = None,
        street_name: Optional[str] = None,
    ) -> List[str]:
        return self.repo.distinct_segments(
            province=province, ward=ward, street_name=street_name,
        )

    def stats(self) -> Dict[str, Any]:
        return {
            "total_records": self.repo.count(),
            "by_province": self.repo.count_by_province(),
        }
