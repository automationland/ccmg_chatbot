import re
from typing import Any, Dict, List, Optional
from datetime import datetime, timezone

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import MongoClient
from pymongo.collection import Collection

from app.core.logger import logger
from app.schemas.qa import QARecord

VALID_STATUSES = frozenset({"pending", "approved", "rejected"})


class QAMongoRepository:
    """Repository for managing curated QA pairs in MongoDB."""

    def __init__(self, mongo_url: str, database_name: str, collection_name: str, timeout_ms: int = 5000):
        self.client = MongoClient(mongo_url, serverSelectionTimeoutMS=timeout_ms)
        self.collection: Collection = self.client[database_name][collection_name]

        self._ensure_indexes()

        logger.info(f"QAMongoRepository connected to {database_name}/{collection_name}")

    def close(self):
        self.client.close()
        logger.info("QAMongoRepository connection closed")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def _ensure_indexes(self):
        self.collection.create_index([("review_status", 1)])
        self.collection.create_index([("synced_to_qdrant", 1)])
        self.collection.create_index([("metadata.created_at", -1)])

    def _to_oid(self, qa_id: str) -> Optional[ObjectId]:
        try:
            return ObjectId(qa_id)
        except (InvalidId, TypeError):
            logger.warning(f"Invalid qa_id format: {qa_id!r}")
            return None

    def insert_qa(self, qa_record: QARecord) -> str:
        """Insert a new QA record. Returns the generated ObjectId as string."""
        doc = qa_record.model_dump(by_alias=False, exclude_none=False)
        if "_id" in doc:
            del doc["_id"]

        result = self.collection.insert_one(doc)
        qa_id_str = str(result.inserted_id)
        logger.info(f"Inserted new QA record: {qa_id_str}")
        return qa_id_str

    def get_qa(self, qa_id: str) -> Optional[QARecord]:
        """Fetch a single QA record by ID."""
        oid = self._to_oid(qa_id)
        if not oid:
            return None
        doc = self.collection.find_one({"_id": oid})
        if not doc:
            return None
        return QARecord.model_validate(doc)

    def list_qas(self, status: Optional[str] = None, skip: int = 0, limit: int = 50, projection: Optional[Dict[str, Any]] = None) -> List[QARecord]:
        """List QA records, optionally filtering by review_status.

        Args:
            status: Filter by review_status ("pending", "approved", "rejected").
            skip: Number of records to skip.
            limit: Max records to return.
            projection: MongoDB projection dict (e.g. {"data.question": 1, "review_status": 1}).
        """
        query = {}
        if status:
            if status not in VALID_STATUSES:
                raise ValueError(f"Invalid status: {status}. Must be one of {VALID_STATUSES}")
            query["review_status"] = status

        cursor = self.collection.find(query, projection=projection).sort("metadata.created_at", -1).skip(skip).limit(limit)
        return [QARecord.model_validate(doc) for doc in cursor]

    def replace_record(self, qa_id: str, qa_record: QARecord) -> bool:
        """Replace the entire QA record document in MongoDB.

        Args:
            qa_id: MongoDB ObjectId string (kept unchanged).
            qa_record: New QARecord to replace the existing document.

        Returns:
            True if a document was replaced.
        """
        oid = self._to_oid(qa_id)
        if not oid:
            return False

        doc = qa_record.model_dump(by_alias=True, exclude_none=False)
        doc.pop("_id", None)
        doc["metadata.updated_at"] = datetime.now(timezone.utc).isoformat()

        result = self.collection.replace_one(
            {"_id": oid},
            doc,
        )
        return result.modified_count > 0

    def update_qa(self, qa_id: str, updates: Dict[str, Any]) -> bool:
        """Update arbitrary fields of a QA record.

        Args:
            qa_id: MongoDB ObjectId string.
            updates: Dict of fields to update, e.g. {"data.question": "new text"}.

        Returns:
            True if a document was modified.
        """
        oid = self._to_oid(qa_id)
        if not oid:
            return False

        now_str = datetime.now(timezone.utc).isoformat()
        updates["metadata.updated_at"] = now_str
        result = self.collection.update_one(
            {"_id": oid},
            {"$set": updates},
        )
        return result.modified_count > 0

    def delete_qa(self, qa_id: str) -> bool:
        """Delete a QA record by ID."""
        oid = self._to_oid(qa_id)
        if not oid:
            return False
        result = self.collection.delete_one({"_id": oid})
        return result.deleted_count > 0

    def find_by_question(self, question: str, exact: bool = False, limit: int = 10) -> List[QARecord]:
        """Find QA records by question text.

        Args:
            question: Search text.
            exact: If True, exact match. Otherwise regex search (case-insensitive).
            limit: Max records to return.
        """
        if exact:
            query = {"data.question": question}
        else:
            escaped = re.escape(question)
            query = {"data.question": {"$regex": escaped, "$options": "i"}}

        cursor = self.collection.find(query).sort("metadata.created_at", -1).limit(limit)
        return [QARecord.model_validate(doc) for doc in cursor]

    def count_by_status(self) -> Dict[str, int]:
        """Count QA records grouped by review_status.

        Returns: {"pending": N, "approved": N, "rejected": N}
        """
        pipeline = [
            {"$group": {"_id": "$review_status", "count": {"$sum": 1}}},
        ]
        result = {s: 0 for s in VALID_STATUSES}
        for doc in self.collection.aggregate(pipeline):
            status = doc.get("_id")
            if status in result:
                result[status] = doc["count"]
        return result

    def update_status(self, qa_id: str, new_status: str) -> bool:
        """Update the review_status of a QA record."""
        if new_status not in VALID_STATUSES:
            raise ValueError(f"Invalid status: {new_status}. Must be one of {sorted(VALID_STATUSES)}")

        oid = self._to_oid(qa_id)
        if not oid:
            return False

        now_str = datetime.now(timezone.utc).isoformat()
        result = self.collection.update_one(
            {"_id": oid},
            {"$set": {"review_status": new_status, "metadata.updated_at": now_str}}
        )
        return result.modified_count > 0

    def mark_as_synced(self, qa_id: str) -> bool:
        """Mark a QA record as successfully synced to Qdrant."""
        oid = self._to_oid(qa_id)
        if not oid:
            return False

        now_str = datetime.now(timezone.utc).isoformat()
        result = self.collection.update_one(
            {"_id": oid},
            {
                "$set": {
                    "synced_to_qdrant": True,
                    "qdrant_id": str(oid),
                    "metadata.updated_at": now_str
                }
            }
        )
        return result.modified_count > 0
