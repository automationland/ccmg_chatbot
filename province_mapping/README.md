# 🗺️ Province Mapping — 63 Tỉnh Cũ → 34 Tỉnh Mới

Chuyển đổi mã tỉnh/thành phố theo Nghị quyết sắp xếp đơn vị hành chính cấp tỉnh 2025.  
Có hiệu lực từ **01/07/2025**: 63 tỉnh/thành → 34 tỉnh/thành, bỏ cấp huyện (3 cấp → 2 cấp).

---

## 📁 Cấu trúc dự án

```
province_mapping/
├── old_data/                         # Data cũ (63 tỉnh, 3 cấp)
│   ├── mongo_data_vn_unit.json       #   Province → District → Ward
│   ├── administrative_regions.json   #   8 vùng hành chính
│   └── administrative_units.json     #   10 loại đơn vị (Tỉnh, Quận, Huyện, Phường, Xã...)
│
├── new_data/                         # Data mới (34 tỉnh, 2 cấp)
│   ├── mongo_data_vn_unit.json       #   Province → Ward (không qua District)
│   ├── administrative_regions.json   #   8 vùng hành chính
│   └── administrative_units.json     #   5 loại đơn vị (Tỉnh, TP TW, Phường, Xã, Đặc khu)
│
├── province_mapping.json             # ⭐ Mapping chính: 63 → 34
├── old_to_new_lookup.json            # Dict tra nhanh {old_code → new_code}
│
├── app.py                            # FastAPI server + REST API
├── ui.html                           # UI test chuyển đổi
│
├── test.py                           # Test cấu trúc data mới
├── validate_data.py                  # Validate cả data cũ + mới
├── verify_mapping.py                 # Verify mapping coverage 100%
│
└── README.md
```

---

## 🚀 Cài đặt & Chạy

### Yêu cầu

- Python 3.10+
- Virtual environment với `fastapi` và `uvicorn`

### Cài đặt

```bash
# Từ thư mục gốc CCMG_RAG (nơi có venv)
source venv/bin/activate

# Cài dependencies (nếu chưa có)
pip install fastapi 'uvicorn[standard]'
```

### Chạy API + UI

```bash
cd province_mapping

# Cách 1: Chạy trực tiếp
../venv/bin/python app.py

# Cách 2: Dùng uvicorn (có reload)
source ../venv/bin/activate
uvicorn app:app --reload --port 8080
```

Mở trình duyệt: **http://localhost:8080**

---

## 📡 API Endpoints

| Method | Endpoint | Mô tả |
|--------|----------|-------|
| `GET` | `/api/stats` | Thống kê tổng quan |
| `GET` | `/api/old-provinces` | Danh sách 63 tỉnh cũ |
| `GET` | `/api/new-provinces` | Danh sách 34 tỉnh mới |
| `GET` | `/api/mapping` | Bảng mapping đầy đủ |
| `GET` | `/api/convert/{old_code}` | Chuyển 1 tỉnh cũ → mới |
| `POST` | `/api/convert-batch` | Chuyển nhiều tỉnh cùng lúc |
| `GET` | `/api/old-province/{old_code}` | Chi tiết tỉnh cũ + quận/huyện |
| `GET` | `/api/new-province/{new_code}` | Chi tiết tỉnh mới + xã/phường |
| `GET` | `/api/search?q=...` | Tìm kiếm tỉnh theo tên |
| `GET` | `/` | UI test chuyển đổi |

### Ví dụ sử dụng

```bash
# Chuyển đổi Hà Giang (02) → Tuyên Quang (08)
curl http://localhost:8080/api/convert/02

# Chuyển đổi nhiều tỉnh
curl -X POST http://localhost:8080/api/convert-batch \
  -H "Content-Type: application/json" \
  -d '{"old_codes": ["02", "27", "74"]}'

# Tìm kiếm
curl "http://localhost:8080/api/search?q=Hà Nội"
```

### Swagger Docs

FastAPI tự tạo tài liệu API tương tác tại:
- **Swagger UI**: http://localhost:8080/docs
- **ReDoc**: http://localhost:8080/redoc

---

## 🔍 Scripts kiểm tra

```bash
# 1. Test cấu trúc data mới
python test.py

# 2. Validate toàn diện cả data cũ + mới
python validate_data.py

# 3. Verify mapping 63→34 đúng 100%
python verify_mapping.py
```

---

## 📊 Tổng quan mapping

| Loại | Số lượng | Mô tả |
|------|----------|-------|
| `keep` | 11 | Giữ nguyên (1 tỉnh cũ → 1 tỉnh mới, cùng code + tên) |
| `merge` | 16 | Sáp nhập nhiều tỉnh, code gốc giữ tên cũ |
| `merge_rename` | 7 | Sáp nhập + code cũ được gán tên tỉnh khác |

### 11 tỉnh giữ nguyên

Hà Nội, Cao Bằng, Điện Biên, Lai Châu, Sơn La, Lạng Sơn, Quảng Ninh, Thanh Hóa, Nghệ An, Hà Tĩnh, Huế

### 7 code đổi tên (merge_rename)

| Code | Tên cũ | Tên mới |
|------|--------|---------|
| 15 | Yên Bái | Lào Cai |
| 24 | Bắc Giang | Bắc Ninh |
| 44 | Quảng Bình | Quảng Trị |
| 52 | Bình Định | Gia Lai |
| 80 | Long An | Tây Ninh |
| 82 | Tiền Giang | Đồng Tháp |
| 91 | Kiên Giang | An Giang |

---

## 🏗️ Triển khai VPS

### Dockerfile (tham khảo)

```dockerfile
FROM python:3.13-slim
WORKDIR /app
COPY . .
RUN pip install --no-cache-dir fastapi 'uvicorn[standard]'
EXPOSE 8080
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080"]
```

### Docker Compose

```yaml
version: '3.8'
services:
  province-mapping:
    build: .
    ports:
      - "8080:8080"
    restart: unless-stopped
```

### Chạy trực tiếp trên VPS

```bash
# Clone repo, cd vào province_mapping
python3 -m venv venv
source venv/bin/activate
pip install fastapi 'uvicorn[standard]'
uvicorn app:app --host 0.0.0.0 --port 8080
```

---

## 📝 Ghi chú

- Data được load từ file JSON, **không cần MongoDB** để chạy API
- Mọi data đã được validate (63 tỉnh cũ ✅, 34 tỉnh mới ✅, mapping 100% coverage ✅)
- API hỗ trợ CORS nên có thể gọi từ bất kỳ frontend nào
- Dự án có thể mở rộng thêm import MongoDB khi cần
