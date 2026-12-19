# Design System

## Visual Reference & Principles

The visual identity is derived from [gokulp.in](https://gokulp.in/) and adapted for a high-clarity, low-cognitive-load operational ERP:

- **Typography**: Local variable fonts `@fontsource-variable/outfit` (headings, `.wordmark`) and `@fontsource-variable/inter` (body, controls).
- **Geometry**: `16px` card/panel radius (`.panel`), `12px` input/select radius, `999px` pill primary buttons (`.btn`), `2px` focus outlines with `2px` offset (`:focus-visible`).
- **Motion**: `160ms cubic-bezier(0.22, 1, 0.36, 1)` color/border transitions, disabled when `prefers-reduced-motion: reduce` or `data-motion="reduce"`.

## Semantic Color Tokens (`frontend/src/app/style.css`)

| Token | Light | Dark | Usage |
| --- | --- | --- | --- |
| `--background` | `#eef2f7` | `#07162b` | Page canvas |
| `--foreground` | `#0c2a4d` | `#e4ecf7` | Primary text |
| `--surface` | `#ffffff` | `#0c2140` | Cards, panels, sidebar, topbar |
| `--secondary` | `#f4f8fc` | `#10294d` | Subtle wells, hover surfaces |
| `--border` | `#cbd6e4` | `#1c3558` | Hairline borders |
| `--muted` | `#4f6280` | `#8fa5c4` | Secondary labels, metadata |
| `--primary` / `--info` / `--ring` | `#1d56b8` | `#6fa8f0` | Primary actions, active links, focus ring |
| `--hover` | `#164696` | `#8cbbf5` | Primary hover state |
| `--accent` / `--success` | `#007956` | `#00d294` | Positive badges, notices |
| `--warning` | `#a84a00` | `#fcbb00` | Warning states |
| `--error` | `#c8284f` | `#ff6b8a` | Validation & error alerts |

## Modes & Density

- **Theme**: `data-theme="light" | "dark"` initialized before first paint in `frontend/src/app/layout.tsx` from `localStorage` and synchronized with PostgreSQL on authenticated load.
- **Density**: `data-density="comfortable" | "compact"` adjusts `.panel` padding and `.row` spacing.
- **Reduced Motion**: `data-motion="system" | "reduce" | "no-preference"` overrides transitions and animations when `reduce` is active.
