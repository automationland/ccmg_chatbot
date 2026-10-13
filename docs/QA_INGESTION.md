# QA Ingestion Pipeline — Tài Liệu

Tài liệu này mô tả quy trình ingest bộ câu hỏi QA từ CSV vào Qdrant collection.

---

## 1. Kiến trúc

### 1.1 QdrantQAService

**File:** `app/services/qdrant_qa_service.py`

Phụ trách:
- Tạo collection trên Qdrant với dense vector
- Đọc CSV → embed → upsert
- 2 phương thức ingest: `index_csv(file_path)` và `index_rows(rows: List[QAData])`

### 1.2 Collection trên Qdrant

```
Collection: {QDRANT_QA_COLLECTION}
  └── Dense vector:  "dense"   (768-dim, Cosine)   ← từ Question

Payload:
  { "Question": "...", "Options": "...", "Correct Answer": "...", ... }
```

### 1.3 API Endpoint

**Route:** `POST /data/ingest-qa-csv`  
Upload file CSV → service xử lý → lưu vào Qdrant.

---

## 2. Cấu trúc dữ liệu

### 2.1 CSV đầu vào

**Thư mục:** `data/qa_dataset/standardized/`  
**Convention:** `CD{number}_structured.csv`

### 2.2 QAData — Schema model

**File:** `app/schemas/qa.py`

```python
class QAData(BaseModel):
    id: str            # ID (e.g. "CD1_1")
    question: str      # Question — dùng cho dense
    options: str       # Options (A. xxx. | B. xxx. | C. xxx. | D. xxx.)
    correct_answer: str  # Correct Answer (full text của option đúng)
    topic: str         # Topic
    explanation: str   # Explanation
    term: str          # Term
    term_content: str  # Term Content
    reference: str     # Reference
```

### 2.3 Vector indexing

| Vector | Text nguồn | Model | Công dụng |
|--------|-----------|-------|-----------|
| Dense | `Question` | BGE-M3 (768-dim) | Retrieval ngữ nghĩa |

---

## 3. Cách sử dụng

### Qua API
```bash
curl -X POST http://localhost:8000/data/ingest-qa-csv \
  -F "file=@data/qa_dataset/standardized/CD1_structured.csv"
```

### Qua script
```bash
python3 scripts/ingest_qa_csvs.py
```

### Qua Python REPL
```python
from app.services.qdrant_qa_service import get_qa_service
svc = get_qa_service()

# Từ file CSV
svc.index_csv("data/qa_dataset/standardized/CD1_structured.csv")

# Từ list QAData
from app.schemas.qa import QAData
rows = [QAData(question="...", options="...", ...)]
svc.index_rows(rows)
```

---

## 4. Cấu hình (.env)

| Biến | Mô tả | Default |
|------|-------|---------|
| `QDRANT_QA_COLLECTION` | Tên collection Qdrant | `ccmg_qa` |
| `DENSE_VECTOR_NAME` | Tên dense vector | `dense` |
