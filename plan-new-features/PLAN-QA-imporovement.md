# Legal RAG Chatbot — Full Technical Plan (QA + RAG + Learning System)

---

## 📋 TÓM TẮT NHANH (Executive Summary)

> Phần này tóm gọn ý tưởng chính cho dễ hiểu — chi tiết kỹ thuật xem các mục bên dưới.

### Vấn đề

Hệ thống RAG thuần (chỉ tìm tài liệu luật, LLM tự sinh câu trả lời) có 3 nhược điểm:

- Câu trả lời không ổn định (phụ thuộc chất lượng tìm kiếm từng lần)
- Chi phí LLM cao (phải nhồi nhiều tài liệu dài)
- Không học hỏi được từ câu hỏi thực tế của người dùng

### Giải pháp: Truy xuất Phân tầng (Tiered Retrieval)

Thay vì tìm thẳng vào tài liệu luật, hệ thống đi qua **3 lớp**:

```
Câu hỏi User
     │
     ▼
[Lớp 1] QA Lookup → Tìm trong bộ Hỏi-Đáp chuẩn đã được Admin biên soạn
     │
     ├─ Điểm cao (≥ 0.92) → Dùng ngay QA chuẩn → LLM trả lời (nhanh + chính xác)
     ├─ Điểm trung (0.75–0.92) → Kết hợp QA chuẩn + tài liệu luật
     └─ Điểm thấp (< 0.75) → Bỏ qua QA, chạy RAG thuần trên tài liệu luật
     │
[Lớp 3] Query Log → Ghi nhận câu hỏi bị trượt để Admin bổ sung QA sau
```

### 3 Thành phần chính cần xây dựng

| Thành phần                  | Là gì?                                         | Ai dùng?                   |
| --------------------------- | ---------------------------------------------- | -------------------------- |
| **Bộ QA chuẩn** (`ccmg_qa`) | Kho Câu hỏi–Đáp án đã kiểm duyệt               | Admin tạo, Chatbot dùng    |
| **Query Log**               | Nhật ký câu hỏi + kết quả truy xuất            | Hệ thống tự ghi, Admin xem |
| **Admin Dashboard**         | Giao diện import Excel, duyệt QA, xem thống kê | Admin vận hành             |

### Vòng lặp cải tiến (Flywheel)

```
User hỏi → Không tìm được QA → Ghi vào Query Log
                                        ↓
                         Admin xem → Soạn câu trả lời chuẩn
                                        ↓
                         Thêm vào bộ QA → Lần sau trả lời tốt hơn
```

### Lộ trình 5 tuần

| Phase                  | Nội dung                        |
| ---------------------- | ------------------------------- |
| **Phase 1** (Tuần 1)   | Tạo DB QA + Tool import Excel   |
| **Phase 2** (Tuần 1–2) | Tích hợp QA node vào LangGraph  |
| **Phase 3** (Tuần 2–3) | Xây dựng Admin API              |
| **Phase 4** (Tuần 3–4) | Giao diện Admin Streamlit       |
| **Phase 5** (Tuần 4+)  | Monitoring & tối ưu ngưỡng điểm |

---

## 🔍 KARPATHY REVIEW — Simplicity First

> Áp dụng [Karpathy Guidelines](.agents/skills/karpathy-guidelines/SKILL.md): "Minimum code that solves the problem. Nothing speculative."

### ❌ Điểm Overengineered trong Plan hiện tại

| Phần                                                                    | Vấn đề                                                        | Karpathy nói gì                                         |
| ----------------------------------------------------------------------- | ------------------------------------------------------------- | ------------------------------------------------------- |
| **3 ngưỡng điểm** (0.92 / 0.75 / fallback)                              | Chưa có dữ liệu thực để chọn ngưỡng — đây là assumption       | "State your assumptions. Ask."                          |
| **State Machine 3 trạng thái** (pending/approved/rejected + deprecated) | `deprecated` = pending mới → không cần trạng thái riêng       | "No abstractions for single-use code"                   |
| **Phase 5: Flywheel Loop, Analytics**                                   | Tính năng chưa được yêu cầu, chưa cần ở V1                    | "No features beyond what was asked"                     |
| **`merge_context` node riêng**                                          | Logic merge chỉ dùng 1 lần, có thể làm thẳng trong `generate` | "No abstractions for single-use code"                   |
| **`query_normalized` field**                                            | Thêm việc normalize query mà chưa rõ dùng để làm gì trong V1  | "No 'flexibility' that wasn't requested"                |
| **Test Plan 3 lớp** (Unit/Integration/E2E)                              | 20+ test cases cho V1 là quá nhiều — dễ thành test-theater    | "If you write 200 lines and it could be 50, rewrite it" |

### ✅ Phiên bản MVP thực sự cần (V1)

