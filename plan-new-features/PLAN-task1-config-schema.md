# Kế hoạch Triển khai: Task 1 - Cấu hình ENV và Tầng Schema

## Mục tiêu
Triển khai Task 1 của QA Collection, cập nhật các biến cấu hình hệ thống (ENV) và định nghĩa Pydantic schemas (Data Models) chuẩn theo kiến trúc của dự án, nhằm phục vụ cho tầng lưu trữ (MongoDB/Qdrant) và xử lý (LangGraph).

## 1. Cập nhật Cấu hình (`app/config/settings.py` & `.env`)

Hệ thống sử dụng `pydantic_settings`.

**Các biến cần thêm:**
- `qdrant_qa_collection` (str): collection chứa vector QA (mặc định: `ccmg_qa`).
- `qa_top_k` (int): số vector QA tối đa trả về mỗi lượt query (mặc định: `3`).
- `qa_score_threshold` (float): ngưỡng để trả về answer trực tiếp, bỏ qua RAG (mặc định: `0.92`).
- `qa_context_threshold` (float): ngưỡng để dùng answer làm context yếu cho RAG (mặc định: `0.75`).

**Chi tiết file `app/config/settings.py`:**
Sẽ gài các biến này vào nhóm `# ==================== QA Search ====================` bên trong class `Settings`. Tương tự, bổ sung các biến với chữ in hoa vào file `.env`.
Ngoài ra, bổ sung các biến cấu hình này vào file `.env.example` hoặc `README.md` (nếu có đoạn config) để dự án được chuẩn hoá cho môi trường Production.

## 2. Tạo Data Models (`app/schemas/qa.py`)

Kế thừa `BaseModel` từ `pydantic` với `Field(..., description="...")` rõ ràng.

### A. QAMetadata
Quản lý các metadata của một cặp QA (sử dụng `Optional[...] = None` cho các trường không bắt buộc):
- `law_id` (Bắt buộc): Mã luật (VD: LKDBDS2023)
- `article_no`, `clause_no` (Optional): Căn cứ pháp lý
- `effective_date`, `expiry_date` (Optional): Hiệu lực văn bản (format: YYYY-MM-DD)
- `tags` (Optional): List keywords dạng chuỗi (Mặc định: `None` hoặc mảng rỗng)
- `created_at`, `updated_at`, `created_by` (Optional): Dấu vết lịch sử
- `term_label`, `correct_letter` (Optional): Hỗ trợ cho câu hỏi MCQ hoặc tra thuật ngữ

### B. QARecord
Document mapping 1-1 với record trong MongoDB (`qa_collection`):
- `id`: Định nghĩa dưới dạng chuỗi `Optional[str]` với Pydantic `Field(alias="_id", default=None)` để tự động map id của MongoDB.
- `question`: Câu hỏi / query đầu vào
- `answer`: Câu trả lời chuẩn / Giải thích
- `metadata`: Schema `QAMetadata`
- `review_status`: `Literal["pending", "approved", "rejected"]`
- `synced_to_qdrant`: boolean (true nếu đã đẩy vector thành công)
- `qdrant_id`: id trên qdrant (`Optional[str]`), thường bằng ObjectId của mongo

### C. QASearchResult & QADocumentSearchResult
DTO structure phục vụ cho các module search. Phải kế thừa logic document chunking để thống nhất với Chat Response.

## 3. Tiêu chí hoàn thành (Done when)
- [ ] Chạy server FastAPI không bị lỗi Pydantic liên quan đến settings mới.
- [ ] Pydantic Model validate chính xác enum cho status (`pending`, `approved`, `rejected`).
- [ ] Code tuân thủ quy tắc PEP8 và rules của Project.
