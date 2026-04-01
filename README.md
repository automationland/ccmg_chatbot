# CCMG Chatbot - Trợ Lý Hỗ Trợ Ôn Thi Chứng Chỉ Hành Nghề Môi Giới Bất Động Sản

API Chatbot RAG xây dựng bằng FastAPI, Qdrant, MongoDB và Gemini. Dự án này phục vụ như một **trợ lý học tập thông minh**, giúp học viên ôn thi Chứng chỉ Hành nghề Môi giới Bất động sản tra cứu kiến thức, giải thích thuật ngữ chuyên ngành và hiểu rõ các quy định pháp lý liên quan (Luật Đất đai, Luật Nhà ở, Luật Kinh doanh BĐS...).

Chatbot sử dụng chiến lược chunking đặc thù: tách tài liệu ôn thi và văn bản pháp luật theo cấu trúc logic `Chương > Mục > Điều > Khoản > Điểm` nhằm đảm bảo tính chính xác tuyệt đối khi truy xuất kiến thức cho học viên.

## Tính năng chính

- **Trợ lý học tập (LegalAgent):** Chat hỏi đáp chuyên môn, giải thích thuật ngữ, luật lệ chuyên ngành bất động sản hỗ trợ quá trình làm bài thi.
- **Semantic Search:** Truy xuất nhanh, chính xác kiến thức ôn tập từ cơ sở dữ liệu Qdrant cho phân hệ Bài học và Từ điển thuật ngữ.
- **Quản lý lịch sử học tập:** Lưu trữ phiên hỏi đáp của người dùng bằng MongoDB, giúp học viên dễ dàng xem lại mạch hội thoại ôn tập.
- **Xử lý tài liệu học tập:** Upload tài liệu (`.docx` / `.doc`), phân mảnh (chunk) cấu trúc chuyên sâu và Ingest vào Vector DB.
- **Quản lý Chunking thông minh:** Định danh `point_id` trên Qdrant được sinh ổn định từ `chunk_id` của tài liệu gốc, tránh tạo dữ liệu trùng lặp khi nạp lại thông tin bài học hay văn bản luật sửa đổi.
- **Health check:** Giám sát trạng thái hoạt động của cả nền tảng Qdrant và MongoDB.

## Cấu trúc dự án

```text
ccmg_chatbot/
├── app/
│   ├── agents/
│   │   ├── legal_agent.py
│   │   └── tools/
│   ├── config/
│   │   └── settings.py
│   ├── core/
│   │   ├── exceptions.py
│   │   ├── lifespan.py
│   │   └── logger.py
│   ├── repositories/
│   │   ├── chat_history_repo.py
│   │   └── mongodb_repository.py
│   ├── routers/
│   │   ├── chat.py
│   │   ├── data_management.py
│   │   ├── health.py
│   │   └── search.py
│   ├── schemas/
│   │   ├── chat.py
│   │   └── data.py
│   ├── services/
│   │   ├── chat_history_service.py
│   │   ├── embedding_service.py
│   │   ├── health_service.py
│   │   ├── law_ingest_service.py
│   │   ├── qdrant_service.py
│   │   ├── rag_service.py
│   │   └── search_service.py
│   ├── utils/
│   │   ├── docx_reader.py
│   │   └── law_chunker.py
│   ├── dependencies.py
│   └── main.py
├── data/
├── logs/
├── tests/
├── requirements.txt
└── README.md
```

## Luồng xử lý chính

1. Học viên gửi câu hỏi ôn tập tới endpoint `/chat/`.
2. `LegalAgent` phân tích câu hỏi và quyết định việc gọi tool tìm kiếm để truy vấn các tài liệu ôn thi tương ứng.
3. `SearchService` truy vấn Qdrant bằng embedding vector để trích xuất các chủ đề, quy định, bài học liên quan nhất.
4. Agent tổng hợp cơ sở kiến thức, giải thích dễ hiểu, giúp học viên củng cố kiến thức trước các câu hỏi khó.
5. Lịch sử hội thoại được tự động lưu vào MongoDB cho phiên học tương lai.

