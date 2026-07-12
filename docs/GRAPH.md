# CCMG Chatbot — StateGraph Architecture

## Overview

The chatbot uses a **LangGraph StateGraph** with **11 nodes** and **3 conditional routers**. All nodes are stateless functions that read from/write to a shared `CCMGState` dict. The graph is compiled once at startup in `build_ccmg_graph()`.

For `query_type = "qa"`, the graph has an **express bypass**: instead of going directly to RAG retrieval + LLM generation, it first tries the dedicated `QdrantQAService` over the `ccmg_qa` collection. If the top result scores ≥ `qa_score_threshold` (0.92), the answer is formatted directly from indexed data (no LLM call). Otherwise it falls back to the standard RAG + LLM path.

## Flow Diagram

```ascii
  START
    │
    ▼
  ┌──────────────────────────────────────────────────┐
  │               extract_query                      │
  │  Pull & sanitize the latest user message         │
  └────────────────────┬─────────────────────────────┘
                       │
                       ▼
  ┌──────────────────────────────────────────────────┐
  │               classify_query                     │
  │  Cascaded classifier: regex → LLM fallback       │
  └────────┬──────────┬──────────┬───────────────────┘
           │          │          │
      greeting      qa     lookup/     general_chat
                            concept
           │          │          │          │
           ▼          ▼          ▼          ▼
  ┌──────────┐  ┌────────────┐  ┌──────┐  ┌──────────────────────┐
  │generate_ │  │qa_convert_ │  │retr.│  │  generate_general_   │
  │greeting  │  │query       │  │ieve │  │  chat                │
  │          │  │(regex→LLM) │  │     │  │  Polite off-topic    │
  │          │  └─────┬──────┘  │     │  │  refusal (no LLM)    │
  └────┬─────┘        │         │     │  └──────────┬───────────┘
       │              ▼         │     │             │
       │      ┌────────────┐    │     │             │
       │      │ qa_search  │    │     │             │
       │      │QdrantQA    │    │     │             │
       │      │Service     │    │     │             │
       │      └──┬──────┬──┘    │     │             │
       │         │      │       │     │             │
       │    score≥thresh <thresh│     │             │
       │         │      │       │     │             │
       │         │      └───┬───┘     │             │
       │         │          │         │             │
       │         ▼          ▼         │             │
       │  ┌────────────┐  ┌──────┐    │             │
       │  │qa_format   │  │grade │    │             │
       │  │_result     │  │_docs │    │             │
       │  │(no LLM)    │  │      │    │             │
       │  └──────┬─────┘  └──┬───┘    │             │
       │         │        rel││irr    │             │
       │         │      ┌────┤        │             │
       │         │      │    ▼        │             │
       │         │      │ ┌───────┐   │             │
       │         │      │ │rewrite│   │             │
       │         │      │ │_query │───┤             │
       │         │      │ └───┬───┘   │             │
       │         │      │     │       │             │
       │         │      │     └──►retrieve (retry)  │
       │         │      │                          │
       │      (rel │ max retry)                    │
       │         │      │                          │
       │         │      ▼                          │
       │         │  ┌────────────┐                  │
       │         │  │  generate  │                  │
       │         │  │  LLM ans.  │                  │
       │         │  │  RAG+web   │                  │
       │         │  └─────┬──────┘                  │
       │         │        │                         │
       ├─────────┼────────┤                         │
       │         │        │                         │
       ▼         ▼        ▼                         ▼
  ┌────────────────────────────────────────────────────┐
  │                    finalize                         │
  │  Wrap answer as AIMessage for checkpointer history  │
  └───────────────────────┬────────────────────────────┘
                          │
                          ▼
                         END
```

## Nodes

### `extract_query`
- **File:** `app/agents/nodes/extract_query.py`
- Finds the last `role="user"` message from `messages[]`, sanitizes it, and sets `state["query"]` + initialises `state["retrieval_retry"] = 0`.

### `classify_query`
- **File:** `app/agents/nodes/classify_query.py`
- **Factory:** `_build_classify_query(llm)`
- **Cascaded strategy (4 tiers):**

