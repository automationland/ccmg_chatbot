# QA Retrieval V2 — Tài Liệu

Tài liệu này mô tả quy trình search QA pairs từ Qdrant collection.

---

## 1. Kiến trúc

### 1.1 Search flow

```
Bước 1: Dense search (BGE-M3) trên Question → top K
Bước 2: Lấy Correct Answer từ payload top 1
Bước 3: Embed Correct Answer + từng option từ q.options → cosine similarity
Bước 4: Trả về option có highest score → correct_answer / correct_letter
```

### 1.2 So sánh options

Correct Answer trong payload là full text của đáp án đúng (VD `"C. Tối thiểu 20%."`).
User options là Dict[str, str] mapping letter → text (VD `{"A": "Tối thiểu 10%.", ...}`).
Mỗi option text được embed bằng BGE-M3 → cosine similarity với Correct Answer embedding.
Option có score cao nhất được chọn.

---

## 2. Schema models

### 2.1 QAQueryV2 — User input

**File:** `app/schemas/qa.py`

```python
class QAQueryV2(BaseModel):
    question: str                    # Nội dung câu hỏi từ user
    options: Dict[str, str]          # Dict letter → text, VD: {"A": "Tối thiểu 10%.", ...}
    top_k: int | None                # Số kết quả trả về
```

### 2.2 QASearchResult — Kết quả trả về

```python
class QASearchResult(BaseModel):
    id: str                    # Qdrant point ID
    score: float               # Dense similarity score
    payload: dict              # Full QA row payload
    correct_answer: str        # Best‑matching option text
    correct_letter: str        # Letter của option đúng
    choices: list              # Mỗi option với score tương ứng
```

Payload chứa các trường từ CSV: `Question`, `Options`, `Correct Answer`, `Explanation`, `Topic`, `Term`, `Term Content`, `Reference`.

---

## 3. Cách sử dụng

```python
from app.schemas.qa import QAQueryV2
from app.services.qdrant_qa_service import get_qa_service

svc = get_qa_service()

q = QAQueryV2(
    question="Luật KDBDS 2023 ...?",
    options={"A": "Tối thiểu 10%.", "B": "Tối thiểu 15%.", "C": "Tối thiểu 20%.", "D": "Tối thiểu 25%."},
)
results = svc.search(q)
if results:
    r = results[0]
    print(r.correct_letter, r.correct_answer, r.choices)
```

---

## 4. Cấu hình (.env)

| Biến | Mô tả | Default |
|------|-------|---------|
| `QA_TOP_K` | Số kết quả tối đa | `3` |
| `QA_SCORE_THRESHOLD` | Ngưỡng score tối thiểu cho dense search | `0.92` |
| `QA_CONTEXT_THRESHOLD` | Ngưỡng score dùng QA làm context cho RAG | `0.75` |