Chỉ cần **3 thứ** để chứng minh ý tưởng hoạt động:

```
1. Tạo ccmg_qa collection + import Excel → verify: search trả đúng kết quả
2. Thêm qa_lookup node vào LangGraph (2 mức: hit/miss) → verify: chatbot dùng QA khi score cao
3. Admin CRUD API cơ bản (list, approve, reject) → verify: QA approved mới xuất hiện
```

**Bỏ qua ở V1:**

- ~~`query_log` phức tạp~~ → chỉ cần log đơn giản (query + qa_hit: bool)
- ~~`context_weak` mode (0.75–0.92)~~ → bắt đầu với 2 mode: hit hoặc fallback
- ~~Admin Streamlit UI~~ → dùng API trực tiếp / Swagger trước
- ~~Phase 5 Monitoring / Flywheel~~ → làm sau khi V1 chạy được
- ~~`deprecated` state~~ → dùng lại `pending` khi luật thay đổi
- ~~`merge_context` node riêng~~ → merge logic viết thẳng trong node `generate`
- ~~`query_normalized` field~~ → bỏ khỏi `query_log` schema, không cần ở V1
- ~~`top_k=5`~~ → dùng `top_k=3` nhất quán toàn plan (đủ context, không phình prompt)

### 🎯 Tiêu chí thành công rõ ràng (Verifiable)

```
Phase 1 done khi: POST /admin/qa/import-excel → search_qa trả về top-3 kết quả đúng
Phase 2 done khi: Chat "điều kiện cấp chứng chỉ môi giới" → response dùng QA answer (log qa_hit=True)
Phase 3 done khi: Approve QA → QA đó xuất hiện trong search; Reject → không xuất hiện
```

---

# 0. Tư duy giải quyết vấn đề

## 0.1 Nhận diện & Xác định vấn đề

### Vấn đề cốt lõi

Hệ thống RAG thuần có các hạn chế:

- ❌ Trả lời không ổn định (phụ thuộc context retrieval)
- ❌ Tốn chi phí (prompt dài, nhiều document)
- ❌ Không học được từ user
- ❌ Không tận dụng tri thức đã biết

---

### Vấn đề mở rộng

Khi scale:

- ❌ Không biết user đang hỏi gì nhiều nhất
- ❌ Không biết QA thiếu ở đâu
- ❌ Không update được QA khi luật thay đổi
- ❌ Admin không có công cụ cải thiện hệ thống

---

## 0.2 Phân tích nguyên nhân

### Nguyên nhân chính

1. Không có layer tri thức ổn định (QA curated)
2. Không có hệ thống logging để học (query_log)
3. | Không                           | Vấn đề                                         | Hệ quả |
   | ------------------------------- | ---------------------------------------------- | ------ |
   | Trả lời không ổn định           | Retrieval quality dao động theo query phrasing |
   | Tốn chi phí LLM                 | Prompt dài, nhiều document mỗi lần             |
   | Không học được từ user          | Query log không được tận dụng                  |
   | Không tận dụng tri thức đã biết | Câu hỏi lặp lại → retrieval lặp lại            |

### Giải pháp: Tiered Retrieval

```
Layer 1: QA Lookup (fast, curated, authoritative)
    ↓ (nếu không match)
Layer 2: RAG (general-purpose, fallback)
    ↓ (mọi query)
Query Log (learning loop)
```

### Đo lường thành công

- QA Hit Rate: % query dùng QA answer thay vì RAG generate
- RAG Fallback Rate: % query phải fallback sang RAG
- Retry Rate: % query cần rewrite_query
- Số QA mới được thêm mỗi tuần

---

## 2. Architecture Decision

### 2.1 Collection Design

| Collection | Vector model  | Dimension | Nội dung                                 | Search type                     |
| ---------- | ------------- | --------- | ---------------------------------------- | ------------------------------- |
| `ccmg`     | `BAAI/bge-m3` | 1024-dim  | Law chunks (Luật Đất đai, Luật Nhà ở...) | Hybrid (dense + BM25 + ColBERT) |
| `ccmg_qa`  | `BAAI/bge-m3` | 1024-dim  | QA pairs (câu hỏi chuẩn + đáp án)        | **Dense only** (simple, fast)   |

- Cùng 1 embedding model → chỉ load 1 model, không phải load 2 lần.
- `ccmg_qa` dùng **dense search thuần** (không hybrid, không rerank) vì QA questions đã được curate → không cần ColBERT phức tạp.
- Score giữa 2 collection **không so sánh trực tiếp** (khác nội dung, khác retrieval method).

### 2.2 State Machine: 3 States

