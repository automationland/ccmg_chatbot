import logging
import threading
from datetime import datetime, timezone
from typing import Optional

from mem0 import Memory
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from app.config.settings import get_settings

logger = logging.getLogger(__name__)


class MemoryService:
    """Persistent memory layer using mem0 — backed by Qdrant, HuggingFace embeddings, and Groq LLM.

    Conversation turns are buffered in-memory and persisted to MongoDB.
    Every N turns (mem0_summary_interval) they are sent to mem0 with infer=True
    so mem0's internal LLM extracts and stores compact structured memories.
    Pending turns survive server restarts via MongoDB persistence.
    """

    def __init__(self) -> None:
        self._enabled = False
        self._memory: Optional[Memory] = None
        self._buffer: dict[str, list[dict]] = {}
        self._buffer_lock = threading.Lock()
        self._mongo_db = None
        self._mongo_client: Optional[MongoClient] = None
        self._init_mem0()
        self._init_mongo()
        self._load_pending_buffers()

    # ── Initialization ─────────────────────────────────────────────────────

    def _init_mem0(self) -> None:
        settings = get_settings()
        if not settings.mem0_enabled:
            logger.info("[mem0] disabled via config (MEM0_ENABLED=false)")
            return

        if not settings.groq_api_key:
            logger.warning("[mem0] GROQ_API_KEY not set — disabling memory layer")
            return

        config = {
            "vector_store": {
                "provider": "qdrant",
                "config": {
                    "collection_name": settings.mem0_qdrant_collection,
                    "url": settings.qdrant_url,
                    "api_key": settings.qdrant_api_key,
                    "embedding_model_dims": 1024,
                },
            },
            "llm": {
                "provider": settings.mem0_llm_provider,
                "config": {
                    "model": settings.mem0_llm_model,
                    "temperature": 0.2,
                    "max_tokens": 1000,
                    "api_key": settings.groq_api_key,
                },
            },
            "embedder": {
                "provider": "huggingface",
                "config": {
                    "model": "BAAI/bge-m3",
                    "embedding_dims": 768,
                },
            },
            "version": "v1.1",
        }

        try:
            self._memory = Memory.from_config(config)
            self._enabled = True
            logger.info(
                "[mem0] initialized | collection='%s' | embedder=bge-m3 | llm=%s via %s",
                settings.mem0_qdrant_collection,
                settings.mem0_llm_model,
                settings.mem0_llm_provider,
            )
        except Exception as exc:
            logger.error("[mem0] initialization failed: %s", exc, exc_info=True)
            self._enabled = False

    def _init_mongo(self) -> None:
        settings = get_settings()
        if not settings.mongodb_url:
            logger.info("[mem0] MongoDB not configured — buffer persistence disabled")
            return

        try:
            self._mongo_client = MongoClient(
                settings.mongodb_url,
                serverSelectionTimeoutMS=2000,
            )
            self._mongo_client.admin.command("ping")
            self._mongo_db = self._mongo_client[settings.mongodb_database]
            logger.info("[mem0] MongoDB buffer persistence initialized")
        except PyMongoError as exc:
            logger.warning("[mem0] MongoDB unavailable — using in-memory buffer only: %s", exc)
            self._mongo_client = None
            self._mongo_db = None

    def _load_pending_buffers(self) -> None:
        """On startup, reload any unprocessed turns from MongoDB into memory."""
        if self._mongo_db is None:
            return

        try:
            collection = self._mongo_db[get_settings().mem0_buffer_collection]
            pending = collection.find().sort("_id", 1)
            count = 0
            for doc in pending:
                uid = doc.get("user_id")
                if not uid:
                    continue
                turn = {
                    "query": str(doc.get("query", "") or ""),
                    "answer": str(doc.get("answer", "") or ""),
                    "metadata": doc.get("metadata", {}) or {},
                    "timestamp": str(doc.get("timestamp", "") or ""),
                }
                self._buffer.setdefault(uid, []).append(turn)
                count += 1

            if count:
                logger.info("[mem0] reloaded %d pending turns from MongoDB", count)
        except PyMongoError as exc:
            logger.warning("[mem0] failed to load pending buffers: %s", exc)

    # ── Core API ───────────────────────────────────────────────────────────

    def get_user_context(self, user_id: str, query: str, top_k: int = 5) -> str:
        """Return relevant memories for *user_id* as a plain-text block."""
        if not self._enabled or not user_id:
            return ""

        try:
            result = self._memory.search(query, filters={"user_id": user_id}, top_k=top_k)
            memories = result.get("results", [])
        except Exception as exc:
            logger.warning("[mem0] search failed for user '%s': %s", user_id[:8], exc)
            return ""

        lines: list[str] = []
        for m in memories:
            text = (m.get("memory") or "").strip()
            score = m.get("score") or 0
            if text and score >= 0.3:
                lines.append(f"  • {text}")

        if not lines:
            return ""

        logger.info("[mem0] retrieved %d memories for user '%s'", len(lines), user_id[:8])
        return "\n".join(lines)

    def record_interaction(
        self,
        user_id: str,
        query: str,
        answer: str,
        metadata: Optional[dict] = None,
    ) -> None:
        """Buffer a conversation turn.  When the buffer reaches the summary
        interval, the batch is sent to mem0.add(infer=True) which uses mem0's
        internal LLM to extract and store compact memories."""
        if not self._enabled or not user_id:
            return

        turn = {
            "query": query,
            "answer": answer,
            "metadata": metadata or {},
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        # Persist to MongoDB first (survives crash before in-memory append)
        self._persist_turn(user_id, turn)

        interval = get_settings().mem0_summary_interval
        should_flush = False

        with self._buffer_lock:
            self._buffer.setdefault(user_id, []).append(turn)
            if len(self._buffer[user_id]) >= interval:
                to_flush = self._buffer[user_id][:interval]
                self._buffer[user_id] = self._buffer[user_id][interval:]
                should_flush = True

        if should_flush:
            self._flush_buffer(user_id, to_flush)

    def get_user_profile(self, user_id: str) -> list[dict]:
        """Return all stored memories for *user_id* (debug / admin)."""
        if not self._enabled or not user_id:
            return []
        try:
            result = self._memory.get_all(filters={"user_id": user_id})
            return result.get("results", [])
        except Exception as exc:
            logger.warning("[mem0] get_all failed for user '%s': %s", user_id[:8], exc)
            return []

    def delete_user_memories(self, user_id: str) -> None:
        """Wipe all memories for *user_id*."""
        if not self._enabled or not user_id:
            return
        try:
            self._memory.delete_all(user_id=user_id)
            logger.info("[mem0] deleted memories for user '%s'", user_id[:8])
        except Exception as exc:
            logger.warning("[mem0] delete failed for user '%s': %s", user_id[:8], exc)
        finally:
            with self._buffer_lock:
                self._buffer.pop(user_id, None)
            self._clear_persisted_turns(user_id)

    @property
    def enabled(self) -> bool:
        return self._enabled

    # ── Buffer persistence ─────────────────────────────────────────────────

    def _persist_turn(self, user_id: str, turn: dict) -> None:
        if self._mongo_db is None:
            return
        try:
            doc = {"user_id": user_id, **turn}
            self._mongo_db[get_settings().mem0_buffer_collection].insert_one(doc)
        except PyMongoError as exc:
            logger.warning("[mem0] buffer persist failed: %s", exc)

    def _clear_persisted_turns(self, user_id: str) -> None:
        if self._mongo_db is None:
            return
        try:
            self._mongo_db[get_settings().mem0_buffer_collection].delete_many(
                {"user_id": user_id}
            )
        except PyMongoError as exc:
            logger.warning("[mem0] buffer cleanup failed: %s", exc)

    # ── Buffer flush → mem0 extraction ─────────────────────────────────────

    def _flush_buffer(self, user_id: str, turns: list[dict]) -> None:
        """Flatten buffered turns into a message list and let mem0's internal
        LLM extract compact memories via add(infer=True)."""
        messages: list[dict[str, str]] = []
        for turn in turns:
            messages.append({"role": "user", "content": turn["query"]})
            messages.append({"role": "assistant", "content": turn["answer"]})

        prompt = (
            "Bạn là trợ lý tóm tắt cho chatbot ôn thi Chứng chỉ Hành nghề Môi giới BĐS (CCMG).\n"
            "Từ hội thoại sau đây, hãy trích xuất các sự kiện/thông tin quan trọng cần nhớ:\n"
            "- Luật/điều khoản/vấn đề pháp lý đã tra cứu\n"
            "- Những gì người học chưa hiểu rõ hoặc hỏi lại\n"
            "- Sở thích/yêu cầu về cách giải thích (nếu có)\n"
            "- Tiến độ ôn tập\n\n"
            "Chỉ trả về các sự kiện dưới dạng danh sách ngắn gọn bằng tiếng Việt."
        )

        try:
            self._memory.add(
                messages,
                user_id=user_id,
                infer=True,
                prompt=prompt,
            )
            logger.info("[mem0] extracted & stored memories from %d turns for user '%s'",
                        len(turns), user_id[:8])
            self._clear_persisted_turns(user_id)
        except Exception as exc:
            logger.warning("[mem0] extraction failed for user '%s': %s", user_id[:8], exc)
            # Re-buffer on failure — turns are not lost
            with self._buffer_lock:
                self._buffer[user_id] = turns + self._buffer.get(user_id, [])


_memory_service_instance: Optional[MemoryService] = None


def get_memory_service() -> MemoryService:
    global _memory_service_instance
    if _memory_service_instance is None:
        _memory_service_instance = MemoryService()
    return _memory_service_instance
