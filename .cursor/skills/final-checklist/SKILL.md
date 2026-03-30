---
name: final-checklist
description: Final verification checklist — chạy audit script trước deploy. Dùng khi user nói "son kontrolleri yap", "final checks", "chạy tất cả test", hoặc trước khi deploy.
---

# Final Checklist Workflow

## Trigger

Khi user nói: "son kontrolleri yap", "final checks", "chạy tất cả test", "kiểm tra cuối", hoặc trước khi deploy.

## Priority Execution Order

```
1. Security   → 2. Lint   → 3. Schema   → 4. Tests   → 5. UX   → 6. SEO   → 7. Performance/E2E
```

## Checklist Script

```bash
# Audit thủ công (không cần URL)
python .agent/scripts/checklist.py .

# Pre-deploy (cần URL production)
python .agent/scripts/checklist.py . --url <URL>
```

## 12 Scripts Available

| Script                       | Skill                  | Khi nào chạy          |
| ---------------------------- | ---------------------- | --------------------- |
| `security_scan.py`           | vulnerability-scanner | Luôn luôn trước deploy |
| `dependency_analyzer.py`      | vulnerability-scanner | Hàng tuần / Deploy    |
| `lint_runner.py`             | lint-and-validate      | Mỗi lần thay đổi code |
| `test_runner.py`             | testing-patterns       | Sau logic change      |
| `schema_validator.py`        | database-design        | Sau DB change         |
| `ux_audit.py`                | frontend-design        | Sau UI change         |
| `accessibility_checker.py`  | frontend-design        | Sau UI change         |
| `seo_checker.py`            | seo-fundamentals       | Sau page change       |
| `bundle_analyzer.py`         | performance-profiling  | Trước deploy          |
| `mobile_audit.py`            | mobile-design          | Sau mobile change     |
| `lighthouse_audit.py`        | performance-profiling  | Trước deploy          |
| `playwright_runner.py`       | webapp-testing         | Trước deploy          |

## Rules

- **Completion**: Task KHÔNG hoàn tất cho đến khi `checklist.py` trả về success.
- **Reporting**: Nếu fail, fix **Critical** blockers trước (Security/Lint).
- **Scripts path**: `python .agent/skills/<skill>/scripts/<script>.py`

## Priority Fix Order khi Fail

1. **Critical**: Security scan → Lint
2. **High**: Schema → Tests
3. **Medium**: UX → SEO
4. **Low**: Performance → E2E

## Anti-Pattern

- ❌ Deploy mà không chạy checklist
- ❌ Fix Low priority trước khi fix Critical
- ❌ "Code xong rồi, lần sau check"