```mermaid
flowchart TD
    %% ===== USER =====
    USER([User])

    %% ===== ENTRY =====
    ROUTER["POST /chat"]
    AGENT["LegalAgent"]

    %% ===== PIPELINE =====
    subgraph PIPELINE["Query Processing Pipeline"]
        direction TB

        A["Preprocess Query"]

        %% INTENT
        subgraph INTENT["Intent Detection"]
            B1["Regex Rules"]
            B2["LLM Fallback"]
            B1 -->|Matched| B_OUT["Intent"]
            B1 -->|No match| B2 --> B_OUT
        end

        %% MAIN
        C["Retrieve Context"]
        D["Relevance Check"]
        E["Query Reformulation"]
        F["Generate Answer"]

        G["Greeting"]
        H["General Chat"]

        I["Finalize"]

        %% Flow
        A --> B1

        B_OUT -->|Legal Query| C
        B_OUT -->|Greeting| G
        B_OUT -->|General| H

        C --> D
        D -->|Good| F
        D -->|Bad| E
        E --> C

        %% FIXED PART
        F --> I

        G --> I
        H --> I
    end

    %% ===== SERVICES =====
    subgraph SERVICES["Core Services"]
        RAG["RAG Service"]
        SEARCH["Vector Search"]
        WEB["Web Search"]
        LLM["LLM"]
        HISTORY["Chat History"]
    end

    %% ===== STORAGE =====
    subgraph STORAGE["Data Layer"]
        VECTOR_DB["Vector DB"]
        DB["Database"]
    end

    %% ===== MAIN FLOW =====
    USER --> ROUTER --> AGENT --> PIPELINE
    PIPELINE --> AGENT --> RESPONSE["Response"]
    RESPONSE --> USER

    %% ===== SERVICE CALLS (dashed) =====
    C -.-> RAG
    RAG -.-> SEARCH -.-> VECTOR_DB
    RAG -.-> WEB

    %% QUAN TRỌNG: LLM chỉ là dependency
    F -.-> LLM
    B2 -.-> LLM

    %% HISTORY
    AGENT -.-> HISTORY -.-> DB
```

**Luồng nạp tài liệu (Ingest tài liệu giảng dạy/luật BĐS):**

1. Quản trị viên upload tài liệu/luật qua chức năng `/data/chunk-law` hoặc `/data/ingest-law`.
2. Hệ thống (`LawChunker`) tiến hành tách tự động file word theo trật tự logic của văn bản.
3. Mỗi thành phần kiến thức được đánh dấu bởi mã `chunk_id` (Ví dụ: `LKDBDS2023-D61-K1` đại diện cho _Điều 61 Khoản 1 Luật Kinh doanh BĐS 2023_).
4. `point_id` sinh ra từ `chunk_id` bảo đảm tính duy nhất của dữ liệu trên Qdrant nhằm phục vụ hệ thống truy vấn lâu dài.

## Yêu cầu nền tảng

- Trong file requirements.txt đã khai báo đầy đủ các thư viện cần thiết

## Hướng dẫn cài đặt

```bash
python -m venv venv
```

**Môi trường Windows:**

```bash
venv\Scripts\activate
```

**Môi trường macOS/Linux:**

```bash
source venv/bin/activate
```

**Cài đặt các thư viện cần thiết:**

```bash
pip install -r requirements.txt
```

## Cấu hình biến môi trường (`.env`)

Tạo file `.env` tại thư mục root và khai báo thông số bắt buộc:

```env
GEMINI_API_KEY=your_gemini_api_key
LLM_MODEL=gemini-2.5-flash

QDRANT_URL=
QDRANT_API_KEY=
QDRANT_COLLECTION=ccmg

MONGODB_URL=mongodb://localhost:27017
MONGODB_DATABASE=ccmg_chatbot
MONGODB_CHAT_COLLECTION=chat_sessions
MONGODB_TIMEOUT_MS=5000

APP_NAME=CCMG AI Chatbot
APP_VERSION=1.0.0
DEBUG=True
HOST=0.0.0.0
PORT=8000

EMBEDDING_MODEL=minhquan6203/paraphrase-vietnamese-law
EMBEDDING_DEVICE=cpu
EMBEDDING_BATCH_SIZE=16
TOP_K=5
MAX_TOKENS=1000
TEMPERATURE=0.7
LOG_LEVEL=INFO
LAW_CHUNK_NAMESPACE=12345678-1234-5678-1234-567812345678
```

