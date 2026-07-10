from typing import List, Optional
from datetime import datetime, timezone

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import MongoClient
from pymongo.collection import Collection

from app.core.logger import logger
from app.schemas.qa import QARecord


class QAMongoRepository:
    """Repository for managing curated QA pairs in MongoDB."""

    def __init__(self, mongo_url: str, database_name: str, collection_name: str, timeout_ms: int = 5000):
        self.client = MongoClient(mongo_url, serverSelectionTimeoutMS=timeout_ms)
        self.collection: Collection = self.client[database_name][collection_name]
        
        # Create indexes for fast lookup
        self.collection.create_index([("review_status", 1)])
        self.collection.create_index([("synced_to_qdrant", 1)])
        
        logger.info(f"QAMongoRepository connected to {database_name}/{collection_name}")

    def _to_oid(self, qa_id: str) -> Optional[ObjectId]:
        try:
            return ObjectId(qa_id)
        except (InvalidId, TypeError):
            logger.warning(f"Invalid qa_id format: {qa_id!r}")
            return None

    def insert_qa(self, qa_record: QARecord) -> str:
        """Insert a new QA record. Returns the generated ObjectId as string."""
        doc = qa_record.model_dump(by_alias=False, exclude_none=True)
        # Drop _id if it's there so Mongo can generate it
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

    def list_qas(self, status: Optional[str] = None, skip: int = 0, limit: int = 50) -> List[QARecord]:
        """List QA records, optionally filtering by review_status."""
        query = {}
        if status:
            query["review_status"] = status
            
        cursor = self.collection.find(query).sort("metadata.created_at", -1).skip(skip).limit(limit)
        return [QARecord.model_validate(doc) for doc in cursor]

    def update_status(self, qa_id: str, new_status: str) -> bool:
        """Update the review_status of a QA record."""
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
