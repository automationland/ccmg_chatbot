# Debug CCMG Chatbot Evaluation — Yêu cầu đánh giá câu hỏi sai trong báo cáo

## 1. File đầu vào (test & đánh giá)

- **File test:** `tests/test_ccmg_evaluation.py`
- **File câu hỏi gốc:** `data/data_test/Đánh giá và Tổng hợp tất cả câu hỏi bổ sung 15_03_2026.xlsx`
- **File kết quả đánh giá:** `data/eval_results/ccmg_eval_results_*.xlsx` (file mới nhất hoặc file tôi chỉ định)

## 2. Câu hỏi cần debug

STT cần kiểm tra: \_\_\_

## 3. Debug checklist

Với mỗi câu hỏi bị đánh sai, tôi cần làm TẤT CẢ các bước sau theo thứ tự:

### Bước 1 — Đọc 3 ô trong file Excel

Đọc 3 ô trên cùng một dòng trong file `ccmg_eval_results_*.xlsx` (sheet "Chi tiết"):

1. **"Đáp án Excel"** — giá trị là gì? (chỉ chữ A/B/C/D/E hay cả câu?)
2. **"Đáp án Chatbot"** — chatbot trả gì? (lấy kết quả từ cột này sau khi chạy test)
3. **"Lời giải Chatbot"** — nội dung câu trả lời đầy đủ là gì?

### Bước 2 — Kiểm tra retrieval

- Tìm xem **luật được trích dẫn trong đáp án Excel** (cột "Trích dẫn luật Excel, Top K Sources") có tồn tại trong `data/law_chunks/` không?
  - Nếu luật KHÔNG có → nguyên nhân: **data gap**
  - Nếu luật CÓ → kiểm tra tiếp
- Đọc file chunk `.json` chứa luật đó → nội dung điều khoản gốc là gì?

### Bước 3 — Xác định loại lỗi

| Loại lỗi                  | Dấu hiệu nhận biết                                                          |
| ------------------------- | --------------------------------------------------------------------------- |
| **A. Data gap**           | Luật/căn cứ pháp lý đề bài hỏi KHÔNG có trong `data/law_chunks/`            |
| **B. Retrieval lấy nhầm** | Luật đúng có trong DB nhưng Top K Sources trả về luật khác, score thấp      |
| **C. Grading threshold**  | Top-1 score không đủ cao → không trigger rewrite → generate với context sai |
| **D. LLM hallucinate**    | Luật trích dẫn trong câu trả lời KHÔNG khớp với luật trong Top K Sources    |
| **E. Parse lỗi đáp án**   | Đáp án Excel & Chatbot đều là chữ A/B/C/D/E nhưng khác nhau                 |

### Bước 4 — Kết luận

Nêu rõ:

1. **Nguyên nhân gốc** (chọn từ Bảng Bước 3)
2. **Bằng chứng cụ thể** (trích nội dung luật, trích log, trích Top K Sources)
3. **Hướng xử lý** (sửa code / bổ sung dữ liệu / không xử lý)

## 4. Lưu ý khi đọc file Excel

Dùng Python trực tiếp để đọc đúng dòng STT:

```python
import openpyxl
wb = openpyxl.load_workbook("path/to/file.xlsx", data_only=True)
ws = wb["Chi tiết"]
# Tìm dòng có STT = <số cần kiểm tra>
for row in ws.iter_rows(min_row=2):
    if str(row[0].value) == "<STT cần kiểm tra>":
        # Đọc các cột cần thiết
        pass
```
