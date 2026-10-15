"""
CCMG Exam Prep Agent — orchestrator using custom LangGraph StateGraph.

Hỗ trợ học viên ôn thi Chứng chỉ Hành nghề Môi giới BĐS:
  - Giải thích câu hỏi trắc nghiệm (Bộ 600 câu Bộ Xây dựng).
  - Tra cứu luật theo Thông tư 04 (15 bộ luật đã chunk trên Qdrant).
  - Giải thích thuật ngữ chuyên ngành.

StateGraph flow (see app/agents/graph.py):
  extract_query → classify_query → retrieve → grade_documents
  → [generate | rewrite_query→retrieve] → check_hallucination → finalize

Memory strategy:
  - LangGraph checkpointer (MongoDBSaver or MemorySaver) for conversation state.
  - ChatHistoryService stores messages for display / session management.

DI pattern:
  - LegalAgent nhận llm: BaseChatModel từ ngoài — không tự tạo LLM bên trong.
  - Hàm get_legal_agent() là entry point singleton, dùng build_llm() để khởi tạo.
"""

import asyncio
import logging
from typing import Any, Dict, Optional

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import MemorySaver
from pymongo import MongoClient

from app.config.settings import get_settings
from app.core.exceptions import ChatProcessingError, ChatValidationError
from app.agents.graph import build_ccmg_graph
from app.agents.helpers.patterns import _FOLLOWUP_REF_PATTERNS, _HISTORY_RECALL_PATTERNS, _LEGAL_KEYWORDS
from app.agents.llm_provider import build_llm
from app.agents.nodes.classify_query import _fold_for_intent
from app.schemas.chat import DocumentChunk
from app.services.answer_cache import AnswerCache, make_cache_key
from app.services.chat_history_service import ChatHistoryService

logger = logging.getLogger(__name__)

# Answers that depend on data that can change, or on this session's history
_UNCACHEABLE_QUERY_TYPES = {"land_price", "history_recall"}


def _is_standalone(query: str, history: list) -> bool:
    """Same rule as classify_query: with history, only a legal question without follow-up refs stands alone."""
    if not history:
        return True
    return (
        bool(_LEGAL_KEYWORDS.search(query))
        and not _FOLLOWUP_REF_PATTERNS.search(query)
        and not _HISTORY_RECALL_PATTERNS.search(_fold_for_intent(query))
    )


def _init_checkpointer():
    """Trả về MongoDBSaver nếu có cấu hình, fallback MemorySaver."""
    settings = get_settings()
    # if settings.mongodb_url:
    #     try:
    #         from langgraph.checkpoint.mongodb import MongoDBSaver
    #         mongo_client = MongoClient(settings.mongodb_url)
    #         checkpointer = MongoDBSaver(mongo_client, db_name=settings.mongodb_database)
    #         logger.info("MongoDB Checkpointer initialized.")
    #         return checkpointer
    #     except Exception as e:
    #         logger.warning(f"MongoDB Checkpointer failed, using MemorySaver: {e}")

    logger.info("Using MemorySaver for LangGraph conversation memory.")
    return MemorySaver()