```
                  ┌─────────────────────────────────────┐
                  │                                     │
                  ▼                                     │
             ┌─────────┐                               │
    create   │ pending │ ◄────────────────────────────┐ │
    ──────▶  └────┬────┘                              │ │
                  │                                   │ │
         ┌────────┴────────┐                          │ │
         │                 │                          │ │
         ▼                 ▼                          │ │
   ┌──────────┐       ┌──────────┐                    │ │
   │ approved │       │ rejected │ ───────────────────┘ │
   └────┬─────┘       └──────────┘           recheck   │
        │                                          ▲   │
        │ deprecate                               │   │
        │ (khi luật thay đổi)                    │   │
        └──────────────────────────────────────────┘
```

| State      | Ý nghĩa                       | Có upsert Qdrant?            |
| ---------- | ----------------------------- | ---------------------------- |
| `pending`  | Mới tạo / chờ review          | Không (chờ approve mới push) |
| `approved` | Đã duyệt, phục vụ production  | **Có**                       |
| `rejected` | Không đạt, giữ lại để recheck | Không                        |

### 2.3 Chunk ID for QA

- **Source of truth**: MongoDB `_id` (ObjectId) — admin import Excel → batch insert MongoDB → có ObjectId.
- **Qdrant point_id**: MongoDB `_id` (string) — vì MongoDB insert trước → ObjectId có sẵn → upsert vào Qdrant với `qdrant_id = str(ObjectId)`.
- **Idempotent**: Re-upload cùng QA → same ObjectId → same Qdrant point_id → upsert, không duplicate.

---

## 3. Data Layer

### 3.1 `qa_collection` (MongoDB)

```json
{
  "_id": "ObjectId",

  "question": "Điều kiện cấp chứng chỉ hành nghề môi giới BĐS là gì?",
  "answer": "Theo Điều 61 Luật KDBĐS 2023, tổ chức/cá nhân kinh doanh dịch vụ môi giới BĐS phải đáp ứng: (1) có chứng chỉ hành nghề; (2) có đăng ký kinh doanh ngành môi giới BĐS; (3) không thuộc các trường hợp bị cấm.",

  "review_status": "pending | approved | rejected",

  "synced_to_qdrant": false,
  "qdrant_id": null,

  "metadata": {
    "law_id": "LKDBDS2023",
    "article_no": "61",
    "clause_no": "1",
    "effective_date": "2025-01-01",
    "expiry_date": null,
    "created_at": "2026-04-01",
    "updated_at": "2026-04-07",
    "created_by": "admin",
    "tags": ["chứng chỉ", "môi giới", "điều kiện"]
  }
}
```

### 3.2 `query_log` (MongoDB)

> ⚠️ **V1 Decision:** `query_normalized` đã bỏ (Karpathy: không cần flexibility chưa được yêu cầu). Chỉ log những gì cần thiết để admin biết QA nào đang bị miss.

```json
{
  "_id": "ObjectId",

  "query": "điều kiện cấp chứng chỉ môi giới BĐS",

  "qa_results": {
    "top_score": 0.82,
    "top_qa_id": "ObjectId",
    "qa_hit": false
  },

  "rag_results": {
    "top_score": 0.91,
    "retrieved_docs_count": 5
  },

  "session_id": "...",
  "user_id": "...",
  "created_at": "2026-04-07T10:30:00Z"
}
```

> **Key insight đơn giản hóa cho V1**: Chỉ ghi `qa_hit: bool` (đánh dấu dùng QA hay không) thay vì 2 flag `used_qa` + `used_as_context`. Admin có thể filter `qa_hit=false` để thấy các query bị miss — đủ cho Flywheel Loop.

### 3.3 Phân biệt 3 data layer

| Data            | Vai trò         | Ai viết?         | Lưu trữ          |
| --------------- | --------------- | ---------------- | ---------------- |
| `chat_sessions` | Hội thoại user  | Hệ thống tự động | MongoDB          |
| `query_log`     | Để hệ thống học | Hệ thống tự động | MongoDB          |
| `qa_collection` | Tri thức chuẩn  | Admin tạo/duyệt  | MongoDB + Qdrant |

---

## 4. QA Retrieval Flow

### 4.1 Decision Logic

```python
def handle_legal_query(query: str) -> QueryResult:
    # Layer 1: QA lookup — top_k=3 (nhất quán toàn plan)
    qa_results = qa_search(query, top_k=3)

    # Decision: score >= 0.92 → dùng QA context trực tiếp, bỏ qua RAG
    if qa_results.top_score >= 0.92:
        return QueryResult(
            qa_context=qa_results.top_3,
            mode="direct",
            qa_hit=True
        )

    # Decision: 0.75 <= score < 0.92 → dùng QA làm context bổ sung + chạy thêm RAG
    if qa_results.top_score >= 0.75:
        return QueryResult(
            qa_context=qa_results.top_3,
            mode="context_weak",
            qa_hit=False
        )

    # Decision: score < 0.75 → fallback RAG thuần
    return QueryResult(
        qa_context=None,
        mode="rag_only",
        qa_hit=False
    )
```

