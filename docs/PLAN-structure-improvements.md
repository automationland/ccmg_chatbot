# KẾ HOẠCH: Cải Thiện Cấu Trúc Dự Án

> **Nhiệm vụ:** Phân tích cấu trúc dự án hiện tại và đề xuất các cải tiến cụ thể, có thể thực hiện được.
> **Loại:** BACKEND (FastAPI + Python)
> **Ngày:** 2026-03-06

---

## Tổng Quan

Dự án là một chatbot RAG tư vấn pháp luật tiếng Việt, sử dụng:

- **FastAPI** (REST API, async)
- **Qdrant** (vector store)
- **Sentence-Transformers** (embedding cục bộ: `paraphrase-vietnamese-law`)
- **Google Gemini** (sinh ngôn ngữ tự nhiên)
- **LawChunker** (bộ phân tích tài liệu pháp luật 2 lần)

Codebase được tổ chức tốt cho phiên bản v1.0. Các cải tiến dưới đây được phân nhóm theo mức độ ưu tiên và tác động, từ vấn đề nghiêm trọng đến cải tiến tùy chọn.

---

## Loại Dự Án

**BACKEND** — Dịch vụ FastAPI Python với tìm kiếm vector và tích hợp LLM.

---

## Tiêu Chí Hoàn Thành

- [ ] Không còn API FastAPI đã lỗi thời được sử dụng
- [ ] Module Settings có một nguồn dữ liệu duy nhất (không trùng lặp cấu hình)
- [ ] Dependency Injection được dùng cho tất cả service trong router
- [ ] Tests bao phủ tối thiểu: health, chat, search, chunk-law, ingest-law
- [ ] CORS được giới hạn theo danh sách origin được phép
- [ ] Không có chuỗi path hardcode trong file router
- [ ] Thư mục output `data/` có thể cấu hình qua Settings

---

## Cấu Trúc Hiện Tại

```
ccmg_chatbot/
├── app/
│   ├── main.py               ← Điểm khởi động ứng dụng
│   ├── dependencies.py       ← DI dùng chung (chưa đầy đủ)
│   ├── agents/               ← (2 file — mục đích chưa rõ)
│   ├── config/
│   │   └── settings.py       ← Pydantic Settings + dict QDRANT_CONFIG dư thừa
│   ├── core/
│   │   ├── exceptions.py     ← Các lớp exception tùy chỉnh
│   │   ├── lifespan.py       ← Lifespan context manager (có nhưng chưa dùng)
│   │   ├── logger.py         ← Singleton logger Loguru
│   │   └── security.py       ← Các hàm hỗ trợ bảo mật
│   ├── prompt_engineering/   ← (1 file — logic prompt)
│   ├── routers/              ← Các handler route API
│   │   ├── chat.py
│   │   ├── data_management.py
│   │   ├── health.py
│   │   └── search.py
│   ├── schemas/              ← Pydantic model request/response
│   │   ├── chat.py
│   │   └── data.py
│   ├── services/             ← Tầng business logic
│   │   ├── embedding_service.py
│   │   ├── health_service.py
│   │   ├── law_ingest_service.py
│   │   ├── qdrant_service.py
│   │   ├── rag_service.py
│   │   └── search_service.py
│   └── utils/                ← Tiện ích theo domain
│       ├── docx_reader.py
│       ├── law_chunker.py    ← 22KB — bộ phân tích chính
│       └── text_processor.py
├── data/                     ← Output chunk (artifact runtime)
├── examples/                 ← File .docx mẫu
├── notebooks/                ← Khám phá Jupyter
├── tests/                    ← Chỉ 2 file — rất ít
│   ├── conftest.py
│   └── test_api.py
├── ui/                       ← Frontend Streamlit
├── requirements.txt
└── .env
```

---

## Vấn Đề Phát Hiện & Nhiệm Vụ Cải Tiến

### 🔴 P0 — Nghiêm Trọng / Ảnh Hưởng Tính Đúng Đắn

---

