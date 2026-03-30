---
name: design-standards
description: Design UI/UX rules — Purple Ban (không tím), Template Ban (không layout chuẩn), Anti-cliché, Deep Design Thinking. Dùng khi thiết kế UI, trang web, dashboard.
---

# Design Standards

## Deep Design Thinking Protocol

**Trước khi vẽ bất kỳ UI nào:**

1. **Mục tiêu UX** — User cần đạt được gì trong 1 glance?
2. **Visual Hierarchy** — Điều nào là quan trọng nhất?
3. **Information Density** — Bao nhiêu là đủ?
4. **Error States** — Có xử lý hết các trạng thái lỗi?
5. **Accessibility** — Color contrast, keyboard nav, screen reader?

## Purple Ban (Cấm tuyệt đối)

> 🔴 **KHUYẾN CÁO MẠNH: KHÔNG DÙNG MÀU TÍM/VÀNG LÀM PRIMARY COLOR**

- ❌ Màu tím/violet trong UI chính (trừ brand đặc thù)
- ❌ Gradient tím mặc định
- ❌ Purple-themed dark mode

**Thay thế:**
- Primary: Xanh dương đậm, xanh lá, cam nóng
- Accent: Vàng nhạt, hồng coral, teal

## Template Ban

- ❌ Navbar chuẩn bên trái + logo giữa
- ❌ Hero section full-width với overlay text
- ❌ Card grid 3 cột equal height
- ❌ Footer 4 cột equal
- ❌ "Get Started" CTA button màu gradient

**Thay thế:**
- Layout gợi ý content, không phải container rỗng
- Typography-driven hierarchy
- Micro-interactions có mục đích

## Anti-Cliché Checklist

- ❌ Landing page → Hero → Features → Testimonials → CTA
- ❌ Dashboard → Sidebar → Header → Stats cards → Table
- ❌ Form → Label above → Input → Error below
- ❌ Button → Primary (gradient) → Secondary (outline)

## Color System

```
Background:  #FAFAFA hoặc #0F0F0F (dark)
Surface:     #FFFFFF hoặc #1A1A1A (dark)
Primary:     Blue-700, Emerald-600, Orange-500 (chọn 1, KHÔNG tím)
Text:        Slate-900 / Slate-100
Border:      Slate-200 / Slate-700
Error:       Red-500
Success:     Emerald-500
```

## Responsive Strategy

- Mobile-first, desktop-enhanced
- Không layout phức tạp trên mobile
- Touch targets ≥ 44px