> **Lý do dùng top_k=3:**  
> Đủ context để LLM tự chọn best match, không phình prompt. Thống nhất với `qa_top_k=3` trong `settings.py`.

### 4.2 Integration với LangGraph

Thêm node mới vào graph, chạy **tuần tự (Sequential)**:

```
classify_query
    │
    ├── greeting ──▶ generate_greeting ──▶ finalize
    ├── general_chat ──▶ generate_general_chat ──▶ finalize
    │
    └── mcq / lookup / concept
            │
            ▼
        qa_lookup (node mới)
            │
            ▼
       route_after_qa (conditional edge)
            |
            +-- "direct" (>= 0.92) -------> generate ──▶ finalize
            |     (Bo qua retrieve + grade_docs)                           ^
            |                                                               |
            +-- "context_weak" (0.75-0.92) --> retrieve -> grade_docs -----+
            |                                                               |
            +-- "rag_only" (< 0.75) -------> retrieve -> grade_docs -------+
```

**Workflow:**

- Mode `direct` (score >= 0.92): Bỏ qua `retrieve` + `grade_docs`. Node `generate` nhận `qa_context` từ state, đặt `docs_relevant=True` nội bộ.
- Mode `context_weak` (0.75–0.92): Chạy `retrieve` (RAG) thêm. Node `generate` merge `qa_context` + `retrieved_docs` (QA context ưu tiên trước).
- Mode `rag_only` (< 0.75): Bỏ qua QA, chạy `retrieve` (RAG) bình thường.

> ⚠️ **Lưu ý**: `qa_context` không bị reset khi `rewrite_query` — chỉ `retrieved_docs` được thay mới sau mỗi retry.

### 4.3 CCMGState mở rộng và State Reset

```python
class CCMGState(TypedDict):
    # ... existing fields ...

    # QA-related fields
    qa_results: list[dict]          # top-3 QA results from qa_lookup
    qa_mode: str                    # "direct" | "context_weak" | "rag_only" | None
    qa_hit: bool                    # True nếu QA được dùng trực tiếp (mode=direct)
    qa_context: list[dict]          # Cùng format với retrieved_docs (xem 4.3b)
```

**State Wiper/Reset:**
Tại node gốc `extract_query` trong `graph.py`, trả về giá trị rỗng cho các biến QA để đảm bảo phiên hỏi trước không kẹt lại:

```python
def extract_query(state: CCMGState) -> dict:
    # ... logic sanitize ...
    return {
        "query": query,
        "retrieval_retry": 0,
        "qa_results": [],
        "qa_mode": None,
        "qa_hit": False,
        "qa_context": []
    }
```

### 4.3b Định nghĩa format `qa_context` item

`qa_context` **phải cùng format với `retrieved_docs`** để tái dùng được logic trong node `generate`:

```python
# Mỗi item trong qa_context:
{
    "id": str,                  # MongoDB ObjectId (string)
    "content": str,             # question + "\n\n" + answer
                                # — format để LLM hiểu ngữ cảnh
    "score": float,             # Dense similarity score từ Qdrant (0.0–1.0)
    "metadata": {
        "law_id": str,          # Ví dụ: "LKDBDS2023"
        "article_no": str,      # Ví dụ: "61"
        "exact_citation": str,  # Ví dụ: "QA — Điều 61 LKDBDS2023"
        "source": "qa_collection"  # Đánh dấu nguồn là QA
    }
}
```

### 4.4 Cập nhật node `generate` nhận `qa_context`

> ⚠️ **Critical — phải sửa trước khi code**: Node `generate` hiện có guard `if not docs or not docs_relevant → fallback`. Nếu mode `direct` bỏ qua `retrieve`, `retrieved_docs` sẽ rỗng → chatbot luôn trả về lỗi. Bắt buộc phải update `generate` trước.

```python
def generate(state: CCMGState) -> dict:
    qa_mode   = state.get("qa_mode")
    qa_context = state.get("qa_context", [])
    rag_docs   = state.get("retrieved_docs", [])

    # Mode direct: chỉ dùng QA context, bỏ qua rag_docs
    if qa_mode == "direct" and qa_context:
        docs         = qa_context
        docs_relevant = True           # QA curated luôn được coi là relevant

    # Mode context_weak: kết hợp QA context + RAG docs
    elif qa_mode == "context_weak" and qa_context:
        docs         = qa_context + rag_docs  # QA ưu tiên trước
        docs_relevant = state.get("docs_relevant", True)

    # Mode rag_only hoặc fallback
    else:
        docs         = rag_docs
        docs_relevant = state.get("docs_relevant", False)

    if not docs or not docs_relevant:
        return {"generation": "xin lỗi hiện tại tôi chưa có đủ dữ liệu để trả lời câu hỏi của bạn"}

    # ... phần còn lại giữ nguyên (sort, prepare_docs, build_prompt...)
```

