# Kế hoạch Triển khai Jira: Tính năng QA Collection (Layer 1 RAG)

## Goal
Tích hợp lớp kiến thức chuẩn (QA Lookup) chặn trước RAG vào hệ thống CCMG Chatbot hiện tại. Quản lý QA qua MongoDB, tìm kiếm qua Qdrant và điều phối đa luồng (Sequential) qua LangGraph.

## Tổng Quan Triển Khai (Dành cho PM/Lead)
- **Tổng số file chỉnh sửa:** 2 file (`app/config/settings.py`, `app/agents/graph.py`)
- **Tổng số file tạo mới:** 7 file (bao gồm `import_excel_to_qa.py`, `app/schemas/qa.py`, `app/services/qa_search_service.py`, `app/repositories/qa_repo.py`, `app/repositories/query_log_repo.py`, `app/services/query_log_service.py`, `app/services/qa_service.py`)
- **Luồng hoạt động (Workflow):**
  0. Admin import data -> Parse Excel chuẩn -> Embed BAAI/bge-m3 -> Lưu MongoDB & Qdrant.
  1. User hỏi -> Xóa cache state cũ (`extract_query`)
  2. Tra cứu `ccmg_qa` trên Qdrant (`qa_lookup`)
  3. Định tuyến (`route_after_qa`):
     - `Score >= 0.92`: Trực tiếp lấy đáp án QA (bỏ qua RAG)
     - `0.75 <= Score < 0.92`: Lấy RAG kết hợp QA
     - `Score < 0.75`: Chỉ chạy tìm kiếm RAG
  4. Trả lời (`generate`) & Lưu Log quá trình xuống MongoDB.

---

## Tasks (Chia trên Jira)

### - [ ] Task 0: Data Ingestion (Import Excel QA vào System)
**Mục tiêu:** Parse file Excel Data chuẩn (ví dụ: `(CTS) Đánh giá và tổng hợp tất cả câu hỏi bổ sung ngày 15.3.2026.xlsx`) và đưa vào hệ thống DB.
- **File tham khảo:** Logic parse từ `tests/test_ccmg_evaluation.py`
- **File tạo mới:** `app/scripts/import_excel_to_qa.py` (hoặc API Endpoint)
- **Hướng dẫn triển khai:**
  1. Tái sử dụng logic đọc Excel hiện có (dùng `openpyxl`), ánh xạ chính xác các cột: `Câu hỏi`, `Đáp án` (A,B,C,D), `Đáp án đúng`, `Người giải lần đầu`, `Thuật ngữ`...
  2. **Gom chuỗi Embed:** `Question_text` = `Câu hỏi` + "\n" + `Đáp án`. `Answer_text` = `Người giải lần đầu`.
  3. Đóng gói `metadata` gồm `correct_letter` (Đáp án đúng) và `term_label` (Thuật ngữ).
  4. Khởi tạo model `BAAI/bge-m3`, embed `Question_text` thành vector.
  5. Bulk insert các record này vào `qa_collection` (MongoDB). Đồng thời lấy danh sách `ObjectId` đó làm ID vector upsert lên Qdrant `ccmg_qa`.
- **Verify:** Chạy script import file Excel mẫu thành công, check log không lỗi. Vào Qdrant UI đếm số lượng vector khớp với số dòng Excel hợp lệ.

### - [ ] Task 1: Cấu hình ENV và Tầng Schema
**Mục tiêu:** Cập nhật các biến hệ thống và định nghĩa Data Models cho QA.
- **File cần sửa:** `app/config/settings.py`
- **File tạo mới:** `app/schemas/qa.py`
- **Hướng dẫn triển khai:**
  1. Mở `settings.py`, cấp thêm các biến: `qdrant_qa_collection="ccmg_qa"`, `qa_top_k=3`, `qa_score_threshold=0.92`, `qa_context_threshold=0.75`.
  2. Tạo file `qa.py` trong `schemas`, viết các lớp `BaseModel` của Pydantic định nghĩa `QARecord` (gồm question, answer, metadata, status: pending/approved/rejected) và `QASearchResult`.
- **Verify:** Chạy app không báo lỗi cấu hình ENV, Pydantic load thành công data.

