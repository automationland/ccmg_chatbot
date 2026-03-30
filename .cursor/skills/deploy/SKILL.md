---
name: deploy
description: Production deployment — pre-flight checks, build, deploy, health verification, rollback. Use when deploying to production, staging, or preview.
---

# Deploy

## Sub-commands

```
/deploy            - Interactive deployment wizard
/deploy check      - Run pre-deployment checks only
/deploy preview    - Deploy to preview/staging
/deploy production - Deploy to production
/deploy rollback   - Rollback to previous version
```

## Pre-Deployment Checklist

### Code Quality
- [ ] No TypeScript/compilation errors
- [ ] Linter passing
- [ ] All tests passing

### Security
- [ ] No hardcoded secrets
- [ ] Environment variables documented
- [ ] Dependencies audited

### Performance
- [ ] Bundle size acceptable
- [ ] No debug statements
- [ ] Images optimized

### Documentation
- [ ] README updated
- [ ] CHANGELOG updated
- [ ] API docs current

## Deployment Flow

```
/deploy
    ↓
Pre-flight checks
    ↓ Pass?
  No → Fix issues
 Yes ↓
Build application
    ↓
Deploy to platform
    ↓
Health check & verify
    ↓
✅ Complete
```

## Platform Support

| Platform | Command | Notes |
|----------|---------|-------|
| Vercel | `vercel --prod` | Auto-detected for Next.js |
| Railway | `railway up` | Needs Railway CLI |
| Fly.io | `fly deploy` | Needs flyctl |
| Docker | `docker compose up -d` | For self-hosted |
| Render | `render deploy` | Needs render.yaml |

## Success Output

```markdown
## Deployment Complete

### Summary
- **Version:** v1.2.3
- **Environment:** production
- **Duration:** 47 seconds
- **Platform:** Vercel

### URLs
- 🌐 Production: https://app.example.com
- 📊 Dashboard: https://vercel.com/project

### What Changed
- Added user profile feature
- Fixed login bug
- Updated dependencies

### Health Check
✅ API responding (200 OK)
✅ Database connected
✅ All services healthy
```

## Failed Deploy

```markdown
## Deployment Failed

### Error
Build failed at step: TypeScript compilation

### Details
error TS2345: Argument of type 'string' is not assignable...

### Resolution
1. Fix TypeScript error in `src/services/user.ts:45`
2. Run build locally to verify
3. Try `/deploy` again

### Rollback Available
Previous version (v1.2.2) is still active.
```
