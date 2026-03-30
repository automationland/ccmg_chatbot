---
name: intelligent-routing
description: Agent routing index — ánh xạ request domain → agent + skills. Dùng khi phân loại request, chọn agent phù hợp, hoặc khi bắt đầu complex task.
---

# Intelligent Agent Routing

## Agent Map

| Domain                | Primary Agent          | Skills                          |
| --------------------- | --------------------- | ------------------------------ |
| **Frontend / Web UI** | `frontend-specialist` | `frontend-design`, `clean-code` |
| **Mobile (iOS/Android/RN/Flutter)** | `mobile-developer` | `mobile-design`, `clean-code` |
| **Backend / API / DB** | `backend-specialist`  | `api-patterns`, `database-design`, `clean-code` |
| **Security / Audit**  | `security-auditor`    | `vulnerability-scanner`         |
| **Full Orchestration** | `orchestrator`        | Tất cả skills                   |
| **Planning**          | `project-planner`     | `plan-writing`, `brainstorming` |
| **Bug Debug**          | `debugger`            | `testing-patterns`             |
| **Game Dev**          | `game-developer`      | (game-specific)                |

## Skill Triggers

| Skill                  | Trigger Keywords                              |
| ---------------------- | --------------------------------------------- |
| `clean-code`           | Mọi lúc viết code                             |
| `brainstorming`        | "build", "create", "refactor", mơ hồ         |
| `design-standards`     | "design", "UI", "page", "dashboard"          |
| `final-checklist`      | "final checks", "deploy", "kiểm tra cuối"    |
| `intelligent-routing`  | (always reference khi phân loại request)     |

## Routing Flow

```
User Request
    ↓
[Request Classifier]  ← luôn chạy trước
    ↓
Detect Domain
    ↓
[Agent Routing Checklist]
    ├── Step 1: Xác định agent đúng?
    ├── Step 2: Đọc agent file?
    ├── Step 3: Thông báo user?
    └── Step 4: Load skills?
    ↓
Apply Agent Persona + Skills
```

## Frontmatter Protocol

Khi agent file có `skills:` field:

```
skills:
  - clean-code
  - frontend-design
  - brainstorming
```

→ Đọc `SKILL.md` của từng skill, sau đó mới implement.

## Anti-Pattern

- ❌ Frontend request → gọi backend-specialist
- ❌ Mobile request → gọi frontend-specialist (MOBILE ≠ WEB)
- ❌ Complex task → bỏ qua agent file
- ❌ Bỏ qua `skills:` field trong agent frontmatter
