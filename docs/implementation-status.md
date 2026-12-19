# Implementation Status

This document is the authoritative status record of what is actually implemented in the repository.

## Fully Implemented (Phases 0, 1, 2, 3, 4, and 5)

- **Authentication & Security**: Argon2id password hashing, HTTP-only SameSite=Lax JWT session cookies, `session.version` revocation, Origin + `X-CSRF: 1` write protection, single-use advisory-locked tokens for email verification, invitations, and password reset (`backend/app/modules/auth.py`).
- **Multi-Tenant School Membership & Relationships**: School-scoped memberships, role grants (`owner`, `admin`, `office`, `instructor`, `student`, `parent`, plus `mechanic` and `garage_manager` when the `garage` extension is enabled), full `/users` data table with multi-role filtering, sorting, grouping, bulk operations, and paged invitations (`backend/app/modules/schools.py`), extended learner and instructor profiles, explicit revocable guardian links, and append-only `audit_log`.
- **CRM, Follow-ups, Trial Requests & Referrals**: Full enquiry lifecycle (`NEW` through `CONVERTED`/`CLOSED`), normalized duplicate detection, follow-up scheduling/completion, trial lesson requests, and school-scoped referral codes with DB-calculated conversion statistics (`backend/app/modules/crm.py`, `backend/app/modules/referrals.py`).
- **Courses, Entitlements, Enrollments, Electronic Consent & Document Collection**: School-configurable course catalogue with structured `CourseActivityRequirement`s, configurable `extra_lesson_price_paise` and `cancellation_hours`, transactional enquiry-to-enrollment conversion with immutable `course_snapshot`, `EnrollmentEntitlement` & `EntitlementAdjustment` ledger, internal electronic enrollment agreement acknowledgement, and private local document upload/review (`backend/app/modules/courses.py`, `backend/app/modules/enrollments.py`, `backend/app/modules/documents.py`).
- **Instructor Qualifications, Shifts & Availability (`/availability`)**: Instructor qualifications, non-overlapping recurring weekly shifts, leave/absence reporting & staff approval, and resource availability restrictions (`backend/app/modules/availability.py`).
- **Fleet Management (`/fleet`)**: School vehicles (manual entry and synthetic VAHAN import), custodianship assignments, compliance monitoring, inspections (serious defects restrict vehicles), breakdown reporting with automatic responsibility fallback, maintenance records, integer-paise fuel/vehicle expenses, and traffic challan reconciliation (`backend/app/modules/fleet.py`).
- **Optional Garage Extension (`/garage`)**: Capability-gated `garage` extension (`status="available"`), `WorkOrder` lifecycle separating repair completion from post-repair safety inspection/release, `InventoryPart` & atomic `InventoryMovement` tracking, and `409` guard preventing disabling while active work orders exist (`backend/app/modules/garage.py`).
- **Scheduling Preparation Contracts**: `ResourceDomainEvent` outbox and `GET /schools/{school_id}/scheduling/resources` normalized availability & compatibility API (`backend/app/modules/scheduling_prep.py`).
- **Fleet Route Optimization Foundation (`/route-preview`)**: Geographic location coordinates on schools/vehicles/instructors/learners, OSRM Table/Route provider + deterministic geographic-circuity fallback (`is_approximate=True`), PostgreSQL `travel_matrix_cache`, OR-Tools GLS + Greedy Insertion + Naive Baseline solvers, hard-constraint validator, deterministic benchmarking, and non-blocking candidate preview API (`backend/app/integrations/routing.py`, `backend/app/optimization/`, `backend/app/modules/routing.py`).
- **Document Processing & Human Review**: Poppler `pdftotext` + optional PyMuPDF embedded PDF text extraction, local `OcrProvider` fallback (`tesseract` CLI when installed), deterministic field extraction (`rc`, `driving_licence`, `learner_licence`, `insurance`, `puc`, `echallan`), processing job tracking, and side-by-side human review UI (`/documents`) with provenance (`backend/app/integrations/doc_processor.py`).
- **Government Transport Integration Layer (Mock MoRTH)**: Unified synthetic `services/mock-morth/` FastAPI service (VAHAN, SARATHI, eChallan, dev-only simulation controls), normalized `TransportProvider` (`MockTransportProvider`) in `backend/app/integrations/morth.py`, idempotent `TransportRecord` reconciliation (`backend/app/modules/transport.py`), and `/transport` staging UI with official portal handoff links.
- **Authenticated Application Shell, Command Palette & Workspaces**: Responsive desktop/mobile shell, portfolio-aligned `Ctrl+K` command palette, global search, personalised widgets, notification & Action Centre, and extension/capability registry.

## Planned (Not Yet Implemented)

- Scheduling & Emergency Rescheduling (Phase 6)
- Finance & Razorpay Integration (Phase 7)
- Learning & Licence Lifecycle (Phase 8)
- Remaining Optional Business Extensions (`simulator`, `referrals_advanced`, `multi_branch`, `accounting_advanced`, `payroll`, `pickup_routing`, `analytics_advanced`, `whatsapp`) — registered as `planned` and cannot be enabled.

## Mock External Services & Credential-Gated Features

- **Mock MoRTH Service (`services/mock-morth/`)**: Independent FastAPI service simulating VAHAN, SARATHI, and eChallan endpoints with synthetic fixtures and dev-only simulation controls. Does not connect to live government APIs.
- **Official NAPIX Integration**: Prepared behind `TransportProvider` boundary; requires government authorization and credentials.
- **Local OCR (`tesseract`)**: Optional host binary (`tesseract-ocr`); if absent, embedded PDF text extraction (`pdftotext`) and manual document review continue working without blocking uploads.
- **Transactional Email (`backend/app/integrations/email.py`)**: Local development uses `EMAIL_PROVIDER=development` (`.outbox/` JSON files); production uses `EMAIL_PROVIDER=resend` requiring `RESEND_API_KEY` and verified `EMAIL_FROM`.
