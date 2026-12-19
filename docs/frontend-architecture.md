# Frontend Architecture

## Application Shell (`frontend/src/components/shell/AppShell.tsx`)

All routes under `frontend/src/app/(protected)/` are wrapped by `WorkspaceProvider` and `AppShell`:

- **Desktop**: Collapsible sidebar (`w-64` / `w-20`, persisted per school membership via `sidebar_collapsed`), sticky topbar with school context / switcher, `Ctrl+K` command palette trigger, notification bell with unread count badge, and account menu.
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

- Invoked via `Ctrl+K` (Linux/Windows), `Cmd+K` (macOS), or header/mobile search triggers.
- Supports `ArrowUp`/`ArrowDown`, `Enter`, `Escape`, focus trapping, and focus restoration.
- Combines authorized registry entries (fuzzy + keyword ranked), recent destinations, and debounced server-side global search (`GET /api/v1/search`) with `AbortController` cancellation.

## Dashboard Widget Registry (`frontend/src/lib/widgets.ts`)

`WIDGET_REGISTRY` defines reusable widgets (`quick_links`, `action_centre`, `notifications_summary`, `user_management_summary`, `linked_learners`, `school_context`, `account_security`).
- Role presets (`getDefaultWidgetOrder`) determine initial layout per role.
- Users can reorder, hide/show optional widgets, and restore role defaults per school membership.
- Each widget is wrapped in `WidgetErrorBoundary` so a single widget failure does not break the dashboard.

## Reusable Contextual Primitives (`frontend/src/components/ui/`)

- `Drawer.tsx`: Slide-over panel for focused contextual forms (e.g., learner profile & guardian viewer, quick-link customization).
- `Dialog.tsx`: Modal confirmation dialog (e.g., deactivating a member, resetting workspace defaults).
- `ActionMenu.tsx`: Accessible row action menu.
