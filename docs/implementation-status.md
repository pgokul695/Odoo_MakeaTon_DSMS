# Implementation Status

This document is the authoritative status record of what is actually implemented in the repository.

## Fully Implemented (Phases 0, 1, and 2)

- **Authentication & Security**: Argon2id password hashing, HTTP-only SameSite=Lax JWT session cookies, `session.version` revocation, Origin + `X-CSRF: 1` write protection, single-use advisory-locked tokens for email verification, invitations, and password reset (`backend/app/modules/auth.py`).
- **Multi-Tenant School Membership & Relationships**: School-scoped memberships, role grants (`owner`, `admin`, `office`, `instructor`, `student`, `parent`), learner/instructor profiles, explicit revocable guardian links, and append-only `audit_log` (`backend/app/modules/schools.py`, `backend/app/core/permissions.py`).
- **Authenticated Application Shell & Navigation**: Responsive desktop collapsible sidebar, `.nav-glass` topbar with school switcher and role pill, full-width desktop layout, mobile compact header + role-aware bottom navigation + drawer (`frontend/src/components/shell/AppShell.tsx`), driven by `ACTION_REGISTRY` (`frontend/src/lib/registry.ts`).
- **Command Palette & Global Search**: Portfolio-aligned `Ctrl+K` / `Cmd+K` command palette (`CommandPalette.tsx`) with keyboard navigation, focus trap/restoration, fuzzy/synonym matching, and debounced PostgreSQL-backed search (`GET /api/v1/search`) strictly scoped by school and relationship (`backend/app/modules/search.py`).
- **Personalised Workspaces & Persistent Preferences**: Global (`theme`, `density`, `reduced_motion`, `school_id`) and school-membership-scoped (`pinned_actions`, `widget_order`, `hidden_widgets`, `sidebar_collapsed`, `default_destination`, `recent_destinations`) preferences persisted in PostgreSQL (`backend/app/modules/workspace.py`, `WorkspacePreference` model).
- **Dashboard Widget Registry & Quick Links**: Role-preset widget composition (`frontend/src/lib/widgets.ts`), independent widget error boundaries, customisable quick links, and restore-defaults.
- **Notification & Action Centre Foundations**: Database-backed notifications (`GET /api/v1/notifications`, mark read, mark all read) wired to real membership, invitation, guardian, and extension events, plus `ActionItemProvider` interface (`GET /api/v1/action-items`).
- **Extension & Capability Infrastructure**: Central first-party extension registry (`backend/app/core/extensions.py`), capability/permission resolution (`backend/app/core/capabilities.py`), and school extension management endpoints (`backend/app/modules/extensions.py`).

## Partially Implemented / Foundations Only

- **Action Centre Providers**: The provider interface and endpoint (`GET /api/v1/action-items`) are implemented; no business module produces operational incidents yet, so the UI displays an honest empty state.

## Planned (Not Yet Implemented)

- CRM, Enquiries, Referrals, and Enrollment (Phase 3)
- Local PDF/OCR Ingestion (Phase 4)
- Courses, Instructor Availability, and Fleet Management (Phase 5)
- Scheduling & Emergency Rescheduling (Phase 6)
- Finance & Razorpay Integration (Phase 7)
- Learning & Licence Lifecycle (Phase 8)
- Optional Business Extensions (`garage`, `simulator`, `referrals_advanced`, `multi_branch`, `accounting_advanced`, `payroll`, `pickup_routing`, `analytics_advanced`, `whatsapp`) — registered as `planned` and cannot be enabled.

## Mock External Services & Credential-Gated Features

- **Mock MoRTH Service (`services/mock-morth/`)**: Independent FastAPI service with synthetic `/health` and `/vahan/vehicles/{registration_number}` endpoints. SARATHI and eChallan endpoints remain planned.
- **Transactional Email (`backend/app/integrations/email.py`)**: Local development uses `EMAIL_PROVIDER=development` (`.outbox/` JSON files); production uses `EMAIL_PROVIDER=resend` requiring `RESEND_API_KEY` and verified `EMAIL_FROM`.
