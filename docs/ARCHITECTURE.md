# CCMG Chatbot — Tài Liệu Kiến Trúc Chi Tiết

Tài liệu này mô tả chi tiết toàn bộ kiến trúc, luồng xử lý, agent system, và bộ dữ liệu của dự án CCMG Chatbot. Mục tiêu: bất kỳ developer hay AI agent nào đọc file này đều hiểu được toàn bộ dự án mà không cần đọc source code.

---

## Mục lục

- [1. Tổng quan hệ thống](#1-tổng-quan-hệ-thống)
- [2. Cấu trúc dự án chi tiết](#2-cấu-trúc-dự-án-chi-tiết)
- [3. Agent Architecture (LangGraph)](#3-agent-architecture-langgraph)
  - [3.1 State Definition (CCMGState)](#31-state-definition-ccmgstate)
  - [3.2 Graph Nodes](#32-graph-nodes)
  - [3.3 Graph Flow & Routing](#33-graph-flow--routing)
  - [3.4 Query Classification](#34-query-classification)
  - [3.5 Retrieval Logic](#35-retrieval-logic)
  - [3.6 Prompt Engineering](#36-prompt-engineering)
  - [3.7 LLM Provider](#37-llm-provider)
  - [3.8 Constants & Hyperparameters](#38-constants--hyperparameters)
- [4. Data — Bộ dữ liệu luật (law_chunks)](#4-data--bộ-dữ-liệu-luật-law_chunks)
  - [4.1 Danh sách văn bản luật](#41-danh-sách-văn-bản-luật)
  - [4.2 Chunk Format](#42-chunk-format)
  - [4.3 Chunking Strategy](#43-chunking-strategy)
- [5. Services Layer](#5-services-layer)
  - [5.1 Hybrid Search Pipeline](#51-hybrid-search-pipeline)
- [6. API Endpoints](#6-api-endpoints)
- [7. Luồng xử lý End-to-End](#7-luồng-xử-lý-end-to-end)
- [8. Cấu hình (.env) đầy đủ](#8-cấu-hình-env-đầy-đủ)
- [9. Lưu ý khi cài đặt (GPU/CUDA)](#9-lưu-ý-khi-cài-đặt-gpucuda)
- [10. Tech Stack](#10-tech-stack)
- [11. Code Convention & Style Guide](#11-code-convention--style-guide)
  - [11.1 Naming Convention](#111-naming-convention)
  - [11.2 Import Ordering](#112-import-ordering)
  - [11.3 Type Hints](#113-type-hints)
  - [11.4 Docstring](#114-docstring)
  - [11.5 Error Handling](#115-error-handling)
  - [11.6 Logging](#116-logging)
  - [11.7 Dependency Injection](#117-dependency-injection)
  - [11.8 Hướng dẫn thêm Feature mới](#118-hướng-dẫn-thêm-feature-mới)
- [12. Testing](#12-testing)
  - [12.1 Cấu trúc thư mục test](#121-cấu-trúc-thư-mục-test)
  - [12.2 Test Convention](#122-test-convention)
  - [12.3 Mock & Fake Pattern](#123-mock--fake-pattern)
  - [12.4 Chạy test](#124-chạy-test)
  - [12.5 Viết test cho feature mới](#125-viết-test-cho-feature-mới)
- [13. Development Workflow](#13-development-workflow)
  - [13.1 Setup môi trường](#131-setup-môi-trường)
  - [13.2 Chạy dev server](#132-chạy-dev-server)
  - [13.3 Docker](#133-docker)
  - [13.4 Quy tắc quan trọng](#134-quy-tắc-quan-trọng)

---

## 1. Tổng quan hệ thống

```
┌─────────────┐     ┌──────────────────────────────────────────────────────┐
│  Streamlit  │     │                  FastAPI Backend                     │
│   UI :8501  │────▶│                                                      │
└─────────────┘     │  ┌─────────┐   ┌────────────┐   ┌───────────────┐   │
                    │  │ Routers │──▶│ LegalAgent │──▶│  StateGraph   │   │
                    │  │ /chat/  │   │ (LangGraph)│   │ (graph.py)    │   │
                    │  │ /search/│   └────────────┘   └───────┬───────┘   │
                    │  │ /data/  │                             │           │
                    │  └─────────┘                             ▼           │
                    │                              ┌──────────────────┐    │
                    │                              │  SearchService   │    │
                    │                              │  EmbeddingService│    │
                    │                              └────────┬─────────┘    │
                    └───────────────────────────────────────┼──────────────┘
                                                           │
                              ┌─────────────────────────────┼──────────────┐
                              ▼                             ▼              ▼
                    ┌──────────────┐             ┌──────────────┐  ┌───────────┐
                    │  Qdrant Cloud│             │   MongoDB    │  │ LLM API   │
                    │  (vectors)   │             │  (sessions)  │  │ GPT/Gemini│
                    │  dense+BM25  │             │  (checkpoint)│  │ /Ollama   │
                    │  +ColBERT    │             └──────────────┘  └───────────┘
                    └──────────────┘
```

**Mục đích:** RAG Chatbot chuyên biệt hỗ trợ học viên ôn thi Chứng chỉ Hành nghề Môi giới Bất động sản (CCMG) theo Thông tư 04/2024/TT-BXD. Trả lời câu hỏi dựa trên 15+ bộ luật liên quan — giải thích trắc nghiệm, tra cứu điều khoản, giải thích khái niệm pháp lý.

---

## 2. Cấu trúc dự án chi tiết

```
ccmg_chatbot/
├── app/
│   ├── main.py                         # FastAPI entry point, CORS, lifespan, router mount
│   ├── dependencies.py                 # DI factories (singleton services)
│   │
│   ├── agents/                         # ★ AI Agent layer (LangGraph)
│   │   ├── __init__.py                 #   Exports: LegalAgent, get_legal_agent, build_llm
│   │   ├── graph.py                    #   ★ LangGraph StateGraph — toàn bộ logic xử lý
│   │   ├── prompts.py                  #   ★ CCMG system prompt
│   │   ├── legal_agent.py              #   Orchestrator: invoke graph, manage sessions
│   │   ├── llm_provider.py             #   LLM factory (Gemini / OpenAI / Ollama)
│   │   └── tools/
│   │       ├── __init__.py
│   │       └── search_tools.py         #   search_law_documents, lookup_exact_article
│   │
│   ├── config/
│   │   └── settings.py                 # Pydantic Settings (đọc .env tự động)
│   │
│   ├── core/
│   │   ├── exceptions.py               # Custom exceptions (ChatError, QdrantConnectionError...)
│   │   ├── lifespan.py                 # Startup prewarm (load model + init agent)
│   │   ├── logger.py                   # Console + file logger (logs/app.log)
│   │   └── security.py                 # Placeholder (auth — chưa implement)
│   │
│   ├── repositories/
│   │   ├── chat_history_repo.py        # ChatHistoryRepository (MongoDB adapter)
│   │   └── mongodb_repository.py       # Low-level MongoDB CRUD
│   │
│   ├── routers/
│   │   ├── chat.py                     # POST /chat/
│   │   ├── search.py                   # POST /search/
│   │   ├── data_management.py          # POST /data/chunk-law, ingest-law, ingest-chunks-file
│   │   └── health.py                   # GET /health, GET /
│   │
│   ├── schemas/
│   │   ├── chat.py                     # ChatRequest, ChatResponse, DocumentChunk
│   │   └── data.py                     # SearchRequest/Response, HealthResponse, law DTOs
│   │
│   ├── services/
│   │   ├── embedding_service.py        # SentenceTransformer (768-dim, CPU/CUDA auto-detect)
│   │   ├── qdrant_service.py           # QdrantManager (dense + sparse BM25 + ColBERT)
│   │   ├── search_service.py           # SearchService wrapper → SearchResponse
│   │   ├── rag_service.py              # Legacy RAG service (retrieve + generate)
│   │   ├── chat_history_service.py     # Session CRUD, message persistence
│   │   ├── law_ingest_service.py       # Chunk + upload pipeline
│   │   └── health_service.py           # Qdrant + MongoDB health check
│   │
│   └── utils/
│       ├── docx_reader.py              # Read .doc/.docx (multi-method fallback)
│       └── law_chunker.py              # LawChunker: Chương > Mục > Điều > Khoản > Điểm
│
├── data/
│   ├── raw/                            # Source .docx law files (12 files)
│   └── law_chunks/                     # ★ Chunked JSON files (16 files, ~5,340 chunks)
│
├── ui/
│   └── streamlit_app.py                # Streamlit UI (Chat, Search, Data Management)
│
├── examples/
│   └── Chunking_Data/                  # Standalone chunking package (scripts, pipeline)
│
├── tests/                              # pytest test suite
│   ├── test_api.py
│   ├── test_chat_api.py
│   ├── test_chat_history_service.py
│   ├── test_legal_agent.py
│   └── test_qdrant_filter.py
│
├── docs/
│   ├── ARCHITECTURE.md                 # ★ File này
│   └── PLAN-structure-improvements.md
│
├── logs/                               # Runtime logs (app.log)
├── .env                                # Environment variables
├── requirements.txt                    # Full dependencies (backend + UI)
├── requirements-backend.txt            # Backend-only dependencies
└── Dockerfile
```

---

## 3. Agent Architecture (LangGraph)

Thư mục `app/agents/` chứa toàn bộ logic AI agent, xây dựng bằng **LangGraph StateGraph**. Agent **không** sử dụng tool calling — retrieval được thực hiện trực tiếp trong node `retrieve` thông qua `SearchService`.

### 3.1 State Definition (`CCMGState`)

Định nghĩa trong `graph.py`. State quản lý toàn bộ context xuyên suốt graph:

| Field                  | Type                            | Mô tả                                                                      |
| ---------------------- | ------------------------------- | -------------------------------------------------------------------------- |
| `messages`             | `Annotated[list, add_messages]` | Lịch sử hội thoại (LangGraph message reducer)                              |
| `query`                | `str`                           | Câu hỏi hiện tại của user                                                  |
| `query_type`           | `str`                           | Phân loại: `"greeting"` \| `"mcq"` \| `"lookup"` \| `"concept"`            |
| `search_params`        | `dict`                          | Filter cho retrieval (`article_no`, `law_id`, `clause_no`, `point_letter`) |
| `retrieved_docs`       | `list[dict]`                    | Chunks truy xuất được (`id`, `content`, `score`, `metadata`)               |
| `generation`           | `str`                           | Câu trả lời cuối cùng                                                      |
| `docs_relevant`        | `bool`                          | Documents có đủ relevance không                                            |
| `retrieval_retry`      | `int`                           | Số lần rewrite → retrieve đã thử                                           |
| `request_filters`      | `dict`                          | Metadata filters từ `ChatRequest`                                          |
| `conversation_summary` | `str`                           | Tóm tắt lịch sử hội thoại (rolling summary)                                |

### 3.2 Graph Nodes

| Node                  | Dùng LLM? | Chức năng                                                           |
| --------------------- | --------- | ------------------------------------------------------------------- |
| **extract_query**     | Không     | Lấy message cuối cùng của user vào `query`, reset `retrieval_retry` |
| **classify_query**    | Không     | Phân loại heuristic → greeting / mcq / lookup / concept             |
| **retrieve**          | Không     | Truy vấn Qdrant (dense search hoặc filtered lookup)                 |
| **grade_documents**   | Không     | Đánh giá relevance (top-1 score ≥ 0.75)                             |
| **rewrite_query**     | Có        | LLM viết lại query (mở rộng viết tắt, thêm keyword pháp lý)         |
| **summarize_history** | Có        | Tóm tắt rolling khi history > 12 turns                              |
| **generate**          | Có        | Sinh câu trả lời chính với context (docs + history + summary)       |
| **generate_greeting** | Có        | Trả lời chào hỏi / chitchat (không cần retrieval)                   |
| **finalize**          | Không     | Thêm AI message vào `messages`, kết thúc graph                      |

### 3.3 Graph Flow & Routing

```
START
  │
  ▼
extract_query ──── Lấy query từ message cuối
  │
  ▼
classify_query ─── Phân loại câu hỏi (heuristic, không dùng LLM)
  │
  ├── greeting ──────────────────────▶ generate_greeting ──▶ finalize ──▶ END
  │
  └── mcq / lookup / concept
       │
       ▼
     retrieve ─────── Truy vấn Qdrant (dense / filtered)
       │
       ▼
     grade_documents ── Đánh giá relevance (top-1 ≥ 0.75)
       │
       ├── relevant ─────────────────▶ summarize_history ──▶ generate ──▶ finalize ──▶ END
       │                                   (chỉ chạy nếu > 12 turns)
       ├── retry ≥ 1 (hết quota) ───▶ summarize_history ──▶ generate ──▶ finalize ──▶ END
       │
       └── irrelevant + retry < 1
            │
            ▼
          rewrite_query ── LLM viết lại query cho rõ hơn
            │
            └──────────▶ retrieve (loop lại, tối đa 1 lần retry)
```

**Routing functions:**

- **`route_after_classify`:** `query_type == "greeting"` → `generate_greeting`; còn lại → `retrieve`
- **`route_after_grading`:** `docs_relevant == True` hoặc `retry ≥ 1` → `summarize_history`; ngược lại → `rewrite_query`

### 3.4 Query Classification

Phân loại bằng **heuristic** (không dùng LLM), dựa trên regex và pattern matching:

| Type         | Điều kiện                                                                                                                               |
| ------------ | --------------------------------------------------------------------------------------------------------------------------------------- |
| **greeting** | Độ dài < 50 ký tự + khớp pattern chào hỏi (`xin chào`, `hello`, `bạn là ai`, `help`...)                                                 |
| **mcq**      | Chứa `"Câu N"` hoặc đáp án `"A. "`, `"B. "`, `"C. "`, `"D. "`                                                                           |
| **lookup**   | Chứa `"Điều N"` và tùy chọn `"Khoản N"`, `"Điểm X"`; trích xuất `article_no`, `law_id`, `clause_no`, `point_letter` vào `search_params` |
| **concept**  | Mặc định — câu hỏi khái niệm, thuật ngữ, quy định                                                                                       |

**Law ID extraction:** Regex nhận diện mã luật: `LKDBDS2023`, `LNO2023`, `LDD2024`, `LDD2024-SDBS`, `LDS2015`, `LDT2025`, `LXD2014`, `LCRT2022`, `LTHUETNCN*`, `LTHUEGTGT2024`...

### 3.5 Retrieval Logic

**Lookup query:**

- Dense search với metadata filters (`law_id`, `article_no`, `clause_no`, `point_letter`)
- Fallback: `lookup_by_filter()` — Qdrant scroll (không cần vector), dùng khi dense search trả rỗng

**MCQ / Concept query:**

- Dense search, `top_k = 10` (constant `CHAT_TOP_K`)
- **Adaptive threshold:** `max(top1_score - 0.10, 0.55)` — loại bỏ docs có score quá thấp so với top-1
- Giữ tối thiểu `MIN_KEEP_DOCS = 3` documents dù score thấp

**Grading:**

- Top-1 document score ≥ `GRADE_TOP1_MIN` (0.75) → `docs_relevant = True`
- Ngược lại → `docs_relevant = False`, trigger rewrite nếu chưa retry

### 3.6 Prompt Engineering

**System Prompt (`CCMG_SYSTEM_PROMPT` — file `prompts.py`):**

- **Vai trò:** Trợ lý Ôn thi CCMG — giải thích trắc nghiệm, tra cứu điều luật, giải thích khái niệm
- **Phạm vi:** Chỉ trả lời dựa trên documents được cung cấp trong context; không bịa đặt
- **Trích dẫn:** Theo thứ tự `điểm [x], khoản [y], Điều [z] - [Tên luật]`
- **Format output:**
  - MCQ: đáp án đúng, căn cứ pháp lý, giải thích, lý do các đáp án sai
  - Lookup: trích dẫn nguyên văn, diễn giải

**Rewrite Query Prompt (inline trong `graph.py`):**

- Viết lại query để tìm kiếm tốt hơn trong DB pháp luật
- Mở rộng viết tắt: GCN → Giấy chứng nhận, SDĐ → Sử dụng đất, BĐS → Bất động sản, NĐ → Nghị định, TT → Thông tư, UBND...

**Summarize History Prompt (inline trong `graph.py`):**

- Tóm tắt 3–6 bullet points bằng tiếng Việt
- Giữ lại: luật/điều đã thảo luận, kết luận pháp lý, câu hỏi còn mở

### 3.7 LLM Provider

Factory `build_llm()` trong `llm_provider.py` — chọn qua biến môi trường `LLM_PROVIDER`:

| Provider   | Env value | LangChain Class          | Config cần thiết                                     |
| ---------- | --------- | ------------------------ | ---------------------------------------------------- |
| **Gemini** | `gemini`  | `ChatGoogleGenerativeAI` | `GEMINI_API_KEY`                                     |
| **OpenAI** | `openai`  | `ChatOpenAI`             | `OPENAI_API_KEY`                                     |
| **Ollama** | `ollama`  | `ChatOllama`             | `OLLAMA_BASE_URL` (default `http://localhost:11434`) |

Model name cấu hình qua `LLM_MODEL` (default: `gemini-2.5-flash`).

### 3.8 Constants & Hyperparameters

Định nghĩa ở đầu file `graph.py`:

| Constant                         | Giá trị   | Mô tả                                     |
| -------------------------------- | --------- | ----------------------------------------- |
| `CHAT_SEARCH_TYPE`               | `"dense"` | Loại vector search cho chat               |
| `CHAT_TOP_K`                     | `10`      | Số docs tối đa truy xuất                  |
| `SCORE_DROP_MARGIN`              | `0.10`    | Biên độ giảm score cho adaptive threshold |
| `ABSOLUTE_MIN_SCORE`             | `0.55`    | Sàn score tối thiểu                       |
| `MIN_KEEP_DOCS`                  | `3`       | Số docs giữ lại tối thiểu                 |
| `GRADE_TOP1_MIN`                 | `0.75`    | Ngưỡng relevance (top-1 doc)              |
| `HISTORY_MAX_MESSAGES`           | `6`       | Số messages gần nhất đưa vào context      |
| `HISTORY_SUMMARY_TRIGGER`        | `12`      | Trigger summarize khi vượt N turns        |
| `HISTORY_SUMMARY_ITEMS`          | `6`       | Số turns cũ hơn để summarize              |
| `HISTORY_SUMMARY_MAX_LINE_CHARS` | `200`     | Max ký tự mỗi dòng history                |

---

## 4. Data — Bộ dữ liệu luật (law_chunks)

### 4.1 Danh sách văn bản luật

Dữ liệu gồm **~5,340 chunks** từ 15+ văn bản luật liên quan đến thi CCMG, lưu tại `data/law_chunks/`:

| File                                    | Chunks | Văn bản luật                         |
| --------------------------------------- | ------ | ------------------------------------ |
| `LDD2024_chunks.json`                   | 1,266  | Luật Đất đai 2024                    |
| `LDD2024_SDBS_chunks.json`              | 8      | Luật Đất đai 2024 (Sửa đổi, Bổ sung) |
| `LDS2015_chunks.json`                   | 1,635  | Bộ luật Dân sự 2015                  |
| `LKDBDS2023_chunks.json`                | 347    | Luật Kinh doanh Bất động sản 2023    |
| `LNO2023_chunks.json`                   | 787    | Luật Nhà ở 2023                      |
| `LXD2014_chunks.json`                   | 86     | Luật Xây dựng 2014                   |
| `LCRT2022_chunks.json`                  | 261    | Luật Phòng, chống rửa tiền 2022      |
| `LDT2025_chunks.json`                   | 268    | Luật Đầu tư 2025                     |
| `LTHUEGTGT2024_chunks.json`             | 86     | Luật Thuế giá trị gia tăng 2024      |
| `LTHUETNCN2007_chunks.json`             | 96     | Luật Thuế thu nhập cá nhân 2007      |
| `LTHUETNCN_SDBS_chunks.json`            | 11     | Luật Thuế TNCN (Sửa đổi, Bổ sung)    |
| `LTHUETNDN_chunks.json`                 | 87     | Luật Thuế thu nhập doanh nghiệp      |
| `LTHUE_SDBS_chunks.json`                | 39     | Luật Thuế (Sửa đổi, Bổ sung 2014)    |
| `LTHUESDDNONGNGHIEP1993_chunks.json`    | 43     | Thuế sử dụng đất nông nghiệp         |
| `LTHUESDDPHINONGNGHIEP2024_chunks.json` | 52     | Thuế sử dụng đất phi nông nghiệp     |

Nguồn gốc: file `.docx` tại `data/raw/` → chunk bằng `LawChunker` → lưu JSON → upload Qdrant.

### 4.2 Chunk Format

Mỗi file JSON là một array of objects với cấu trúc:

```json
{
  "id": "LKDBDS2023-D61-K1",
  "content": "Điều 61. Điều kiện của tổ chức, cá nhân kinh doanh dịch vụ môi giới bất động sản\nKhoản 1. Tổ chức, cá nhân kinh doanh dịch vụ môi giới bất động sản phải...",
  "metadata": {
    "law_no": "29/2023/QH15",
    "law_title": "Luật kinh doanh bất động sản 2023",
    "law_id": "LKDBDS2023",
    "issued_date": "2023-11-28",
    "effective_date": "2025-01-01",
    "expiry_date": null,
    "signer": "",
    "chapter": "Chương V",
    "chapter_number": "5",
    "chapter_title": "Kinh doanh dịch vụ bất động sản",
    "section": null,
    "article_no": "61",
    "article_title": "Điều kiện của tổ chức, cá nhân kinh doanh dịch vụ môi giới bất động sản",
    "clause_no": "1",
    "clause_intro": "",
    "point_id": null,
    "point_letter": null,
    "exact_citation": "Điều 61 khoản 1"
  }
}
```

**Metadata fields:**

| Field                                            | Mô tả                                      |
| ------------------------------------------------ | ------------------------------------------ |
| `law_no`                                         | Số hiệu văn bản (VD: `31/2024/QH15`)       |
| `law_title`                                      | Tên luật đầy đủ                            |
| `law_id`                                         | Mã ngắn (VD: `LDD2024`, `LKDBDS2023`)      |
| `issued_date` / `effective_date` / `expiry_date` | Ngày ban hành / hiệu lực / hết hiệu lực    |
| `chapter` / `chapter_number` / `chapter_title`   | Thông tin Chương                           |
| `section`                                        | Mục                                        |
| `article_no` / `article_title`                   | Số và tiêu đề Điều                         |
| `clause_no` / `clause_intro`                     | Số Khoản                                   |
| `point_id` / `point_letter`                      | Điểm (VD: `a`, `b`, `c`)                   |
| `exact_citation`                                 | Trích dẫn ngắn gọn (VD: `Điều 61 khoản 1`) |

**Quy tắc đặt chunk ID:** `{law_id}-D{article_no}[-K{clause_no}[-{point_letter}]]`

| Ví dụ ID             | Ý nghĩa                               |
| -------------------- | ------------------------------------- |
| `LDD2024-D1`         | Luật Đất đai 2024, Điều 1 (toàn bộ)   |
| `LDD2024-D2-K1`      | Luật Đất đai 2024, Điều 2, Khoản 1    |
| `LDD2024-SDBS-D1-K1` | Luật ĐĐ 2024 Sửa đổi, Điều 1, Khoản 1 |

### 4.3 Chunking Strategy

Sử dụng `LawChunker` (`app/utils/law_chunker.py`) — tách theo cấu trúc pháp điển Việt Nam:

```
Chương (Chapter) > Mục (Section) > Điều (Article) > Khoản (Clause) > Điểm (Point)
```

- Mỗi chunk = 1 đơn vị pháp lý nhỏ nhất có ý nghĩa (thường là 1 Khoản hoặc 1 Điểm)
- Metadata đầy đủ cho phép filter chính xác khi tra cứu
- `point_id` trên Qdrant sinh từ `UUID5(chunk_id)` → idempotent, không trùng lặp khi re-upload
- File SDBS (Sửa đổi, Bổ sung) có `chapter`/`chapter_number`/`chapter_title` = `null` vì chỉ sửa đổi từng điều cụ thể

---

## 5. Services Layer

| Service                 | File                      | Chức năng                                                                                                              |
| ----------------------- | ------------------------- | ---------------------------------------------------------------------------------------------------------------------- |
| **EmbeddingService**    | `embedding_service.py`    | Load SentenceTransformer `BAAI/bge-m3` (768-dim). Auto-detect CUDA/CPU via `EMBEDDING_DEVICE`. Lazy load, singleton.   |
| **QdrantManager**       | `qdrant_service.py`       | Quản lý Qdrant: tạo collection (dense 768-dim + sparse BM25 + ColBERT), index chunks, hybrid search, scroll by filter. |
| **SearchService**       | `search_service.py`       | Wrapper trên QdrantManager → `SearchResponse` với `DocumentChunk[]`. Hỗ trợ `search()` và `lookup_by_filter()`.        |
| **ChatHistoryService**  | `chat_history_service.py` | CRUD session MongoDB: `ensure_session()`, `create_session()`, `get_messages()`, `add_message()`, `delete_session()`.   |
| **LawIngestionService** | `law_ingest_service.py`   | Pipeline: DOCX → `LawChunker` → chunks JSON → embed → upload Qdrant.                                                   |
| **RAGService**          | `rag_service.py`          | Legacy RAG (retrieve + generate). Chat hiện tại dùng `LegalAgent` thay thế.                                            |
| **HealthService**       | `health_service.py`       | Kiểm tra kết nối Qdrant + MongoDB.                                                                                     |

### 5.1 Hybrid Search Pipeline

`QdrantManager` hỗ trợ multi-stage hybrid retrieval:

```
Stage 1: Parallel retrieval
  ├── Dense search (embedding 768-dim, cosine) → 20 candidates
  └── Sparse search (BM25, Qdrant/bm25)        → 20 candidates

Stage 2: RRF Fusion
  └── Reciprocal Rank Fusion → top 15 candidates

Stage 3: ColBERT Rerank (optional)
  └── Late interaction reranking (colbert-ir/colbertv2.0) → final top_k
```

**Qdrant collection structure:**

- **Dense vector:** 768-dim, cosine similarity, name `"dense"`
- **Sparse vector:** BM25 (`Qdrant/bm25`), IDF modifier, name `"bm25"`
- **ColBERT vector:** `colbert-ir/colbertv2.0`, late interaction, name `"colbertv2.0"`
- **Payload indexes:** keyword/integer indexes cho `law_id`, `article_no`, `clause_no`, `point_letter`, `law_no`, `law_title`

---

## 6. API Endpoints

| Endpoint                   | Method | Mô tả                                               |
| -------------------------- | ------ | --------------------------------------------------- |
| `/`                        | GET    | Thông tin server                                    |
| `/health`                  | GET    | Health check (Qdrant + MongoDB status)              |
| `/chat/`                   | POST   | Chat hỏi đáp → LegalAgent xử lý                     |
| `/search/`                 | POST   | Semantic search (hybrid / dense / sparse / colbert) |
| `/data/chunk-law`          | POST   | Upload .docx → chunk JSON (không upload Qdrant)     |
| `/data/ingest-law`         | POST   | Upload .docx → chunk → embed → upload Qdrant        |
| `/data/ingest-chunks-file` | POST   | Upload file .json chunks có sẵn → Qdrant            |
| `/data/uploaded-laws`      | GET    | Thống kê các luật đã upload trên Qdrant             |

### Request / Response chính

**Chat (`POST /chat/`):**

```json
// Request
{
  "query": "Điều kiện cấp chứng chỉ môi giới BĐS?",
  "session_id": "69b42507a4ed462c419591b1",
  "user_id": "user123",
  "top_k": 5,
  "filters": { "law_id": "LKDBDS2023" }
}

// Response
{
  "answer": "Theo Điều 61, Khoản 1 Luật KDBĐS 2023...",
  "sources": [
    { "id": "LKDBDS2023-D61-K1", "content": "...", "score": 0.95, "metadata": {...} }
  ],
  "query": "Điều kiện cấp chứng chỉ môi giới BĐS?",
  "session_id": "69b42507a4ed462c419591b1",
  "user_id": "user123"
}
```

**Search (`POST /search/`):**

```json
// Request
{
  "query": "quyền sử dụng đất",
  "top_k": 5,
  "search_type": "hybrid",
  "filters": { "law_id": "LDD2024" },
  "dense_candidates": 20,
  "sparse_candidates": 20,
  "rrf_candidates": 15
}
```

**Session ID:** MongoDB `ObjectId` dạng string (24 hex chars). UUID format sẽ bị reject.

---

## 7. Luồng xử lý End-to-End

### 7.1 Chat Flow

```
1. Client gửi POST /chat/ với ChatRequest
       │
2. Router → LegalAgent.process_message(request)
       │
3. ChatHistoryService.ensure_session(session_id, user_id)
   → MongoDB: get hoặc create session (ObjectId)
       │
4. graph.invoke({ messages, request_filters }, config={ thread_id: session_id })
       │
5. LangGraph StateGraph:
   extract_query → classify_query
     ├── greeting → generate_greeting → finalize → END
     └── mcq/lookup/concept → retrieve → grade_documents
         ├── relevant → summarize_history → generate → finalize → END
         └── irrelevant + retry<1 → rewrite_query → retrieve (loop)
       │
6. Retrieve node:
   SearchService.search() → EmbeddingService.encode(query) → Qdrant
       │
7. Generate node:
   LLM invoke (CCMG_SYSTEM_PROMPT + context docs + conversation history)
       │
8. Persist:
   ChatHistoryService.add_message(session_id, "user", query)
   ChatHistoryService.add_message(session_id, "assistant", answer, sources)
       │
9. Return ChatResponse(answer, sources, session_id, user_id)
```

### 7.2 Ingest Flow

```
1. Upload .docx file + metadata (law_id, law_no, law_title)
       │
2. docx_reader.read_docx(file) → raw text
       │
3. LawChunker.chunk(text, metadata) → list[dict] chunks
       │
4. EmbeddingService.encode(contents) → vectors
       │
5. QdrantManager.index_law_chunks(chunks, vectors)
   → point_id = UUID5(chunk_id) → idempotent upload
```

### 7.3 Startup (Lifespan)

Khi FastAPI khởi động (`app/core/lifespan.py`):

1. `_prewarm()` chạy:
   - Load `SearchService` singleton → `EmbeddingService` load SentenceTransformer model
   - Init `LegalAgent` singleton → build LLM, connect MongoDB checkpointer, compile graph
2. Sau khi prewarm xong → server sẵn sàng nhận request

---

## 8. Cấu hình (.env) đầy đủ

```env
# ==================== LLM Provider ====================
LLM_PROVIDER=openai                # gemini | openai | ollama
LLM_MODEL=gpt-4o                   # hoặc gemini-2.5-flash, llama3.2...
GEMINI_API_KEY=your_key
OPENAI_API_KEY=your_key
OLLAMA_BASE_URL=http://localhost:11434

# ==================== Qdrant ====================
QDRANT_URL=https://your-cluster.cloud.qdrant.io
QDRANT_API_KEY=your_key
QDRANT_COLLECTION=ccmg

# ==================== MongoDB ====================
MONGODB_URL=mongodb+srv://user:pass@cluster.mongodb.net/
MONGODB_DATABASE=ccmg_chatbot
MONGODB_CHAT_COLLECTION=chat_sessions
MONGODB_TIMEOUT_MS=5000

# ==================== Embedding ====================
EMBEDDING_MODEL=BAAI/bge-m3
EMBEDDING_DEVICE=cuda               # cuda | cpu (auto-fallback nếu CUDA không khả dụng)
EMBEDDING_BATCH_SIZE=16

# ==================== Hybrid Search ====================
ENABLE_DENSE_VECTOR=true
ENABLE_SPARSE_VECTOR=true
ENABLE_COLBERT_VECTOR=true
DENSE_VECTOR_NAME=dense
SPARSE_VECTOR_NAME=bm25
COLBERT_VECTOR_NAME=colbertv2.0
SPARSE_MODEL=Qdrant/bm25
COLBERT_MODEL=colbert-ir/colbertv2.0
HYBRID_DENSE_CANDIDATES=20
HYBRID_SPARSE_CANDIDATES=20
HYBRID_RRF_CANDIDATES=15

# ==================== Application ====================
APP_NAME=CCMG AI Chatbot
APP_VERSION=1.0.0
DEBUG=true
HOST=0.0.0.0
PORT=8000
TOP_K=5
MAX_TOKENS=1000
TEMPERATURE=0.7
LOG_LEVEL=INFO
```

---

## 9. Lưu ý khi cài đặt (GPU/CUDA)

File `requirements.txt` / `requirements-backend.txt` **không** include `torch` trực tiếp. Khi cài `sentence-transformers`, pip sẽ tự cài `torch` bản **CPU-only** từ PyPI mặc định.

Để dùng GPU (CUDA), cài `torch` bản CUDA **trước** khi cài requirements:

```bash
# Bước 1: Cài torch CUDA 12.4
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu124

# Bước 2: Cài dependencies (sentence-transformers sẽ skip torch vì đã có)
pip install -r requirements-backend.txt
```

Đặt `EMBEDDING_DEVICE=cuda` trong `.env`. Code trong `embedding_service.py` sẽ:

- Kiểm tra `torch.cuda.is_available()`
- Nếu có CUDA → dùng GPU
- Nếu không → log warning và tự động fallback về CPU

---

## 10. Tech Stack

| Layer         | Công nghệ                            | Vai trò                                               |
| ------------- | ------------------------------------ | ----------------------------------------------------- |
| **Backend**   | FastAPI + Uvicorn                    | REST API, async                                       |
| **Agent**     | LangGraph (StateGraph)               | Orchestration: classify → retrieve → grade → generate |
| **LLM**       | Gemini / OpenAI / Ollama             | Sinh câu trả lời, rewrite query, summarize history    |
| **Embedding** | SentenceTransformers (`BAAI/bge-m3`) | 768-dim dense vectors cho văn bản luật VN             |
| **Vector DB** | Qdrant Cloud                         | Dense + Sparse BM25 + ColBERT hybrid search           |
| **Database**  | MongoDB Atlas                        | Chat sessions, LangGraph checkpointer                 |
| **UI**        | Streamlit                            | Giao diện web (Chat, Search, Data Management)         |
| **Chunking**  | Custom `LawChunker`                  | Tách văn bản luật theo cấu trúc pháp điển             |

---

## 11. Code Convention & Style Guide

### 11.1 Naming Convention

| Đối tượng              | Quy tắc                | Ví dụ                                                                |
| ---------------------- | ---------------------- | -------------------------------------------------------------------- |
| **File / module**      | `snake_case.py`        | `legal_agent.py`, `search_service.py`, `law_chunker.py`              |
| **Class**              | `PascalCase`           | `LegalAgent`, `SearchService`, `QdrantManager`, `ChatHistoryService` |
| **Function / method**  | `snake_case`           | `process_message()`, `ensure_session()`, `get_search_service()`      |
| **Biến**               | `snake_case`           | `session_id`, `retrieved_docs`, `top_k`                              |
| **Hằng số**            | `UPPER_SNAKE_CASE`     | `CHAT_TOP_K`, `GRADE_TOP1_MIN`, `HISTORY_MAX_MESSAGES`               |
| **Pydantic model**     | `PascalCase`           | `ChatRequest`, `ChatResponse`, `DocumentChunk`                       |
| **Router prefix**      | `kebab-case` trong URL | `/chat/`, `/search/`, `/data/chunk-law`                              |
| **Test file**          | `test_<module>.py`     | `test_chat_api.py`, `test_legal_agent.py`                            |
| **Test function**      | `test_<mô_tả_hành_vi>` | `test_process_message_generates_session_and_returns_sources`         |
| **Private / internal** | Prefix `_`             | `_prewarm()`, `_init_checkpointer()`, `_legal_agent_instance`        |

### 11.2 Import Ordering

Thứ tự import trong mỗi file Python:

```python
# 1. Standard library
import asyncio
import time
from typing import Optional, Dict, Any

# 2. Third-party packages
from fastapi import APIRouter, Depends, HTTPException
from langchain_core.language_models import BaseChatModel
from pydantic import BaseModel, Field

# 3. Internal modules (app.*)
from app.config.settings import get_settings
from app.core.exceptions import ChatError, ChatProcessingError
from app.core.logger import logger
from app.services.search_service import SearchService
```

### 11.3 Type Hints

- **Bắt buộc** type hints cho function parameters và return types trên tất cả public functions.
- Dùng `typing.Optional[T]` hoặc `T | None` (Python 3.10+) cho nullable.
- Pydantic models dùng `Field(...)` với `description` cho API schema.

```python
def search(self, query: str, top_k: Optional[int] = None) -> SearchResponse:
    ...

class ChatRequest(BaseModel):
    query: str = Field(..., description="User's question or query")
    session_id: Optional[str] = Field(None, description="Existing chat session ID")
```

### 11.4 Docstring

- Sử dụng **Google-style docstrings** cho functions/classes phức tạp.
- Module-level docstring (`"""..."""`) ở dòng đầu mỗi file mô tả ngắn gọn chức năng module.
- Không cần docstring cho functions tự giải thích (getter/setter đơn giản).

```python
"""Search service — wraps QdrantManager and returns typed schema responses."""

def search(self, query: str, top_k: Optional[int] = None) -> SearchResponse:
    """
    Search for relevant documents and return a typed SearchResponse.

    Args:
        query: User's search query.
        top_k: Max number of results to return.

    Returns:
        SearchResponse with typed DocumentChunk list.
    """
```

### 11.5 Error Handling

Hệ thống exception phân tầng trong `app/core/exceptions.py`:

```
Exception
├── ChatError (base, 500)
│   ├── ChatValidationError (400) — input không hợp lệ
│   ├── ChatPersistenceError (503) — MongoDB lỗi
│   ├── ChatRetrievalError (503) — Qdrant/search lỗi
│   └── ChatProcessingError (502) — LLM/agent lỗi
├── EmbeddingError — embedding generation lỗi
├── LLMGenerationError — LLM sinh text lỗi
│
HTTPException (FastAPI built-in)
├── DocumentNotFoundError (404)
└── QdrantConnectionError (503)
```

**Quy tắc:**

- **Router layer:** Catch `ChatError` → trả `HTTPException` với `status_code` và `user_message` an toàn cho client. Catch `Exception` → trả HTTP 500 generic.
- **Service/Agent layer:** Raise `ChatError` subclass kèm log. Không raise `HTTPException` trực tiếp.
- `ChatError` có field `user_message` riêng (không lộ internal error detail cho client).

```python
# Router pattern
try:
    result = await agent.process_message(request)
    return ChatResponse(**result)
except ChatError as e:
    raise HTTPException(status_code=e.status_code, detail=e.user_message)
except Exception as e:
    logger.error(f"Error: {e}")
    raise HTTPException(status_code=500, detail="Service temporarily unavailable.")
```

### 11.6 Logging

- Import: `from app.core.logger import logger` (global singleton) hoặc `logger = logging.getLogger(__name__)` (module-level).
- Format: `%(asctime)s - %(name)s - %(levelname)s - %(message)s`
- Output: console (`stdout`) + file (`logs/app.log`).
- Dùng `logger.info()` cho flow chính, `logger.warning()` cho fallback, `logger.error(..., exc_info=True)` cho exceptions.

### 11.7 Dependency Injection

- **Singleton services:** `@lru_cache()` decorator trong `app/dependencies.py`.
- **Stateless services:** Tạo mới mỗi request (VD: `LawIngestionService`).
- **FastAPI DI:** Router nhận service qua `Depends(get_xxx)`.
- **Agent DI:** `LegalAgent` nhận `llm: BaseChatModel` từ bên ngoài (constructor injection), không tự tạo LLM.

```python
# dependencies.py
@lru_cache()
def get_search_service_dependency() -> SearchService:
    return get_search_service()

# router
@router.post("/")
async def search(svc: SearchService = Depends(get_search_service_dependency)):
    ...
```

### 11.8 Hướng dẫn thêm Feature mới

**Thêm API endpoint mới:**

1. **Schema:** Tạo Request/Response model trong `app/schemas/` (Pydantic `BaseModel` + `Field`).
2. **Service:** Tạo hoặc mở rộng service trong `app/services/`. Business logic nằm ở đây.
3. **Router:** Tạo file router trong `app/routers/`, import schema + service, dùng `Depends()`.
4. **DI:** Đăng ký factory function trong `app/dependencies.py` nếu cần singleton.
5. **Mount:** Thêm `app.include_router(xxx.router)` trong `app/main.py`.
6. **Test:** Tạo `tests/test_<feature>.py` với fake/mock (xem Section 12).

**Thêm Agent tool mới:**

1. Tạo function trong `app/agents/tools/`.
2. Đăng ký tool trong `app/agents/graph.py` (thêm node hoặc gọi trong node hiện có).
3. Cập nhật `CCMGState` nếu cần thêm state field.

---

## 12. Testing

### 12.1 Cấu trúc thư mục test

```
tests/
├── conftest.py                    # sys.path setup
├── test_api.py                    # Integration: health, root endpoints
├── test_chat_api.py               # API-level: POST /chat/ với FakeLegalAgent
├── test_chat_history_service.py   # Unit: ChatHistoryService với FakeRepo
├── test_legal_agent.py            # Unit: LegalAgent với FakeGraph + FakeRepo
└── test_qdrant_filter.py          # Integration: Qdrant filter (cần Qdrant live)
```

### 12.2 Test Convention

| Quy tắc         | Chi tiết                                                                                                  |
| --------------- | --------------------------------------------------------------------------------------------------------- |
| File naming     | `test_<module_hoặc_feature>.py`                                                                           |
| Function naming | `test_<hành_vi_cụ_thể>` — mô tả rõ kỳ vọng                                                                |
| Fixture scope   | `module` cho integration (Qdrant client), mặc định `function` cho unit                                    |
| Mock strategy   | **Không dùng `unittest.mock.patch`** — dùng `monkeypatch` (pytest built-in) để inject fake class/function |
| Fake pattern    | Tạo `FakeXxx` class (in-memory) thay thế real dependency                                                  |
| Test client     | `fastapi.testclient.TestClient(app)` cho API tests                                                        |
| DI override     | `app.dependency_overrides[get_xxx] = lambda: FakeXxx()` → clear sau test                                  |

### 12.3 Mock & Fake Pattern

```python
# Fake in-memory repo (thay thế MongoDB)
class FakeRepo:
    def __init__(self):
        self._sessions: dict = {}

    def create_session(self, title="New Chat") -> dict: ...
    def get_session(self, session_id: str): ...
    def add_message(self, session_id, role, content, *, sources=None, metadata=None): ...

# Inject qua monkeypatch
def _build_service(monkeypatch) -> ChatHistoryService:
    fake_repo = FakeRepo()
    monkeypatch.setattr(chat_history_service_module, "ChatHistoryRepository", lambda: fake_repo)
    return ChatHistoryService()

# Fake LangGraph (thay thế compiled graph)
class FakeGraph:
    def __init__(self, responses):
        self.responses = list(responses)
    def invoke(self, payload, config=None):
        return self.responses.pop(0)
```

### 12.4 Chạy test

```bash
# Chạy toàn bộ unit tests
pytest tests/ -v

# Chạy 1 file cụ thể
pytest tests/test_legal_agent.py -v

# Chạy 1 test function cụ thể
pytest tests/test_legal_agent.py::test_process_message_generates_session_and_returns_sources -v

# Integration test (cần Qdrant đang chạy + data đã ingest)
pytest tests/test_qdrant_filter.py -v -s

# Xem coverage (nếu cài pytest-cov)
pytest tests/ --cov=app --cov-report=term-missing
```

**Lưu ý:**

- Unit tests (`test_chat_api.py`, `test_legal_agent.py`, `test_chat_history_service.py`) **không cần** external service (Qdrant, MongoDB, LLM).
- Integration tests (`test_qdrant_filter.py`) **cần** Qdrant chạy + data ingest sẵn.
- Test dependencies: `pytest`, `httpx`, `pytest-asyncio` (đã có trong `requirements.txt`).

### 12.5 Viết test cho feature mới

1. Tạo file `tests/test_<feature>.py`.
2. Tạo `FakeXxx` class in-memory cho mỗi dependency cần mock.
3. Dùng `monkeypatch.setattr()` để inject fake vào module target.
4. Mỗi test function kiểm tra **1 hành vi** cụ thể — tên function mô tả rõ kỳ vọng.
5. Dùng `assert` trực tiếp (không dùng `self.assertEqual`).
6. Cleanup `app.dependency_overrides.clear()` sau mỗi API test.

---

## 13. Development Workflow

### 13.1 Setup môi trường

```bash
# Clone & tạo virtual environment
git clone <repo_url>
cd ccmg_chatbot
python -m venv venv

# Activate (Windows)
venv\Scripts\activate

# Activate (macOS/Linux)
source venv/bin/activate

# Cài dependencies
pip install -r requirements.txt

# Tạo file .env từ template (xem Section 8)
cp .env.example .env   # hoặc tạo thủ công
```

### 13.2 Chạy dev server

```bash
# Backend API (hot reload)
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# Streamlit UI
streamlit run ui/streamlit_app.py --server.port 8501
```

### 13.3 Docker

```bash
# Build
docker build -t ccmg-backend:latest .

# Run
docker run -d --name ccmg-backend -p 8000:8000 --env-file .env ccmg-backend:latest
```

### 13.4 Quy tắc quan trọng

| Quy tắc                  | Chi tiết                                                                                     |
| ------------------------ | -------------------------------------------------------------------------------------------- |
| **Session ID format**    | MongoDB ObjectId — chuỗi 24 ký tự hex. UUID format **sẽ bị reject** bởi MongoDB layer.       |
| **Chunk ID format**      | `{law_id}-D{article_no}[-K{clause_no}[-{point_letter}]]` — VD: `LDD2024-D2-K1`               |
| **Point ID trên Qdrant** | `UUID5(chunk_id)` — idempotent, không trùng lặp khi re-upload.                               |
| **Embedding model**      | `BAAI/bge-m3` (768-dim) — **không** đổi model mà không re-embed toàn bộ data.                |
| **LLM swap**             | Chỉ cần đổi `LLM_PROVIDER` + `LLM_MODEL` trong `.env`. Không sửa code.                       |
| **Singleton services**   | Dùng `@lru_cache()` — **không** tạo instance mới trong mỗi request (trừ stateless pipeline). |