| Tier | Trigger | Result |
|---|---|---|
| 1a — Greeting regex | `len < 50` chars + `_GREETING_PATTERNS` match | `query_type = "greeting"` |
| 1b — QA regex | `_QA_OPTION_PATTERN` finds ≥3 unique option letters + `_LEGAL_KEYWORDS` or exam keyword | `query_type = "qa"` |
| 1c — Lookup regex | `Điều \d+` match | `query_type = "lookup"`, extracts params |
| 1d — Legal keywords | `_LEGAL_KEYWORDS` match → fast `concept` | `query_type = "concept"`, sets `is_followup` |
| 2 — LLM fallback | No regex matched → prompt | `query_type = "concept"` or `"general_chat"` |

### `qa_convert_query`
- **File:** `app/agents/nodes/qa_convert.py`
- **Factory:** `_build_qa_convert_query(llm)`
- Parses raw user query into `QAQueryV2` (`question` + `options` dict).
- **Two-tier cascade:**
  - **Regex:** finds option markers (`A.`, `B)`, `C.`, ...) and splits — question before first marker, options between markers. Requires ≥2 matches.
  - **LLM fallback:** if regex fails, prompt extracts question + options as JSON.
- Returns `{"qa_query_v2": QAQueryV2 | None}`.

### `qa_search`
- **File:** `app/agents/nodes/qa_search.py`
- Pure function, no LLM.
- Calls `QdrantQAService.search(qa_query_v2)` on the dedicated `ccmg_qa` collection (dense vector search on `Question` column).
- The service internally: dense search → extract `Correct Answer` → embed + cosine similarity with user options → return `QASearchResult`.
- Returns `{"qa_search_result": QASearchResult | None}`.

### `qa_format_result`
- **File:** `app/agents/nodes/qa_format.py`
- Pure function, no LLM.
- Formats `QASearchResult` fields into generation text:

```
**Đáp án đúng: {correct_letter}. {correct_answer}**

{explanation}

📌 {reference}
```

- Applies `_append_disclaimer()` and returns `{"generation": str}`.

### `retrieve` (inner, RAG-only)
- **File:** `app/agents/nodes/retrieve.py` (function `retrieve`)
- Builds `CustomSearchServiceRetriever` around Qdrant hybrid search (dense + BM25 + ColBERTv2 → RRF fusion).
- Falls back to `search_service.search()` if native query_points fails.
- Reranks with CrossEncoder if available; filters by `ABSOLUTE_MIN_SCORE`.

### `retrieve_rag_and_web_context` (orchestrator)
- **File:** `app/agents/nodes/retrieve.py` (top-level entry point)
- Runs `retrieve()` (RAG) and `web_service.search_context()` (web) in `ThreadPoolExecutor(max_workers=2)`.
- Web search conditional on `_should_use_web_search()`:
  - `qa` → always on
  - `concept` → only if freshness markers (`mới nhất`, `cập nhật`, ...)
  - everything else → off
- Merges Tavily/SerpAPI output into `web_text_blocks`, `web_markdown`, `web_references`.

### `grade_documents`
- **File:** `app/agents/nodes/grade_documents.py`
- No LLM call. Score-based: takes top-1 score, computes dynamic threshold via `_compute_grade_threshold()`.
- Returns `{"docs_relevant": bool}`.

### `rewrite_query`
- **File:** `app/agents/nodes/rewrite_query.py`
- **Factory:** `_build_rewrite_query(llm)`
- LLM rewrites query for better retrieval using conversation history.
- Preserves structured search params, increments `retrieval_retry`.
- Always resets `query_type = "concept"`.

### `generate`
- **File:** `app/agents/nodes/generate.py`
- **Factory:** `_build_generate(llm)`
- Bakes `CCMG_SYSTEM_PROMPT` + RAG context + web context into user message.
- Two output paths:
  - **qa (fallback, bypass skipped):** Uses `llm.with_structured_output(QAAnswer)` → `_format_qa_answer()` to produce structured answer with `correct_answer`, `term` (legal basis), `explanation`, `why_others_wrong`. Early return before generic prompt.
  - **concept/lookup:** Concise Q&A with citation-first layout, post-processed via sanitize → postprocess → disclaimer.
