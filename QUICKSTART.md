# 🚀 Quick Start Guide

## 1. Cài đặt dependencies

```bash
pip install -r requirements.txt
```

## 2. Lấy Gemini API Key

1. Truy cập: https://aistudio.google.com/app/apikey
2. Đăng nhập bằng Google account
3. Click "Create API Key"
4. Copy API key

## 3. Cấu hình .env

Mở file `.env` và thêm API key:

```bash
GEMINI_API_KEY=your_api_key_here
```

## 4. Khởi động Qdrant

```bash
docker run -p 6333:6333 qdrant/qdrant
```

## 5. Thêm dữ liệu

Tạo file trong `data/raw/`:

```bash
# Tạo file mẫu
echo "Đây là tài liệu về Python. Python là ngôn ngữ lập trình..." > data/raw/python.txt
echo "RAG là viết tắt của Retrieval-Augmented Generation..." > data/raw/rag.txt
```

## 6. Ingest dữ liệu

```bash
python data/scripts/ingest_data.py
```

## 7. Chạy server

```bash
python app/main.py
```

## 8. Test API

Mở trình duyệt: http://localhost:8000/docs

Hoặc test với curl:

```bash
# Health check
curl http://localhost:8000/health

# Chat
curl -X POST http://localhost:8000/chat/ \
  -H "Content-Type: application/json" \
  -d '{"query": "Python là gì?"}'
```

## Các lỗi thường gặp

### Lỗi: "gemini_api_key field required"
➡️ Bạn chưa set GEMINI_API_KEY trong file .env

### Lỗi: "Connection refused" (Qdrant)
➡️ Qdrant chưa chạy, run: `docker run -p 6333:6333 qdrant/qdrant`

### Lỗi: "No documents found"
➡️ Chưa ingest data, run: `python data/scripts/ingest_data.py`
