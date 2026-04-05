# API Specification — `/chat`

**Base URL:** `https://api.ccmg.example.com` _(tuỳ môi trường deploy)_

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

| Method | Path | Content-Type | Authentication |
|--------|------|-------------|---------------|
| `POST` | `/chat/` | `application/json` | _(tuỳ cấu hình — hiện tại không bắt buộc)_ |

---

## 2. Request

### Request Body (`POST /chat/`)

```json
{
  "query": "Quyền và nghĩa vụ của người môi giới BĐS?",
  "user_id": "user-123",
  "session_id": null,
  "top_k": 5,
  "filters": null
}
```

#### Fields

| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `query` | `string` | ✅ | — | Câu hỏi của người dùng (tiếng Việt). **Tối thiểu 1 ký tự.** |
| `user_id` | `string \| null` | ❌ | `null` | ID người dùng — dùng để gom các session theo user. |
| `session_id` | `string \| null` | ❌ | `null` | ID phiên hội thoại. `null` = tạo session mới; giá trị trả về trong response để dùng cho request tiếp theo. |
| `top_k` | `integer` | ❌ | `5` | Số lượng document tối đa backend trả về trong `sources` (1–20). |
| `filters` | `object \| null` | ❌ | `null` | Metadata filter cho vector search (VD: `{"law_id": "LKDBDS2023"}`). Thường để `null`. |

### Sample

```json
// Tạo phiên mới
POST /chat/
{
  "query": "Quyền của cá nhân hành nghề môi giới BĐS là gì?",
  "user_id": "student-abc",
  "session_id": null,
  "top_k": 5,
  "filters": null
}
```

---

## 3. Response

### Success (`200 OK`)

```json
{
  "answer": "**Trả lời ngắn gọn:** …\n\n**Chi tiết phân tích:** …\n\n**Quyền cụ thể:** …\n\n*Thông tin mang tính hỗ trợ ôn thi, không thay thế tư vấn pháp lý chuyên nghiệp.*",
  "sources": [
    {
      "id": "LKDBDS2023-D64-K2-a",
      "content": "Doanh nghiệp kinh doanh dịch vụ môi giới bất động sản, cá nhân hành nghề môi giới bất động sản có các quyền sau đây: a) Quyền quy định tại các điểm a, b, d và đ khoản 1 Điều này; ...",
      "score": 0.874,
      "metadata": {
        "law_id": "LKDBDS2023",
        "law_title": "Luật Kinh doanh Bất động sản 2023",
        "exact_citation": "Điều 64",
        "article_no": 64,
        "clause_no": 2,
        "law_no": "29/2023/QH15"
      },
      "references": null,
      "parent_content": null,
      "cross_encoder_score": null
    }
  ],
  "web_context": [
    "LEXcentra: Quyền của cá nhân hành nghề môi giới BĐS theo Điều 64 Luật Kinh doanh Bất động sản 2023..."
  ],
  "web_context_markdown": "...",
  "web_references": [
    {
      "index": "1",
      "title": "Quyền và nghĩa vụ của môi giới BĐS — LEXcentra",
      "source": "lexcentra.ai",
      "link": "https://lexcentra.ai/..."
    }
  ],
  "query": "Quyền của cá nhân hành nghề môi giới BĐS là gì?",
  "session_id": "67f2a1b3c9d4e5f6a7b8c9d0",
  "user_id": "student-abc"
}
```

#### Response Fields

| Field | Type | Description |
|-------|------|-------------|
| `answer` | `string` | **Câu trả lời hoàn chỉnh** — chứa markdown nội bộ (bold, italic, blockquote `>`, `📌`, `---`, danh sách `a) b) c)`). |
| `sources` | `DocumentChunk[]` | Danh sách chunk pháp luật được dùng để sinh câu trả lời. Dùng để hiển thị nguồn / citation footnotes. |
| `web_context` | `string[]` | Các đoạn văn bản bổ sung từ web search (SerpAPI). Thường để trống hoặc dùng làm reference panel. |
| `web_context_markdown` | `string` | Toàn bộ web context ghép thành một chuỗi markdown. |
| `web_references` | `object[]` | Danh sách nguồn web có tiêu đề + link. Dùng để hiển thị panel nguồn tham khảo. |
| `query` | `string` | Câu hỏi gốc của user (echo back). |
| `session_id` | `string` | **ID phiên hội thoại — LƯU LẠI** để gửi trong request tiếp theo cùng session. |
| `user_id` | `string \| null` | User ID đã gửi (echo back). |

#### `DocumentChunk` — Cấu trúc từng nguồn

| Field | Type | Description |
|-------|------|-------------|
| `id` | `string` | Chunk ID duy nhất (VD: `LKDBDS2023-D64-K2-a`). |
| `content` | `string` | Toàn bộ văn bản pháp luật của chunk đó. |
| `score` | `float` | Relevance score (0–1 hoặc 0–10 tuỳ search type). Càng cao càng liên quan. |
| `metadata` | `object` | Metadata bổ sung: `law_id`, `law_title`, `exact_citation`, `article_no`, `clause_no`, `point_letter`, `law_no`. |
| `references` | `CrossRefChunk[] \| null` | Các điều liên quan tự động được fetch thêm (hiện tại thường `null`). |
| `parent_content` | `string \| null` | Toàn bộ văn bản Điều cha (nếu chunk này là Khoản/Điểm). Thường `null`. |
| `cross_encoder_score` | `float \| null` | Cross-encoder rerank score (thang 0–10). `null` nếu không dùng rerank. |

