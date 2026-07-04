from typing import Dict, Any, Optional
from datetime import datetime, timezone
from pymongo import MongoClient
from pymongo.collection import Collection

from app.core.logger import logger


class QueryLogMongoRepository:
    """Repository for managing query logs in MongoDB (used for the learning loop)."""

    def __init__(self, mongo_url: str, database_name: str, collection_name: str, timeout_ms: int = 5000):
        self.client = MongoClient(mongo_url, serverSelectionTimeoutMS=timeout_ms)
        self.collection: Collection = self.client[database_name][collection_name]
        
        # Create indexes for analytics / filtering
        self.collection.create_index([("created_at", -1)])
        self.collection.create_index([("qa_results.qa_hit", 1)])
        
        logger.info(f"QueryLogMongoRepository connected to {database_name}/{collection_name}")

    def log_query(
        self,
        query: str,
        session_id: str,
        qa_top_score: Optional[float] = None,
        qa_top_id: Optional[str] = None,
        qa_hit: bool = False,
        rag_top_score: Optional[float] = None,
        rag_docs_count: int = 0,
        user_id: Optional[str] = None
    ) -> str:
        """Log a user query and its retrieval results."""
        doc: Dict[str, Any] = {
            "query": query,
            "session_id": session_id,
            "created_at": datetime.now(timezone.utc),
            "qa_results": {
                "top_score": qa_top_score,
                "top_qa_id": qa_top_id,
                "qa_hit": qa_hit
            },
            "rag_results": {
                "top_score": rag_top_score,
                "retrieved_docs_count": rag_docs_count
            }
        }
        if user_id:
            doc["user_id"] = user_id
            
        result = self.collection.insert_one(doc)
        return str(result.inserted_id)
