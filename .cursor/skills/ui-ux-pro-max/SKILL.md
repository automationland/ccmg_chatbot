---
name: ui-ux-pro-max
description: AI-powered UI/UX design — 50+ styles, 95+ color palettes, automated design system generation. Use when designing UI, building pages, dashboards, or landing pages.
---

# UI/UX Pro Max

## Workflow

### Step 1: Analyze Requirements

Extract from user request:
- **Product type**: SaaS, e-commerce, portfolio, dashboard, landing page
- **Style keywords**: minimal, playful, professional, elegant, dark mode
- **Industry**: healthcare, fintech, gaming, education, beauty
- **Stack**: React, Vue, Next.js, or default to `html-tailwind`

### Step 2: Generate Design System (REQUIRED)

Always start with `--design-system`:

```bash
python3 .agent/.shared/ui-ux-pro-max/scripts/search.py "<product_type> <industry> <keywords>" --design-system [-p "Project Name"]
```

This searches 5 domains in parallel and returns: pattern, style, colors, typography, effects, anti-patterns.

**Persist for session hierarchy:**
```bash
python3 .agent/.shared/ui-ux-pro-max/scripts/search.py "<query>" --design-system --persist -p "Project Name"
```

Creates `design-system/MASTER.md` + `design-system/pages/<page>.md` overrides.

### Step 3: Supplement (as needed)

```bash
python3 .agent/.shared/ui-ux-pro-max/scripts/search.py "<keyword>" --domain <domain>
```

| Need | Domain | Example |
|------|--------|---------|
| More style options | `style` | `--domain style "glassmorphism dark"` |
| Chart recommendations | `chart` | `--domain chart "real-time dashboard"` |
| UX best practices | `ux` | `--domain ux "animation accessibility"` |
| Alternative fonts | `typography` | `--domain typography "elegant luxury"` |
| Landing structure | `landing` | `--domain landing "hero social-proof"` |

### Step 4: Stack Guidelines

Default to `html-tailwind` if not specified:

```bash
python3 .agent/.shared/ui-ux-pro-max/scripts/search.py "<keyword>" --stack html-tailwind
```

Available stacks: `html-tailwind`, `react`, `nextjs`, `vue`, `svelte`, `swiftui`, `react-native`, `flutter`, `shadcn`, `jetpack-compose`

## Common Rules

### Icons & Visual Elements

| Rule | Do | Don't |
|------|----|----- |
| **No emoji icons** | SVG icons (Heroicons, Lucide) | Emojis like 🎨 🚀 ⚙️ |
| **Stable hover states** | Color/opacity transitions | Scale transforms that shift layout |
| **Correct brand logos** | Official SVG from Simple Icons | Guess logo paths |

### Interaction & Cursor

| Rule | Do | Don't |
|------|----|----- |
| **Cursor pointer** | `cursor-pointer` on clickable cards | Default cursor on interactive elements |
| **Hover feedback** | Color, shadow, border feedback | No visual indication |
| **Smooth transitions** | `transition-colors duration-200` | Instant or >500ms |

### Light/Dark Mode

| Rule | Do | Don't |
|------|----|----- |
| **Glass light mode** | `bg-white/80` or higher opacity | `bg-white/10` (too transparent) |
| **Text contrast** | `#0F172A` (slate-900) | `#94A3B8` (slate-400) |
| **Border visibility** | `border-gray-200` light mode | `border-white/10` (invisible) |

## Pre-Delivery Checklist

### Visual Quality
- [ ] No emojis as icons (use SVG)
- [ ] Icons from consistent set (Heroicons/Lucide)
- [ ] Hover states don't cause layout shift

### Interaction
- [ ] All clickable elements have `cursor-pointer`
- [ ] Hover states provide clear feedback
- [ ] Transitions 150-300ms
- [ ] Focus states visible for keyboard nav

### Light/Dark Mode
- [ ] Text contrast ≥ 4.5:1
- [ ] Glass/transparent elements visible in light mode
- [ ] Both modes tested

### Layout
- [ ] No content hidden behind fixed navbars
- [ ] Responsive at 375px, 768px, 1024px, 1440px
- [ ] No horizontal scroll on mobile
