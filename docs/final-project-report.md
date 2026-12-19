# Final Project Report — FirstGear Driving School ERP

## 1. Executive Summary
FirstGear is a multi-tenant driving school ERP built as a native modular monolith using **Next.js (App Router, TypeScript, Tailwind CSS)**, **FastAPI (Python 3.13, SQLAlchemy 2, Alembic)**, and **PostgreSQL 18**, alongside an independent **Mock MoRTH** FastAPI service.

## 2. Implemented Capabilities (Phases 0–9)
- **Authentication & Multi-Tenancy**: Argon2id hashing, HTTP-only JWT cookies, CSRF/Origin checks, `session.version` revocation, school memberships, multi-role grants, guardian links, and `/users` bulk management.
- **CRM, Enrollments & Documents**: Enquiries, follow-ups, trials, referrals, configurable courses with immutable pricing snapshots, electronic consent, local PDF/OCR extraction (`pdftotext` + optional `tesseract`), human review, and `LicenceJourney` sync.
- **Fleet, Garage & Route Optimization**: Vehicles, compliance tracking, breakdowns, maintenance/fuel expenses, optional `garage` extension with post-repair inspection gates, OSRM + geographic fallback routing, and OR-Tools GLS / Greedy solvers.
- **Scheduling, Recovery & Worker**: `btree_gist` non-overlapping bookings, entitlement reserve/consume/restore, breakdown/absence recovery, and native `app.worker` reminders.
- **Finance & Compensation**: Concurrency-safe invoicing, Razorpay Test Mode + webhooks, cash custody & office handover, double-entry journal, and instructor earnings.
- **Learning, Testing & Licence Lifecycle**: Versioned competencies/curricula, ordinal lesson assessments (with parent privacy filtering), deterministic recommendations, anti-leakage mock tests, readiness evaluation, CMVR-informed LL/DL lifecycle, RTO test-day vehicle allocation, internal certificates, and learner feedback.
- **Business Intelligence & Stabilization (Phase 9)**: `/reports` BI workspace, capacity & bottleneck analysis, scoped CSV exports, structured JSON request logging, `/health` & `/system/status`, backup/restore scripts, systemd/nginx deployment configs, and `app.demo_seed`.

## 3. Integration Boundaries & Known Limitations
- **Government APIs**: `services/mock-morth` is strictly synthetic; live Parivahan/NAPIX integration requires government authorization.
- **Payments**: Razorpay is configured for **Test Mode** only.
- **Email & OCR**: Local dev writes to `.outbox/` unless `EMAIL_PROVIDER=resend` is configured; scanned-image OCR requires `tesseract` installed on the host.
- **Rate Limiting**: In-process 40 writes/min limit per IP; multi-worker deployments should enforce shared rate limiting in nginx.
