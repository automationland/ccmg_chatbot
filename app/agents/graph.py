"""
Custom LangGraph StateGraph for the CCMG Exam Prep Agent.

Flow:
  extract_query → classify_query ─── greeting ──► generate_greeting → finalize → END
                                  ├── overview ──► overview_retrieve → generate_overview → finalize
                                  │
                                  └── qa/lookup/concept → retrieve → grade_documents → generate → finalize
                                                                       │ (concept follow-up only)
                                                                       └── rewrite_query → retrieve
"""

import logging

from langgraph.graph import StateGraph, START, END

from app.agents.state import CCMGState
from app.agents.llm_provider import build_llm
from app.config.settings import get_settings
from app.agents.nodes import (
    extract_query,
    _build_classify_query,
    retrieve_rag_and_web_context,
    grade_documents,
    _build_rewrite_query,
    _build_generate,
    _build_generate_greeting,
    generate_general_chat,
    answer_history_recall,
    finalize,
    _build_qa_convert_query,
    qa_search,
    qa_format_result,
    execute_calculation_tool,
    overview_retrieve,
    _build_generate_overview,
)
from app.agents.edges import route_after_classify, route_after_grading, route_after_qa_search

logger = logging.getLogger(__name__)


def build_ccmg_graph(llm, checkpointer=None):
    """Build and compile the CCMG exam prep StateGraph."""
    graph = StateGraph(CCMGState)

    # Answer generation may use a stronger model than routing/classification (GENERATE_LLM_MODEL)
    settings = get_settings()
    generate_llm = (
        build_llm(
            settings.model_copy(update={"llm_model": settings.generate_llm_model or settings.llm_model}),
            thinking_budget=settings.generate_thinking_budget,
        )
        if settings.generate_llm_model or settings.generate_thinking_budget is not None else llm
    )

    graph.add_node("extract_query", extract_query)
    graph.add_node("classify_query", _build_classify_query(llm))
    graph.add_node("retrieve", retrieve_rag_and_web_context)
    graph.add_node("grade_documents", grade_documents)
    graph.add_node("rewrite_query", _build_rewrite_query(llm))
    graph.add_node("generate", _build_generate(generate_llm))
    graph.add_node("generate_greeting", _build_generate_greeting(llm))
    graph.add_node("generate_general_chat", generate_general_chat)
    graph.add_node("answer_history_recall", answer_history_recall)
    graph.add_node("finalize", finalize)
    graph.add_node("qa_convert_query", _build_qa_convert_query(llm))
    graph.add_node("qa_search", qa_search)
    graph.add_node("qa_format_result", qa_format_result)
    graph.add_node("execute_calculation_tool", execute_calculation_tool)
    graph.add_node("overview_retrieve", overview_retrieve)
    graph.add_node("generate_overview", _build_generate_overview(generate_llm))

    graph.add_edge(START, "extract_query")
    graph.add_edge("extract_query", "classify_query")
    graph.add_conditional_edges("classify_query", route_after_classify)
    graph.add_conditional_edges("qa_search", route_after_qa_search)
    graph.add_edge("qa_convert_query", "qa_search")
    graph.add_edge("qa_format_result", "finalize")
    graph.add_edge("retrieve", "grade_documents")
    graph.add_conditional_edges("grade_documents", route_after_grading)
    graph.add_edge("rewrite_query", "retrieve")
    graph.add_edge("generate", "finalize")
    graph.add_edge("generate_greeting", "finalize")
    graph.add_edge("generate_general_chat", "finalize")
    graph.add_edge("answer_history_recall", "finalize")
    graph.add_edge("execute_calculation_tool", "finalize")
    graph.add_edge("overview_retrieve", "generate_overview")
    graph.add_edge("generate_overview", "finalize")
    graph.add_edge("finalize", END)

    compiled = graph.compile(checkpointer=checkpointer)
    logger.info("CCMG StateGraph compiled successfully")
    return compiled