### 4.5 QA Search (Dense only) & Xử lý nhiễu MCQ

> 💡 **Thiết kế Xử lý Truy vấn MCQ (Noise Reduction):**  
> Khi User đặt câu hỏi MCQ (vd: _"Câu 1: Ai cấp sổ đỏ? A. Sở B. Bộ C. Phường D. Quận"_), các phương án A/B/C/D là nhiễu lớn khiến dense score giảm mạnh, query có thể rơi vào nhóm `< 0.75` dù QA DB có câu hỏi tương tự.
>
> **Giải pháp V1 — Regex Extract (không dùng LLM để giảm latency):**
> Tại đầu node `qa_lookup`, nếu `query_type == "mcq"`, dùng regex để extract phần câu hỏi chính trước các phương án:

```python
import re

def _extract_mcq_core_question(query: str) -> str:
    """
    Extract câu hỏi lõi từ MCQ string, loại bỏ phương án A/B/C/D.
    Nếu không detect được MCQ pattern, trả về query gốc.
    """
    # Pattern: tìm câu hỏi trước phương án đầu tiên (A. / A) / a.)
    mcq_split = re.split(
        r'\n?\s*[Aa][.\)]\s+|\n?\s*[Aa]\s*\.',
        query,
        maxsplit=1
    )
    if len(mcq_split) > 1:
        core = mcq_split[0].strip()
        # Loại prefix "Câu N:" nếu có
        core = re.sub(r'^[Cc]âu\s*\d+[:.\s]+', '', core).strip()
        return core if core else query
    return query


# Sử dụng trong node qa_lookup:
def qa_lookup(state: CCMGState) -> dict:
    query = state["query"]
    query_type = state.get("query_type", "")

    # MCQ noise reduction: chỉ embed phần câu hỏi, không embed cả phương án
    search_query = _extract_mcq_core_question(query) if query_type == "mcq" else query

    results = qa_search_service.search(search_query, top_k=settings.qa_top_k)
    # ... xử lý tiếp
```

```python
# app/services/qa_search_service.py
def search_qa(
    self,
    query: str,
    top_k: int = 3,      # top_k=3 nhất quán với settings.qa_top_k
) -> list[QASearchResult]:
    """
    Dense-only search trên ccmg_qa collection.
    — Không hybrid, không rerank (QA đã curated)
    — Lấy tất cả kết quả, filter theo threshold sau
    """
    vector = self.dense_model.encode(query)  # BAAI/bge-m3 (tái dùng _hybrid_dense_model)
    results = self.qdrant_client.query_points(
        collection_name=settings.qdrant_qa_collection,
        query=vector,
        using="dense",
        limit=top_k,
        with_payload=True,
    )
    return [
        QASearchResult(
            qa_id=str(point.id),
            question=point.payload.get("question", ""),
            answer=point.payload.get("answer", ""),
            score=point.score,
            metadata=point.payload.get("metadata"),
        )
        for point in results.points
    ]
```

---

## 5. Admin Workflow

### 5.1 Tạo QA mới (Excel Import)

> ✅ **Quy tắc quan trọng**: Upsert Qdrant **chỉ xảy ra khi Admin approve**, không phải khi import. Lý do: nếu upsert ngay lúc `pending`, chatbot có thể search ra QA chưa được kiểm duyệt — ảnh hưởng chất lượng.

```
Admin upload Excel
        │
        ▼
  Validate format
  (question, answer, law_id, article_no, effective_date, tags)
        │
        ▼
  Batch insert MongoDB → review_status = "pending"
  synced_to_qdrant = false, qdrant_id = null
        │
        ▼
  Trả về list ObjectId đã insert
  (✔️ STOP — chưa đụng Qdrant)
```

### 5.2 Review & Approve

```
Admin mở dashboard → xem list pending QA
        │
        ├── Edit answer / metadata
        ├── Preview: test search thử với sample queries
        │
        ▼
  Approve: POST /admin/qa/{id}/approve
        │
        ▼
  1. Update review_status = "approved" trong MongoDB
        │
        ▼
  2. Embed question với BAAI/bge-m3
        │
        ▼
  3. Upsert vector vào Qdrant (point_id = str(MongoDB _id))
        │
        ▼
  4. Update synced_to_qdrant = true, qdrant_id = str(_id)

  OR

  Reject: POST /admin/qa/{id}/reject
        review_status = "rejected"
        (giữ lại trong MongoDB để recheck sau)
        (Không cần làm gì với Qdrant — chưa upsert)
```

### 5.3 Excel Format (Chuẩn theo Data Test hiện tại)

