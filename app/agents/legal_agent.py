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
import re
from typing import Any, AsyncIterator, Dict, Optional, Tuple

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import MemorySaver
from pymongo import MongoClient

from app.config.settings import get_settings
from app.core.exceptions import ChatProcessingError, ChatValidationError
from app.agents.graph import build_ccmg_graph
from app.agents.helpers.constants import HISTORY_MAX_MESSAGES
from app.agents.helpers.llm_utils import _content_text
from app.agents.helpers.patterns import _FOLLOWUP_REF_PATTERNS, _HISTORY_RECALL_PATTERNS, _LEGAL_KEYWORDS
from app.agents.llm_provider import build_llm
from app.agents.nodes.classify_query import _fold_for_intent, _is_short_vague
from app.schemas.chat import DocumentChunk
from app.services.answer_cache import AnswerCache, make_cache_key
from app.services.chat_history_service import ChatHistoryService

logger = logging.getLogger(__name__)

# Answers that depend on data that can change, or on this session's history
_UNCACHEABLE_QUERY_TYPES = {"land_price", "history_recall"}
# Nodes whose LLM output is the answer itself (streamed to the client)
_ANSWER_NODES = {"generate", "generate_overview", "generate_greeting"}
# Nodes that finish right before answer generation starts
_BEFORE_ANSWER_NODES = {"grade_documents", "overview_retrieve"}


_OPTION_LINE = re.compile(r"^\s*([A-E])[\.\)]\s*(.+?)\s*$", re.MULTILINE)


def _normalize_option(text: Optional[str]) -> str:
    return re.sub(r"[\W_]+", " ", text or "").strip().casefold()


def _official_label(query: str, correct_answer_text: Optional[str]) -> str:
    """Label ("B") of the option in `query` whose text is the exam's correct answer, "" if none matches."""
    target = _normalize_option(correct_answer_text)
    if not target:
        return ""
    for label, text in _OPTION_LINE.findall(query or ""):
        if _normalize_option(text) == target:
            return label.upper()
    return ""