- Falls back to static "xin lỗi..." if no relevant docs.

### `generate_greeting`
- **File:** `app/agents/nodes/generate.py`
- **Factory:** `_build_generate_greeting(llm)`
- Short LLM response for greetings, no retrieval.

### `generate_general_chat`
- **File:** `app/agents/nodes/generate.py`
- Static function — hardcoded polite refusal (CCMG scope only).

### `finalize`
- **File:** `app/agents/nodes/finalize.py`
- Wraps `state["generation"]` into `AIMessage` and appends to `messages[]` for checkpointer.

## Conditional Edges

### `route_after_classify`
- **File:** `app/agents/edges/routing.py`

| `query_type` | Target |
|---|---|
| `"greeting"` | `generate_greeting` |
| `"general_chat"` | `generate_general_chat` |
| `"qa"` | `qa_convert_query` |
| `"lookup"`, `"concept"` | `retrieve` |

### `route_after_qa_search`
- **File:** `app/agents/edges/routing.py`

| Condition | Target |
|---|---|
| `qa_search_result exists && score ≥ qa_score_threshold` | `qa_format_result` (bypass LLM) |
| otherwise | `retrieve` (fallback to RAG + LLM) |

### `route_after_grading`
- **File:** `app/agents/edges/routing.py`

| Condition | Target |
|---|---|
| `is_followup && concept && retry==0` | `rewrite_query` |
| `docs_relevant == true` | `generate` |
| `retrieval_retry >= 1` | `generate` (max 1 retry) |
| otherwise | `rewrite_query` |

## QA Score Threshold

| Setting | Default | Role |
|---|---|---|
| `qa_score_threshold` | `0.92` | Graph-level threshold for qa_search → bypass or fallback |

Since `QdrantQAService._search_dense()` already filters results by this same threshold, the bypass fires whenever the QA service returns a result. The fallback (NO branch) only triggers when no match is found in the `ccmg_qa` collection.

## State (`CCMGState`)

**File:** `app/agents/state.py`

```python
from app.schemas.qa import QAQueryV2, QASearchResult

class CCMGState(TypedDict):
    messages: Annotated[list, add_messages]     # conversation + checkpointer history
    query: str                                   # current sanitized query
    query_type: str                              # greeting | qa | lookup | concept | general_chat
    search_params: dict                          # structured params from classify
    retrieved_docs: list[dict]                   # RAG results
    generation: str                              # final answer text
    docs_relevant: bool                          # grade_documents output
    retrieval_retry: int                         # rewrite counter (max 1)
    request_filters: dict                        # metadata filters from ChatRequest
    web_provider: str                            # serpapi | tavily
    web_text_blocks: list[str]                   # web search snippets
    web_markdown: str                            # merged web context
    web_references: list[dict[str, str]]         # UI reference links
    conversation_summary: str                    # rolling summary (unused)
    is_followup: bool                            # force rewrite flag from classify
    qa_query_v2: QAQueryV2 | None                # parsed QA query for Qdrant QA service
    qa_search_result: QASearchResult | None      # result from Qdrant QA service
```

## Helper Modules