Hệ thống tái sử dụng cấu trúc file Excel đánh giá hiện hành (VD: `(CTS) Đánh giá và tổng hợp...xlsx`). Các cột quan trọng cần parse:

| Column Header        | Map to DB Field           | Ý nghĩa                                                                       |
| -------------------- | ------------------------- | ----------------------------------------------------------------------------- |
| `Câu hỏi`            | `question`                | Nội dung câu hỏi gốc                                                          |
| `Đáp án`             | `answer_options`          | Các phương án A, B, C, D (Dùng để concat vào question khi embed)              |
| `Đáp án đúng`        | `metadata.correct_letter` | Phương án đúng (A, B, C, D, ĐÚNG, SAI)                                        |
| `Chốt đáp án`        | **`answer`**              | **Nguồn chính cho field `answer`** — giải thích đã kiểm duyệt, căn cứ pháp lý |
| `Người giải lần đầu` | (bỏ qua)                  | Chỉ dùng tham khảo nếu `Chốt đáp án` trống — ưu tiên thấp hơn                 |
| `Thuật ngữ`          | `metadata.term_label`     | Từ khóa/thuật ngữ pháp lý liên quan                                           |
| `Nội dung thuật ngữ` | `metadata.term_content`   | Ý nghĩa thuật ngữ                                                             |

**Logic lấy `answer`:** `Chốt đáp án` → nếu trống → fallback `Người giải lần đầu`.

**Khi embed:** `question_vector` = Embed(`Câu hỏi` + `\n` + `Đáp án`).

### 5.4 Luật thay đổi → Deprecate QA

```
Admin phát hiện luật thay đổi (thông báo / tự theo dõi)
        │
        ▼
  Tìm tất cả QA liên quan:
  db.qa_collection.find({ "metadata.law_id": "LDD2024", "review_status": "approved" })
        │
        ▼
  Đánh dấu: review_status = "pending" (cần re-review)
        │
        ▼
  Admin review từng câu:
  ├── Còn đúng → giữ approved
  ├── Sai / lỗi thời → reject + ghi expiry_date
  └── Cần sửa → edit + giữ pending cho đến khi đúng
```

---

## 6. Flywheel Loop

```
┌──────────────┐
│  User Query  │
└──────┬───────┘
       │
       ▼
┌──────────────────┐    no QA     ┌─────────────┐
│   QA Lookup      │────────────▶ │  Query Log  │
│  (ccmg_qa)       │              │ (MongoDB)   │
└────────┬─────────┘              └──────┬──────┘
         │                                  │
         │ QA miss / low score              │
         │                                  ▼
         │                          ┌──────────────┐
         │                          │ Admin Review │
         │                          │ (Dashboard)  │
         │                          └──────┬───────┘
         │                                 │
         │ Promote to QA                    │
         ▼                                 ▼
┌──────────────────────────────────────────────┐
│           qa_collection (MongoDB)             │
│              review_status=approved           │
└────────────────────┬─────────────────────────┘
                     │
                     ▼
              Qdrant ccmg_qa
              (upsert với ObjectId)
                     │
                     ▼
         Better QA → Better Hit Rate
```

---

## 7. Implementation Phases

### Phase 1: Data Layer & Data Ingestion (Import Excel) (Tuần 1)

- [ ] Settings đã có sẵn: `qdrant_qa_collection`, `qa_top_k=3`, `qa_score_threshold=0.92`, `qa_context_threshold=0.75` trong `app/config/settings.py` (✔️ không cần thêm)
- [ ] Schema `app/schemas/qa.py` đã được tạo (✔️ không cần tạo lại)
- [ ] Tạo collection `ccmg_qa` trên Qdrant (BAAI/bge-m3, 1024-dim, **dense-only** — không BM25, không ColBERT)
- [ ] Xây dựng `app/scripts/import_excel_to_qa.py`:
  - Đọc Excel bằng `openpyxl`, mapping các cột: `Câu hỏi`, `Đáp án` (A/B/C/D), `Đáp án đúng`, **`Chốt đáp án` → `answer`** (fallback `Người giải lần đầu` nếu trống)
  - Embed `Câu hỏi + "\n" + Đáp án` bằng `BAAI/bge-m3` (tái dùng `_hybrid_dense_model` đã load trong `graph.py`)
  - Insert batch vào MongoDB (`qa_collection`) với `review_status="pending"`, `synced_to_qdrant=false`
  - **❌ KHÔNG upsert Qdrant ở bước này** — chỉ insert MongoDB
- [ ] Tạo `app/repositories/qa_repo.py`:
  - `insert_batch(qa_list)` — batch insert vào MongoDB
  - `update_status(id, status)` — thay đổi review_status
  - `find_by_law_id(law_id)` — để deprecate theo luật
  - Tạo MongoDB indexes: `review_status`, `metadata.law_id`, `synced_to_qdrant`
