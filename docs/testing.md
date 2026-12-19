# Testing & Verification Guide

## Backend Tests (`backend/`)

Requires a dedicated local PostgreSQL database whose name ends with `_test`:

```sh
cd backend
TEST_DATABASE_URL='postgresql+psycopg://driving_school_test:YOUR_TEST_PASSWORD@localhost:5432/driving_school_test' uv run pytest -q
```

### Coverage
- `backend/tests/test_foundation.py`: Authentication, registration, invitations, verification, password reset, CSRF/origin checks, school isolation, role grants, composite constraints, and Phase 1 preferences.
- `backend/tests/test_phase2.py`: Global and school-scoped workspace preferences, invalid action/widget ID rejection, cross-school preference isolation, preference reset, global search scoping (owner vs parent vs instructor), extension registry/dependency/config validation (via isolated test-only fixture), notification authorization, and action-item empty state.
- `backend/tests/test_phase3.py`: Paged user directory, extended learner/instructor profiles, CRM enquiry lifecycle & duplicate detection, overdue follow-ups & Action Centre items, trial requests, referral attribution & conversion rate, course price snapshot preservation, transactional enquiry conversion, electronic agreement acknowledgement, private document upload/review, and guardian document-access permissions.
- `backend/tests/test_phase3_1.py`: Multi-role filtering, deterministic sorting, school-wide group counts, bulk membership status & role operations (owner/self/last-admin/cross-school protection), paged invitations, bulk resend/revoke with cooldown enforcement, and `users_view_prefs` persistence.
- `backend/tests/test_phase4.py`: `MockTransportProvider` VAHAN/SARATHI/eChallan lookups, idempotent reconciliation, fault handling, cross-school isolation, real Poppler `pdftotext` extraction, OCR fallback fixture, and human field-level review.
- `backend/tests/test_phase5.py`, `test_phase5_1.py`, `test_phase6.py`, `test_phase7.py`, `test_phase8.py`: Courses, fleet, garage extension, route optimization, concurrent scheduling & recovery, Razorpay & cash custody, competencies, mock tests, readiness, and licence lifecycle.
- `backend/tests/test_phase9.py`: Analytics overview, capacity planning, optimization comparison, scoped CSV export, `/health` & `/system/status`, and document extraction review syncing `LicenceJourney`.
- `backend/tests/test_scalability.py`: SQL-level pagination contract (`page`, `page_size` clamped to 100, `total_pages`, `has_next`, `has_previous`), out-of-first-page search, full-dataset sorting, multi-filters, stable tiebreaker ordering, cross-school isolation, and role restrictions across `/paged` endpoints.
- `backend/tests/test_interest_forms.py`: Expression of Interest form lifecycle (create, unsafe HTML rejection, publish, unpublish), unauthenticated public GET/POST, inactive course filtering, idempotency, duplicate detection without public leakage, honeypot spam protection, referral attribution, staff notifications, and acknowledgement emails.
- `backend/tests/test_reports_bi.py`: PostgreSQL-aggregated BI reporting endpoints (`overview`, `admissions`, `finance`, `scheduling`, `instructors`, `fleet`, `learning`, `routing`, `export`), cohort conversion math, synthetic test exclusion from official pass rates, role denial, and metadata-rich CSV export.

## Alembic Migration Verification

```sh
cd backend
uv run alembic upgrade head
uv run alembic check
# Optional disposable rollback verification:
uv run alembic downgrade -1
uv run alembic upgrade head
```

## Mock MoRTH Service Tests (`services/mock-morth/`)

```sh
cd services/mock-morth
uv run pytest -q
```

## Frontend Checks (`frontend/`)

```sh
cd frontend
npm run lint
npm run typecheck
npm run build
```