class LegalAgent:
    """
    CCMG Exam Prep Agent using custom LangGraph StateGraph.
    LLM nhận qua DI — swap provider chỉ cần đổi .env.
    """

    def __init__(
        self,
        llm: BaseChatModel,
        chat_history_service: Optional[ChatHistoryService] = None,
        checkpointer=None,
    ):
        self.llm = llm
        self.chat_history_service = chat_history_service or ChatHistoryService()
        self.checkpointer = checkpointer or _init_checkpointer()

        self.graph = build_ccmg_graph(
            llm=self.llm,
            checkpointer=self.checkpointer,
        )
        settings = get_settings()
        self.answer_cache = (
            AnswerCache(settings.answer_cache_max_items, settings.answer_cache_ttl_seconds)
            if getattr(settings, "answer_cache_enabled", False) else None
        )
        logger.info(f"LegalAgent ready (CCMG StateGraph). LLM: {type(self.llm).__name__}")

    async def process_message(self, request: Any) -> Dict[str, Any]:
        """
        Process user message through the CCMG StateGraph.

        StateGraph returns a state dict with:
          - generation: final answer text
          - retrieved_docs: list of doc dicts used as sources
          - messages: conversation history (managed by checkpointer)
        """
        try:
            if not getattr(request, "query", "").strip():
                raise ChatValidationError("Query must not be empty.")

            user_id = getattr(request, "user_id", None)

            session = self.chat_history_service.ensure_session(
                getattr(request, "session_id", None),
                user_id=user_id,
            )
            session_id = session["id"]

            config = {
                "configurable": {
                    "thread_id": session_id,
                }
            }

            cache_key = make_cache_key(request.query, getattr(request, "filters", None))
            cacheable = False
            cached = None
            if self.answer_cache is not None:
                state = await asyncio.to_thread(self.graph.get_state, config)
                cacheable = _is_standalone(request.query, state.values.get("messages", []))
                cached = self.answer_cache.get(cache_key) if cacheable else None

            if cached is not None:
                logger.info(f"[answer_cache] hit | query='{request.query[:80]}'")
                # Keep the turn in conversation memory so follow-up questions still have context
                await asyncio.to_thread(
                    self.graph.update_state,
                    config,
                    {"messages": [HumanMessage(content=request.query), AIMessage(content=cached["answer"])]},
                    as_node="finalize",
                )
                answer = cached["answer"]
                sources = [DocumentChunk(**s) for s in cached["sources"]]
                web_provider = cached["web_provider"]
                web_context = cached["web_context"]
                web_context_markdown = cached["web_context_markdown"]
                web_references = cached["web_references"]
            else:
                response = await asyncio.to_thread(
                    self.graph.invoke,
                    {
                        "messages": [{"role": "user", "content": request.query}],
                        "request_filters": getattr(request, "filters", None) or {},
                    },
                    config,
                )

                answer = response.get("generation", "Xin lỗi, tôi không nhận được phản hồi.")
                retrieved_docs = response.get("retrieved_docs", [])
                web_provider = response.get("web_provider", "serpapi")
                web_context = response.get("web_text_blocks", [])
                web_context_markdown = response.get("web_markdown", "")
                web_references = response.get("web_references", [])

                sources = []
                seen_ids: set[str] = set()
                for doc in retrieved_docs:
                    doc_id = doc.get("id", "")
                    if doc_id in seen_ids:
                        continue
                    seen_ids.add(doc_id)
                    sources.append(DocumentChunk(
                        id=doc_id,
                        content=doc.get("content", ""),
                        score=doc.get("score", 0.0),
                        metadata=doc.get("metadata", {}),
                    ))

                if cacheable and response.get("generation") and response.get("query_type") not in _UNCACHEABLE_QUERY_TYPES:
                    self.answer_cache.set(cache_key, {
                        "answer": answer,
                        "sources": [s.model_dump() for s in sources],
                        "web_provider": web_provider,
                        "web_context": web_context,
                        "web_context_markdown": web_context_markdown,
                        "web_references": web_references,
                    })

            self.chat_history_service.add_message(
                session_id, "user", request.query,
                metadata={"filters": request.filters or {}},
            )
            self.chat_history_service.add_message(
                session_id, "assistant", answer,
                sources=[s.model_dump() for s in sources],
            )

            return {
                "answer": answer,
                "sources": [s.model_dump() for s in sources],
                "web_provider": web_provider,
                "web_context": web_context,
                "web_context_markdown": web_context_markdown,
                "web_references": web_references,
                "session_id": session_id,
                "user_id": user_id,
                "query": request.query,
            }

        except ChatValidationError:
            raise
        except Exception as e:
            logger.error(f"Error processing message: {e}", exc_info=True)
            raise ChatProcessingError(f"Legal agent failed: {e}") from e


# ---------------------------------------------------------------------------
# Singleton — entry point duy nhất cho DI
# ---------------------------------------------------------------------------

_legal_agent_instance: Optional[LegalAgent] = None


def get_legal_agent() -> LegalAgent:
    """
    Singleton factory.
    LLM được build từ settings.llm_provider — swap provider chỉ cần đổi .env.
    """
    global _legal_agent_instance
    if _legal_agent_instance is None:
        _legal_agent_instance = LegalAgent(llm=build_llm())
    return _legal_agent_instance
