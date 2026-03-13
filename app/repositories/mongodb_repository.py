"""
MongoDB Repository — low-level CRUD for chat sessions.
MongoDB auto-generates ObjectId on insert; exposed as str to the outside.
"""
from datetime import datetime, timezone
from typing import Dict, List, Optional

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import MongoClient

from app.core.logger import logger


class MongoDBRepository:

    def __init__(self, mongo_url: str, database_name: str, collection_name: str, timeout_ms: int = 5000):
        self.client = MongoClient(mongo_url, serverSelectionTimeoutMS=timeout_ms)
        self.client.admin.command("ping")
        self.collection = self.client[database_name][collection_name]
        self.collection.create_index([("updated_at", -1)])
        self.collection.create_index([("user_id", 1), ("updated_at", -1)])
        logger.info(f"MongoDB repository connected to {database_name}/{collection_name}")

    def _to_oid(self, session_id: str) -> Optional[ObjectId]:
        """Convert session_id string to ObjectId; return None if invalid."""
        try:
            return ObjectId(session_id)
        except (InvalidId, TypeError):
            logger.warning(f"Invalid session_id format: {session_id!r}")
            return None

    def create_session(self, title: str = "New Chat", user_id: Optional[str] = None) -> Dict:
        now = datetime.now(timezone.utc)
        doc: Dict = {"title": title, "messages": [], "created_at": now, "updated_at": now}
        if user_id:
            doc["user_id"] = user_id
        result = self.collection.insert_one(doc)
        doc["_id"] = result.inserted_id
        logger.info(f"Created session: {result.inserted_id} (user_id={user_id})")
        return self._fmt(doc)

    def get_session(self, session_id: str) -> Optional[Dict]:
        oid = self._to_oid(session_id)
        if not oid:
            return None
        return self._fmt(self.collection.find_one({"_id": oid}))

    def add_message(self, session_id: str, role: str, content: str, *, sources=None, metadata=None) -> None:
        oid = self._to_oid(session_id)
        if not oid:
            return
        message = {
            "role": role,
            "content": content,
            "sources": sources or [],
            "metadata": metadata or {},
            "timestamp": datetime.now(timezone.utc),
        }
        self.collection.update_one(
            {"_id": oid},
            {"$push": {"messages": message}, "$set": {"updated_at": datetime.now(timezone.utc)}},
        )

    def get_session_messages(self, session_id: str) -> List[Dict]:
        oid = self._to_oid(session_id)
        if not oid:
            return []
        doc = self.collection.find_one({"_id": oid}, {"messages": 1})
        return doc.get("messages", []) if doc else []

    def delete_session(self, session_id: str) -> None:
        oid = self._to_oid(session_id)
        if oid:
            self.collection.delete_one({"_id": oid})
            logger.info(f"Deleted session: {session_id}")

    def get_all_sessions(self, user_id: Optional[str] = None) -> List[Dict]:
        query: Dict = {}
        if user_id:
            query["user_id"] = user_id
        return [self._fmt(doc) for doc in self.collection.find(query).sort("updated_at", -1)]

    def _fmt(self, doc: Optional[Dict]) -> Optional[Dict]:
        if not doc:
            return None
        return {
            "id": str(doc["_id"]),
            "title": doc.get("title", "New Chat"),
            "user_id": doc.get("user_id"),
            "messages": doc.get("messages", []),
            "created_at": doc["created_at"].isoformat() if doc.get("created_at") else "",
            "updated_at": doc["updated_at"].isoformat() if doc.get("updated_at") else "",
        }
