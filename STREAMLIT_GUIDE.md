# 🚀 RAG Data Pipeline với Streamlit

## Quy trình xử lý dữ liệu mới

### 📋 Tổng quan quy trình

```
1. Upload Documents (Word/PDF)
   ↓
2. Chunking với thuật toán tùy chỉnh
   ↓
3. Preview JSON + AI Review với Gemini
   ↓
4. Upload to Qdrant Collection
```

## 🎯 Các bước thực hiện

### Bước 1: Cài đặt dependencies

```bash
# Activate virtual environment (nếu chưa có)
python3 -m venv venv
source venv/bin/activate

# Cài đặt
pip install -r requirements.txt
```

### Bước 2: Cấu hình .env

Đảm bảo file `.env` có đầy đủ:
```env
GEMINI_API_KEY=your_key_here
QDRANT_HOST=your_qdrant_host
QDRANT_API_KEY=your_qdrant_key
QDRANT_COLLECTION_NAME=rag_documents
```

### Bước 3: Chạy Streamlit App

```bash
streamlit run streamlit_app.py
```

App sẽ mở tại: http://localhost:8501

## 🎨 Giao diện Streamlit

### 📤 Step 1: Upload Documents
- Upload file Word (.docx, .doc) hoặc PDF
- Chọn nhiều file cùng lúc
- Xem preview danh sách file và kích thước
- Click "Tiến hành xử lý"

### ✂️ Step 2: Chunking
- Xem tổng quan nội dung đã extract
- Điều chỉnh tham số:
  - Chunk Size (100-2000 characters)
  - Chunk Overlap (0-500 characters)
- Click "Bắt đầu Chunking"
- **Thuật toán chunking**: Xem file `data/scripts/chunking_algorithm.py`

### 🔍 Step 3: Preview & AI Review
- **Preview JSON**: Xem trước dữ liệu chunks
- **Download JSON**: Tải về file JSON đầy đủ
- **AI Review**: 
  - Gemini phân tích chất lượng chunks
  - Phát hiện vấn đề: chunks quá ngắn/dài, cắt ngang câu, trùng lặp
  - Đưa ra đề xuất cải thiện
  - Hiển thị status: ✅ Good | ⚠️ Warning | ❌ Error

### 🚀 Step 4: Upload to Qdrant
- Xem tổng quan: số chunks, collection name, embedding model
- Confirm và upload
- Theo dõi progress bar
- Xem kết quả: tổng documents trong collection

## ⚙️ Tùy chỉnh Chunking Algorithm

File: `data/scripts/chunking_algorithm.py`

```python
def chunk_documents(documents, chunk_size, chunk_overlap):
    # TODO: Implement your algorithm here
    # 
    # Available strategies:
    # - Simple size-based chunking
    # - Paragraph-based chunking
    # - Sentence-based chunking
    # - Semantic chunking
    # - Custom business logic
    
    pass
```

### Ví dụ strategies có sẵn:

**1. Paragraph-based:**
```python
def advanced_chunking_example(text, strategy='paragraph'):
    if strategy == 'paragraph':
        chunks = [p.strip() for p in text.split('\n\n') if p.strip()]
        return chunks
```

**2. Sentence-based:**
```python
if strategy == 'sentence':
    sentences = re.split(r'[.!?]+', text)
    chunks = [s.strip() for s in sentences if s.strip()]
    return chunks
```

**3. Semantic chunking:**
- TODO: Implement với sentence embeddings
- Group semantically similar sentences

## 📊 Output Format

Mỗi chunk là một point trong Qdrant:

```json
{
  "content": "nội dung chunk...",
  "metadata": {
    "source": "document.docx",
    "chunk_index": 0,
    "total_chunks": 10,
    "chunk_size": 512
  }
}
```

## 🤖 AI Review Details

AI Review sẽ kiểm tra:

1. ✅ Độ dài chunks hợp lý
2. ✅ Không cắt ngang câu
3. ✅ Không có chunks trùng lặp
4. ✅ Metadata đầy đủ
5. ✅ Không có chunks rỗng
6. ✅ Không mất thông tin quan trọng

### Cơ chế xử lý JSON dài:

- **Sampling**: Nếu > 50 chunks, sample đều
- **Batching**: Chia nhỏ thành batches (max 5000 chars/batch)
- **Sequential review**: Review từng batch
- **Aggregation**: Tổng hợp kết quả từ tất cả batches

## 🎯 Workflow Example

```bash
# 1. Chạy app
streamlit run streamlit_app.py

# 2. Upload file Word/PDF

# 3. Customize chunking trong:
vim data/scripts/chunking_algorithm.py

# 4. Trong UI:
#    - Chunk documents
#    - Preview JSON
#    - AI Review
#    - Upload to Qdrant

# 5. Sử dụng data trong FastAPI:
python app/main.py
```

## 📁 Cấu trúc file mới

```
CCMG_RAG/
├── streamlit_app.py              # 🆕 Main Streamlit UI
├── data/
│   ├── raw/                      # Upload files here
│   └── scripts/
│       ├── document_loader.py    # 🆕 Word/PDF loader
│       ├── chunking_algorithm.py # 🆕 Your custom chunking
│       └── ai_reviewer.py        # 🆕 Gemini AI review
├── app/                          # FastAPI (unchanged)
├── qdrant/                       # Qdrant client (unchanged)
└── config/                       # Settings (unchanged)
```

## 🔧 Tips & Best Practices

1. **Chunk Size**: 
   - Nhỏ (100-300): Tìm kiếm chính xác, context ít
   - Vừa (300-700): Cân bằng
   - Lớn (700-1500): Context nhiều, tìm kiếm rộng

2. **Overlap**:
   - Dùng 10-20% của chunk_size
   - Tránh mất thông tin ở biên

3. **AI Review**:
   - Luôn review trước khi upload
   - Nếu có warning, xem xét chunk lại
   - Nếu error, nhất định phải sửa

4. **Custom Chunking**:
   - Hiểu rõ domain của data
   - Test với nhiều strategies
   - Đo lường quality với AI review

## 🐛 Troubleshooting

**Lỗi: "Import error"**
```bash
pip install -r requirements.txt --upgrade
```

**Lỗi: "Gemini API"**
- Check GEMINI_API_KEY trong .env
- Đảm bảo có quota

**Lỗi: "Qdrant connection"**
- Check QDRANT_HOST và QDRANT_API_KEY
- Test connection với curl

**Chunks không tốt:**
- Điều chỉnh chunk_size và overlap
- Thử strategies khác trong chunking_algorithm.py
- Dùng AI review để phát hiện vấn đề

---

**Happy Chunking! 🚀**
