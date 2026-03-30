---
name: clean-code
description: Clean code standards: concise code, mandatory testing (AAA + pyramid), performance-first, 5-phase deployment. Use when writing any code.
---

# Clean Code Standards

## Core Principles

- **Concise**: Không over-engineering. Code tự giải thích.
- **Direct**: Giải quyết đúng vấn đề, không thừa abstraction.
- **Self-documenting**: Biến/hàm đặt tên rõ ràng, không cần comment.

## Testing (Mandatory)

### Test Pyramid

```
       /\
      /E2E\        ← Ít nhất, chạy chậm
     /------\
    / Int    \     ← Vừa đủ, test integration points
   /----------\
  /  Unit      \   ← Nhiều nhất, chạy nhanh
 /______________\
```

### AAA Pattern (bắt buộc)

```python
def test_calculate_total():
    # Arrange
    items = [{"price": 10}, {"price": 20}]

    # Act
    result = calculate_total(items)

    # Assert
    assert result == 30
```

```javascript
// Arrange → Act → Assert
const items = [{price: 10}, {price: 20}];
const result = calculateTotal(items);
expect(result).toBe(30);
```

## Performance

1. **Measure first** — đo trước khi tối ưu
2. **Follow current standards** (2025: Core Web Vitals, backend latency targets)
3. **Don't premature optimize** — nếu code chưa rõ bottleneck, viết code sạch trước

## Deployment (5-Phase)

1. Security scan → 2. Lint check → 3. Schema validation → 4. Unit tests → 5. Integration/E2E

## Anti-Patterns

- ❌ Comment nhiều mà code rối = code không tự giải thích
- ❌ Abstraction quá sớm (YAGNI)
- ❌ Global state không kiểm soát
- ❌ Side effects không rõ ràng
- ❌ Test phụ thuộc thứ tự
