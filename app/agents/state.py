from typing import TypedDict, Annotated

from langgraph.graph.message import add_messages

from app.schemas.qa import QAAnswer, QAQueryV2, QARecord, QASearchResult


class CCMGState(TypedDict):
    messages: Annotated[list, add_messages]
    query: str
    query_type: str                # "greeting" | "qa" | "lookup" | "concept" | "overview" | "general_chat" | "calculation" | "history_recall"
    search_params: dict
    retrieved_docs: list[dict]
    generation: str
    docs_relevant: bool
    retrieval_retry: int
    request_filters: dict          # metadata filters passed from ChatRequest
    web_provider: str              # "serpapi" or "tavily"
    web_text_blocks: list[str]     # external context from web search
    web_markdown: str              # merged web context markdown
    web_references: list[dict[str, str]]  # compact web reference list for UI
    conversation_summary: str      # rolling LLM-generated summary
    is_followup: bool              # force rewrite for follow-up context
    exam_correct_answer: str       # official answer label ("B") of an exam question asked from a test, "" if none
    qa_query_v2: QAQueryV2 | None
    qa_search_result: QASearchResult | None
    qa_answer: QAAnswer | None
    qa_record: QARecord | None