def _is_standalone(query: str, history: list) -> bool:
    """Same rule as classify_query: with history, only a legal question without follow-up refs stands alone."""
    if not history:
        return True
    return (
        bool(_LEGAL_KEYWORDS.search(query))
        and not _FOLLOWUP_REF_PATTERNS.search(query)
        and not _HISTORY_RECALL_PATTERNS.search(_fold_for_intent(query))
        and not _is_short_vague(query)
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

    @staticmethod
    def _graph_input(request: Any) -> Dict[str, Any]:
        return {
            "messages": [{"role": "user", "content": request.query}],
            "request_filters": getattr(request, "filters", None) or {},
            # always set (also to ""), so a previous turn's official answer never leaks into this one
            "exam_correct_answer": _official_label(request.query, getattr(request, "correct_answer_text", None)),
        }

    async def _prepare(self, request: Any) -> Dict[str, Any]:
        """Validate, resolve the session and look the question up in the answer cache."""
        if not getattr(request, "query", "").strip():
            raise ChatValidationError("Query must not be empty.")

        user_id = getattr(request, "user_id", None)
        session = self.chat_history_service.ensure_session(getattr(request, "session_id", None), user_id=user_id)
        config = {"configurable": {"thread_id": session["id"]}}
        history = await self._load_history(config, session["id"])

        official = _official_label(request.query, getattr(request, "correct_answer_text", None))
        cache_key = make_cache_key(
            request.query, {**(getattr(request, "filters", None) or {}), **({"official": official} if official else {})},
        )
        cacheable = False
        cached = None
        if self.answer_cache is not None:
            cacheable = _is_standalone(request.query, history)
            cached = self.answer_cache.get(cache_key) if cacheable else None

        return {
            "user_id": user_id, "session_id": session["id"], "config": config,
            "cache_key": cache_key, "cacheable": cacheable, "cached": cached,
        }

    async def _load_history(self, config: Dict[str, Any], session_id: str) -> list:
        """
        Conversation memory lives in RAM (MemorySaver: full checkpoints are too heavy for MongoDB),
        so after a restart/deploy it is rebuilt from the last turns already saved in the chat history.
        """
        state = await asyncio.to_thread(self.graph.get_state, config)
        messages = state.values.get("messages", [])
        if messages:
            return messages

        restored = [
            HumanMessage(content=m["content"]) if m["role"] == "user" else AIMessage(content=m["content"])
            for m in self.chat_history_service.get_messages(session_id)[-HISTORY_MAX_MESSAGES:]
            if m.get("role") in ("user", "assistant") and m.get("content")
        ]
        if restored:
            await asyncio.to_thread(self.graph.update_state, config, {"messages": restored}, as_node="finalize")
            logger.info(f"[history] restored {len(restored)} messages for session {session_id}")
        return restored

    async def _serve_cached(self, ctx: Dict[str, Any], request: Any) -> Dict[str, Any]:
        logger.info(f"[answer_cache] hit | query='{request.query[:80]}'")
        # Keep the turn in conversation memory so follow-up questions still have context
        await asyncio.to_thread(
            self.graph.update_state,
            ctx["config"],
            {"messages": [HumanMessage(content=request.query), AIMessage(content=ctx["cached"]["answer"])]},
            as_node="finalize",
        )
        return ctx["cached"]

    @staticmethod
    def _payload_from_state(response: Dict[str, Any]) -> Dict[str, Any]:
        sources = []
        seen_ids: set[str] = set()
        for doc in response.get("retrieved_docs", []):
            doc_id = doc.get("id", "")
            if doc_id in seen_ids:
                continue
            seen_ids.add(doc_id)
            sources.append(DocumentChunk(
                id=doc_id,
                content=doc.get("content", ""),
                score=doc.get("score", 0.0),
                metadata=doc.get("metadata", {}),
            ).model_dump())

        return {
            "answer": response.get("generation", "Xin lỗi, tôi không nhận được phản hồi."),
            "sources": sources,
            "web_provider": response.get("web_provider", "serpapi"),
            "web_context": response.get("web_text_blocks", []),
            "web_context_markdown": response.get("web_markdown", ""),
            "web_references": response.get("web_references", []),
        }

    def _finish(
        self, ctx: Dict[str, Any], request: Any, payload: Dict[str, Any], response: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Cache a fresh answer when allowed, persist the turn, build the API result."""
        if (
            response is not None
            and ctx["cacheable"]
            and response.get("generation")
            and response.get("query_type") not in _UNCACHEABLE_QUERY_TYPES
        ):
            self.answer_cache.set(ctx["cache_key"], payload)

        self.chat_history_service.add_message(
            ctx["session_id"], "user", request.query,
            metadata={"filters": request.filters or {}},
        )
        self.chat_history_service.add_message(
            ctx["session_id"], "assistant", payload["answer"],
            sources=payload["sources"],
        )
        return {**payload, "session_id": ctx["session_id"], "user_id": ctx["user_id"], "query": request.query}

    async def process_message(self, request: Any) -> Dict[str, Any]:
        """
        Process user message through the CCMG StateGraph.

        StateGraph returns a state dict with:
          - generation: final answer text
          - retrieved_docs: list of doc dicts used as sources
          - messages: conversation history (managed by checkpointer)
        """
        try:
            ctx = await self._prepare(request)
            if ctx["cached"] is not None:
                return self._finish(ctx, request, await self._serve_cached(ctx, request), None)

            response = await asyncio.to_thread(self.graph.invoke, self._graph_input(request), ctx["config"])
            return self._finish(ctx, request, self._payload_from_state(response), response)

        except ChatValidationError:
            raise
        except Exception as e:
            logger.error(f"Error processing message: {e}", exc_info=True)
            raise ChatProcessingError(f"Legal agent failed: {e}") from e

    async def process_message_stream(self, request: Any) -> AsyncIterator[Tuple[str, Dict[str, Any]]]:
        """
        Same as process_message, but yields ("status" | "token" | "done", data) events: the answer
        text as the LLM writes it, then the final post-processed result (replaces the streamed text).
        """
        try:
            ctx = await self._prepare(request)
            if ctx["cached"] is not None:
                yield "done", self._finish(ctx, request, await self._serve_cached(ctx, request), None)
                return

            yield "status", {"stage": "searching"}
            generating = False
            final_state: Dict[str, Any] = {}
            async for mode, data in self.graph.astream(
                self._graph_input(request), ctx["config"], stream_mode=["messages", "updates", "values"],
            ):
                if mode == "updates":
                    if not generating and any(node in data for node in _BEFORE_ANSWER_NODES):
                        generating = True
                        yield "status", {"stage": "generating"}
                elif mode == "messages":
                    chunk, meta = data
                    if meta.get("langgraph_node") in _ANSWER_NODES:
                        text = _content_text(chunk.content)
                        if text:
                            yield "token", {"text": text}
                else:
                    final_state = data

            yield "done", self._finish(ctx, request, self._payload_from_state(final_state), final_state)

        except ChatValidationError:
            raise
        except Exception as e:
            logger.error(f"Error processing streamed message: {e}", exc_info=True)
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