---

## 4. Error Handling

### HTTP Status Codes

| Status | Nghĩa | Cách xử lý frontend |
|--------|--------|----------------------|
| `200` | Thành công | Parse `answer`, hiển thị cho user. |
| `400` | Request không hợp lệ | Kiểm tra `detail` trong body, hiển thị lỗi cho user. |
| `422` | Validation error (thiếu/tr sai field type) | Backend trả JSON với danh sách lỗi chi tiết. |
| `500` | Lỗi server nội bộ | Thông báo "Dịch vụ tạm thời gián đoạn. Vui lòng thử lại sau." |
| `503` | Chat service unavailable | Thử lại sau 5–10 giây (exponential backoff). |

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

### 5.1 Gửi request

```javascript
const createChatRequest = (query, { userId, sessionId = null, topK = 5 } = {}) => ({
  query,
  user_id: userId,
  session_id: sessionId,
  top_k: topK,
  filters: null,
});

const sendMessage = async (text, { userId, sessionId = null }) => {
  const res = await fetch("/chat/", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(createChatRequest(text, { userId, sessionId })),
  });

  if (!res.ok) {
    const err = await res.json();
    throw new Error(err.detail ?? "Lỗi không xác định");
  }

  return res.json(); // ChatResponse
};
```

### 5.2 Render câu trả lời (`answer`)

Field `answer` là **markdown string**. Tuỳ stack frontend:

| Stack | Cách render |
|-------|-------------|
| **React + React Markdown** | `<ReactMarkdown>{answer}</ReactMarkdown>` |
| **Vue** | `v-html="markdown(answer)"` (dùng `marked` hoặc `markdown-it`) |
| **Streamlit** | `st.markdown(answer, unsafe_allow_html=False)` |
| **Vanilla HTML** | Dùng thư viện `marked.js` hoặc `markdown.js` |

> ⚠️ **Lưu ý:** Trường `answer` đã được post-process ở backend để:
> - Loại bỏ mọi URL / markdown link (`[text](url)`).
> - Các khối `📌` và `---` đã được tách dòng đúng cách.
> - Nếu vẫn thấy hiển thị dính, kiểm tra CSS `white-space` — nên dùng `white-space: pre-wrap` hoặc đảm bảo markdown renderer hỗ trợ xuống dòng `\n\n`.

### 5.3 Hiển thị nguồn (`sources`)

```jsx
// Ví dụ React
const SourceList = ({ sources }) => (
  <details>
    <summary>Nguồn tham khảo ({sources.length})</summary>
    <ul>
      {sources.map((src) => (
        <li key={src.id}>
          <strong>{src.metadata.exact_citation}</strong> — {src.metadata.law_title}
          <br />
          <small>{src.content.slice(0, 200)}…</small>
          <br />
          <small>Score: {src.score.toFixed(3)}</small>
        </li>
      ))}
    </ul>
  </details>
);
```

### 5.4 Gửi câu tiếp theo (cùng session)

```javascript
// Sau khi nhận response đầu tiên
const { session_id } = firstResponse;
const secondResponse = await sendMessage("Câu hỏi tiếp theo", {
  userId: "student-abc",
  sessionId: session_id,   // ← Dùng lại session_id từ response trước
});
```

> **Quan trọng:** Nếu không gửi `session_id` (hoặc gửi `null`), backend tạo session mới — lịch sử hội thoại trước **sẽ không được nhớ**.

---

## 6. Session Management

### Luồng

```
Request 1: session_id = null  →  Backend tạo session mới → Response: session_id = "abc123"
Request 2: session_id = "abc123"  →  Backend tiếp tục session → Response: session_id = "abc123" (không đổi)
Request 3: session_id = null  →  Backend tạo session mới → Response: session_id = "def456" (session mới)
```

### Lưu ý

- `session_id` là ObjectId của MongoDB (24 ký tự hex, ví dụ: `67f2a1b3c9d4e5f6a7b8c9d0`).
- Frontend **phải lưu** `session_id` từ response và gửi lại trong request tiếp theo nếu muốn duy trì ngữ cảnh hội thoại.
- Không tự ý tạo `session_id` — luôn nhận từ backend.
- Muốn **reset cuộc trò chuyện**: gửi `session_id = null` để tạo session mới (frontend nên confirm với user trước khi reset).

---

## 7. Postman / cURL Examples

### Tạo phiên mới

```bash
curl -X POST https://api.ccmg.example.com/chat/ \
  -H "Content-Type: application/json" \
  -d '{
    "query": "Quyền và nghĩa vụ của người môi giới BĐS?",
    "user_id": "student-abc",
    "session_id": null,
    "top_k": 5,
    "filters": null
  }'
```

### Tiếp tục cuộc hội thoại (dùng lại session_id)

```bash
curl -X POST https://api.ccmg.example.com/chat/ \
  -H "Content-Type: application/json" \
  -d '{
    "query": "Khoản 2 Điều 64 quy định gì thêm?",
    "user_id": "student-abc",
    "session_id": "67f2a1b3c9d4e5f6a7b8c9d0",
    "top_k": 5,
    "filters": null
  }'
```

---

## Change Log

| Version | Date | Changes |
|---------|------|---------|
| 1.0 | 2026-04-05 | Tạo mới — mô tả `/chat/` endpoint, request/response schema, frontend integration guide, session management, và cURL examples. |
