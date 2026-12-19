# Implementation Status

This document is the authoritative status record of what is actually implemented in the repository.

## Fully Implemented (Phases 0, 1, 2, 3, and 4)

- **Authentication & Security**: Argon2id password hashing, HTTP-only SameSite=Lax JWT session cookies, `session.version` revocation, Origin + `X-CSRF: 1` write protection, single-use advisory-locked tokens for email verification, invitations, and password reset (`backend/app/modules/auth.py`).
- **Multi-Tenant School Membership & Relationships**: School-scoped memberships, role grants (`owner`, `admin`, `office`, `instructor`, `student`, `parent`), full `/users` data table with multi-role filtering, sorting, grouping, bulk operations, and paged invitations (`backend/app/modules/schools.py`), extended learner and instructor profiles, explicit revocable guardian links, and append-only `audit_log`.
- **CRM, Follow-ups, Trial Requests & Referrals**: Full enquiry lifecycle (`NEW` through `CONVERTED`/`CLOSED`), normalized duplicate detection, follow-up scheduling/completion, trial lesson requests, and school-scoped referral codes with DB-calculated conversion statistics (`backend/app/modules/crm.py`, `backend/app/modules/referrals.py`).
- **Courses, Enrollments, Electronic Consent & Manual Document Collection**: School-configurable course catalogue, transactional enquiry-to-enrollment conversion with immutable `course_snapshot`, internal electronic enrollment agreement acknowledgement, and private local document upload/review (`backend/app/modules/courses.py`, `backend/app/modules/enrollments.py`, `backend/app/modules/documents.py`).
- **Document Processing & Human Review**: Poppler `pdftotext` + optional PyMuPDF embedded PDF text extraction, local `OcrProvider` fallback (`tesseract` CLI when installed), deterministic field extraction (`rc`, `driving_licence`, `learner_licence`, `insurance`, `puc`, `echallan`), processing job tracking, and side-by-side human review UI (`/documents`) with provenance (`backend/app/integrations/doc_processor.py`).
- **Government Transport Integration Layer (Mock MoRTH)**: Unified synthetic `services/mock-morth/` FastAPI service (VAHAN, SARATHI, eChallan, dev-only simulation controls), normalized `TransportProvider` (`MockTransportProvider`) in `backend/app/integrations/morth.py`, idempotent `TransportRecord` reconciliation (`backend/app/modules/transport.py`), and `/transport` staging UI with official portal handoff links.
- **Authenticated Application Shell, Command Palette & Workspaces**: Responsive desktop/mobile shell, portfolio-aligned `Ctrl+K` command palette, global search, personalised widgets, notification & Action Centre, and extension/capability registry.

## Planned (Not Yet Implemented)

- Fleet Management & Advanced Instructor Scheduling Inputs (Phase 5)
- Scheduling & Emergency Rescheduling (Phase 6)
- Finance & Razorpay Integration (Phase 7)
- Learning & Licence Lifecycle (Phase 8)
- Optional Business Extensions (`garage`, `simulator`, `referrals_advanced`, `multi_branch`, `accounting_advanced`, `payroll`, `pickup_routing`, `analytics_advanced`, `whatsapp`) — registered as `planned` and cannot be enabled.

## Mock External Services & Credential-Gated Features

- **Mock MoRTH Service (`services/mock-morth/`)**: Independent FastAPI service simulating VAHAN, SARATHI, and eChallan endpoints with synthetic fixtures and dev-only simulation controls. Does not connect to live government APIs.
- **Official NAPIX Integration**: Prepared behind `TransportProvider` boundary; requires government authorization and credentials.
- **Local OCR (`tesseract`)**: Optional host binary (`tesseract-ocr`); if absent, embedded PDF text extraction (`pdftotext`) and manual document review continue working without blocking uploads.
- **Transactional Email (`backend/app/integrations/email.py`)**: Local development uses `EMAIL_PROVIDER=development` (`.outbox/` JSON files); production uses `EMAIL_PROVIDER=resend` requiring `RESEND_API_KEY` and verified `EMAIL_FROM`.
