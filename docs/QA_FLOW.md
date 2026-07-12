# QA Flow — QdrantQA Service Integration

## Overview

When the classifier detects a **multiple-choice question** (`query_type = "qa"`), the graph now has an **express bypass**: instead of going directly to RAG retrieval + LLM generation, it first tries the dedicated `QdrantQAService` — a dense‑vector search over the curated `ccmg_qa` collection. If the top result scores high enough, the answer is formatted directly from the indexed data (no LLM call). Otherwise, it falls back to the standard RAG + LLM generation path.

## Flow Diagram

```ascii
classify_query
  │
  ├── greeting ──► generate_greeting ──► finalize ──► END
  │
  ├── qa ────────► qa_convert_query
  │                   │
  │               parse query thành QAQueryV2
  │               (regex → LLM fallback)
  │                   │
  │                   ▼
  │               qa_search
  │                   │
  │               QdrantQAService.search(QAQueryV2)
  │                   │
  │          ┌─── score ≥ qa_score_threshold (0.92)
  │          │        │
  │        YES        NO
  │          │        │
  │          ▼        ▼
  │   qa_format    retrieve (RAG hybrid search
  │   _result       trên law collection cũ)
  │       │          │
  │       │     grade_documents
  │       │          │
  │       │      ┌── docs_relevant?
  │       │      │     │
  │       │   YES      NO ──► rewrite_query ──► retrieve (retry)
  │       │      │
  │       │    generate
  │       │    (LLM + RAG + web)
  │       │      │
  │       └──────┴──► finalize ──► END
  │
  ├── lookup/concept ──► retrieve (giữ nguyên)
  │
  └── general_chat ──► generate_general_chat ──► finalize ──► END
```

## Nodes

### `qa_convert_query`

**File:** `app/agents/nodes/qa_convert.py`
**Factory:** `_build_qa_convert_query(llm)`

Parses the raw user query into a `QAQueryV2` object.

Uses a **two‑tier cascade** (same pattern as `classify_query`):

| Tier | Method | Trigger |
|---|---|---|
| 1 — Regex | `_qa_convert_regex()` | Tìm option letters (`A.`, `B.`, `C.`, `D.`, `E.`, ...) bằng regex, split vị trí → `question` (text trước option đầu) + `options` dict. |
| 2 — LLM | Prompt tiếng Việt | Regex không tìm đủ ≥2 options → LLM trích xuất `question` + `options` và trả về JSON. |

**Regex parse logic:**
```python
_QA_OPTION_SPLIT = re.compile(r'\b([A-ZĐ])([\)\.])\s+')
matches = list(_QA_OPTION_SPLIT.finditer(query))
# question = text trước match đầu tiên
# options = {letter: text giữa các match}
```

Số lượng options không cố định — có thể từ 2 (A, B) đến nhiều hơn 4 (A, B, C, D, E...). Regex và LLM đều xử lý linh hoạt.

**LLM prompt** (`_QA_CONVERT_PROMPT`):
```
Bạn là chuyên gia xử lý dữ liệu trắc nghiệm cho kỳ thi CCMG.
Nhiệm vụ: Trích xuất câu hỏi và các phương án trắc nghiệm từ input.

Output phải là JSON với 2 key:
  - "question": string — phần câu hỏi
  - "options": object — mapping letter → text

Quy tắc:
1. Letter có thể là A, B, C, D, E... (không giới hạn số lượng).
2. CHỈ xoá letter ở ĐẦU mỗi option, không xoá letter trong nội dung.
3. KHÔNG bao gồm chữ cái trong nội dung text.
4. CHỈ 2 key "question" và "options".
5. JSON hợp lệ, parsed được bằng json.loads().

Input:
{query}

Output (CHỈ JSON):
```

**Returns:** `{"qa_query_v2": QAQueryV2 | None}`

---

### `qa_search`

**File:** `app/agents/nodes/qa_search.py`
**Type:** Pure function (không cần LLM)

Lấy `state["qa_query_v2"]`, gọi `QdrantQAService.search()` và lưu top‑1 result.

**Implementation:**
```python
def qa_search(state: CCMGState) -> dict:
    qa_query = state.get("qa_query_v2")
    if not qa_query:
        return {"qa_search_result": None}

    service = get_qa_service()
    results = service.search(qa_query)

    top = results[0] if results else None
    return {"qa_search_result": top}
```

**`QdrantQAService.search()` flow (inside the service):**

```
QAQueryV2
  │
  ▼
Dense search trên cột "Question" của collection "ccmg_qa"
  (score_threshold = qa_score_threshold = 0.92)
  │
  ▼
Lấy top-1 → trích "Correct Answer" từ payload
  │
  ▼
Clean correct answer (strip letter prefix)
  → Embed correct answer
  → Embed từng user option
  → Cosine similarity → chọn option có score cao nhất
  │
  ▼
QASearchResult { id, score, payload, correct_answer, correct_letter, explanation, choices }
```

**Returns:** `{"qa_search_result": QASearchResult | None}`

---

### `qa_format_result`

**File:** `app/agents/nodes/qa_format.py`
**Type:** Pure function (không cần LLM)

Chuyển `QASearchResult` thành generation text cho user.

**Format output:** Uses `_format_qa_answer()` helper (`app/agents/helpers/qa_formatter.py:13-50`), shared with the `generate` fallback path. Output includes **Câu hỏi**, **Các phương án**, **Đáp án đúng**, **Giải thích**, **Căn cứ pháp lý**, and optionally **Thuật ngữ liên quan**.