- [ ] Tạo `app/repositories/query_log_repo.py`:
  - `insert_log(query, qa_hit, qa_score, session_id)` — log đơn giản
- [ ] Tạo `app/services/qa_search_service.py` (dense-only search trên `ccmg_qa`)

### Phase 2: LangGraph Integration (Tuần 1-2)

- [ ] Thêm `qa_results`, `qa_mode`, `qa_hit`, `qa_context` vào `CCMGState` trong `graph.py`
- [ ] Thêm state wiper trong `extract_query`: reset 4 field QA về giá trị mặc định
- [ ] Tạo node `qa_lookup`: gọi `qa_search_service.search()`, MCQ noise reduction bằng regex
- [ ] Tạo `route_after_qa` conditional edge: `direct` | `context_weak` | `rag_only`
- [ ] **Cập nhật node `generate`**: nhận `qa_context` từ state, merge với `retrieved_docs` theo mode (xem Section 4.4)
- [ ] **KHÔNG** tạo node `merge_context` riêng — merge logic viết thẳng trong `generate`
- [ ] Thêm query logging ở node `finalize`: gọi `query_log_repo.insert_log()`
- [ ] Update `app/dependencies.py`: register `QASearchService`, `QARepo`, `QueryLogRepo`

### Phase 3: Admin API (Tuần 2-3)

- [ ] `POST /admin/qa/import-excel` — upload + batch insert
- [ ] `GET /admin/qa/` — list với filter (status, law_id)
- [ ] `PUT /admin/qa/{id}` — edit QA
- [ ] `POST /admin/qa/{id}/approve` — approve
- [ ] `POST /admin/qa/{id}/reject` — reject
- [ ] `POST /admin/qa/{id}/recheck` — rejected → pending
- [ ] `GET /admin/query-log/` — xem query log
- [ ] `POST /admin/qa/deprecate-by-law` — mass deprecate khi luật thay đổi

### Phase 4: Admin Streamlit UI (Tuần 3-4)

- [ ] Repository: Xử lý Streamlit như 1 client độc lập hoàn toàn (independent client), kết nối qua FastAPI.
- [ ] QA management page (list, search, edit, approve/reject)
- [ ] Query log dashboard (top missed queries, qa_hit rate)
- [ ] Excel import/export UI
- [ ] Deprecate flow UI

### Phase 5: Monitoring & Flywheel (Tuần 4+)

- [ ] Analytics: qa_hit_rate, rag_fallback_rate, qa_score_distribution
- [ ] Priority queue: gợi ý QA mới từ query_log miss
- [ ] Auto-notification khi luật thay đổi (optional)

---

## 8. Test Plan

### 8.1 Unit Tests (không cần live services)

**`tests/test_qa_decision.py`**

```python
# QA Decision Logic
test_qa_score_092_above_returns_qa_context
test_qa_score_075_above_returns_qa_context_weak
test_qa_score_below_075_returns_rag_only
test_qa_empty_results_returns_rag_only
test_qa_top_k_always_3_regardless_of_threshold
```

**`tests/test_qa_state_machine.py`**

```python
test_pending_to_approved_transition
test_pending_to_rejected_transition
test_rejected_can_recheck_to_pending
test_approved_deprecate_to_pending
test_synced_to_qdrant_true_after_approve
```

**`tests/test_qa_repo.py`**

```python
test_batch_insert_creates_pending_qa
test_upsert_qdrant_idempotent
test_find_by_law_id_filters_correctly
test_deprecate_by_law_id_sets_pending
```

**`tests/test_query_log.py`**

```python
test_log_creates_document
test_log_qa_hit_is_true_when_score_above_092
test_log_qa_used_as_context_when_score_between_075_092
test_normalized_query_is_stored
```

### 8.2 Integration Tests (cần Qdrant live)

```python
test_qa_search_returns_top_5
test_qa_search_threshold_092_mode
test_qa_upsert_no_duplicates  # same ObjectId → upsert, not insert
test_law_collection_still_works_after_qa_added
test_multi_collection_search_isolation  # ccmg ≠ ccmg_qa
```

### 8.3 E2E Tests (với mock LLM)

```python
test_chat_flow_with_qa_context  # mock LLM, check QA context passed
test_chat_flow_rag_fallback      # mock LLM, check RAG docs passed
test_query_logged_every_request  # assert query_log collection grows
```

---

## 9. Environment Variables

```env
# ==================== QA Collection ====================
QDRANT_QA_COLLECTION=ccmg_qa

# ==================== QA Embedding (BAAI/bge-m3) ====================
# Dùng CHUNG model với law collection (không load riêng)
EMBEDDING_MODEL=BAAI/bge-m3
EMBEDDING_DEVICE=cuda  # cuda | cpu
EMBEDDING_BATCH_SIZE=128

# ==================== QA Search ====================
QA_TOP_K=3
QA_SCORE_THRESHOLD=0.92
QA_CONTEXT_THRESHOLD=0.75
```

