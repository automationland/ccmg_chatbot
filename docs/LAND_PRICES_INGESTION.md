# Land Price Ingestion Pipeline

Tài liệu này mô tả quy trình ingest bảng giá đất từ CSV vào MongoDB.

---

## 1. Kiến trúc

### 1.1 Pipeline

```
CSV file ──► parse_csv() ──► list[LandPriceRecord] ──► LandPriceRepository.bulk_insert() ──► MongoDB
```

| Layer | File | Chức năng |
|-------|------|-----------|
| Parser | `app/services/land_price_parser.py` | Đọc CSV → validate → trả về `list[LandPriceRecord]` |
| Repository | `app/repositories/land_price_repository.py` | Ghi M records vào MongoDB |
| Router | `app/routers/land_price.py` | API endpoint nhận file upload |

### 1.2 MongoDB Collection

```
Collection: {mongodb_land_price_collection} ("land_prices")
  │
  ├── _id: str          ← dùng id (lp_2, lp_20, ...)
  ├── ward_region: { province, region, district, ward }
  ├── street_info: { street_name, segment_from, segment_to, ... }
  ├── price_info: { residential, commercial_service, non_agricultural_business }
  ├── metadata: { resolution_number, effective_date, unit }
  └── text_for_embedding: str

Indexes:
  - ward_region.province
  - ward_region.ward
  - ward_region.region
```

Mỗi record là một dòng trong CSV, **denormalized** — không có collection riêng cho ward hay street.

### 1.3 API Endpoint

| Method | Route | Chức năng |
|--------|-------|-----------|
| `POST` | `/land-price/ingest` | Upload CSV → parse → insert MongoDB |
| `GET` | `/land-price/records` | List records (filter theo province/ward) |
| `GET` | `/land-price/records/{id}` | Get single record |
| `GET` | `/land-price/stats` | Thống kê theo tỉnh |

---

## 2. Chi tiết Ingestion Flow

### 2.1 `POST /land-price/ingest`

```python
# app/routers/land_price.py:30

async def ingest_land_price_csv(file, repo):
    content = await file.read()
    tmp_path = _save_temp_file(file, content)
    records = parse_csv(tmp_path)       # → list[LandPriceRecord]
    inserted = repo.bulk_insert(records) # → MongoDB
```

Steps:
1. Nhận file CSV upload
2. Ghi tạm ra disk (dùng `tempfile.NamedTemporaryFile`)
3. `parse_csv()` — parse 10.736 dòng, skip 297 dòng lỗi, trả về 10.439 records
4. `bulk_insert()` — `insert_many(ordered=False)` → dùng `id` làm `_id`
5. Xoá temp file
6. Trả về response: `{ status, filename, total_parsed, total_skipped, total_inserted }`

### 2.2 `LandPriceRepository.bulk_insert()`

```python
# app/repositories/land_price_repository.py:35

def bulk_insert(self, records: List[LandPriceRecord]) -> int:
    docs = []
    for r in records:
        doc = r.model_dump()
        doc["_id"] = doc.pop("id")   # id → _id
        docs.append(doc)
    result = self.collection.insert_many(docs, ordered=False)
    return len(result.inserted_ids)
```

- `ordered=False` — tiếp tục insert dù có duplicate `_id`
- Dùng `id` (format `lp_{row_index}`) làm `_id` của MongoDB để lookup nhanh

### 2.3 `parse_csv()`

Chi tiết tại `docs/LAND_PRICES_SCHEMA.md` — phần Xử lý khi parse.

---

## 3. Cách sử dụng

### Qua API

```bash
curl -X POST http://localhost:8000/land-price/ingest \
  -F "file=@data/land_price/Real_estate_prices_Final.csv"
```

Response:
```json
{
  "status": "success",
  "filename": "Real_estate_prices_Final.csv",
  "total_parsed": 10439,
  "total_skipped": 0,
  "total_inserted": 10439
}
```

### Qua Python REPL

```python
from pathlib import Path
from app.services.land_price_parser import parse_csv
from app.repositories.land_price_repository import LandPriceRepository
from app.config.settings import get_settings

# Parse
records = parse_csv("data/land_price/Real_estate_prices_Final.csv")
print(f"Parsed: {len(records)}")

# Insert
s = get_settings()
repo = LandPriceRepository(
    mongo_url=s.mongodb_url,
    database_name=s.mongodb_database,
    collection_name=s.mongodb_land_price_collection,
)
inserted = repo.bulk_insert(records)
repo.close()
print(f"Inserted: {inserted}")

# Query
repo = LandPriceRepository(
    mongo_url=s.mongodb_url,
    database_name=s.mongodb_database,
    collection_name=s.mongodb_land_price_collection,
)
print(repo.count())                # 10439
print(repo.count_by_province())    # {"TP Hồ Chí Minh": 8513, ...}
print(repo.get("lp_2"))            # LandPriceRecord(...)
repo.close()
```

### Reset & re-ingest

```python
repo.delete_all()           # Xoá toàn bộ
repo.bulk_insert(records)   # Insert lại
```

---

## 4. Cấu hình (.env)

| Biến | Mô tả | Default |
|------|-------|---------|
| `MONGODB_URL` | MongoDB connection string | (required) |
| `MONGODB_DATABASE` | Database name | (required) |
| `MONGODB_LAND_PRICE_COLLECTION` | Collection name | `land_prices` |
| `MONGODB_TIMEOUT_MS` | Timeout | `5000` |

---

## 5. Xử lý lỗi

| Tình huống | Hành vi |
|------------|---------|
| CSV sai format (không phải .csv) | HTTP 400 |
| Dòng không parse được giá | Skip (không insert) |
| Duplicate ID (`ordered=False`) | MongoDB skip, không fail |
| MongoDB không reachable | HTTP 500 + log error |
