# API Specification — `/chat`

**Base URL:** `https://api.ccmg.example.com` *(tuỳ môi trường deploy)*

---

## Mục lục

1. [Endpoint](#1-endpoint)
2. [Request](#2-request)
3. [Response](#3-response)
4. [Error Handling](#4-error-handling)
5. [Frontend Integration Guide](#5-frontend-integration-guide)
6. [Session Management](#6-session-management)
7. [Postman / cURL Examples](#7-postman--curl-examples)

---

## 1. Endpoint


| Method | Path     | Content-Type       | Authentication                             |
| ------ | -------- | ------------------ | ------------------------------------------ |
| `POST` | `/chat/` | `application/json` | *(tuỳ cấu hình — hiện tại không bắt buộc)* |


---

## 2. Request

### Request Body (`POST /chat/`)

```json
{
  "query": "Quyền và nghĩa vụ của người môi giới BĐS?",
  "user_id": "user-123",
  "session_id": 123-4567,
  "top_k": 5,
  "filters": null
}
```

#### Fields


| Field        | Type            | Required | Default | Description                                                                                                         |
| ------------ | --------------- | -------- | ------- | ------------------------------------------------------------------------------------------------------------------- |
| `query`      | `string`        | ✅        | —       | Câu hỏi của người dùng (tiếng Việt). Tối thiểu 1 ký tự.                                                             |
| `user_id`    | `string | null` | ✅        | —       | ID người dùng — dùng để gom các session theo user.                                                                  |
| `session_id` | `string | null` | ✅        | —       | ID phiên hội thoại. Nếu `null` thì sẽ tạo session mới. Giá trị trả về trong response để dùng cho request tiếp theo. |
| `top_k`      | `integer`       | ❌        | `5`     | Số lượng document tối đa backend trả về trong `sources` (1–20).                                                     |
| `filters`    | `object | null` | ❌        | `null`  | Metadata filter cho vector search (VD: `{"law_id": "LKDBDS2023"}`). Thường để `null`.                               |


---

## 3. Response

### Success (`200 OK`)

#### 3.1. Sample — lookup / concept

```json
{
  "answer": "**Trả lời ngắn gọn:** Bất động sản là tài sản gắn liền với đất đai theo Điều 107 Bộ luật Dân sự 2015, bao gồm đất đai, nhà, công trình xây dựng gắn liền với đất và tài sản khác theo quy định của pháp luật.\n\n**Chi tiết phân tích:** Điều 107 quy định 4 loại tài sản được xem là bất động sản...\n\n---\n\nTrên đây là kết quả tra cứu của QBroker AI để bạn tham khảo. Xin lưu ý rằng nội dung này không phải là tư vấn pháp lý, không thay thế tư vấn của luật sư.",
  "sources": [
    {
      "id": "lds2015-d107-k1",
      "content": "Điều 107. Bất động sản\n1. Đất đai...\n2. Nhà, công trình xây dựng gắn liền với đất đai...",
      "score": 17.242,
      "metadata": {
        "chunk_id": "LDS2015-D107-K1",
        "law_id": "LDS2015",
        "law_title": "Bộ luật Dân sự 2015",
        "exact_citation": "Điều 107 khoản 1",
        "article_no": 107,
        "clause_no": 1,
        "law_no": "91/2015/QH13"
      },
      "references": null,
      "parent_content": null,
      "cross_encoder_score": null
    }
  ],
  "web_context": [],
  "web_context_markdown": "",
  "web_references": [],
  "query": "Bất động sản là gì?",
  "session_id": "69d34fe5c6295181ef7805c0",
  "user_id": null
}
```

#### 3.2. Sample — mcq (trắc nghiệm)

```json
{
  "answer": "**Đáp án đúng: B.**\n\n**Căn cứ pháp lý:**\n\n📌 khoản 1, Điều 107 - Bộ luật Dân sự 2015:\n> a) Đất đai; b) Nhà, công trình xây dựng gắn liền với đất đai; c) Tài sản khác gắn liền với đất đai, nhà, công trình xây dựng; d) Tài sản khác theo quy định của pháp luật.\n\n**Giải thích:**\n\nĐáp án B đúng vì phương án này trùng khớp chính xác với 4 loại tài sản được liệt kê tại điểm a–d, khoản 1 Điều 107 Bộ luật Dân sự 2015. Các phương án còn lại đều bỏ sót ít nhất một loại tài sản mà luật quy định.\n\n**Tại sao các đáp án khác sai:**\n\n- [A]: Sai vì Điều 107 chỉ liệt kê đất đai mà không bao gồm nhà, công trình xây dựng và tài sản gắn liền — phạm vi của [A] đã hẹp hơn so với quy định.\n- [C]: Sai vì quyền sử dụng đất là quyền tài sản theo Điều 105 BLDS 2015, không phải chính bất động sản — [C] lẫn lộn giữa quyền tài sản và đối tượng của quyền.\n- [D]: Sai vì [D] chỉ liệt kê nhà ở và công trình xây dựng, bỏ sót đất đai và tài sản khác theo quy định pháp luật.\n\n---\n\nTrên đây là kết quả tra cứu của QBroker AI để bạn tham khảo. Xin lưu ý rằng nội dung này không phải là tư vấn pháp lý, không thay thế tư vấn của luật sư.",
  "sources": [...],
  "web_context": [],
  "web_context_markdown": "",
  "web_references": [],
  "query": "Loại tài sản nào được xem là bất động sản? A. Chỉ có đất đai. B. Đất đai; nhà, công trình xây dựng gắn liền với đất; tài sản khác gắn liền với đất/nhà/công trình; tài sản khác do luật quy định. C. Chỉ có quyền sử dụng đất. D. Chỉ có nhà ở và công trình xây dựng.",
  "session_id": "69d34fe5c6295181ef7805c0",
  "user_id": null
}
```

#### 3.3. Response Fields


| Field                  | Type              | Description                                                                                                                                                        |
| ---------------------- | ----------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `answer`               | `string`          | Câu trả lời hoàn chỉnh — chuỗi markdown. Xem [Phân loại câu trả lời](#34-phân-loại-câu-trả-lời). Luôn kết thúc bằng disclaimer (trừ `greeting` và `general_chat`). |
| `sources`              | `DocumentChunk[]` | Danh sách chunk pháp luật dùng để sinh câu trả lời. Mảng rỗng nếu không tìm thấy tài liệu.                                                                         |
| `web_context`          | `string[]`        | Các đoạn text bổ sung từ web search (SerpAPI). **Thường rỗng.**                                                                                                    |
| `web_context_markdown` | `string`          | Web context ghép thành một chuỗi markdown. **Thường rỗng.**                                                                                                        |
| `web_references`       | `object[]`        | Danh sách nguồn web có tiêu đề + link. **Thường rỗng.**                                                                                                            |
| `query`                | `string`          | Câu hỏi gốc của user (echo back).                                                                                                                                  |
| `session_id`           | `string`          | **ID phiên hội thoại — LƯU LẠI** để gửi trong request tiếp theo cùng session.                                                                                      |
| `user_id`              | `string | null`   | User ID đã gửi (echo back).                                                                                                                                        |


---

### 3.4. Phân loại câu trả lời (`answer`)

Backend phân loại câu hỏi thành 4 loại — nội dung và cấu trúc `answer` thay đổi theo loại đó:


| Loại                 | Trigger                                     | Cấu trúc `answer`                                                                                                                                                                                                                                                |
| -------------------- | ------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **mcq**              | Câu hỏi trắc nghiệm (A/B/C/D hoặc "Câu N")  | `**Đáp án đúng: B.`** → `**Căn cứ pháp lý:**` + 📌 blockquote → `**Giải thích:**` (nói **tại sao ĐÚNG**, so sánh với các phương án khác) → `**Tại sao các đáp án khác sai:`** (mỗi đáp án 1 câu, chỉ rõ điều/khoản, **không dùng** "có thể") → footer disclaimer |
| **lookup / concept** | Tra cứu luật, hỏi khái niệm, quyền/nghĩa vụ | `**Trả lời ngắn gọn:`** → `**Chi tiết phân tích:**` → `**Quyền/Nghĩa vụ cụ thể:**` a) b) c) → `**Phân tích thực tiễn:**` → `**Khuyến nghị:**` → footer disclaimer                                                                                                |
| **greeting**         | Xin chào, cảm ơn, hỏi về bot                | 1–2 câu ngắn gọn. **Không có disclaimer.**                                                                                                                                                                                                                       |
| **general_chat**     | Ngoài phạm vi pháp luật BĐS/CCMG            | Thông báo từ chối lịch sự + gợi ý loại câu hỏi được hỗ trợ. **Không có disclaimer.**                                                                                                                                                                             |


#### Footer Disclaimer (tự động — gắn bằng code, không phụ thuộc prompt)

Mọi câu trả lời thuộc loại `mcq`, `lookup`, `concept` đều được gắn footer ở cuối:

```
---

Trên đây là kết quả tra cứu của QBroker AI để bạn tham khảo. Xin lưu ý rằng nội dung này không phải là tư vấn pháp lý, không thay thế tư vấn của luật sư.
```

> ⚠️ Footer được gắn bằng **code tự động**, không phải bằng prompt — nên nếu LLM tự thêm "QBroker AI" vào thì cũng không bị nhân đôi.

#### Quy tắc nội dung MCQ (cho prompt LLM)


| Khối                            | Yêu cầu                                                                                                                                                                                                  |
| ------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Giải thích**                  | Phải **so sánh đáp án đã chọn với các phương án còn lại**, chỉ ra điểm trùng khớp / khác biệt với quy định luật. **Cấm** tóm lại nội dung blockquote căn cứ (vì người đọc đã thấy luật ở khối trước đó). |
| **Tại sao các đáp án khác sai** | Mỗi đáp án: **1 câu ngắn**, phải **chỉ rõ điều/khoản cụ thể**. **Cấm** cụm mơ hồ: `"có thể"`, `"có liên quan"`, `"có thể là một phần"`, `"có thể thuộc"`.                                                |


#### Post-processing (backend tự động)

Backend áp dụng post-processing lên `answer` **trước khi trả về**:

- Loại bỏ số thứ tự thừa (`1.`) ở đầu câu trả lời.
- Loại bỏ mọi URL / markdown link (`[text](url)`).
- Tách `📌` / `---` / tiêu đề mục `**…`** xuống dòng riêng (tránh "tường chữ").
- Với `mcq`: tách riêng khối **Căn cứ pháp lý** → **Giải thích** → **Tại sao các đáp án khác sai** (model thường gộp sai các khối này).
- Gắn footer disclaimer cho mọi loại câu hỏi luật (`mcq`, `lookup`, `concept`).

---

### 3.5. `DocumentChunk` — Cấu trúc từng nguồn

Mỗi phần tử trong `sources[]` tương ứng một chunk pháp luật được trích xuất từ vector database.


| Field                 | Type                     | Luôn có? | Description                                                                                                                                     |
| --------------------- | ------------------------ | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| `id`                  | `string`                 | ✅        | Chunk ID duy nhất (UUID hoặc dạng `LDS2015-D107-K1`).                                                                                           |
| `content`             | `string`                 | ✅        | Toàn bộ văn bản pháp luật của chunk đó.                                                                                                         |
| `score`               | `float`                  | ✅        | Relevance score. **Thang điểm thực tế: 0 → ~200**. Giá trị càng cao càng liên quan (do search type `hybrid` / `rerank` trả về score lớn hơn 1). |
| `metadata`            | `object`                 | ✅        | Metadata gắn kèm chunk. Xem bảng con bên dưới.                                                                                                  |
| `references`          | `CrossRefChunk[] | null` | ❌        | Các điều liên quan tự động fetch thêm. **Thường `null`.**                                                                                       |
| `parent_content`      | `string | null`          | ❌        | Toàn bộ văn bản Điều cha (khi chunk là Khoản/Điểm). **Thường `null`.**                                                                          |
| `cross_encoder_score` | `float | null`           | ❌        | Cross-encoder rerank score (thang 0–10). **Thường `null`.**                                                                                     |


##### `metadata` — Các trường thường có


| Field            | Type             | Description                                                     |
| ---------------- | ---------------- | --------------------------------------------------------------- |
| `chunk_id`       | `string`         | Dạng `LDS2015-D107-K1`                                          |
| `law_id`         | `string`         | Mã luật trong hệ thống (VD: `LKDBDS2023`, `LNO2023`, `LDS2015`) |
| `law_title`      | `string`         | Tên đầy đủ văn bản luật                                         |
| `exact_citation` | `string`         | Nhãn trích dẫn (VD: `"Điều 107 khoản 1"`, `"Điều 107"`)         |
| `article_no`     | `integer`        | Số Điều                                                         |
| `clause_no`      | `integer | null` | Số Khoản (`null` nếu chunk là toàn Điều)                        |
| `point_letter`   | `string | null`  | Điểm a/b/c (nếu có)                                             |
| `law_no`         | `string`         | Số hiệu luật (VD: `"91/2015/QH13"`)                             |
| `chunk_type`     | `string`         | `"article"` hoặc `"clause"` hoặc `"point"`                      |
| `parent_id`      | `string | null`  | Chunk ID của Điều cha (`null` nếu chunk là toàn Điều)           |


> ⚠️ Frontend **không nên hard-code** tên trường metadata. Dùng optional chaining: `src.metadata?.law_title ?? ""`.

---

## 4. Error Handling

### HTTP Status Codes


| Status | Nghĩa                                     | Cách xử lý frontend                                           |
| ------ | ----------------------------------------- | ------------------------------------------------------------- |
| `200`  | Thành công                                | Parse `answer`, hiển thị cho user.                            |
| `400`  | Request không hợp lệ                      | Kiểm tra `detail` trong body, hiển thị lỗi.                   |
| `422`  | Validation error (thiếu / sai field type) | Backend trả JSON với danh sách lỗi chi tiết.                  |
| `500`  | Lỗi server nội bộ                         | Thông báo "Dịch vụ tạm thời gián đoạn. Vui lòng thử lại sau." |
| `503`  | Chat service unavailable                  | Thử lại sau 5–10 giây (exponential backoff).                  |


### Error Response Shape

```json
// HTTP 400 / 422
{
  "detail": "Query must not be empty."
}

// HTTP 500 / 503
{
  "detail": "Chat service is temporarily unavailable."
}
```

---

## 5. Frontend Integration Guide

### 5.1. Gửi request

```javascript
const sendMessage = async (
  text,
  { userId = null, sessionId = null, topK = 5 } = {},
) => {
  const res = await fetch("/chat/", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      query: text,
      user_id: userId,
      session_id: sessionId,
      top_k: topK,
      filters: null,
    }),
  });

  if (!res.ok) {
    const err = await res.json();
    throw new Error(err.detail ?? "Lỗi không xác định");
  }

  return res.json(); // ChatResponse
};
```

### 5.2. Render câu trả lời (`answer`)

Field `answer` là **chuỗi markdown**. Tuỳ stack:


| Stack            | Cách render                                                        |
| ---------------- | ------------------------------------------------------------------ |
| **React**        | `<ReactMarkdown>{answer}</ReactMarkdown>`                          |
| **Vue**          | `<div v-html="marked.parse(answer)" />` (dùng `marked`)            |
| **Streamlit**    | `st.markdown(answer)`                                              |
| **Vanilla HTML** | `document.getElementById("root").innerHTML = marked.parse(answer)` |


> ⚠️ Backend đã loại bỏ URL, đã tách dòng cho `📌` / `---` / `**mục`**, và đã gắn footer disclaimer. Nếu vẫn thấy hiển thị dính, kiểm tra CSS — nên dùng `white-space: pre-wrap` trên container hoặc đảm bảo markdown renderer xử lý `\n\n` đúng.

### 5.3. Hiển thị nguồn (`sources`)

```jsx
// Ví dụ React
const SourcePanel = ({ sources }) => (
  <details>
    <summary>Nguồn tham khảo ({sources.length})</summary>
    <ul>
      {sources.map((src) => (
        <li key={src.id}>
          <strong>{src.metadata?.exact_citation ?? src.id}</strong>
          {src.metadata?.law_title && ` — ${src.metadata.law_title}`}
          <br />
          <small>{src.content?.slice(0, 200)}…</small>
          <br />
          <small>Score: {(src.score ?? 0).toFixed(2)}</small>
        </li>
      ))}
    </ul>
  </details>
);
```

### 5.4. Gửi câu tiếp theo (cùng session)

```javascript
// Lưu session_id từ response đầu tiên
const { session_id } = await sendMessage("Câu hỏi đầu tiên", {
  userId: "student-abc",
});

// Dùng lại session_id để tiếp tục hội thoại
const second = await sendMessage("Câu hỏi tiếp theo", {
  userId: "student-abc",
  sessionId: session_id,
});
```

> ⚠️ Nếu không gửi `session_id` (hoặc gửi `null`), backend tạo session mới — **lịch sử hội thoại trước không được nhớ**.

---

## 6. Session Management

### Luồng

```
Request 1: session_id = null        → Backend tạo session mới → Response: session_id = "abc…"
Request 2: session_id = "abc…"     → Backend tiếp tục session  → Response: session_id = "abc…" (không đổi)
Request 3: session_id = null       → Backend tạo session mới → Response: session_id = "def…" (session mới)
```

### Lưu ý

- `session_id` là MongoDB ObjectId (24 ký tự hex, ví dụ: `69d34fe5c6295181ef7805c0`).
- Frontend **phải lưu** `session_id` từ response và gửi lại trong request tiếp theo.
- Không tự ý tạo `session_id` — luôn nhận từ backend.
- Muốn **reset cuộc trò chuyện**: gửi `session_id = null` (nên confirm với user trước).

---

## 7. Postman / cURL Examples

### Tạo phiên mới

```bash
curl -X POST https://api.ccmg.example.com/chat/ \
  -H "Content-Type: application/json" \
  -d '{
    "query": "Hành vi bị nghiêm cấm trong kinh doanh BĐS?",
    "user_id": "student-abc",
    "session_id": null,
    "top_k": 5,
    "filters": null
  }'
```

### Tiếp tục cuộc hội thoại

```bash
curl -X POST https://api.ccmg.example.com/chat/ \
  -H "Content-Type: application/json" \
  -d '{
    "query": "Khoản 2 Điều 8 quy định gì thêm?",
    "user_id": "student-abc",
    "session_id": "69d34fe5c6295181ef7805c0",
    "top_k": 5,
    "filters": null
  }'
```

---

## Change Log


| Version | Date       | Changes                                                                                                                                                                                                                                               |
| ------- | ---------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1.0     | 2026-04-05 | Tạo mới — mô tả `/chat/` endpoint, request/response schema, frontend integration guide, session management, và cURL examples.                                                                                                                         |
| 1.1     | 2026-04-05 | Khái quát hóa: mô tả 4 loại câu trả lời + cấu trúc điển hình; sửa thang điểm score (0→~200); liệt kê rõ trường `metadata`; đánh dấu các trường thường `null`.                                                                                         |
| 1.2     | 2026-04-06 | Cập nhật sample response: thêm sample MCQ đầy đủ; thêm mục footer disclaimer + quy tắc nội dung MCQ (Giải thích phải so sánh, không tóm lại; Tại sao sai phải chỉ rõ điều/khoản, cấm "có thể"); cập nhật post-processing để gắn disclaimer bằng code. |