| Module | Key Exports |
|---|---|
| `helpers/constants.py` | `CHAT_TOP_K`, `ABSOLUTE_MIN_SCORE`, `GRADE_TOP1_MIN_*`, `MAX_CONTEXT_DOCS_BY_TYPE`, `MAX_DOC_CHARS_BY_TYPE`, `WEB_MAX_*`, `HISTORY_MAX_MESSAGES` |
| `helpers/patterns.py` | `_GREETING_PATTERNS`, `_LEGAL_KEYWORDS`, `_QA_OPTION_PATTERN`, `_FOLLOWUP_REF_PATTERNS`, `_LAW_PATTERNS` |
| `helpers/scoring.py` | `_compute_grade_threshold()` — dynamic relevance threshold |
| `helpers/retrieval.py` | `_extract_law_id()`, `_format_mcq_collection_content()`, `_prepare_docs_for_generation()`, `_prepare_web_context()`, `_should_use_web_search()` |
| `helpers/history.py` | `_build_history_context()` — normalises messages into `[(role, content)]` tuples |
| `helpers/llm_utils.py` | `_invoke_llm_with_limit()`, `_answer_token_limit()`, `_log_llm_usage()`, `_dump_prompt_trace()` |
| `helpers/sanitize.py` | `_sanitize_query()`, `_sanitize_web_source_phrasing()`, `_postprocess_generated_answer()`, `_append_disclaimer()` |
| `helpers/models.py` | `_reranker_model` (CrossEncoder singleton), `_get_hybrid_search_resources()` (Qdrant client + embedders) |

## Key Design Decisions

1. **No LLM in grading** — `grade_documents` uses a deterministic score threshold instead of an LLM call.
2. **Cascaded classification** — regex handles ~90%+ of queries without an LLM call.
3. **QA bypass with QdrantQAService** — for high-confidence MCQ matches, answers come directly from the indexed `ccmg_qa` collection with zero LLM cost (~100ms).
4. **Cascaded QA parsing** — `qa_convert_query` uses regex first; LLM fallback for malformed input.
5. **Parallel RAG + Web** — web search runs in a background thread alongside RAG retrieval.
6. **Retry capped at 1** — `rewrite_query → retrieve → grade_documents` loops at most once.
7. **No summarise_history** — intentionally disabled; `generate` uses raw conversation history.

## Bypass vs Fallback Comparison

| | Bypass (`qa_format_result`) | Fallback (RAG + LLM) |
|---|---|---|
| **Collection** | `ccmg_qa` (curated QA pairs) | Law documents collection (hybrid search) |
| **Search** | Dense vector (Question → Question) | Hybrid dense + BM25 + ColBERT → RRF fusion |
| **Answer** | From pre-indexed `Correct Answer` + `Explanation` | Structured output via `with_structured_output(QAAnswer)` → `_format_qa_answer()` |
| **Speed** | ~100ms | ~2-5s |
| **Cost** | 0 LLM tokens | 400-650 LLM output tokens + embeddings |
| **Use case** | High-confidence exact match | Ambiguous / multi-law / needs reasoning |
| **"Tại sao các đáp án khác sai"** | ❌ | ✅ `QAAnswer.why_others_wrong` |
| **Web search** | ❌ | ✅ Parallel web search |

## `build_ccmg_graph(llm, checkpointer=None)` — Wiring

```python
graph.add_node("extract_query",          extract_query)
graph.add_node("classify_query",         _build_classify_query(llm))
graph.add_node("qa_convert_query",       _build_qa_convert_query(llm))
graph.add_node("qa_search",              qa_search)
graph.add_node("qa_format_result",       qa_format_result)
graph.add_node("retrieve",               retrieve_rag_and_web_context)
graph.add_node("grade_documents",        grade_documents)
graph.add_node("rewrite_query",          _build_rewrite_query(llm))
graph.add_node("generate",               _build_generate(llm))
graph.add_node("generate_greeting",      _build_generate_greeting(llm))
graph.add_node("generate_general_chat",  generate_general_chat)
graph.add_node("finalize",               finalize)

graph.add_edge(START, "extract_query")
graph.add_edge("extract_query", "classify_query")
graph.add_conditional_edges("classify_query",  route_after_classify)
graph.add_edge("qa_convert_query", "qa_search")
graph.add_conditional_edges("qa_search",       route_after_qa_search)
graph.add_edge("qa_format_result", "finalize")
graph.add_edge("retrieve", "grade_documents")
graph.add_conditional_edges("grade_documents", route_after_grading)
graph.add_edge("rewrite_query", "retrieve")
graph.add_edge("generate", "finalize")
graph.add_edge("generate_greeting", "finalize")
graph.add_edge("generate_general_chat", "finalize")
graph.add_edge("finalize", END)
```
