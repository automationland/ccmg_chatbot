---
name: create-app
description: Create new application from scratch. Triggers App Builder, orchestrates agents for new projects. Use when user wants to build a new app, site, or system.
---

# Create Application

## Steps

### 1. Request Analysis

Understand what the user wants. If missing info, ask:
- What type of application?
- What are the basic features?
- Who will use it?

Use defaults, add details later.

### 2. Project Planning

- Use `project-planner` agent for task breakdown
- Determine tech stack
- Plan file structure
- Create plan file and proceed to building

### 3. Application Building (After Approval)

- Orchestrate with `app-builder` skill
- Coordinate expert agents:
  - `database-architect` → Schema
  - `backend-specialist` → API
  - `frontend-specialist` → UI

### 4. Preview

- Start with `auto_preview.py` when complete
- Present URL to user

## Usage

```
/create blog site
/create e-commerce app with product listing and cart
/create todo app
/create Instagram clone
/create crm system with customer management
```

## Before Starting

If request is unclear, ask:
- What type of application?
- What are the basic features?
- Who will use it?
