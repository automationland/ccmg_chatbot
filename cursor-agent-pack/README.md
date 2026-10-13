# Cursor Agent Pack — GEMINI Protocol

Bộ rules + skills tách từ GEMINI.md, dán được vào bất kỳ dự án Cursor nào.

---

## Cấu trúc

```
cursor-agent-pack/
├── README.md
├── rules/                          # Luôn áp dụng
│   ├── universal-protocols.mdc     # Ngôn ngữ, clean code, dependency, Read→Apply
│   ├── request-classifier.mdc      # Phân loại request (QUESTION→DESIGN)
│   └── agent-routing.mdc           # Routing checklist, mode mapping
└── skills/                         # Module chuyên biệt
    ├── clean-code/
    │   └── SKILL.md                # Code sạch, AAA testing, performance
    ├── brainstorming/
    │   └── SKILL.md                # Socratic Gate, đặt câu hỏi trước khi code
    ├── design-standards/
    │   └── SKILL.md                # Purple Ban, Template Ban, Anti-cliché
    ├── final-checklist/
    │   └── SKILL.md                # Pre-deploy audit, 12 scripts
    └── intelligent-routing/
        └── SKILL.md                # Domain → Agent mapping, routing flow
```

---

## Cách cài đặt

### Cách 1: Copy toàn bộ (Khuyến nghị)

Copy **thư mục `cursor-agent-pack/`** vào thư mục gốc của dự án mới:

```
dự án-mới/
├── .cursor/
│   ├── rules/           ← copy vào đây
│   │   ├── universal-protocols.mdc
│   │   ├── request-classifier.mdc
│   │   └── agent-routing.mdc
│   └── skills/          ← copy vào đây
│       ├── clean-code/SKILL.md
│       ├── brainstorming/SKILL.md
│       ├── design-standards/SKILL.md
│       ├── final-checklist/SKILL.md
│       └── intelligent-routing/SKILL.md
└── ...
```

### Cách 2: Copy từng phần

#### Rules (luôn áp dụng)

```bash
# Tạo thư mục
mkdir -p .cursor/rules

# Copy 3 rule files
cp cursor-agent-pack/rules/*.mdc .cursor/rules/
```

#### Skills (dùng khi cần)

```bash
# Tạo thư mục
mkdir -p .cursor/skills

# Copy skill folders
cp -r cursor-agent-pack/skills/* .cursor/skills/
```

---

## Cách hoạt động

### Rules (`.cursor/rules/`)

- **alwaysApply: true** → tự động active mọi session
- Không cần kích hoạt thủ công

### Skills (`.cursor/skills/`)

- Cursor tự động gợi ý khi trigger keywords match
- Hoặc gõ `@skill-name` trong conversation để gọi thủ công

| Skill | Trigger |
|-------|---------|
| `clean-code` | Mọi lúc viết code |
| `brainstorming` | "build", "create", "refactor", request mơ hồ |
| `design-standards` | "design", "UI", "page", "dashboard" |
| `final-checklist` | "final checks", "deploy", "kiểm tra cuối" |
| `intelligent-routing` | Phân loại request, complex tasks |

---

## Thứ tự ưu tiên

```
RULE Priority: P0 (alwaysApply rules) > P1 (Agent .md) > P2 (Skills)
```

1. **3 rules luôn active** (universal protocols, request classifier, agent routing)
2. **5 skills** activate khi trigger hoặc được gọi
3. **Agent-specific rules** (`.agent/`) override khi có

---

## Tuỳ chỉnh

### Thêm rule mới

Tạo file `.mdc` trong `.cursor/rules/`:

```markdown
---
description: Mô tả ngắn
alwaysApply: true  # hoặc false + globs
---

# Rule Title
Nội dung...
```

### Tuỳ chỉnh theo project

- **`clean-code`**: Thêm conventions riêng của team
- **`design-standards`**: Đổi color system, thêm brand guidelines
- **`brainstorming`**: Thêm câu hỏi domain-specific

---

## Các agent mở rộng (tuỳ chọn)

Bộ agent masters có thể thêm vào `.cursor/rules/`:

| Agent | File |
|-------|------|
| Orchestrator | `.cursor/rules/agent-orchestrator.mdc` |
| Frontend Specialist | `.cursor/rules/agent-frontend-specialist.mdc` |
| Backend Specialist | `.cursor/rules/agent-backend-specialist.mdc` |
| Security Auditor | `.cursor/rules/agent-security-auditor.mdc` |
| Project Planner | `.cursor/rules/agent-project-planner.mdc` |
| Debugger | `.cursor/rules/agent-debugger.mdc` |
| Mobile Developer | `.cursor/rules/agent-mobile-developer.mdc` |
| Game Developer | `.cursor/rules/agent-game-developer.mdc` |

Mỗi agent chứa persona + domain-specific rules (Purple Ban, API patterns, Security checks, v.v.).
