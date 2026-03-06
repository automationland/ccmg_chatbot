# RAG Chatbot Project

Dự án RAG (Retrieval-Augmented Generation) Chatbot sử dụng FastAPI và Qdrant vector database.

## 🚀 Tính năng

- ✅ Xử lý và làm sạch dữ liệu tự động
- ✅ Vector embeddings với Sentence Transformers
- ✅ Lưu trữ và tìm kiếm vector với Qdrant
- ✅ API RESTful với FastAPI
- ✅ RAG (Retrieval-Augmented Generation) với Google Gemini
- ✅ Tìm kiếm ngữ nghĩa (semantic search)
- ✅ Hỗ trợ metadata filtering
- ✅ Load toàn bộ cấu hình từ biến môi trường

## 📁 Cấu trúc dự án

```
CCMG_RAG/
├── app/                        # Ứng dụng FastAPI
│   ├── api/                    # API endpoints
│   │   ├── chat.py            # Chat RAG endpoint
│   │   ├── search.py          # Search endpoint
│   │   ├── index.py           # Indexing endpoint
│   │   └── health.py          # Health check
│   ├── models/                # Pydantic models
│   │   └── schemas.py         # Request/Response schemas
│   ├── services/              # Business logic
│   │   └── rag_service.py     # RAG service
│   └── main.py                # FastAPI app
├── data/                       # Dữ liệu
│   ├── raw/                   # Dữ liệu thô
│   ├── processed/             # Dữ liệu đã xử lý
│   └── scripts/               # Scripts xử lý dữ liệu
│       ├── data_loader.py     # Load dữ liệu
│       ├── text_processor.py  # Xử lý text
│       └── ingest_data.py     # Script ingest data
├── qdrant/                     # Qdrant integration
│   └── client.py              # Qdrant client manager
├── config/                     # Configuration
│   └── settings.py            # App settings
├── utils/                      # Utilities
├── tests/                      # Tests
├── requirements.txt           # Python dependencies
├── .env.example              # Environment variables template
└── README.md                 # Documentation

```

## 🛠️ Cài đặt

### 1. Yêu cầu

- Python 3.9+
- Google Gemini API key
- OpenAI API key (hoặc Anthropic)

### 2. Clone và cài đặt dependencies

```bash
# Clone repository
cd CCMG_RAG

# Tạo virtual environment
python -m venv venv

# Activate virtual environment
# macOS/Linux:
source venv/bin/activate
# Windows:
# venv\Scripts\activate

# Cài đặt dependencies
pip install -r requirements.txt
```

### 3. Cấu hình môi trường

```bash
# Copy file .env.example
cp .env.example .env
Gemini API key của bạn
# GEMINI_API_KEY=your_key_here
# QDRANT_HOST=localhost
# QDRANT_PORT=6333
# ...
```

**Lấy Gemini API Key:**

1. Truy cập https://aistudio.google.com/app/apikey
2. Tạo API key mới
3. Copy và paste vào file `.env...

````

### 4. Chạy Qdrant

**Option A: Docker (Khuyến nghị)**

```bash
docker run -p 6333:6333 qdrant/qdrant
````

**Option B: Docker Compose**

```bash
# Tạo file docker-compose.yml
cat > docker-compose.yml << EOF
version: '3.8'
services:
  qdrant:
    image: qdrant/qdrant
    ports:
      - "6333:6333"
    volumes:
      - ./qdrant_storage:/qdrant/storage
EOF

# Chạy
docker-compose up -d
```

## 🚦 Sử dụng

### 1. Chuẩn bị dữ liệu

Đặt các file dữ liệu của bạn vào thư mục `data/raw/`:

```bash
# Ví dụ: thêm file text
echo "Đây là nội dung tài liệu mẫu..." > data/raw/sample.txt

# Hoặc file JSON
echo '{"content": "Nội dung tài liệu...", "title": "Tiêu đề"}' > data/raw/sample.json
```

### 2. Ingest dữ liệu vào Qdrant

```bash
# Chạy script ingest data
python data/scripts/ingest_data.py
```

### 3. Chạy API server

```bash
# Chạy server
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Server sẽ chạy tại: `http://localhost:8000`

API docs: `http://localhost:8000/docs`

### 4. Test API

**Health Check:**

```bash
curl http://localhost:8000/health
```

**Search (tìm kiếm tài liệu):**

```bash
curl -X POST http://localhost:8000/search/ \
  -H "Content-Type: application/json" \
  -d '{
    "query": "câu hỏi của bạn",
    "top_k": 5
  }'
```

**Chat (RAG - trả lời câu hỏi):**

