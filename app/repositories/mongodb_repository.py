"""
MongoDB Repository — low-level CRUD for chat sessions.
Adapted from examples/chatbot/src/repositories/mongodb_repository.py
(config object replaced by explicit constructor parameters).
"""
from datetime import datetime, timezone
from typing import Dict, List, Optional

from app.core.logger import logger

try:
    from pymongo import MongoClient, errors as mongo_errors
    from pymongo.collection import Collection
    from pymongo.database import Database
    MONGODB_AVAILABLE = True
except ImportError:
    MongoClient = None
    MONGODB_AVAILABLE = False

try:
    from bson import ObjectId

    def generate_session_id() -> str:
        """Sortable, collision-resistant ID backed by MongoDB ObjectId."""
        return str(ObjectId())

except ImportError:
    import uuid

    def generate_session_id() -> str:
        """Fallback ID using UUID4 hex when bson is unavailable."""
        return uuid.uuid4().hex


class MongoDBRepository:
    """
    MongoDB CRUD layer for chat sessions.
    Knows nothing about fallback strategies or business logic.
    """

    def __init__(
        self,
        mongo_url: str,
        database_name: str,
        collection_name: str,
        timeout_ms: int = 5000,
    ):
        if not MONGODB_AVAILABLE:
            raise ImportError("pymongo is not installed. Run: pip install pymongo")

        self.client = MongoClient(mongo_url, serverSelectionTimeoutMS=timeout_ms)
        self.client.admin.command("ping")
        db = self.client[database_name]
        self.collection = db[collection_name]
        self.collection.create_index([("updated_at", -1)])
        logger.info(f"MongoDB repository connected to {database_name}/{collection_name}")

    def is_available(self) -> bool:
        return self.client is not None and MONGODB_AVAILABLE

    def create_session(self, session_id: str, title: str = "New Chat") -> Dict:
        session = {
            "_id": session_id,
            "title": title,
            "messages": [],
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
        }
        try:
            self.collection.insert_one(session)
            logger.info(f"Created MongoDB chat session: {session_id}")
            return self._format_session(session)
        except Exception as e:
            logger.error(f"Failed to create session: {e}")
            raise

    def get_session(self, session_id: str) -> Optional[Dict]:
        try:
            doc = self.collection.find_one({"_id": session_id})
            return self._format_session(doc) if doc else None
        except Exception as e:
            logger.error(f"Failed to get session {session_id}: {e}")
            return None

    def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        *,
        sources: Optional[List] = None,
        metadata: Optional[Dict] = None,
    ) -> None:
        message = {
            "role": role,
            "content": content,
            "sources": sources or [],
            "metadata": metadata or {},
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        try:
            self.collection.update_one(
                {"_id": session_id},
                {
                    "$push": {"messages": message},
                    "$set": {"updated_at": datetime.now(timezone.utc)},
                },
            )
        except Exception as e:
            logger.error(f"Failed to add message to session {session_id}: {e}")

    def get_session_messages(self, session_id: str) -> List[Dict]:
        session = self.get_session(session_id)
        return session["messages"] if session else []

    def delete_session(self, session_id: str) -> None:
        try:
            self.collection.delete_one({"_id": session_id})
            logger.info(f"Deleted session: {session_id}")
        except Exception as e:
            logger.error(f"Failed to delete session: {e}")

    def get_all_sessions(self) -> List[Dict]:
        try:
            docs = list(self.collection.find({}).sort("updated_at", -1))
            return [self._format_session(d) for d in docs]
        except Exception as e:
            logger.error(f"Failed to get all sessions: {e}")
            return []

    def _format_session(self, doc: Optional[Dict]) -> Optional[Dict]:
        if not doc:
            return None
        return {
            "id": doc["_id"],
            "title": doc.get("title", "New Chat"),
            "messages": doc.get("messages", []),
            "created_at": str(doc.get("created_at", "")),
            "updated_at": str(doc.get("updated_at", "")),
        }

    def close(self) -> None:
        if self.client:
            self.client.close()
            logger.info("MongoDB connection closed")