#### TASK-01: Thay thế `@app.on_event` đã lỗi thời bằng lifespan

**Vấn đề:** `main.py` đang dùng `@app.on_event("startup")` và `@app.on_event("shutdown")` — đã bị deprecated từ FastAPI 0.93 và sẽ bị xóa trong phiên bản tương lai. File `core/lifespan.py` đã tồn tại nhưng **chưa được kết nối vào `main.py`**.

**File:** [`app/main.py`](file:///d:/5.Remote/AI/ccmg/ccmg_chatbot/app/main.py), [`app/core/lifespan.py`](file:///d:/5.Remote/AI/ccmg/ccmg_chatbot/app/core/lifespan.py)

|              |                                                                                   |
| ------------ | --------------------------------------------------------------------------------- |
| **INPUT**    | `main.py` dùng `@app.on_event`                                                    |
| **OUTPUT**   | `main.py` dùng `lifespan=lifespan` trong `FastAPI()`, `lifespan.py` được cập nhật |
| **KIỂM TRA** | App khởi động không có cảnh báo deprecated; log không in warning                  |
| **Agent**    | `backend-specialist`                                                              |
| **Skill**    | `python-patterns`                                                                 |

---

#### TASK-02: Loại bỏ trùng lặp cấu hình trong Settings

**Vấn đề:** `settings.py` khai báo một dict `QDRANT_CONFIG = {...}` ở cấp module VÀ class `Settings` đọc cùng biến môi trường đó, rồi còn expose lại qua `@property`. Hai nguồn cấu hình song song khiến code khó đọc, khó bảo trì.

**File:** [`app/config/settings.py`](file:///d:/5.Remote/AI/ccmg/ccmg_chatbot/app/config/settings.py)

|              |                                                                             |
| ------------ | --------------------------------------------------------------------------- |
| **INPUT**    | Dict `QDRANT_CONFIG` + class `Settings` có field trùng                      |
| **OUTPUT**   | Chỉ còn class `Settings` — dict `QDRANT_CONFIG` được xóa hoàn toàn          |
| **KIỂM TRA** | `get_settings().qdrant_url` hoạt động đúng; không còn reference đến dict cũ |
| **Agent**    | `backend-specialist`                                                        |
| **Skill**    | `clean-code`                                                                |

---

#### TASK-03: Đưa CORS allowed origins vào Settings

**Vấn đề:** `main.py` hardcode `allow_origins=["*"]` với comment "configure for production", nhưng không bao giờ thực sự được kiểm soát qua biến môi trường.

**File:** [`app/main.py`](file:///d:/5.Remote/AI/ccmg/ccmg_chatbot/app/main.py), [`app/config/settings.py`](file:///d:/5.Remote/AI/ccmg/ccmg_chatbot/app/config/settings.py)

|              |                                                                                         |
| ------------ | --------------------------------------------------------------------------------------- |
| **INPUT**    | `allow_origins=["*"]` hardcoded                                                         |
| **OUTPUT**   | `settings.allowed_origins: List[str]`; `.env` default vẫn là `["*"]` cho dev local      |
| **KIỂM TRA** | Đổi `ALLOWED_ORIGINS=http://localhost:3000` trong `.env` → CORS middleware áp dụng đúng |
| **Agent**    | `security-auditor`                                                                      |
| **Skill**    | `vulnerability-scanner`                                                                 |

---

### 🟡 P1 — Kiến Trúc / Khả Năng Bảo Trì

---

#### TASK-04: Thêm hàm DI provider cho services trong router

**Vấn đề:** Các router khởi tạo service trực tiếp bên trong handler: `LawIngestionService()`, `QdrantManager()`, `TextProcessor(...)` được tạo inline. Điều này khiến việc viết test khó (không thể mock qua DI) và có thể tạo lại object tốn kém mỗi request.

**File:** [`app/routers/data_management.py`](file:///d:/5.Remote/AI/ccmg/ccmg_chatbot/app/routers/data_management.py), [`app/dependencies.py`](file:///d:/5.Remote/AI/ccmg/ccmg_chatbot/app/dependencies.py)

|              |                                                                                                                |
| ------------ | -------------------------------------------------------------------------------------------------------------- |
| **INPUT**    | Service tạo thẳng trong handler                                                                                |
| **OUTPUT**   | `dependencies.py` cung cấp `get_law_ingest_service()`, `get_qdrant()`, `get_rag_service()` dưới dạng `Depends` |
| **KIỂM TRA** | Route dùng `Depends(get_law_ingest_service)`. Test override được bằng `app.dependency_overrides`               |
| **Agent**    | `backend-specialist`                                                                                           |
| **Skill**    | `api-patterns`                                                                                                 |

---

#### TASK-05: Đưa đường dẫn output vào Settings

**Vấn đề:** Các chuỗi `"data/law_chunks"` và `"data"` được hardcode trực tiếp trong router `data_management.py`. Chúng nên được lấy từ `Settings`.

**File:** [`app/routers/data_management.py`](file:///d:/5.Remote/AI/ccmg/ccmg_chatbot/app/routers/data_management.py), [`app/config/settings.py`](file:///d:/5.Remote/AI/ccmg/ccmg_chatbot/app/config/settings.py)

|              |                                                                          |
| ------------ | ------------------------------------------------------------------------ |
| **INPUT**    | `output_dir="data/law_chunks"` và `"data"` cứng trong code               |
| **OUTPUT**   | `settings.law_chunks_dir` và `settings.data_dir`; router đọc từ settings |
| **KIỂM TRA** | Đổi `LAW_CHUNKS_DIR=custom_path` trong `.env` → file lưu đúng vị trí     |
| **Agent**    | `backend-specialist`                                                     |
| **Skill**    | `clean-code`                                                             |

---

#### TASK-06: Bổ sung test unit và integration

**Vấn đề:** Chỉ có 2 test (health check + root). Không có coverage cho luồng chính: chunking, embedding, RAG retrieval, ingest. `pytest` và `httpx` đã có trong `requirements.txt`.

**File:** Thư mục `tests/` — tạo file mới

|              |                                                                                    |
| ------------ | ---------------------------------------------------------------------------------- |
| **INPUT**    | `tests/test_api.py` với 2 test                                                     |
| **OUTPUT**   | `test_chat.py`, `test_search.py`, `test_data_management.py`, `test_law_chunker.py` |
| **KIỂM TRA** | `pytest tests/ -v` pass (với Qdrant + Gemini được mock)                            |
| **Agent**    | `test-engineer`                                                                    |
| **Skill**    | `testing-patterns`                                                                 |

**Coverage đề xuất:**

| File                      | Tests                                                               |
| ------------------------- | ------------------------------------------------------------------- |
| `test_chat.py`            | POST `/chat` — response RAG được mock                               |
| `test_search.py`          | POST `/search` — kết quả Qdrant được mock                           |
| `test_data_management.py` | POST `/data/chunk-law` với file .docx mẫu; validate schema chunk    |
| `test_law_chunker.py`     | Unit test `LawChunker.chunk_from_file()` với file trong `examples/` |

---

### 🟢 P2 — Chất Lượng Code / Trải Nghiệm Lập Trình Viên

---

#### TASK-07: Ghim phiên bản cụ thể trong requirements.txt

**Vấn đề:** `requirements.txt` dùng giới hạn tối thiểu (`>=`), có thể gây lỗi âm thầm khi cài mới do release không tương thích.

**File:** [`requirements.txt`](file:///d:/5.Remote/AI/ccmg/ccmg_chatbot/requirements.txt)

|              |                                                                           |
| ------------ | ------------------------------------------------------------------------- |
| **INPUT**    | `fastapi>=0.115.0`...                                                     |
| **OUTPUT**   | `pip freeze > requirements-lock.txt` hoặc dùng `==` cho deploy production |
| **KIỂM TRA** | `pip install -r requirements-lock.txt` thành công trong venv mới          |
| **Agent**    | `devops-engineer`                                                         |
| **Skill**    | `deployment-procedures`                                                   |

---

#### TASK-08: Chuyển prompt ra khỏi `rag_service.py` vào `prompt_engineering/`

**Vấn đề:** Các chuỗi system instruction và user prompt được hardcode bên trong `RAGService.generate_answer()`. Thư mục `prompt_engineering/` đã có nhưng chưa được tận dụng.

**File:** [`app/services/rag_service.py`](file:///d:/5.Remote/AI/ccmg/ccmg_chatbot/app/services/rag_service.py), `app/prompt_engineering/`

|              |                                                                                                         |
| ------------ | ------------------------------------------------------------------------------------------------------- |
| **INPUT**    | Chuỗi prompt nhúng trong `generate_answer()`                                                            |
| **OUTPUT**   | `prompt_engineering/rag_prompts.py` với `build_rag_prompt(query, context)` và hằng `SYSTEM_INSTRUCTION` |
| **KIỂM TRA** | `RAGService.generate_answer()` import từ `prompt_engineering.rag_prompts`; câu trả lời không thay đổi   |
| **Agent**    | `backend-specialist`                                                                                    |
| **Skill**    | `clean-code`                                                                                            |

---

#### TASK-09: Làm rõ vai trò của `app/agents/` so với `app/services/`

**Vấn đề:** Thư mục `app/agents/` tồn tại cạnh `app/services/`. Tên gợi ý logic AI agent nhưng ranh giới với `services/` chưa rõ ràng.

**File:** `app/agents/`

|              |                                                                                             |
| ------------ | ------------------------------------------------------------------------------------------- |
| **INPUT**    | Thư mục `agents/` không rõ mục đích                                                         |
| **OUTPUT**   | Docstring trong `__init__.py` hoặc README ngắn giải thích pattern; hoặc gộp vào `services/` |
| **KIỂM TRA** | Dev mới có thể phân biệt ngay khi nào dùng `agents/` vs `services/`                         |
| **Agent**    | `documentation-writer`                                                                      |
| **Skill**    | `documentation-templates`                                                                   |

---

## Tech Stack Hiện Tại

| Tầng          | Công nghệ                        | Ghi chú                                 |
| ------------- | -------------------------------- | --------------------------------------- |
| API Framework | FastAPI + Uvicorn                | Lựa chọn tốt                            |
| Vector DB     | Qdrant (cloud)                   | Cấu hình qua `QDRANT_URL`               |
| Embeddings    | `sentence-transformers` cục bộ   | `paraphrase-vietnamese-law` (768 chiều) |
| LLM           | Google Gemini via `google-genai` | Yêu cầu API key                         |
| Config        | `pydantic-settings`              | Tốt, nhưng có trùng lặp                 |
| Logging       | `loguru`                         | Singleton từ `core/logger.py`           |
| Testing       | `pytest` + `httpx`               | Cần bổ sung nhiều hơn                   |

---

## Đồ Thị Phụ Thuộc Nhiệm Vụ

```
TASK-02 (dọn settings)
  └─► TASK-03 (CORS từ settings)
  └─► TASK-05 (output dir từ settings)

TASK-04 (DI providers)
  └─► TASK-06 (test có thể mock qua DI)

TASK-01 (lifespan) — độc lập
TASK-07 (ghim version) — độc lập
TASK-08 (tách prompt) — độc lập
TASK-09 (tài liệu agents/) — độc lập
```

---

## Thứ Tự Triển Khai Đề Xuất

| Giai đoạn                    | Nhiệm vụ                  | Lý do                               |
| ---------------------------- | ------------------------- | ----------------------------------- |
| **Giai đoạn 1 (Nền tảng)**   | TASK-01, TASK-02, TASK-03 | Sửa lỗi deprecated và bảo mật trước |
| **Giai đoạn 2 (Kiến trúc)**  | TASK-04, TASK-05, TASK-08 | DI + tập trung cấu hình             |
| **Giai đoạn 3 (Chất lượng)** | TASK-06                   | Test tận dụng được DI override      |
| **Giai đoạn 4 (Hoàn thiện)** | TASK-07, TASK-09          | Trải nghiệm lập trình viên          |

---

## Phase X: Danh Sách Kiểm Tra Xác Minh

Chạy sau mỗi giai đoạn để đảm bảo không có lỗi hồi quy:

```bash
# 1. Khởi động server (đang chạy sẵn)
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# 2. Chạy tất cả test
pytest tests/ -v

# 3. Quét bảo mật
python .agent/skills/vulnerability-scanner/scripts/security_scan.py .

# 4. Smoke test thủ công
curl http://localhost:8000/health
curl -X POST http://localhost:8000/chat -H "Content-Type: application/json" -d '{"query":"test"}'
```

---

> ✅ **Báo Cáo Tiến Độ (2026-03-06):**
>
> **Đã hoàn thành Giai đoạn 1 (Nền tảng):**
>
> - **TASK-01:** Chuyển sang dùng `@asynccontextmanager` cho lifespan trong `app/core/lifespan.py`, kết nối vào `FastAPI()` trong `main.py`, và xóa decorators cũ.
> - **TASK-02:** Xóa dict `QDRANT_CONFIG` thừa khỏi `settings.py`. Sửa `qdrant_service.py` để dùng `get_settings()` hoàn toàn. Cấu hình giờ là Single Source of Truth.
> - **TASK-03:** Thay hardcode `allow_origins=["*"]` bằng cấu hình `settings.allowed_origins` trong `main.py`, cho phép cấu hình từ biến môi trường. Thêm `data_dir` và `law_chunks_dir` vào settings cho Task 05 sau này.
>
> Tất cả thay đổi đã được áp dụng. Uvicorn đã tự động reload thành công.

---

> ✅ **Báo Cáo Tiến Độ (2026-03-06) - Cập nhật lần 2:**
>
> **Giai đoạn 2 (Kiến trúc):**
>
> - **TASK-04:** Đã xây dựng hoàn chỉnh các hàm cung cấp dependency (Providers) trong `app/dependencies.py` bao gồm `get_qdrant`, `get_text_processor`, và sửa lỗi tham chiếu `LawIngestionService`. Sau đó đã refactor toàn bộ phương thức `POST` trong `app/routers/data_management.py` (`/index`, `/chunk-law`, `/ingest-law`) để tiếp nhận service thông qua tham số `Depends(...)`. Router hiện tại đã "sạch", không còn tự Instantiate (Khởi tạo) Service inline nữa.
> - **TASK-05:** Đã chuyển đổi thành công đường dẫn cứng thành biến điều khiển từ cấu hình file `settings.py` trong `app/routers/data_management.py`.
>
> _Tất cả các router khác (`chat.py`, `health.py`, `search.py`) đã được rà soát và xác nhận đang sử dụng Dependency Injection qua `Depends` một cách chuẩn xác._
>
> > **Giai đoạn 4 (Hoàn thiện - Vượt cấp):**
>
> - **TASK-07:** Đã thay thế toàn bộ dấu `>=` thành dấu `==` để ghim phiên bản cụ thể trong file `requirements.txt` (Dựa trên môi trường hiện tại do lệnh pip list cung cấp). File `requirements-lock.txt` lưu toàn bộ thư viện con đã được tự động generate để sẵn sàng Deploy mà không bị crash.
> - **TASK-09:** Đã triển khai cấu trúc LangChain Agent vào `app/agents/`, bổ sung Docstring trong `__init__.py` giải thích ranh giới rõ ràng: Services xử lý logic tích hợp/vận hành cốt lõi, Agents dùng LangChain/LangGraph xử lý ngữ cảnh, phiên giao tiếp cùng Tool calling (`legal_agent.py` kết nối với `search_tools.py` theo mẫu `examples`).
>
> ---
>
> ✅ Đang tồn đọng **TASK-08 (Prompt Engineering)** và **TASK-06 (Bổ sung test script)**. Bạn muốn triển khai cái nào trước?
