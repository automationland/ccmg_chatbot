# RAG Pháp Luật Việt Nam — Thiết kế & Quy trình

> Tài liệu tổng kết thiết kế hệ thống RAG (Retrieval-Augmented Generation) cho văn bản pháp luật Việt Nam, bao gồm chiến lược chunking, schema metadata, và quy trình query hoàn chỉnh.

---

## Mục lục

1. [Cấu trúc phân cấp văn bản pháp luật](#1-cấu-trúc-phân-cấp-văn-bản-pháp-luật)
2. [Chiến lược Chunking](#2-chiến-lược-chunking)
3. [Schema Metadata hoàn chỉnh](#3-schema-metadata-hoàn-chỉnh)
4. [Quy tắc xây dựng Content](#4-quy-tắc-xây-dựng-content)
5. [Quy trình Query hoàn chỉnh](#6-quy-trình-query-hoàn-chỉnh)
6. [Thông số Top-K](#7-thông-số-top-k)
7. [RRF Fusion — Giải thích](#8-rrf-fusion--giải-thích)
8. [Quy tắc quyết định nhanh](#9-quy-tắc-quyết-định-nhanh)

---

## 1. Cấu trúc phân cấp văn bản pháp luật

```
Văn bản
  └── Chương
        └── Mục (nếu có)
              └── Điều        ← chunk_type: article
                    └── Khoản ← chunk_type: clause
                          └── Điểm ← chunk_type: point
```

---

## 2. Chiến lược Chunking

### Nguyên tắc: Hierarchical Parent-Child Chunking

```
┌─────────────────────────────────────┐
│  PARENT CHUNK = Điều (toàn bộ)      │  → Trả về cho LLM (ngữ cảnh đầy đủ)
│  ┌─────────────────────────────┐    │
│  │ Child chunk = Khoản / Điểm  │    │  → Dùng để tính similarity score
│  └─────────────────────────────┘    │
└─────────────────────────────────────┘
```

### Quy tắc tạo chunk

| Trường hợp | Số chunk tạo ra |
|---|---|
| Điều không có Điểm | 1 article + N clauses |
| Điều có Điểm | 1 article + N clauses + M points |
| Khoản dài, có nhiều ý | Vẫn giữ nguyên 1 clause chunk |

### So sánh chunk theo Điều vs theo Điểm

| Tiêu chí | Chunk = Điều | Chunk = Điểm/Khoản |
|---|---|---|
| Ngữ nghĩa | ✅ Đầy đủ | ⚠️ Cần prefix ngữ cảnh |
| Kích thước | ⚠️ Không đồng đều | ✅ Nhỏ, đồng đều |
| Precision | ⚠️ Noise nếu Điều dài | ✅ Trỏ chính xác |
| Recall | ✅ Cao | ⚠️ Cần fetch parent |
| **Kết luận** | Dùng làm parent | **Dùng để embed & search** |

---

## 3. Schema Metadata hoàn chỉnh

### chunk_type: `article` (Điều — Parent)

```json
{
  "id": "LNNO2023-D91",
  "content": "Điều 91. [tên điều]. Khoản 1. [...] Khoản 2. [...] Khoản 3. [...]",
  "metadata": {

    "law_id":           "LNNO2023",
    "law_no":           "27/2023/QH15",
    "law_title":        "Luật Nhà ở 2023",

    "issued_date":      "2023-11-27",
    "effective_date":   "2025-08-01",
    "expiry_date":      null,
    "signer":           "Vương Đình Huệ",

    "chapter_number":   5,
    "chapter_title":    "Chương V – NHÀ Ở XÃ HỘI",
    "section":          null,
    "article_no":       91,
    "article_title":    "Cho thuê nhà ở xã hội",
    "clause_no":        null,
    "point_letter":     null,

    "chunk_type":       "article",
    "parent_id":        null,
    "children":         ["LNNO2023-D91-K1", "LNNO2023-D91-K2", "LNNO2023-D91-K3"],
    "siblings":         [],

    "cross_references": ["LNNO2023-D88-K4", "LNNO2023-D88-K5", "LNNO2023-D163"],

    "exact_citation":   "Điều 91 Luật Nhà ở 2023"
  }
}
```

### chunk_type: `clause` (Khoản — Con của Điều)

```json
{
  "id": "LNNO2023-D91-K3",
  "content": "Điều 91. [tên điều]. Khoản 3. Việc cho thuê nhà ở xã hội...",
  "metadata": {

    "law_id":           "LNNO2023",
    "law_no":           "27/2023/QH15",
    "law_title":        "Luật Nhà ở 2023",

    "issued_date":      "2023-11-27",
    "effective_date":   "2025-08-01",
    "expiry_date":      null,
    "signer":           "Vương Đình Huệ",

    "chapter_number":   5,
    "chapter_title":    "Chương V – NHÀ Ở XÃ HỘI",
    "section":          null,
    "article_no":       91,
    "article_title":    "Cho thuê nhà ở xã hội",
    "clause_no":        3,
    "point_letter":     null,

    "chunk_type":       "clause",
    "parent_id":        "LNNO2023-D91",
    "children":         ["LNNO2023-D91-K3-Da", "LNNO2023-D91-K3-Db", "LNNO2023-D91-K3-Dc"],
    "siblings":         ["LNNO2023-D91-K1", "LNNO2023-D91-K2"],

    "cross_references": ["LNNO2023-D88-K4", "LNNO2023-D88-K5", "LNNO2023-D163"],

    "exact_citation":   "Điều 91 khoản 3 Luật Nhà ở 2023"
  }
}
```

### chunk_type: `point` (Điểm — Con của Khoản)

```json
{
  "id": "LNNO2023-D91-K3-Da",
  "content": "Điều 91. [tên điều]. Khoản 3. [intro khoản]. Điểm a. Việc cho thuê...",
  "metadata": {

    "law_id":           "LNNO2023",
    "law_no":           "27/2023/QH15",
    "law_title":        "Luật Nhà ở 2023",

    "issued_date":      "2023-11-27",
    "effective_date":   "2025-08-01",
    "expiry_date":      null,
    "signer":           "Vương Đình Huệ",

    "chapter_number":   5,
    "chapter_title":    "Chương V – NHÀ Ở XÃ HỘI",
    "section":          null,
    "article_no":       91,
    "article_title":    "Cho thuê nhà ở xã hội",
    "clause_no":        3,
    "point_letter":     "a",

    "chunk_type":       "point",
    "parent_id":        "LNNO2023-D91-K3",
    "children":         [],
    "siblings":         ["LNNO2023-D91-K3-Db", "LNNO2023-D91-K3-Dc"],

    "cross_references": ["LNNO2023-D88-K4", "LNNO2023-D88-K5"],

    "exact_citation":   "Điều 91 khoản 3 điểm a Luật Nhà ở 2023"
  }
}
```

### Giải thích từng trường metadata

| Trường | Bắt buộc | Mô tả |
|---|---|---|
| `law_id` | ✅ | ID viết tắt của luật, dùng làm prefix cho chunk ID |
| `law_no` | ✅ | Số hiệu văn bản chính thức |
| `law_title` | ✅ | Tên đầy đủ của luật |
| `issued_date` | ✅ | Ngày ban hành |
| `effective_date` | ✅ | Ngày có hiệu lực (**chú ý: thường khác issued_date**) |
| `expiry_date` | ✅ | Ngày hết hiệu lực, null nếu còn hiệu lực |
| `signer` | ⚠️ | Người ký ban hành |
| `chapter_number` | ✅ | Số thứ tự chương |
| `chapter_title` | ✅ | Tên chương đầy đủ |
| `section` | ⚠️ | Tên mục (nếu có), null nếu không |
| `article_no` | ✅ | Số điều |
| `article_title` | ✅ | Tên điều |
| `clause_no` | ✅ | Số khoản, null nếu chunk_type = article |
| `point_letter` | ✅ | Chữ cái điểm (a/b/c...), null nếu không có |
| `chunk_type` | ✅ | `article` / `clause` / `point` |
| `parent_id` | ✅ | ID chunk cha, null nếu là article |
| `children` | ✅ | Danh sách ID chunk con |
| `siblings` | ✅ | Danh sách ID chunk cùng cấp |
| `cross_references` | ✅ | Danh sách ID các điều/khoản được dẫn chiếu |
| `exact_citation` | ✅ | Chuỗi trích dẫn chuẩn để LLM output |

> ⚠️ **Lưu ý quan trọng**: `effective_date` thường **khác** `issued_date`. Luật thường có độ trễ 6–12 tháng trước khi có hiệu lực. Sai trường này sẽ gây lỗi nghiêm trọng khi filter theo thời gian.

---

## 4. Quy tắc xây dựng Content

```
chunk_type = article  →  Tên Điều + TOÀN BỘ các khoản/điểm
chunk_type = clause   →  Tên Điều + Nội dung Khoản đó
chunk_type = point    →  Tên Điều + Intro Khoản cha + Nội dung Điểm đó
```

**Lý do luôn prefix Tên Điều vào content:**
- Embedding hiểu ngữ cảnh ngay cả khi chunk đứng một mình
- BM25 match được khi query nhắc đến tên điều
- Cross-encoder rerank chính xác hơn khi có đủ ngữ cảnh

**Quy tắc với cross_references:**
- ❌ **KHÔNG** nhúng nội dung điều được dẫn chiếu vào chunk
- ✅ **CHỈ** lưu ID vào `cross_references`, fetch lúc runtime
- Lý do: tránh phình chunk, tránh lệch embedding, đảm bảo Single Source of Truth

---

## 5. Quy trình Query hoàn chỉnh

```
                       USER QUERY
                           │
                           ▼
             ┌─────────────────────────┐
             │      EMBED QUERY        │
             │  text-embedding-3-small │
             └─────────────────────────┘
                           │
               query_vector│
                           │
             ┌─────────────┴──────────────┐
             ▼                            ▼
   ┌──────────────────┐        ┌──────────────────┐
   │  VECTOR SEARCH   │        │   BM25 SEARCH    │
   │  summary_vec     │        │   sparse_vec     │
   │  top-20          │        │   top-20         │
   │  threshold: 0.70 │        │                  │
   └──────────────────┘        └──────────────────┘
             │                            │
             └─────────────┬──────────────┘
                           ▼
             ┌─────────────────────────┐
             │      RRF FUSION         │
             │  score = 1/(60 + rank)  │
             │  ~25-35 unique chunks   │
             │  lấy top-15             │
             └─────────────────────────┘
                           │
                           ▼
             ┌─────────────────────────┐
             │    CROSS-ENCODER        │
             │      RE-RANK            │
             │  (query, content) pair  │
             │  lấy top-5              │
             └─────────────────────────┘
                           │
                           ▼
             ┌─────────────────────────┐
             │   FETCH PARENT CHUNK    │
             │  Khoản → fetch Điều cha │
             │  Điểm  → fetch Khoản cha│
             └─────────────────────────┘
                           │
                           ▼
             ┌─────────────────────────┐
             │  FETCH CROSS_REFERENCES │
             │  retrieve theo ID list  │
             └─────────────────────────┘
                           │
                           ▼
             ┌─────────────────────────┐
             │     BUILD CONTEXT       │
             │  matched chunk          │
             │  + parent content       │
             │  + referenced chunks    │
             │  lấy top-3 vào LLM      │
             └─────────────────────────┘
                           │
                           ▼
             ┌─────────────────────────┐
             │         LLM             │
             │   Generate Answer       │
             │   + exact_citation      │
             └─────────────────────────┘
                           │
                           ▼
                      RESPONSE
```

### Code Pipeline với Prefect

```python
from prefect import flow, task
from qdrant_client.models import ScoredPoint
from sentence_transformers import CrossEncoder
import asyncio

cross_encoder = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")

# ── TẦNG 1: Song song Vector + BM25 ──────────────────────────

@task
async def vector_search(query_vec: list[float], k: int = 20):
    return client.search(
        collection_name="luat_vn",
        query_vector=("summary_vec", query_vec),
        limit=k,
        with_payload=True,
        score_threshold=0.70
    )

@task
async def bm25_search(query: str, k: int = 20):
    sparse_vec = bm25_encoder.encode_queries(query)
    return client.search(
        collection_name="luat_vn",
        query_vector=("bm25_vec", sparse_vec),
        limit=k,
        with_payload=True
    )

# ── TẦNG 2: RRF Fusion ───────────────────────────────────────

@task
def reciprocal_rank_fusion(
    vector_hits: list,
    bm25_hits: list,
    k_rrf: int = 60,
    top_k: int = 15
) -> list:
    rrf_scores = {}

    for rank, hit in enumerate(vector_hits):
        cid = hit.id
        rrf_scores[cid] = rrf_scores.get(cid, 0) + 1 / (k_rrf + rank + 1)

    for rank, hit in enumerate(bm25_hits):
        cid = hit.id
        rrf_scores[cid] = rrf_scores.get(cid, 0) + 1 / (k_rrf + rank + 1)

    all_hits = {}
    for hit in bm25_hits + vector_hits:
        all_hits[hit.id] = hit

    sorted_ids = sorted(rrf_scores, key=rrf_scores.get, reverse=True)[:top_k]

    result = []
    for cid in sorted_ids:
        hit = all_hits[cid]
        hit.score = rrf_scores[cid]
        result.append(hit)
    return result

# ── TẦNG 3: Cross-encoder Re-rank ────────────────────────────

@task
def rerank(query: str, candidates: list, top_k: int = 5) -> list:
    pairs = [(query, hit.payload["content"]) for hit in candidates]
    scores = cross_encoder.predict(pairs)
    ranked = sorted(zip(scores, candidates), key=lambda x: x[0], reverse=True)
    return [hit for _, hit in ranked[:top_k]]

# ── TẦNG 4: Enrich Context ───────────────────────────────────

@task
def enrich_context(hits: list, top_k: int = 3) -> list:
    enriched = []
    for hit in hits[:top_k]:
        meta = hit.payload["metadata"]
        item = {
            "citation": meta["exact_citation"],
            "content": hit.payload["content"],
            "parent_content": None,
            "references": []
        }

        # Fetch parent chunk
        if meta.get("parent_id"):
            parent = client.retrieve(
                collection_name="luat_vn",
                ids=[meta["parent_id"]]
            )
            if parent:
                item["parent_content"] = parent[0].payload["content"]

        # Fetch cross_references
        cross_refs = meta.get("cross_references", [])
        if cross_refs:
            ref_chunks = client.retrieve(
                collection_name="luat_vn",
                ids=cross_refs,
                with_payload=True
            )
            item["references"] = [
                {
                    "citation": r.payload["metadata"]["exact_citation"],
                    "content": r.payload["content"]
                }
                for r in ref_chunks
            ]

        enriched.append(item)
    return enriched

# ── FLOW TỔNG ────────────────────────────────────────────────

@flow(name="legal-rag")
async def legal_rag_flow(query: str) -> list:
    query_vec = embed_query(query)

    vec_hits, bm25_hits = await asyncio.gather(
        vector_search(query_vec, k=20),
        bm25_search(query, k=20)
    )

    fused    = reciprocal_rank_fusion(vec_hits, bm25_hits, top_k=15)
    reranked = rerank(query, fused, top_k=5)
    enriched = enrich_context(reranked, top_k=3)

    return enriched
```

---

## 6. Thông số Top-K

| Bước | K | Lý do |
|---|---|---|
| Vector search | 20 | Lưới rộng, bù cho BM25 miss ngữ nghĩa |
| BM25 search | 20 | Bắt exact keyword pháp lý (số điều, số khoản) |
| Unique sau fusion | ~25–35 | Tự động dedup theo ID |
| Sau RRF lấy top | 15 | Sort theo RRF score, loại noise rõ |
| Sau cross-encoder | 5 | Chính xác, tiết kiệm compute |
| Fetch parent | 5 | 1 parent cho mỗi hit |
| Fetch cross_refs | ~10 | Trung bình 2 refs/hit |
| Đưa vào LLM | 3 | Tránh lost-in-the-middle |

**Tại sao BM25 quan trọng với pháp luật?**

```
Query: "khoản 1 Điều 17"

Vector search → hiểu nghĩa "quyền sở hữu người nước ngoài" → có thể miss ❌
BM25          → exact match "khoản 1 Điều 17"              → tìm đúng ngay ✅

BM25 cực mạnh khi query chứa: số điều, số khoản, số luật, thuật ngữ pháp lý đặc thù
```

---

## 7. RRF Fusion — Giải thích

### Tại sao không cộng score trực tiếp?

```
Vector search trả về score:  0.91  (cosine similarity, 0–1)
BM25 trả về score:           9.40  (BM25 score, không giới hạn)
→ Đơn vị khác nhau, KHÔNG thể cộng trực tiếp
```

### RRF chỉ dùng RANK, bỏ score gốc

```
Công thức: RRF_score(chunk) = 1/(60 + rank_vector) + 1/(60 + rank_bm25)

Hằng số 60: điểm cân bằng giữa ưu tiên rank cao và không bỏ qua rank thấp
            (Cormack et al., 2009)
```

### Ví dụ tính tay

| Chunk | Vector rank | BM25 rank | RRF score |
|---|---|---|---|
| D19-K1 | 1 | 2 | 1/61 + 1/62 = **0.03252** |
| D17-K1 | 2 | 1 | 1/62 + 1/61 = **0.03252** |
| D44-K5 | 3 | 4 | 1/63 + 1/64 = **0.03150** |
| D33-K2 | 5 | không có | 1/65 + 0 = **0.01538** |

> Chunk xuất hiện ở **cả 2 list** → score cộng dồn → **nổi lên top**
> Chunk chỉ có ở **1 list** → score thấp hơn đáng kể

---

## 8. Quy tắc quyết định nhanh

| Gặp tình huống | Làm gì |
|---|---|
| Điều không có Điểm | Chunk: article + clauses |
| Điều có Điểm | Chunk: article + clauses + points |
| Khoản dẫn chiếu Điều khác | Thêm vào `cross_references`, **KHÔNG nhúng nội dung** |
| Điều bị sửa đổi/thay thế | Set `expiry_date` chunk cũ, tạo chunk mới |
| Query có "Điều X khoản Y" | BM25 bắt được, không cần xử lý thêm |
| Query mơ hồ ngôn ngữ tự nhiên | Vector search trên `summary_vec` bắt được |
| `issued_date` ≠ `effective_date` | Luôn tra chính xác, **không được để bằng nhau mặc định** |

---
