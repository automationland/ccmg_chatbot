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
from typing import Any, Dict, Optional

from langchain_core.language_models import BaseChatModel
from langgraph.checkpoint.memory import MemorySaver
from pymongo import MongoClient

from app.config.settings import get_settings
from app.core.exceptions import ChatProcessingError, ChatValidationError
from app.agents.graph import build_ccmg_graph
from app.agents.llm_provider import build_llm
from app.schemas.chat import DocumentChunk
from app.services.chat_history_service import ChatHistoryService

logger = logging.getLogger(__name__)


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

            response = await asyncio.to_thread(
                self.graph.invoke,
                {
                    "messages": [{"role": "user", "content": request.query}],
                    "request_filters": getattr(request, "filters", None) or {},
                    "quiz": {
                        "question_id": getattr(request, "question_id", None),
                        "choices": getattr(request, "choices", None),
                        "correct_answer": getattr(request, "correct_answer", None),
                    },
                },
                config,
            )

            answer = response.get("generation", "Xin lỗi, tôi không nhận được phản hồi.")
            retrieved_docs = response.get("retrieved_docs", [])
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

            # MCQ post-processing: determine selected option and correctness when quiz data is provided
            selected_option: Optional[str] = None
            is_correct: Optional[bool] = None
            explanation: Optional[str] = None

            try:
                # known correct answer sent by frontend
                correct_from_request = getattr(request, "correct_answer", None)

                # try to find correct answer inside retrieved docs' metadata
                correct_from_docs = None
                for d in retrieved_docs:
                    meta = d.get("metadata", {}) or {}
                    for key in ("correct_answer", "correct_option", "answer", "solution"):
                        if key in meta and meta.get(key):
                            correct_from_docs = meta.get(key)
                            break
                    if correct_from_docs:
                        break

                ai_text = (answer or "").strip()

                # 1) If frontend provided a known correct answer, use it for evaluation
                if correct_from_request:
                    selected_option = None
                    # if AI's answer explicitly contains a letter (A/B/C...), capture it
                    m = re.search(r"\b([A-Z])\b", ai_text, re.IGNORECASE)
                    if m and getattr(request, "choices", None):
                        letter = m.group(1).upper()
                        idx = ord(letter) - 65
                        if 0 <= idx < len(request.choices):
                            selected_option = letter
                        else:
                            selected_option = ai_text
                    else:
                        # fallback: try to match ai_text to one of the choices
                        if getattr(request, "choices", None):
                            for opt in request.choices:
                                if opt and opt.lower() in ai_text.lower():
                                    selected_option = opt
                                    break
                        if not selected_option:
                            selected_option = ai_text

                    # normalize comparison
                    is_correct = (
                        str(selected_option).strip().lower() == str(correct_from_request).strip().lower()
                    )

                else:
                    # 2) If no correct answer from frontend, try to infer selected option from AI text + choices
                    if getattr(request, "choices", None):
                        # check for letter answer like 'A' or 'B'
                        m = re.search(r"\b([A-D])\b", ai_text, re.IGNORECASE)
                        if m:
                            letter = m.group(1).upper()
                            idx = ord(letter) - 65
                            if 0 <= idx < len(request.choices):
                                selected_option = letter
                                # if choices are like 'A. text', try to extract full text
                                selected_text = request.choices[idx]
                            else:
                                selected_option = ai_text
                        else:
                            # try to match choice text
                            for opt in request.choices:
                                if opt and opt.lower() in ai_text.lower():
                                    selected_option = opt
                                    break

                    # 3) If retrieved docs contain canonical answer, set correctness
                    if correct_from_docs:
                        # prefer letter match if both exist
                        if selected_option:
                            is_correct = (
                                str(selected_option).strip().lower() == str(correct_from_docs).strip().lower()
                            )
                        else:
                            selected_option = correct_from_docs
                            is_correct = True

                # explanation: use AI generation as explanation if not empty
                explanation = ai_text if ai_text else None
            except Exception:
                # never fail the whole request for post-processing issues
                selected_option = None
                is_correct = None
                explanation = answer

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
                "web_context": web_context,
                "web_context_markdown": web_context_markdown,
                "web_references": web_references,
                "session_id": session_id,
                "user_id": user_id,
                "query": request.query,
                "selected_option": selected_option,
                "is_correct": is_correct,
                "explanation": explanation,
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
