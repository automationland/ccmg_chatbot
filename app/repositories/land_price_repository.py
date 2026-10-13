import re
from typing import Any, Dict, List, Optional

from pymongo import MongoClient
from pymongo.collection import Collection

from app.core.logger import logger
from app.schemas.land_price import LandPriceRecord


class LandPriceRepository:

    def __init__(self, mongo_url: str, database_name: str, collection_name: str, timeout_ms: int = 5000):
        self.client = MongoClient(mongo_url, serverSelectionTimeoutMS=timeout_ms)
        self.collection: Collection = self.client[database_name][collection_name]

        self._ensure_indexes()

        logger.info(f"LandPriceRepository connected to {database_name}/{collection_name}")

    def close(self):
        self.client.close()
        logger.info("LandPriceRepository connection closed")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def _ensure_indexes(self):
        self.collection.create_index("ward_region.province")
        self.collection.create_index("ward_region.ward")
        self.collection.create_index("ward_region.region")

    def bulk_insert(self, records: List[LandPriceRecord]) -> int:
        docs: List[Dict[str, Any]] = []
        for r in records:
            doc = r.model_dump(mode="json")
            doc["_id"] = doc.pop("id")
            docs.append(doc)
        result = self.collection.insert_many(docs, ordered=False)
        logger.info(f"Inserted {len(result.inserted_ids)} land price records")
        return len(result.inserted_ids)

    def count(self) -> int:
        return self.collection.estimated_document_count()

    def count_by_province(self) -> Dict[str, int]:
        pipeline = [
            {"$group": {"_id": "$ward_region.province", "count": {"$sum": 1}}},
        ]
        result: Dict[str, int] = {}
        for doc in self.collection.aggregate(pipeline):
            result[doc["_id"]] = doc["count"]
        return result

    def find_by_province(self, province: str, skip: int = 0, limit: int = 50) -> List[LandPriceRecord]:
        cursor = self.collection.find({"ward_region.province": province}).skip(skip).limit(limit)
        return [self._to_record(doc) for doc in cursor]

    def find_by_ward(self, ward: str, skip: int = 0, limit: int = 50) -> List[LandPriceRecord]:
        cursor = self.collection.find({"ward_region.ward": ward}).skip(skip).limit(limit)
        return [self._to_record(doc) for doc in cursor]

    def get(self, record_id: str) -> Optional[LandPriceRecord]:
        doc = self.collection.find_one({"_id": record_id})
        return self._to_record(doc) if doc else None

    def delete_all(self) -> int:
        result = self.collection.delete_many({})
        logger.info(f"Deleted {result.deleted_count} land price records")
        return result.deleted_count

    def search(
        self,
        province: Optional[str] = None,
        ward: Optional[str] = None,
        street_name: Optional[str] = None,
        segment_from: Optional[str] = None,
        segment_to: Optional[str] = None,
        skip: int = 0,
        limit: int = 50,
    ) -> List[LandPriceRecord]:
        filters: Dict[str, Any] = {}
        if province:
            filters["ward_region.province"] = province
        if ward:
            filters["ward_region.ward"] = {"$regex": re.escape(ward), "$options": "i"}
        if street_name:
            filters["street_info.street_name"] = {"$regex": re.escape(street_name), "$options": "i"}
        if segment_from:
            filters["street_info.segment_from"] = {"$regex": re.escape(segment_from), "$options": "i"}
        if segment_to:
            filters["street_info.segment_to"] = {"$regex": re.escape(segment_to), "$options": "i"}
        cursor = self.collection.find(filters).skip(skip).limit(limit)
        return [self._to_record(doc) for doc in cursor]

    def distinct_provinces(self) -> List[str]:
        return sorted(self.collection.distinct("ward_region.province"))

    def distinct_wards(self, province: Optional[str] = None) -> List[str]:
        q = {"ward_region.province": province} if province else {}
        return sorted(self.collection.distinct("ward_region.ward", q))

    def distinct_streets(self, province: Optional[str] = None, ward: Optional[str] = None) -> List[str]:
        q: Dict[str, Any] = {}
        if province:
            q["ward_region.province"] = province
        if ward:
            q["ward_region.ward"] = ward
        return sorted(self.collection.distinct("street_info.street_name", q))

    def distinct_segments(self, province: Optional[str] = None, ward: Optional[str] = None,
                          street_name: Optional[str] = None) -> List[str]:
        q: Dict[str, Any] = {}
        if province:
            q["ward_region.province"] = province
        if ward:
            q["ward_region.ward"] = ward
        if street_name:
            q["street_info.street_name"] = street_name
        pipeline = [
            {"$match": q},
            {"$project": {
                "segment": {"$cond": [
                    {"$eq": ["$street_info.is_entire_street", True]},
                    "TRỌN ĐƯỜNG",
                    {"$cond": [
                        {"$and": [
                            {"$ne": ["$street_info.segment_from", None]},
                            {"$ne": ["$street_info.segment_to", None]},
                        ]},
                        {"$concat": ["$street_info.segment_from", " - ", "$street_info.segment_to"]},
                        {"$ifNull": ["$street_info.segment_from", "$street_info.segment_to", ""]},
                    ]}
                ]}
            }},
            {"$group": {"_id": "$segment"}},
        ]
        results = self.collection.aggregate(pipeline)
        segments = [r["_id"] for r in results if r["_id"]]
        return sorted(segments)

    def _to_record(self, doc: Dict[str, Any]) -> LandPriceRecord:
        doc["id"] = doc.pop("_id")
        return LandPriceRecord.model_validate(doc)