## Khởi chạy service

Sử dụng lệnh sau để khởi động Chatbot API ở môi trường dev:

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Sử dụng lệnh này để chạy giao diện streamlit:

```bash
streamlit run ui/streamlit_app.py --server.port 8501
```

Sau khi khởi chạy thành công:

- API Service: `http://localhost:8000`
- Swagger UI (Test API Interactive): `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

## Danh mục API endpoint

| Endpoint           | Method | Mô tả                                                                            |
| ------------------ | ------ | -------------------------------------------------------------------------------- |
| `/`                | GET    | Thông tin cơ bản và trạng thái của server                                        |
| `/health`          | GET    | Kiểm tra sự ổn định kết nối tới Qdrant và MongoDB                                |
| `/chat/`           | POST   | Gửi tin nhắn hỏi đáp, phục vụ trợ lý học tập                                     |
| `/search/`         | POST   | Tìm kiếm từ khoá (Semantic Search) cho từ điển thuật ngữ/kiến thức BĐS           |
| `/data/chunk-law`  | POST   | Upload file tài liệu (.docx), phân mảnh cấu trúc và trả về định dạng JSON        |
| `/data/ingest-law` | POST   | Upload file tài liệu, extract, nhúng vector (embed) và tự động insert vào Qdrant |

## Ví dụ gọi Call API thực tế

### Kiểm tra sức khoẻ server (Health check)

```bash
curl http://localhost:8000/health
```

### Tra cứu khái niệm / quy định ôn tập (Search)

```bash
curl -X POST http://localhost:8000/search/ \
  -H "Content-Type: application/json" \
  -d '{
    "query": "điều kiện cấp chứng chỉ hành nghề môi giới bất động sản",
    "top_k": 5,
    "filters": {
      "law_id": "LKDBDS2023"
    }
  }'
```

### Hỏi đáp cùng Trợ lý học tập (Chatbot)

```bash
curl -X POST http://localhost:8000/chat/ \
  -H "Content-Type: application/json" \
  -d '{
    "query": "Hành vi nào bị nghiêm cấm trong kinh doanh dịch vụ môi giới bất động sản?",
    "top_k": 5
  }'
```

### Chunking (Phân mảnh) Tài liệu ôn thi

```bash
curl -X POST http://localhost:8000/data/chunk-law \
  -F "file=@data/LKDBDS2023.docx" \
  -F "law_id=LKDBDS2023" \
  -F "law_no=29/2023/QH15" \
  -F "law_title=Luật Kinh doanh Bất động sản 2023"
```

### Nạp dữ liệu kiến thức vào Vector DB (Ingest)

```bash
curl -X POST http://localhost:8000/data/ingest-law \
  -F "file=@data/LKDBDS2023.docx" \
  -F "law_id=LKDBDS2023" \
  -F "law_no=29/2023/QH15" \
  -F "law_title=Luật Kinh doanh Bất động sản 2023"
```

## Chạy kiểm thử (Unit Tests)

```bash
pytest tests/
```

## Tài liệu chi tiết

Xem [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) để hiểu toàn bộ kiến trúc dự án, bao gồm:

- Agent architecture (LangGraph StateGraph, nodes, routing, prompts)
- Bộ dữ liệu luật (~5,340 chunks từ 15+ văn bản luật)
- Hybrid search pipeline (dense + BM25 + ColBERT)
- Luồng xử lý end-to-end
- Cấu hình đầy đủ

## Docker

```bash
docker build -t ccmg-backend:latest .
docker rm -f ccmg-backend
docker run -d --name ccmg-backend -p 8000:8000 --env-file .env ccmg-backend:latest
```

## Tài nguyên kỹ thuật

- [FastAPI](https://fastapi.tiangolo.com/)
- [Qdrant](https://qdrant.tech/documentation/)
- [MongoDB](https://www.mongodb.com/docs/)
- [LangGraph](https://langchain-ai.github.io/langgraph/)
- [Sentence-Transformers](https://www.sbert.net/)
