# CCMG Chatbot — Conversation History Implementation

## Trạng thái hiện tại: DISABLED

Conversation history (memory) đã **bị disable** trong phiên bản hiện tại để tiết kiệm token.

### Tại sao bị disable?

```
Token explosion khi cuộc hội thoại dài:

Hội thoại #1:  ~2,100 tokens  (system + 1 câu hỏi)
Hội thoại #5:  ~5,500 tokens  (system + 5 câu hỏi trước đó × 2)
Hội thoại #20: ~17,000 tokens (system + 20 cuộc hỏi-đáp × 2)
Hội thoại #50: ~40,000 tokens (vượt context window!)
```

Nguyên nhân: mỗi cuộc hỏi-đáp gửi kèm **toàn bộ câu trả lời** (500-700 chars) vào `history_section`. Với 50 câu thi → token tăng **tuyến tính**.

---

## Cách Re-enable (Gỡ comment)

Có 4 bước, thực hiện theo thứ tự:

### Bước 1: `_build_history_context` (graph.py, ~line 301)

**Hiện tại:**

```python
def _build_history_context(...) -> tuple[str, list[tuple[str, str]]]:
    # Always return empty — history intentionally disabled to save tokens.
    return "", []
```

**Đổi thành:**

```python
def _build_history_context(messages: list, current_query: str) -> tuple[str, list[tuple[str, str]]]:
    normalized: list[tuple[str, str]] = []
    for msg in messages:
        role, content = _normalize_message(msg)
        if role and content:
            normalized.append((role, content))

    # Exclude current user query if it is the last message in state
    if normalized and normalized[-1][0] == "user" and normalized[-1][1] == (current_query or "").strip():
        normalized = normalized[:-1]

    if not normalized:
        return "", []

    recent = normalized[-HISTORY_MAX_MESSAGES:]
    return "", recent
```

### Bước 2: `_build_generate` (graph.py, ~line 768)

**Hiện tại:**

```python
def generate(state: CCMGState) -> dict:
    query = state["query"]
    docs = state.get("retrieved_docs", [])
    # NOTE: conversation history intentionally NOT passed to LLM.

    # ── History: DISABLED ────────────────────────────────────────────────────
    history_section = ""   # ← was: ngữ cảnh hội thoại gần đây + conversation_summary

    # ── Prompt (no history) ──────────────────────────────────────────────────
    user_content = (
        f"Tài liệu pháp luật liên quan:\n{context}\n\n"
        f"---\nCâu hỏi của học viên: {query}"
    )
```

**Đổi thành:**

```python
def generate(state: CCMGState) -> dict:
    query = state["query"]
    docs = state.get("retrieved_docs", [])
    messages = state.get("messages", [])
    conversation_summary = (state.get("conversation_summary") or "").strip()

    _, recent_history = _build_history_context(messages, query)

    # ── History (re-enabled) ─────────────────────────────────────────────────
    history_lines = []
    for role, content in recent_history:
        prefix = "User" if role == "user" else "Assistant"
        history_lines.append(f"{prefix}: {content}")
    history_text = "\n".join(history_lines) if history_lines else "(Không có ngữ cảnh trước đó)"

    if conversation_summary:
        history_section = (
            f"Tóm tắt ngữ cảnh trước đó:\n{conversation_summary}\n\n"
            f"Ngữ cảnh hội thoại gần đây:\n{history_text}"
        )
    else:
        history_section = f"Ngữ cảnh hội thoại gần đây:\n{history_text}"

    user_content = (
        f"{history_section}\n\n"
        f"Tài liệu pháp luật liên quan:\n{context}\n\n"
        f"---\nCâu hỏi của học viên: {query}"
    )
```

**Đồng thời đổi log line từ:**

```python
logger.info(
    f"[generate] query='{query[:80]}' | context_docs={len(docs)} "
    f"| history=DISABLED (token-saving mode)"
)
```

**Thành:**

```python
logger.info(
    f"[generate] query='{query[:80]}' | context_docs={len(docs)} "
    f"| history_recent={len(recent_history)} | has_history_summary={bool(conversation_summary)}"
)
```

### Bước 3: `build_ccmg_graph` (graph.py, ~line 974)

