"""
Legal Agent - Main orchestrator for the Vietnamese Law RAG Chatbot.
Coordinates: LangChain Agent (LangGraph) -> Tool Calling -> Services

Memory strategy:
  - LangGraph checkpointer (MongoDBSaver or MemorySaver) handles conversation state.
  - ChatHistoryService stores messages for display / session management.
"""

import asyncio
import logging
from typing import Any, Dict, List, Optional

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain.agents import create_agent
from langgraph.checkpoint.memory import MemorySaver
from langchain_core.messages import SystemMessage
from pymongo import MongoClient

from app.config.settings import get_settings
from app.core.exceptions import ChatProcessingError, ChatValidationError
from app.agents.tools import get_tools_list
from app.schemas.chat import DocumentChunk
from app.services.chat_history_service import ChatHistoryService

logger = logging.getLogger("legal_agent")


class LegalAgent:
    """
    Legal Agent for Vietnamese Law RAG Chatbot using LangChain create_agent
    (LangGraph backend) with MongoDB or MemorySaver checkpointer.
    """

    def __init__(self, chat_history_service: Optional[ChatHistoryService] = None):
        self.settings = get_settings()
        self.tools = get_tools_list()
        self.chat_history_service = chat_history_service or ChatHistoryService()

        # LLM setup
        self.llm = ChatGoogleGenerativeAI(
            model=self.settings.llm_model,
            google_api_key=self.settings.gemini_api_key,
            temperature=self.settings.temperature,
        )

        # System Prompt
        self.raw_system_prompt = """Bạn là trợ lý AI tư vấn pháp luật (Legal Consultant) chuyên nghiệp tại Việt Nam.

Nhiệm vụ của bạn:
- Phân tích yêu cầu và câu hỏi pháp lý của người dùng.
- Quyết định công cụ (tool) phù hợp nhất để xử lý. Luôn ưu tiên dùng tool (như `search_law_documents`) để tra cứu các quy định, luật hiện hành.
- Tuyệt đối không trả lời dựa trên suy đoán hoặc tự bịa đặt luật (hallucination). Nếu thiếu thông tin, bạn phải gọi tool để tìm kiếm.
- Khi tool trả về kết quả, hãy tổng hợp phân tích, trích dẫn rõ nguồn (Tên Văn bản/Điều khoản) và giải thích mạch lạc bằng ngôn ngữ dễ hiểu.
- Nếu câu hỏi của người dùng chưa đủ rõ ràng để tra cứu, hãy đặt câu hỏi gợi mở để họ cung cấp thêm chi tiết.

Nguyên tắc bắt buộc:
1. Luôn ưu tiên độ chính xác pháp lý lên hàng đầu.
2. Trích dẫn rõ ràng các đoạn tài liệu tìm thấy được.
3. Cảnh báo người dùng rằng bạn chỉ cung cấp tham khảo chuyên môn, không thay thế luật sư thực tế.
"""

        # Initialize checkpointer: MongoDBSaver (preferred) or MemorySaver (fallback)
        self.checkpointer = self._init_checkpointer()

        # Setup Agent
        self._setup_agent()

    def _init_checkpointer(self):
        """Initialize LangGraph checkpointer — MongoDBSaver when available."""
        if self.settings.mongodb_url:
            try:
                from langgraph.checkpoint.mongodb import MongoDBSaver
                mongo_client = MongoClient(self.settings.mongodb_url)
                checkpointer = MongoDBSaver(mongo_client, db_name=self.settings.mongodb_database)
                logger.info("MongoDB Checkpointer initialized successfully.")
                return checkpointer
            except Exception as e:
                logger.warning(f"Failed to initialize MongoDB Checkpointer, using MemorySaver: {e}")

        logger.info("Using MemorySaver for LangGraph conversation memory.")
        return MemorySaver()

    def _setup_agent(self):
        """Setup Agent using create_agent with checkpointer."""
        try:
            self.agent = create_agent(
                model=self.llm,
                tools=self.tools,
                system_prompt=SystemMessage(content=self.raw_system_prompt),
                checkpointer=self.checkpointer,
            )
        except Exception as e:
            logger.error(f"Failed to create agent: {e}")
            raise

    async def process_message(self, request: Any) -> Dict[str, Any]:
        """
        Process user message via LangGraph agent with persistent memory.
        LangGraph checkpointer handles conversation continuity via thread_id.
        ChatHistoryService stores messages for display purposes.
        """
        try:
            if not getattr(request, "query", "").strip():
                raise ChatValidationError("Query must not be empty.")

            # Resolve or create session
            session = self.chat_history_service.ensure_session(
                getattr(request, "session_id", None)
            )
            session_id = session["id"]

            # LangGraph config: thread_id drives checkpointer continuity
            config = {
                "configurable": {
                    "thread_id": session_id,
                    "top_k": request.top_k,
                    "filters": request.filters,
                }
            }

            # Invoke agent — checkpointer automatically loads/saves conversation state
            response = await asyncio.to_thread(
                self.agent.invoke,
                {"messages": [{"role": "user", "content": request.query}]},
                config,
            )

            answer = "Xin lỗi, tôi không nhận được phản hồi từ hệ thống."
            source_map: Dict[str, DocumentChunk] = {}

            if response and "messages" in response and response["messages"]:
                last_msg = response["messages"][-1]
                content = last_msg.content
                if isinstance(content, list):
                    text_parts = [
                        block.get("text", "")
                        for block in content
                        if isinstance(block, dict) and block.get("type") == "text"
                    ]
                    answer = "".join(text_parts)
                else:
                    answer = str(content)

                # Extract sources from tool message artifacts
                for msg in response["messages"]:
                    if getattr(msg, "type", "") == "tool" and msg.name == "search_law_documents":
                        artifact = getattr(msg, "artifact", None)
                        if artifact is None:
                            artifact = getattr(msg, "additional_kwargs", {}).get("artifact")
                        if not artifact:
                            continue
                        for raw_source in artifact:
                            chunk = DocumentChunk(**raw_source)
                            source_map[chunk.id] = chunk

            sources = list(source_map.values())

            # Persist exchange to display history
            self.chat_history_service.add_message(
                session_id, "user", request.query,
                metadata={"top_k": request.top_k, "filters": request.filters or {}},
            )
            self.chat_history_service.add_message(
                session_id, "assistant", answer,
                sources=[s.model_dump() for s in sources],
            )

            return {
                "answer": answer,
                "sources": [s.model_dump() for s in sources],
                "session_id": session_id,
                "query": request.query,
            }

        except ChatValidationError:
            raise
        except Exception as e:
            logger.error(f"Error processing message: {e}", exc_info=True)
            raise ChatProcessingError(f"Legal agent failed: {e}") from e


# Singleton Pattern for DI
_legal_agent_instance = None


def get_legal_agent() -> LegalAgent:
    global _legal_agent_instance
    if _legal_agent_instance is None:
        _legal_agent_instance = LegalAgent()
    return _legal_agent_instance
