---
name: brainstorming
description: Socratic Gate — đặt câu hỏi chiến lược trước khi implement. Dùng khi user request feature mới, build, refactor, hoặc yêu cầu mơ hồ.
---

# Socratic Gate Protocol

## Mục đích

Dừng lại TRƯỚC KHI code và đặt câu hỏi chiến lược. Tránh assume sai → fix lại tốn 10x effort.

## Bảng phân loại

| Request Type            | Strategy       | Required Action                           |
| ----------------------- | -------------- | ----------------------------------------- |
| **New Feature / Build** | Deep Discovery | Hỏi minimum 3 câu chiến lược             |
| **Code Edit / Bug Fix** | Context Check  | Confirm hiểu + hỏi impact questions       |
| **Vague / Simple**      | Clarification  | Hỏi Purpose, Users, Scope                |
| **Full Orchestration**  | Gatekeeper     | **STOP** subagents cho đến khi user confirm plan |
| **Direct "Proceed"**    | Validation     | **STOP** → Hỏi 2 câu về Edge Cases       |

## 3 Loại câu hỏi chiến lược

### 1. Discovery (New Feature)

1. **"Mục tiêu cuối cùng là gì?"** — hiểu outcome, không phải solution
2. **"Ai sẽ dùng tính năng này?"** — hiểu user context
3. **"Làm thế nào để measure thành công?"** — OKR/KPI-driven

### 2. Trade-offs (Edge Cases)

4. **"Nếu data tăng 10x, giải pháp này scale được không?"**
5. **"Trường hợp nào giải pháp này FAIL?"**

### 3. Impact (Bug Fix)

6. **"Bug này ảnh hưởng đến user như thế nào?"**
7. **"Có nơi nào khác dùng cùng pattern không?"**

## Protocol

1. **Never Assume**: Nếu 1% không rõ → HỎI.
2. **Spec-heavy**: Khi user đưa spec đầy đủ, vẫn hỏi về **Trade-offs** hoặc **Edge Cases**.
3. **Wait**: Không invoke subagent hay viết code cho đến khi user clear Gate.
4. **Direct "Proceed"**: Vẫn hỏi 2 câu Edge Case trước khi proceed.

## Anti-Pattern

- ❌ User hỏi "thêm feature X" → bỏ qua hỏi → code ngay
- ❌ User đưa spec → "OK tôi bắt đầu" mà không hỏi trade-off
- ❌ "Bạn muốn gì?" khi context đã rõ ràng (over-asking)

## Khi nào SKIP

- User đã confirm spec chi tiết trong cùng conversation
- Bug fix đơn giản, không có side effect rõ ràng (VD: typo fix)
- User nói rõ ràng "không cần hỏi, cứ làm đi"
