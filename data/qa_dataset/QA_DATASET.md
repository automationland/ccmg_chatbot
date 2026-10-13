# QA Dataset

Bộ câu hỏi trắc nghiệm ôn thi luật dành cho kỳ thi công chứng viên, được phân loại theo từng chuyên đề (CD).

## Cấu trúc thư mục

```
data/qa_dataset/
├── raw/              # CSV gốc từ nguồn (tiếng Việt)
│   ├── CD1_raw.csv
│   ├── CD2_raw.csv
│   └── ...
├── standardized/     # CSV đã chuẩn hóa (tiếng Anh)
│   ├── CD1_structured.csv
│   ├── CD2_structured.csv
│   └── ...
└── QA_DATASET.md     # Tài liệu này
```

## Quy ước đặt tên

- File raw: `{ChuyenDe}_raw.csv` — ví dụ `CD1_raw.csv`
- File chuẩn hóa: `{ChuyenDe}_structured.csv` — ví dụ `CD1_structured.csv`
- Prefix `{ChuyenDe}` được trích xuất từ tên file (loại bỏ hậu tố `_raw`)
- Cột ID trong file chuẩn hóa có định dạng `{Prefix}_{STT}` — ví dụ `CD1_1`, `CD1_2`

## Raw CSV (đầu vào)

Các cột tiếng Việt trong file raw:

| Cột gốc | Ý nghĩa |
|---|---|
| `STT` | Số thứ tự câu hỏi |
| `Câu Hỏi` | Nội dung câu hỏi |
| `Đáp án` | Các lựa chọn A, B, C, D (mỗi lựa chọn trên một dòng) |
| `Đáp án đúng` | Ký tự đáp án đúng (A, B, C, D, ...) |
| `Chuyên đề` | Mã chuyên đề |
| `Chốt đáp án` | Giải thích / chốt đáp án |
| `Thuật ngữ` | Thuật ngữ liên quan (có thể xuất hiện 2 lần) |
| `Nội dung thuật ngữ` | Nội dung giải thích thuật ngữ (có thể xuất hiện 2 lần) |
| `Bảng tham chiếu` | Tham chiếu điều luật |
| `Thu âm` | File thu âm (bị loại bỏ khi chuẩn hóa) |

## Standardized CSV (đầu ra)

Quy trình chuẩn hóa (`raw_to_structured.py`) thực hiện:

1. Dịch header từ tiếng Việt sang tiếng Anh
2. Gộp các cột Thuật ngữ / Nội dung thuật ngữ trùng lặp
3. Loại bỏ cột Thu âm
4. Tạo cột ID theo định dạng `{Prefix}_{STT}`
5. Làm phẳng các ô đa dòng (thay `\n` bằng ` | `)

### Các cột đầu ra

| Cột | Nguồn | Mô tả |
|---|---|---|
| `ID` | `STT` | Định danh duy nhất: `{Prefix}_{STT}` |
| `Question` | `Câu Hỏi` | Nội dung câu hỏi |
| `Options` | `Đáp án` | Các lựa chọn, phân cách bằng ` \| ` |
| `Correct Answer` | `Đáp án đúng` + `Đáp án` | Chữ cái và nội dung đáp án đúng (ví dụ: `C. Tối thiểu 20%.`) |
| `Topic` | `Chuyên đề` | Mã chuyên đề |
| `Explanation` | `Chốt đáp án` | Giải thích chi tiết |
| `Term` | `Thuật ngữ` | Thuật ngữ (đã gộp nếu có 2 cột) |
| `Term Content` | `Nội dung thuật ngữ` | Nội dung thuật ngữ (đã gộp nếu có 2 cột) |
| `Reference` | `Bảng tham chiếu` | Tham chiếu điều luật |

## Quy trình xử lý

```bash
python data/transform/raw_to_structured.py
```

Script đọc tất cả file `*_raw.csv` trong `raw/` và ghi file `*_structured.csv` tương ứng vào `standardized/`.

## Danh sách chuyên đề

| File | Chuyên đề |
|---|---|
| CD1 | Luật Kinh doanh Bất động sản 2023 |
| CD2 | Luật Đất đai 2024 |
| CD3 | Luật Nhà ở 2023 |
| CD4 | Luật Công chứng 2014 |
| CD5 | Luật Đấu giá tài sản 2016 |
| CD6 | Luật Doanh nghiệp 2020 |
| CD7 | Luật Hôn nhân và Gia đình 2014 |
| CD8 | Luật Dân sự 2015 |
| CD9 | Luật Đất đai |
| CD10 | Luật Tố tụng Hành chính 2015 |
| CD11 | Luật Khiếu nại |
| CD12 | Luật Tố cáo |
| CD13 | Luật Xử lý Vi phạm Hành chính |
| CD14 | Luật Kinh doanh Bất động sản |
