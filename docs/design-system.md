# Design System

## Visual Reference & Principles

The authoritative visual reference is the owner's portfolio source at `/home/gokul/Project/Portfolio` (live at [gokulp.in](https://gokulp.in/)). Phase 2.1 directly reuses its layered surface tokens, glass navigation blur, secondary emerald accent (`--accent-2`), hairline section dividers, and command palette styling:

- **Typography**: Local variable fonts `@fontsource-variable/outfit` (headings, `.wordmark`) and `@fontsource-variable/inter` (body, controls), with antialiased rendering and `--primary` text selection highlight.
- **Geometry**: `16px` card/panel radius (`.panel`), `12px` input/select radius, `999px` pill primary buttons (`.btn`), `2px` focus outlines with `2px` offset (`:focus-visible`), and thin themed scrollbars.
- **Motion**: `160ms–220ms cubic-bezier(0.22, 1, 0.36, 1)` (`--ease-shared`) transitions, disabled when `prefers-reduced-motion: reduce` or `data-motion="reduce"`.

## Semantic Color Tokens (`frontend/src/app/style.css`)

| Token | Light | Dark | Usage |
| --- | --- | --- | --- |
| `--background` | `#eef2f7` (vertical gradient to `#f4f8fc`) | `#07162b` (vertical gradient to `#061226`) | Page canvas |
| `--foreground` | `#0c2a4d` | `#e4ecf7` | Primary text |
| `--card` / `--surface` | `#ffffff` | `#0c2140` | Cards, panels, sidebar |
| `--card-elevated` / `--secondary` | `#f4f8fc` | `#10294d` | Active pills, elevated rows, hover surfaces |
| `--glass` | `rgba(255, 255, 255, 0.78)` | `rgba(12, 33, 64, 0.72)` | `.nav-glass` sticky topbar (`blur(14px)`) |
| `--border` | `#cbd6e4` | `#1c3558` | Hairline borders |
| `--border-accent` | `rgba(29, 86, 184, 0.28)` | `rgba(111, 168, 240, 0.28)` | Active nav borders, section hairlines, hover accents |
| `--muted` | `#4f6280` | `#8fa5c4` | Secondary labels, metadata |
| `--faint-foreground` | `#6b7c96` | `#6a82a6` | Uppercase group labels, shortcut hints |
| `--primary` / `--info` / `--ring` | `#1d56b8` | `#6fa8f0` | Primary actions, active links, focus ring |
| `--hover` | `#164696` | `#8cbbf5` | Primary hover state |
| `--accent` / `--accent-2` / `--success` | `#007956` | `#00d294` | Live status dots, unread indicators, positive states |
| `--warning` | `#a84a00` | `#fcbb00` | Warning states |
| `--error` | `#c8284f` | `#ff6b8a` | Validation & error alerts |
| `--scrim` | `rgba(12, 42, 77, 0.40)` | `rgba(2, 8, 18, 0.66)` | Modal & command palette backdrop |

## Modes & Density

- **Theme**: `data-theme="light" | "dark"` initialized before first paint in `frontend/src/app/layout.tsx` from `localStorage` and synchronized with PostgreSQL on authenticated load.
- **Density**: `data-density="comfortable" | "compact"` adjusts `.panel` padding and `.row` spacing.
- **Reduced Motion**: `data-motion="system" | "reduce" | "no-preference"` overrides transitions and animations when `reduce` is active.
