# Frontend Architecture

## Application Shell (`frontend/src/components/shell/AppShell.tsx`)

All routes under `frontend/src/app/(protected)/` are wrapped by `WorkspaceProvider` and `AppShell`:

- **Desktop**: Collapsible sidebar (`w-64` / `w-20`, persisted per school membership via `sidebar_collapsed`) with `--card-elevated` / `--border-accent` active state, sticky `.nav-glass` topbar with school switcher, live role pill, `Ctrl+K` command palette trigger, notification bell with `--accent-2` unread badge, and account menu (containing user identity, role/timezone summary, and `ThemeSwitcher`). Main content uses full available desktop width (`px-4 sm:px-6 lg:px-10 py-6`) rather than a narrow article container.
- **Mobile**: Compact header (Brand, Search trigger, Notification bell, Account menu), fixed bottom navigation bar with up to 4 role-aware primary destinations, a "More" slide-over drawer, `>= 44px` touch targets, and `env(safe-area-inset-bottom)` spacing.

## Central Action & Navigation Registry (`frontend/src/lib/registry.ts`)

`ACTION_REGISTRY` is the single source of truth for implemented destinations and actions. Each entry declares:
- `id`, `label`, `description`, `category`, `icon` (`RegistryIcon`)
- `href` or `actionId`
- `keywords` (for synonyms such as `pupils`, `students`, `staff`, `accounts`)
- `requiredPermissions` and `requiredCapabilities`
- `contexts` (`sidebar`, `mobile_nav`, `quick_link`, `command_palette`)

Frontend filtering is a usability layer; the backend enforces all permissions and tenant boundaries.

## Command Palette (`frontend/src/components/shell/CommandPalette.tsx`)

Directly adopts the portfolio's `command-palette.tsx` visual treatment (`--scrim` overlay, `--card` container, `ESC` badge, uppercase `--faint-foreground` group labels, `--card-elevated` active row, `ArrowUpRight` indicator):
- Invoked via `Ctrl+K` (Linux/Windows), `Cmd+K` (macOS), or header/mobile search triggers.
- Supports `ArrowUp`/`ArrowDown`, `Enter`, `Escape`, focus trapping, and focus restoration.
- Combines authorized registry entries (fuzzy + keyword ranked), recent destinations, and debounced server-side global search (`GET /api/v1/search`) with `AbortController` cancellation.

## Dashboard Widget Registry (`frontend/src/lib/widgets.ts`)

`WIDGET_REGISTRY` defines reusable widgets (`quick_links`, `action_centre`, `notifications_summary`, `user_management_summary`, `linked_learners`, `school_context`, `account_security`).
- Homepage composition separates `quick_links` (an open horizontal strip of compact pill shortcuts) from the 12-column operational grid (`lg:col-span-7` primary tasks + `lg:col-span-5` recent updates).
- Sparse-data empty states collapse gracefully (e.g. `action_centre` renders a compact single-row status banner when no unresolved items exist).
- Role presets (`getDefaultWidgetOrder`) determine initial layout per role. Users can reorder, hide/show optional widgets, and restore role defaults per school membership.
- Each widget is wrapped in `WidgetErrorBoundary` so a single widget failure does not break the dashboard.

## Reusable Contextual Primitives (`frontend/src/components/ui/`)

- `Drawer.tsx`: Slide-over panel for focused contextual forms (e.g., learner profile & guardian viewer, quick-link customization, user details, invite user).
- `Dialog.tsx`: Modal confirmation dialog (e.g., deactivating memberships, bulk role/status confirmations, resetting workspace defaults).
- `ActionMenu.tsx`: Accessible row action menu.
- `DataTableControls.tsx`: Reusable `IndeterminateCheckbox`, `SortableHeader`, `BulkActionBar`, and `PaginationBar` primitives powering `/users` (desktop table + mobile card list sharing the same selection and filter model).