---

## Appendix A: Pseudo Code — Full Query Flow

```python
def handle_legal_query(query: str, session_id: str):
    # 1. QA Lookup
    qa_raw = qa_search(query, top_k=3)
    qa_scores = [r.score for r in qa_raw]
    top_qa_score = max(qa_scores) if qa_scores else 0.0

    # 2. QA Decision
    if top_qa_score >= 0.92:
        qa_mode = "direct"
        qa_hit = True
        qa_context = qa_raw  # top-5 đều đưa vào context
    elif top_qa_score >= 0.75:
        qa_mode = "context_weak"
        qa_hit = False
        qa_context = qa_raw  # vẫn đưa vào context, nhưng đánh dấu yếu
    else:
        qa_mode = None
        qa_hit = False
        qa_context = []

    # 3. RAG Retrieval (Tuần tự / Cắt giảm nhảy cóc)
    rag_docs = []
    if qa_mode in ["context_weak", "rag_only"] or qa_mode is None:
        rag_docs = retrieve_law_docs(query, top_k=10)

    # 4. Merge context
    merged = merge_qa_and_rag(qa_context, rag_docs, qa_mode)

    # 5. Generate
    answer = llm.generate(query, merged)

    # 6. Log
    query_log.insert({
        "query": query,
        "qa_results": {
            "top_score": top_qa_score,
            "all_scores": qa_scores,
            "used_qa": qa_hit,
            "used_as_context": qa_mode is not None,
            "used_rag": True,
        },
        "rag_results": {
            "top_score": rag_docs[0].score if rag_docs else None,
            "retrieved_docs_count": len(rag_docs),
        },
        "session_id": session_id,
    })

    return answer
```

---

## Appendix B: Risk Register

| Risk                                                                          | Likelihood | Impact | Mitigation                                      |
| ----------------------------------------------------------------------------- | ---------- | ------ | ----------------------------------------------- |
| QA answer sai nhưng score cao → LLM vẫn dùng                                  | Medium     | High   | Human review bắt buộc trước approve             |
| BAAI/bge-m3 kém hiệu quả hơn paraphrase-vietnamese-law cho tiếng Việt pháp lý | Medium     | Medium | Benchmark trước khi deploy, có thể switch model |
| QA collection grow không kiểm soát (spam)                                     | Low        | Medium | Chỉ admin import, không user-generated          |
| MongoDB ObjectId không stable khi restore                                     | Low        | Low    | Dùng UUID5(question) làm backup point_id        |

---

## Appendix C: Re-embed Law Chunks Protocol (Đã bỏ qua)

> ⚠️ **Update:** Hiện tại dự án đã sử dụng model `BAAI/bge-m3` cho toàn bộ collection. Do đó, KHÔNG cần phải thực hiện quá trình re-embed này. Chỉ cần thiết lập biến môi trường chuẩn xác cho `QA_EMBEDDING_MODEL=BAAI/bge-m3`.

---

## Appendix D: Open Decisions (resolved)

| Decision                        | Resolution                                                              | Based on                                                                   |
| ------------------------------- | ----------------------------------------------------------------------- | -------------------------------------------------------------------------- |
| Gap threshold cho top-k đều cao | Không dùng gap threshold — top-k=5 luôn đưa vào context, LLM tự chọn    | User: "tôi bỏ top-k vào context để LLM tự suy luận"                        |
| State machine                   | Option B: `pending` → `approved` / `rejected` (không có draft)          | User: "theo option B"                                                      |
| Embedding model                 | BAAI/bge-m3 chung cho cả 2 collection                                   | User: "dùng BAAI cho cả 2 collection"                                      |
| Admin ưu tiên xem miss type nào | Cả 2 loại, sort by frequency                                            | Deferred → resolved as "show both, sort by frequency"                      |
| QA tạo từ đâu trước             | Option A: Insert MongoDB trước → upsert Qdrant sau                      | User: "optione A"                                                          |
| ObjectId cho Qdrant             | Dùng MongoDB `_id` làm Qdrant point_id (batch insert → ObjectId có sẵn) | User confirmed Option A                                                    |
| Luật thay đổi                   | Admin tự vào sửa; SDBS → list thêm SDBS, admin đánh giá                 | User: "admin sẽ tự vào sửa"                                                |
| Metadata                        | Admin add tất cả metadata (effective_date, expiry_date)                 | User: "admin sẽ add metadata"                                              |
| Admin flow miss detection       | Admin xem query log miss → review QA → viết answer → approve            | User: "admin sẽ check các câu QA khi không được trả lời dựa vào ccmg flow" |
