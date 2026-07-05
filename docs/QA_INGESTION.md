# QA Ingestion Pipeline — Tài Liệu Chi Tiết

Tài liệu này mô tả pipeline ingest bộ câu hỏi (QA pairs) từ CSV vào Qdrant, phục vụ cho tầng retrieval layer 1 của hệ thống.

---

## Mục lục

- [1. Tổng quan](#1-tổng-quan)
- [2. Dữ liệu đầu vào](#2-dữ-liệu-đầu-vào)
  - [2.1 Format CSV chuẩn hóa](#21-format-csv-chuẩn-hóa)
  - [2.2 Cột dữ liệu](#22-cột-dữ-liệu)
- [3. Kiến trúc](#3-kiến-trúc)
  - [3.1 QdrantQAService](#31-qdrantqaservice)
  - [3.2 API Endpoint](#32-api-endpoint)
  - [3.3 Script tự động](#33-script-tự-động)
- [4. Vector Indexing](#4-vector-indexing)
  - [4.1 Dense vector (BGE-M3)](#41-dense-vector-bge-m3)
  - [4.2 Sparse vector (BM25)](#42-sparse-vector-bm25)
  - [4.3 ColBERT](#43-colbert)
  - [4.4 Hybrid search pipeline](#44-hybrid-search-pipeline)
- [5. Cách sử dụng](#5-cách-sử-dụng)
  - [5.1 Qua API](#51-qua-api)
  - [5.2 Qua script](#52-qua-script)
  - [5.3 Qua Python REPL](#53-qua-python-repl)
- [6. Cấu hình](#6-cấu-hình)
- [7. Kiến trúc collection trên Qdrant](#7-kiến-trúc-collection-trên-qdrant)

---

## 1. Tổng quan

QA Ingestion Pipeline chịu trách nhiệm đọc bộ câu hỏi trắc nghiệm từ file CSV chuẩn hóa, embedding cột câu hỏi (question) bằng hybrid vector (dense + sparse + ColBERT), và lưu vào Qdrant collection riêng. Collection này được dùng cho tầng retrieval layer 1: nếu câu hỏi người dùng match với QA pair trong collection với score cao, hệ thống trả lời trực tiếp từ đáp án có sẵn, không cần gọi RAG pipeline.

**Luồng xử lý:**
```
CSV file → detect question column → tách batch → embed (dense, sparse, ColBERT) → upsert lên Qdrant
```

---

## 2. Dữ liệu đầu vào

### 2.1 Format CSV chuẩn hóa

File CSV được đặt trong thư mục `data/qa_dataset/standardized/`. Tên file theo convention `CD{number}_structured.csv`.

### 2.2 Cột dữ liệu

| Cột | Mô tả | Bắt buộc | Ghi chú |
|-----|-------|----------|---------|
| `ID` | Mã định danh câu hỏi (e.g. `CD1_1`) | No | Lưu vào metadata |
| `Question` | Nội dung câu hỏi — **cột được dùng để embedding** | **Yes** | Nếu thiếu cột này, pipeline báo lỗi |
| `Answer` | Các đáp án A/B/C/D | No | Lưu vào metadata |
| `Correct Answer` | Đáp án đúng | No | Lưu vào metadata |
| `Topic` | Chuyên đề | No | Lưu vào metadata |
| `Final Answer` | Giải thích / đáp án chi tiết | No | Lưu vào metadata |
| `Term` | Thuật ngữ pháp lý được dùng | No | Lưu vào metadata |
| `Term Content` | Nội dung thuật ngữ | No | Lưu vào metadata |
| `Reference` | Bảng tham chiếu | No | Lưu vào metadata |

Các cột có giá trị rỗng/empty/whitespace-only sẽ được loại bỏ khỏi payload trước khi lưu vào Qdrant.

---

## 3. Kiến trúc

### 3.1 QdrantQAService

**File:** `app/services/qdrant_qa_service.py`

Class quản lý toàn bộ lifecycle của QA collection trên Qdrant:

- `__init__()` — Khởi tạo QdrantClient từ settings, lazy-load embedding services
- `index_csv(csv_path, batch_size)` — Đọc CSV, embed, upsert lên Qdrant
- `search(query, top_k, score_threshold, search_type)` — Tìm kiếm QA pairs
- `_ensure_collection()` — Tạo collection nếu chưa tồn tại (với cả 3 loại vector)
- `_detect_question_column(headers)` — Tìm cột `Question` trong headers CSV

**Singleton pattern:** Dùng `@lru_cache` qua `get_qa_service()` — giống các service khác trong project.

### 3.2 API Endpoint

**Route:** `POST /data/ingest-qa-csv`

**File:** `app/routers/data_management.py`

```
Request:  multipart/form-data với file .csv
Response: { "status": "success", "filename": "...", "collection": "...", "rows_indexed": ... }
```

Endpoint nhận file CSV upload, save tạm ra disk, gọi `QdrantQAService.index_csv()`, sau đó xoá file tạm.

### 3.3 Script tự động

**File:** `scripts/ingest_qa_csvs.py`

Script Python iterate tất cả file `.csv` trong `data/qa_dataset/standardized/` và gọi API cho từng file:

```bash
python3 scripts/ingest_qa_csvs.py
```

---

## 4. Vector Indexing

Mỗi question được embed thành **3 loại vector** dựa trên cấu hình trong `.env`:

### 4.1 Dense vector (BGE-M3)

- **Model:** `BAAI/bge-m3` (sentence-transformers)
- **Dimension:** 768
- **Distance:** Cosine
- **Vector name:** `dense` (cấu hình qua `DENSE_VECTOR_NAME`)

### 4.2 Sparse vector (BM25)

- **Model:** `Qdrant/bm25` (fastembed)
- **Type:** Sparse vector với modifier `IDF`
- **Vector name:** `bm25` (cấu hình qua `SPARSE_VECTOR_NAME`)

### 4.3 ColBERT

- **Model:** `colbert-ir/colbertv2.0` (fastembed)
- **Type:** Multi-vector với `MultiVectorComparator.MAX_SIM`
- **Vector name:** `colbertv2.0` (cấu hình qua `COLBERT_VECTOR_NAME`)
- **Note:** HNSW disabled (`m=0`) — dùng riêng cho late interaction rerank

### 4.4 Hybrid search pipeline

Khi search, pipeline chạy multi-stage:

```
Stage 1: Dense prefetch (top-K từ settings) + Sparse prefetch (top-K từ settings) — song song
Stage 2: RRF fusion → gộp & rerank (top-K từ settings)
Stage 3: ColBERT rerank → final top-K
```

---

## 5. Cách sử dụng

### 5.1 Qua API

```bash
curl -X POST http://localhost:8000/data/ingest-qa-csv \
  -F "file=@data/qa_dataset/standardized/CD1_structured.csv"
```

Response:
```json
{
  "status": "success",
  "filename": "CD1_structured.csv",
  "collection": "qa_test",
  "rows_indexed": 314
}
```

### 5.2 Qua script

```bash
python3 scripts/ingest_qa_csvs.py
```

Script sẽ chạy lần lượt tất cả CSV trong `data/qa_dataset/standardized/`.

### 5.3 Qua Python REPL

```python
from app.services.qdrant_qa_service import get_qa_service
svc = get_qa_service()
svc.index_csv("data/qa_dataset/standardized/CD1_structured.csv")
```

---

## 6. Cấu hình

Các biến môi trường liên quan (trong `.env`):

| Biến | Mô tả | Giá trị mặc định |
|------|-------|-----------------|
| `QDRANT_QA_COLLECTION` | Tên collection trên Qdrant | `ccmg_qa` (ví dụ: `qa_test`) |
| `QA_TOP_K` | Số kết quả trả về khi search | `3` |
| `QA_SCORE_THRESHOLD` | Ngưỡng score dùng QA answer trực tiếp | `0.92` |
| `QA_CONTEXT_THRESHOLD` | Ngưỡng score dùng QA làm context cho RAG | `0.75` |

Các setting về vector (dense, sparse, ColBERT) dùng chung với law collection:
`ENABLE_DENSE_VECTOR`, `ENABLE_SPARSE_VECTOR`, `ENABLE_COLBERT_VECTOR`, `DENSE_VECTOR_NAME`, `SPARSE_VECTOR_NAME`, `COLBERT_VECTOR_NAME`, v.v.

---

## 7. Kiến trúc collection trên Qdrant

Collection QA trên Qdrant có cấu trúc:

```
Collection: {QDRANT_QA_COLLECTION}
  ├── Dense vector:  "dense"      (768-dim, Cosine)
  ├── Sparse vector: "bm25"       (IDF modifier)
  └── Multi-vector:  "colbertv2.0" (MAX_SIM comparator)

  Payload mỗi point:
  {
    "Question": "...",
    "ID": "...",
    "Answer": "...",
    "Correct Answer": "...",
    "Topic": "...",
    "Final Answer": "...",
    "Term": "...",
    "Term Content": "...",
    "Reference": "..."
    // chỉ các cột có giá trị mới được lưu
  }
```

Các cột rỗng/empty sẽ không xuất hiện trong payload để tiết kiệm dung lượng lưu trữ.