```bash
curl -X POST http://localhost:8000/chat/ \
  -H "Content-Type: application/json" \
  -d '{
    "query": "câu hỏi của bạn",
    "top_k": 5
  }'
```

**Index (thêm tài liệu mới):**

```bash
curl -X POST http://localhost:8000/index/ \
  -H "Content-Type: application/json" \
  -d '{
    "documents": [
      {
        "content": "Nội dung tài liệu...",
        "title": "Tiêu đề",
        "metadata": "optional"
      }
    ]
  }'
```

## 📚 API Endpoints

| Endpoint   | Method | Mô tả             |
| ---------- | ------ | ----------------- |
| `/`        | GET    | Root endpoint     |
| `/health`  | GET    | Health check      |
| `/chat/`   | POST   | Chat với RAG      |
| `/search/` | POST   | Tìm kiếm tài liệu |

Tất cả các tham số được load từ biến môi trường trong file `.env`:

### API Configuration

- **GEMINI_API_KEY**: API key cho Google Gemini (bắt buộc)

### Qdrant Configuration

- **QDRANT_HOST**: Địa chỉ Qdrant server (mặc định: localhost)
- **QDRANT_PORT**: Port Qdrant (mặc định: 6333)
- **QDRANT_API_KEY**: API key cho Qdrant Cloud (tùy chọn)
- **QDRANT_COLLECTION_NAME**: Tên collection (mặc định: rag_documents)

### Application Settings

- **APP_NAME**: Tên ứng dụng
- **APP_VERSION**: Phiên bản
- **DEBUG**: Debug mode (True/False)
- **HOST**: Host address (mặc định: 0.0.0.0)
- **PORT**: Port (mặc định: 8000)

### Model Settings

- **EMBEDDING_MODEL**: Model embedding (mặc định: all-MiniLM-L6-v2)
- **LLM_MODEL**: Gemini model (mặc định: gemini-2.0-flash-exp)
- **CHUNK_SIZE**: Kích thước chunk văn bản (mặc định: 512)
- **CHUNK_OVERLAP**: Độ overlap giữa chunks (mặc định: 50)
- **TOP_K**: Số lượng tài liệu retrieve (mặc định: 5)
- **MAX_TOKENS**: Số token tối đa cho response (mặc định: 1000)
- **TEMPERATURE**: Temperature cho LLM (mặc định: 0.7)

### Logging

- **LOG_LEVEL**: Mức độ logging (INFO, DEBUG, WARNING, ERROR)I
- **QDRANT_HOST/PORT**: Địa chỉ Qdrant server
- **EMBEDDING_MODEL**: Model embedding (mặc định: all-MiniLM-L6-v2)
- **LLM_MODEL**: LLM model (mặc định: gpt-3.5-turbo)
- **CHUNK_SIZE**: Kích thước chunk văn bản
- **CHGemini API:**
- Kiểm tra API key trong file `.env`
- Kiểm tra quota API tại https://aistudio.google.com/
- Đảm bảo model name đúng (gemini-2.0-flash-exp, gemini-1.5-pro, etc.)

## 🧪 Testing

```bash
# Chạy tests
pytest tests/

# Với coverage
pytest --cov=app tests/
```

Google Gemini API](https://ai.google.dev/gemini-api/docs)

- [Google GenAI Python SDK](https://github.com/googleapis/python-genai

## 📝 Quy trình phát triển

1. **Thêm dữ liệu mới**: Đặt file vào `data/raw/`
2. **Xử lý dữ liệu**: Chỉnh sửa `data/scripts/text_processor.py` nếu cần
3. **Ingest**: Chạy `python data/scripts/ingest_data.py`
4. **Test API**: Sử dụng `/docs` để test

## 🐛 Troubleshooting

**Lỗi kết nối Qdrant:**

- Kiểm tra Qdrant có đang chạy không: `docker ps`
- Kiểm tra port 6333 có available không

**Lỗi OpenAI API:**

- Kiểm tra API key trong file `.env`
- Kiểm tra quota API của bạn

**Lỗi embedding model:**

- Model sẽ tự động download lần đầu
- Cần kết nối internet và dung lượng ổ đĩa

## 📖 Tài liệu thêm

- [FastAPI Documentation](https://fastapi.tiangolo.com/)
- [Qdrant Documentation](https://qdrant.tech/documentation/)
- [Sentence Transformers](https://www.sbert.net/)
- [OpenAI API](https://platform.openai.com/docs)

## 📄 License

MIT License

## 👥 Đóng góp

Mọi đóng góp đều được chào đón! Vui lòng tạo issue hoặc pull request.

---

**Phát triển bởi CCMG Team** 🚀
