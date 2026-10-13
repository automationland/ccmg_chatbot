---
name: orchestrate
description: Multi-agent orchestration — coordinate 3+ specialized agents for complex tasks. Use for full-stack builds, comprehensive reviews, or tasks needing multiple domains.
---

# Orchestrate

## CRITICAL: Minimum 3 Agents

> ⚠️ **ORCHESTRATION = MINIMUM 3 DIFFERENT AGENTS**
> If fewer than 3 agents → NOT orchestrating, just delegating.

### Agent Selection Matrix

| Task Type | REQUIRED Agents (minimum) |
|-----------|--------------------------|
| **Web App** | frontend-specialist, backend-specialist, test-engineer |
| **API** | backend-specialist, security-auditor, test-engineer |
| **UI/Design** | frontend-specialist, seo-specialist, performance-optimizer |
| **Database** | database-architect, backend-specialist, security-auditor |
| **Full Stack** | project-planner, frontend-specialist, backend-specialist, devops-engineer |
| **Debug** | debugger, explorer-agent, test-engineer |
| **Security** | security-auditor, penetration-tester, devops-engineer |

## Pre-Flight: Mode Check

| Current Mode | Task Type | Action |
|-------------|-----------|--------|
| **plan** | Any | ✅ Planning-first approach |
| **edit** | Simple execution | ✅ Proceed directly |
| **edit** | Complex/multi-file | ⚠️ Ask: switch to plan mode? |
| **ask** | Any | ⚠️ Ask: ready to orchestrate? |

## 2-PHASE STRICT PROTOCOL

### PHASE 1: PLANNING (Sequential — NO parallel agents)

| Step | Agent | Action |
|------|-------|--------|
| 1 | `project-planner` | Create docs/PLAN.md |
| 2 | (optional) `explorer-agent` | Codebase discovery if needed |

> 🔴 **NO OTHER AGENTS during planning!**

### ⏸️ CHECKPOINT: User Approval

```
✅ Plan created: docs/PLAN.md

Do you approve? (Y/N)
- Y: Start implementation
- N: I'll revise the plan
```

> 🔴 **DO NOT proceed to Phase 2 without explicit user approval!**

### PHASE 2: IMPLEMENTATION (Parallel agents after approval)

| Parallel Group | Agents |
|--------------|--------|
| Foundation | `database-architect`, `security-auditor` |
| Core | `backend-specialist`, `frontend-specialist` |
| Polish | `test-engineer`, `devops-engineer` |

## Available Agents (17)

| Agent | Domain | Use When |
|-------|--------|----------|
| `project-planner` | Planning | Task breakdown, PLAN.md |
| `explorer-agent` | Discovery | Codebase mapping |
| `frontend-specialist` | UI/UX | React, Vue, CSS, HTML |
| `backend-specialist` | Server | API, Node.js, Python |
| `database-architect` | Data | SQL, NoSQL, Schema |
| `security-auditor` | Security | Vulnerabilities, Auth |
| `penetration-tester` | Security | Active testing |
| `test-engineer` | Testing | Unit, E2E, Coverage |
| `devops-engineer` | Ops | CI/CD, Docker, Deploy |
| `mobile-developer` | Mobile | React Native, Flutter |
| `performance-optimizer` | Speed | Lighthouse, Profiling |
| `seo-specialist` | SEO | Meta, Schema, Rankings |
| `documentation-writer` | Docs | README, API docs |
| `debugger` | Debug | Error analysis |

## Context Passing (MANDATORY)

When invoking ANY subagent, include:
1. **Original User Request** — full text
2. **Decisions Made** — all user answers to questions
3. **Previous Agent Work** — summary of what previous agents did
4. **Current Plan State** — if plan files exist, include them

```markdown
Use the project-planner agent to create PLAN.md:

**CONTEXT:**
- User Request: "A social platform for students"
- Decisions: Tech=Vue 3, Layout=Grid Widgets, Auth=Mock, Design=Youthful & dynamic
- Previous Work: Orchestrator asked 6 questions, user chose all options

**TASK:** Create detailed PLAN.md based on ABOVE decisions.
```

> ⚠️ Invoking subagent without full context = wrong assumptions!

## Verification (MANDATORY)

Last agent must run:
```bash
python .agent/skills/vulnerability-scanner/scripts/security_scan.py .
python .agent/skills/lint-and-validate/scripts/lint_runner.py .
```

## EXIT GATE

Before completing:
1. ✅ Agent Count: `invoked_agents >= 3`
2. ✅ Scripts Executed: at least `security_scan.py` ran
3. ✅ Report Generated: Orchestration Report with all agents listed

## Output Format

```markdown
## Orchestration Report

### Task
[Original task summary]

### Mode
[plan/edit/ask]

### Agents Invoked (MINIMUM 3)
| # | Agent | Focus Area | Status |
|---|-------|------------|--------|
| 1 | project-planner | Task breakdown | ✅ |
| 2 | frontend-specialist | UI implementation | ✅ |
| 3 | test-engineer | Verification scripts | ✅ |

### Verification Scripts Executed
- [x] security_scan.py → Pass
- [x] lint_runner.py → Pass

### Key Findings
1. **[Agent 1]**: Finding
2. **[Agent 2]**: Finding

### Deliverables
- [ ] PLAN.md created
- [ ] Code implemented
- [ ] Tests passing
- [ ] Scripts verified

### Summary
[One paragraph synthesis]
```