**Hiện tại:**

```python
# graph.add_node("summarize_history", _build_summarize_history(llm))
# NOTE: summarize_history temporarily disabled — see route_after_grading docstring.
```

```python
# graph.add_edge("summarize_history", "generate")  # DISABLED: summarize_history temporarily off
```

**Đổi thành:**

```python
graph.add_node("summarize_history", _build_summarize_history(llm))
```

```python
graph.add_edge("summarize_history", "generate")
```

### Bước 4: `route_after_grading` (graph.py, ~line 919)

**Hiện tại:**

```python
def route_after_grading(state: CCMGState) -> Literal["generate", "rewrite_query"]:
    # ... docs_relevant → "generate" (summarize DISABLED)
```

**Đổi return type và logic:**

```python
def route_after_grading(state: CCMGState) -> Literal["summarize_history", "rewrite_query"]:
    # ...
    if state.get("docs_relevant", False):
        logger.info("[route] grade → summarize_history (docs relevant)")
        return "summarize_history"   # ← thay vì "generate"
```

---

## Các lựa chọn thay thế (nếu không muốn gửi full history)

Nếu bạn muốn re-enable nhưng với chi phí token thấp hơn, có 3 lựa chọn:

### Option A: Chỉ gửi câu hỏi của user, bỏ câu trả lời assistant

```python
# Chỉ lấy user message, bỏ assistant response
history_lines = []
for role, content in recent_history:
    if role == "user":  # ← chỉ user
        history_lines.append(f"User: {content}")
history_text = "\n".join(history_lines)
```

→ Giảm ~40-50% token trong history section.

### Option B:

```python
# Thay vì 6 cuộc hỏi, chỉ gửi 2 cuộc hỏi gần nhất
recent = normalized[-2:]  # ← thay vì HISTORY_MAX_MESSAGES (6)
```

### Option C: Dùng Gemini context cache cho system instruction

System instruction (~1,500 tokens) được gửi lại **mỗi request**. Nếu dùng [Gemini Context Cache](https://ai.google.dev/gemini-api/docs/context-caching):

```
Trước: system prompt gửi lại mỗi lần  → 1,500 tokens/câu hỏi
Sau:  system prompt cache 1 lần        → 1,500 tokens chia cho N câu hỏi
```

→ Giảm ~1,400 tokens/câu hỏi (chỉ cần gửi `cache_token_count`).

**Cách implement:**

1. Gọi `models.generateContent` với `cachedContent` parameter cho system instruction
2. Hoặc dùng LangChain + Gemini LangChain adapter có hỗ trợ cache

---

## Constants liên quan

| Constant                         | Giá trị hiện tại | Mô tả                                 |
| -------------------------------- | ---------------- | ------------------------------------- |
| `HISTORY_MAX_MESSAGES`           | `6`              | Số cuộc hỏi-đáp gửi vào context       |
| `HISTORY_SUMMARY_TRIGGER`        | `12`             | Trigger summarize khi vượt N cuộc hỏi |
| `HISTORY_SUMMARY_ITEMS`          | `6`              | Số cuộc hỏi cũ hơn để summarize       |
| `HISTORY_SUMMARY_MAX_LINE_CHARS` | `200`            | Max chars mỗi dòng trong history      |

Tất cả định nghĩa ở đầu file `app/agents/graph.py`.

---

## Kiểm tra sau khi re-enable

```bash
# Khởi động lại backend
uvicorn app.main:app --reload

# Gửi 5 câu hỏi trong cùng session, kiểm tra log:
# grep "history_recent" logs/app.log
# → mỗi câu hỏi tiếp theo phải tăng history_recent = 1, 2, 3...
```

**Token sau khi re-enable (ước tính):**

```
Câu 1:  ~2,100 tokens
Câu 5:  ~4,000 tokens  (history: 4 cuộc hỏi × ~200 chars/câu)
Câu 20: ~11,000 tokens (vẫn trong context 1M tokens)
Câu 50: ~27,000 tokens (bắt đầu có vấn đề)
```

**Khuyến nghị:** Dùng Option A (chỉ user questions) + Gemini context cache → tiết kiệm ~70% token mà vẫn giữ được ngữ cảnh.