**Implementation:** See `app/agents/nodes/qa_format.py:9-28`. Delegates formatting to `_format_qa_answer()`.

**Returns:** `{"generation": str}` → `finalize` → `END`

---

## Routing

### `route_after_classify` — Sửa đổi

**File:** `app/agents/edges/routing.py`

Thêm nhánh `qa` trước `else`:

```python
def route_after_classify(state: CCMGState) -> Literal[
    "retrieve", "generate_greeting", "generate_general_chat", "qa_convert_query"
]:
    query_type = state.get("query_type", "")
    if query_type == "greeting":
        return "generate_greeting"
    elif query_type == "general_chat":
        return "generate_general_chat"
    elif query_type == "qa":
        return "qa_convert_query"       # ← new
    else:
        return "retrieve"               # lookup, concept
```

### `route_after_qa_search` — Mới

```python
def route_after_qa_search(state: CCMGState) -> Literal["qa_format_result", "retrieve"]:
    result = state.get("qa_search_result")
    threshold = get_settings().qa_score_threshold  # 0.92

    if result and result.score >= threshold:
        logger.info(f"[route] qa_search → qa_format_result (score={result.score:.4f})")
        return "qa_format_result"

    logger.info(f"[route] qa_search → retrieve fallback (score={result.score if result else 'N/A'} < {threshold})")
    return "retrieve"
```

## Score Threshold

| Setting | Default | Vai trò |
|---|---|---|
| `qa_score_threshold` | `0.92` | Ngưỡng tại graph layer → quyết định bypass LLM hay fallback |
| (dùng lại từ settings) | — | `QdrantQAService._search_dense` cũng dùng threshold này để filter Qdrant results |

Vì Qdrant search đã filter `score >= threshold`, khi có result thì score luôn ≥ 0.92. Nhánh `NO` chỉ xảy ra khi **QA service không tìm thấy kết quả** (empty list) → fallback sang RAG cũ.

## State — Fields mới

```python
from app.schemas.qa import QAQueryV2, QASearchResult

class CCMGState(TypedDict):
    ...
    qa_query_v2: QAQueryV2 | None
    qa_search_result: QASearchResult | None
```

## Graph Wiring — Thay đổi trong `graph.py`

```python
# Imports (thêm vào existing imports)
from app.agents.nodes import _build_qa_convert_query, qa_search, qa_format_result
from app.agents.edges import route_after_qa_search

# New nodes
graph.add_node("qa_convert_query", _build_qa_convert_query(llm))
graph.add_node("qa_search", qa_search)
graph.add_node("qa_format_result", qa_format_result)

# New edges (after classify_query conditional)
graph.add_conditional_edges("qa_search", route_after_qa_search)
graph.add_edge("qa_convert_query", "qa_search")
graph.add_edge("qa_format_result", "finalize")
```

## Comparison: Bypass path vs Fallback path

| | Bypass (`qa_format_result`) | Fallback (RAG + LLM) |
|---|---|---|
| **Collection** | `ccmg_qa` (curated QA pairs) | Law documents collection (hybrid search) |
| **Search** | Dense vector (Question → Question) | Hybrid dense + BM25 + ColBERT → RRF fusion |
| **Answer** | From pre‑indexed `Correct Answer` + `Explanation` | Structured output via `with_structured_output(QAAnswer)` → formatted by `_format_qa_answer()` |
| **Speed** | ~100ms (1 Qdrant query + 1 embedding) | ~2-5s (hybrid search + rerank + LLM) |
| **Cost** | 0 LLM tokens | 400-650 LLM output tokens + embeddings |
| **Use case** | High‑confidence exact match | Ambiguous / multi‑law / needs reasoning |
| **"Tại sao các đáp án khác sai"** | ❌ Không có | ✅ Via `QAAnswer.why_others_wrong` |
| **Web search** | ❌ | ✅ Parallel web search |

## Files Summary

| File | Action |
|---|---|
| `app/agents/nodes/qa_convert.py` | **CREATE** — `_qa_convert_regex` + `_build_qa_convert_query` |
| `app/agents/nodes/qa_search.py` | **CREATE** — `qa_search` |
| `app/agents/nodes/qa_format.py` | **CREATE** — `qa_format_result` |
| `app/agents/state.py` | **EDIT** — add `qa_query_v2`, `qa_search_result` |
| `app/agents/edges/routing.py` | **EDIT** — update `route_after_classify`, add `route_after_qa_search` |
| `app/agents/nodes/__init__.py` | **EDIT** — export new nodes |
| `app/agents/edges/__init__.py` | **EDIT** — export `route_after_qa_search` |
| `app/agents/graph.py` | **EDIT** — wire new nodes/edges |
| `app/schemas/qa.py` | **CREATE** — `QAAnswer` model for structured output |
| `app/agents/helpers/qa_formatter.py` | **CREATE** — `_format_qa_answer` + `_unwrap_pipes` shared helpers |
| `app/agents/helpers/__init__.py` | **EDIT** — export `_format_qa_answer`, `_unwrap_pipes` |
| `app/agents/nodes/generate.py` | **EDIT** — `query_type == "qa"` uses `with_structured_output(QAAnswer)` + `_format_qa_answer()` (early return); old verbose prompt removed |
| `docs/GRAPH.md` | **EDIT** — update flow diagram |