### - [ ] Task 2: Xây dựng Cấu trúc Router & REST API (API-First Design)
**Mục tiêu:** Định nghĩa sớm các API endpoints trong thư mục `routers` để OpenAPI/Swagger (`/docs`) compile được ngay. Việc này giúp có Contract kết nối cho Frontend/Streamlit từ sớm.
- **File tạo mới:** `app/routers/admin_qa.py` (Và nhớ đăng ký include_router vào `app/main.py`)
- **Hướng dẫn triển khai:**
  1. Viết API `POST /admin/qa/import-excel`: Nhận file upload (`UploadFile`), gọi logic import.
  2. Viết API `GET /admin/qa/`: Request lấy danh sách QA pending, setup các query params (`law_id`, `review_status`).
  3. Viết API Actions: `PUT /admin/qa/{id}`, `POST /admin/qa/{id}/approve`, `POST /admin/qa/{id}/reject`.
- **Verify:** Truy cập `/docs` của FastAPI, thấy hiển thị đủ các API mới. (Hiện tại API sẽ tạm return rỗng hoặc mock do chưa code Logic).

### - [ ] Task 3: Thao tác DB & Logic Nghiệp vụ (Repositories & Services)
**Mục tiêu:** Xây dựng phần lưu trữ MongoDB/Qdrant và logic xử lý, sau đó móc nối ngược lại vào Router API đã tạo ở Task 2.
- **File tạo mới:** 
  - `app/repositories/qa_repo.py`, `app/repositories/query_log_repo.py`
  - `app/services/qa_search_service.py`, `app/services/query_log_service.py`
- **Hướng dẫn triển khai:**
  1. **Repo**: Viết CRUD thao tác với `qa_collection` (MongoDB) và method `insert_log`.
  2. **Service**: Viết class `QASearchService` chứa method `search_qa(query, top_k)` tìm kiếm vector trên `ccmg_qa`. Viết class xử lý approve/reject để gọi DB.
  3. **Mapping**: Trở lại file `app/routers/admin_qa.py` ở Task 2, đẩy các hàm gọi Service vào và thế chỗ đoạn mock.
- **Verify:** Chạy API trên Swagger sẽ trả về Data thật từ DB.

### - [ ] Task 4: Tích hợp State Wiper và Node `qa_lookup` vào LangGraph
**Mục tiêu:** Lắp não tìm kiếm QA vào Chatbot, đồng thời làm sạch state bộ nhớ lưu trữ cũ.
- **File cần sửa:** `app/agents/graph.py`
- **Hướng dẫn triển khai:**
  1. Tìm `class CCMGState(TypedDict)`: Thêm các keys (`qa_results`, `qa_mode`, `qa_hit`, `qa_context`).
  2. Tìm hàm `extract_query`: Cập nhật hàm trả về dict rỗng cho 4 biến state truy vấn cũ để reset khi qua lượt hội thoại mới.
  3. Khởi tạo node `qa_lookup(state) -> dict`: Nối với `qa_search_service` ở Task 3, đẩy mảng context tìm QA vào State. **Lưu ý xử lý Truy vấn MCQ:** Nếu phát hiện input có câu hỏi & nhiễu A,B,C,D, dùng Rewrite LLM extract câu hỏi lõi ra trước khi gọi `search_qa`.
- **Verify:** `print(state)` ở 2 turn liên tiếp, thấy context cũ bị clear hoàn toàn.

### - [ ] Task 5: Chẻ nhánh Sequential và Logging Session (Hoàn thiện Graph)
**Mục tiêu:** Quyết định đường đi thông minh dựa trên logic điểm `qa_mode` và lưu query log.
- **File cần sửa:** `app/agents/graph.py`
- **Hướng dẫn triển khai:**
  1. Router rẽ nhánh `route_after_qa(state)`: Nếu Mode = `direct` chuyển tới `generate`, kém hơn đẩy qua nhánh RAG `retrieve`.
  2. Map vào build logic: sửa Edge giữa `classify` -> `qa_lookup` -> nhánh rẽ.
  3. Node `generate`: Nếu nhận được `qa_context`, ghép gộp với `rag_docs` đưa vào text mô hình sinh.
  4. Cuối cùng ở node `finalize`: Gọi hàm Service `insert_log` ở Task 3 để ghi Data log.
- **Verify:** Hỏi Chatbot trong API `routers/chat.py` 1 câu đã nạp trong DB Excel, QA phản hồi ngay lập tức, tiết kiệm tài nguyên LLM.

## Done When
- [ ] Luồng LangGraph chạy tuần tự không bị kẹt state giữa các lượt chat cũ.
- [ ] Xây dựng hoàn chỉnh luồng REST Admin API, có thể dùng Swagger Import và thay đổi Status QA.
- [ ] Truy xuất trả về chính xác mà không gọi RAG phụ tốn Token.
- [ ] Log MongoDB bắn về đầy đủ 3 trạng thái Query (Hit QA/ RAG).
