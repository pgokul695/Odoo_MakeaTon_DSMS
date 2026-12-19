# FirstGear — Intelligent Driving School Management System

FirstGear is a modular, multi-tenant driving school management platform that integrates admissions, learner management, intelligent lesson scheduling, fleet operations, financial management, competency tracking and business analytics into a unified operational workspace.

The platform is designed for both independent driving schools and growing multi-branch organizations, with optional extensions that allow businesses to adopt additional functionality as needed.

---

## Demo Access

- **Live Deployment**: [https://firstgear.gokulp.online](https://firstgear.gokulp.online)

FirstGear provides two isolated demonstration organizations with synthetic operational data:

- **FirstGear Driving School** — standard driving school operations (core admissions, scheduling, fleet, finance, learning and BI).
- **FirstGear Driving Academy** — multi-branch operations with all implemented extensions enabled.

> **Credential Notice**: The passwords listed below (`Gear-demo-2026!` and `Gear-ext-2026!`) are the **default local development passwords** created by the repository seed scripts. The live public deployment at `https://firstgear.gokulp.online` uses separately rotated demonstration passwords provided for evaluation; do not commit or publish deployment secrets.

### Standard Demonstration Accounts (`FirstGear Driving School`)

Start with the **Owner** account (`firstgear.owner@example.com`) for full evaluation access across all standard modules. A separate **Hilltop Driving School** (`hilltop`) tenant is also seeded for tenant isolation testing.

| Role | Email |
| --- | --- |
| **Owner** *(Recommended)* | [firstgear.owner@example.com](mailto:firstgear.owner@example.com) |
| Administrator | [firstgear.admin@example.com](mailto:firstgear.admin@example.com) |
| Office Staff | [firstgear.office@example.com](mailto:firstgear.office@example.com) |
| Instructor | [firstgear.isha@example.com](mailto:firstgear.isha@example.com) |
| Instructor | [firstgear.rahul@example.com](mailto:firstgear.rahul@example.com) |
| Learner | [firstgear.arya@example.com](mailto:firstgear.arya@example.com) |
| Learner | [firstgear.dev@example.com](mailto:firstgear.dev@example.com) |
| Parent | [firstgear.maya@example.com](mailto:firstgear.maya@example.com) |
| Parent | [firstgear.sam@example.com](mailto:firstgear.sam@example.com) |

- **Default local development password**: `Gear-demo-2026!`

### Extension Demonstration Accounts (`FirstGear Driving Academy`)

Start with the **Owner** account (`extensions.owner@example.com`) to evaluate multi-branch and extended operations. This organization demonstrates:

- Kakkanad, Edappally and Aluva branches
- Simulator management
- Garage and workshop management
- Staff management and payroll
- Advanced accounting
- Multi-branch operations
- Six months of interconnected historical records

| Role | Email |
| --- | --- |
| **Owner** *(Recommended)* | [extensions.owner@example.com](mailto:extensions.owner@example.com) |
| Administrator | [extensions.admin@example.com](mailto:extensions.admin@example.com) |
| Branch Manager | [extensions.manager@example.com](mailto:extensions.manager@example.com) |
| Office Staff | [extensions.office@example.com](mailto:extensions.office@example.com) |
| Instructor | [extensions.instructor@example.com](mailto:extensions.instructor@example.com) |
| Mechanic | [extensions.mechanic@example.com](mailto:extensions.mechanic@example.com) |
| Learner | [extensions.learner@example.com](mailto:extensions.learner@example.com) |
| Parent | [extensions.parent@example.com](mailto:extensions.parent@example.com) |

- **Default local development password**: `Gear-ext-2026!`

---

## 1. Project Overview

FirstGear provides end-to-end operational management for driving schools through role-specific workspaces for school owners, administrators, office staff, instructors, mechanics, learners and parents. Every workflow is backed by server-enforced PostgreSQL tenant isolation, append-only audit trails, transactional state transitions and concurrency-safe resource allocation.

---

## 2. Problem Statement

Driving schools commonly rely on fragmented spreadsheets, paper registers and disconnected payment or calendar tools. This leads to:

- Double-booked instructors, vehicles or learners across manual calendars.
- High deadhead (empty) vehicle travel between pick-up locations and inefficient instructor utilization.
- Unreconciled cash collections, partial fee payments and untracked instructor earnings.
- Expired vehicle compliance documents (insurance, PUC, fitness) or missed post-repair safety checks.
- Disconnected admissions enquiries, duplicate learner records and opaque licence progression.

FirstGear unifies these operational lifecycles in a single modular monolith with strict resource compatibility, route-aware scheduling, auditable financial ledgers and structured learning readiness tracking.

---

## 3. Key Capabilities

### Admissions and CRM
- Self-service driving school registration (`/register-school`) with email verification, transactional tenant/primary-branch initialization, and an interactive setup checklist (`/onboarding`).
- Public expression-of-interest forms (`/interest/[schoolSlug]/[formSlug]`) with QR code sharing and anonymous submission.
- Enquiry management (`/enquiries`, `/enquiries/[id]`) across lifecycle stages (`NEW` through `CONVERTED` / `CLOSED`).
- Follow-up scheduling and overdue tracking.
- Trial lesson request intake and scheduling.
- Cross-channel normalized phone/email duplicate prevention.
- Referral code attribution (`/referrals`, `/r/[code]`) with conversion tracking.
- Transactional enquiry-to-enrollment conversion.

### Learner Management
- Canonical learner profiles (`/learners`, `/learners/[id]`) with configurable instructor gender preferences for eligible women learners.
- Explicit, revocable parent and guardian links (`Guardian`) with granular permissions.
- Course enrollment (`/enrollments`, `/enrollments/new`, `/enrollments/[id]`) with immutable `course_snapshot` pricing and terms.
- Electronic enrollment agreement acknowledgement and administrative approval workflow.
- Lesson entitlement ledger (`EnrollmentEntitlement` & `EntitlementAdjustment`).
- Private local document upload, OCR/PDF text extraction and human review (`/documents`, `/documents/[id]`).
- Role-tailored learner and parent workspaces.

### Intelligent Scheduling
- Instructor recurring weekly shifts, qualifications, service areas and leave/exception approvals (`/availability`).
- Vehicle availability and breakdown/defect restrictions.
- PostgreSQL `btree_gist` exclusion constraints preventing double-booking of learners, instructors and vehicles.
- Vehicle category and transmission compatibility enforcement (`backend/app/core/vehicle_compatibility.py`).
- Learner instructor preferences integrated into booking and optimization.
- Automatic breakdown and instructor-absence disruption recovery (`backend/app/modules/recovery.py`).
- Rolling-horizon schedule optimization and candidate route preview (`/schedule`, `/route-preview`).

### Fleet Management
- Vehicle inventory (`/fleet`, `/fleet/[id]`) via manual entry or synthetic VAHAN import.
- Vehicle category (`car`, `two_wheeler`, `heavy_vehicle`) and transmission (`manual`, `automatic`) compatibility.
- Registration, insurance, PUC and fitness compliance tracking.
- Vehicle inspections with automatic restriction on serious defects.
- Breakdown and incident reporting with responsibility fallback.
- Vehicle custodianship assignments and integer-paise operating cost records.

### Finance and Payments
- Configurable tax and billing settings (`/finance`, `/finance/invoices/[id]`).
- Concurrency-safe invoice and receipt numbering (`Invoice`, `Payment`).
- Razorpay Checkout integration (order creation, HMAC signature verification and webhooks).
- Partial, full and mixed online/offline payments against the same invoice.
- Manual cash, UPI and external bank transfer recording.
- Cash custody and office handover reconciliation (`CashHandover`).
- Instructor earnings calculation and compensation statements.

### Learning and Licence Management
- School-configurable competencies and versioned curriculum templates (`/learning`).
- Lesson-linked practical assessments (`LessonAssessment`) and deterministic recommendations.
- Theory question bank (`QuestionVersion`) with server-scored practice and mock tests (`TestAttempt`).
- Practical mock tests and explainable test readiness evaluation (`ReadinessAssessment`).
- Learner licence (LL) eligibility/expiry tracking, RTO appointment tracking and driving test vehicle allocation (`/licences`).
- Failed driving test recovery and internal HTML training certificate generation.

### Reports and Business Intelligence
- Interactive Apache ECharts analytics across `/reports` and sub-routes (`/reports/admissions`, `/reports/finance`, `/reports/scheduling`, `/reports/instructors`, `/reports/fleet`, `/reports/learning`, `/reports/routing`).
- Revenue, collections, receivables, operating expenses, enquiry conversion, instructor/fleet utilization, training capacity, demand heatmaps and learner performance.
- School-scoped CSV data exports.

### Platform Functionality
- School-scoped cookie JWT authentication and RBAC authorization.
- Role-specific personalized dashboards (`/dashboard`) and widget preferences.
- Command palette (`Ctrl+K` / `Cmd+K`) and PostgreSQL-backed global search.
- Responsive desktop sidebar and mobile bottom navigation.
- Server-side paginated, searchable and sortable data tables (`DataTable`).
- Transactional email (`Resend` or local `.outbox`) and in-app Action Centre notifications (`/notifications`).

---

## 4. Modular Architecture

FirstGear is structured as a FastAPI + Next.js modular monolith backed by PostgreSQL, paired with an independent synthetic MoRTH service (`services/mock-morth`). Core capabilities (including scheduling, route optimization and business intelligence) are available to all schools, while optional business modules are gated by school-level extension enablement (`backend/app/core/extensions.py`) and capability checks (`backend/app/core/capabilities.py`).

### System Architecture

```mermaid
flowchart LR
  UI["Next.js App Router\n(TypeScript + Tailwind + ECharts)"] -->|"HTTP-only Cookie JWT\n+ Origin + X-CSRF: 1"| API["FastAPI Modular Monolith\n(/api/v1)"]
  API --> Auth["Auth, RBAC & Tenant Guard\n(Argon2id, PyJWT, Audit)"]
  API --> Core["Core Modules\n(CRM, Enrollments, Scheduling,\nFleet, Finance, Learning, BI)"]
  API --> Ext["Optional Extensions\n(Garage, Simulators, Payroll,\nAccounting, Multi-Branch)"]
  Core --> DB[("PostgreSQL\n(SQLAlchemy 2 + btree_gist)")]
  Ext --> DB
  Worker["Background Worker\n(backend/app/worker.py)"] --> DB
  API --> Int["Integrations\n(Razorpay, Resend, OSRM,\nOCR, Mock MoRTH)"]
  Int --> MoRTH["Mock MoRTH Service\n(FastAPI Port 8001)"]
```

### Business Lifecycle

```mermaid
flowchart LR
  EOI["Expression of Interest\n(/interest/...)"] -->|"Referral / Source"| ENQ["Enquiry & Follow-ups\n(Duplicate Check)"]
  ENQ --> ENR["Enrollment\n(Course Snapshot + Entitlements)"]
  ENR --> AGR["Agreement & Approval\n(Electronic / In-Person)"]
  AGR --> FIN["Invoice & Payments\n(Razorpay / Cash / Partial)"]
  FIN --> SCH["Intelligent Scheduling\n(Shifts + Fleet + Route Opt)"]
  SCH --> LRN["Training & Assessments\n(Competency + Mock Tests)"]
  LRN --> LIC["Licence Progression\n(LL -> RTO Test -> DL)"]
```

### Optional Extensions

| Extension | Purpose | Availability |
| --- | --- | --- |
| Garage & Workshop Management (`garage`) | Work orders, diagnostics, spare-parts inventory and post-repair safety release | `main` (optional per school) |
| Simulator Management (`simulator`) | Simulator bay inventory, non-conflicting session booking and competency scoring | `main` (optional per school) |
| Staff Management & Payroll (`payroll`) | Fixed/hourly/per-lesson/hybrid compensation, attendance, Draft→Review→Approved→Paid runs, payslips and CSV export | `main` (optional per school) |
| Advanced Accounting (`accounting_advanced`) | Double-entry Chart of Accounts, Journal Entries, reversals, GL, Trial Balance, P&L, Balance Sheet, Ageing and Reconciliation | `main` (optional per school) |
| Multi-Branch Operations (`multi_branch`) | Branch CRUD, branch-scoped `BranchMembership`, header branch filter, vehicle/learner transfers and comparative analytics | `main` (optional per school) |

> **Note:** Scheduling, route optimization and business intelligence reports are **core capabilities**, not optional extensions. `referrals_advanced` remains `planned` (`visible=False`) and cannot be enabled. Telegram, WhatsApp and Twilio are not implemented; email (Resend / local `.outbox`) and in-app notifications are used instead.

---

## 5. Intelligent Scheduling and Optimization

FirstGear separates **operational lesson booking** (`backend/app/modules/scheduling.py`) from **fleet-wide route optimization** (`backend/app/optimization/solvers.py`):

- **Hard Constraints (`backend/app/optimization/validator.py`, `scheduling.py`)**:
  - Zero time overlap for any learner, instructor or vehicle (enforced in PostgreSQL via `btree_gist` exclusion constraints on half-open `[start_at, end_at)` intervals).
  - Active instructor shift coverage and approved leave/unavailability exclusions.
  - Vehicle category and transmission compatibility (`vehicle_compatibility.py`) and active restriction checks.
  - Strict `woman_only` instructor preference enforcement for eligible women learners.
  - Travel-time feasibility between consecutive pick-up/drop-off locations.
- **Soft Constraints & Fairness (`_compute_objective`, `_fair_request_sort_key`)**:
  - Hierarchical objective prioritizing: (1) hard constraint satisfaction, (2) locked/confirmed bookings, (3) served request coverage, (4) fair learner priority (waiting duration, prior disruptions, unfulfilled attempts, request creation time), (5) soft instructor preferences (`prefer_woman`) and continuity, (6) deadhead travel distance/time and idle time, and (7) resource workload balance.
- **Implemented Solvers (`solve_fleet_routes`)**:
  - `NaiveBaselineSolver` (`naive`): Simple chronological baseline for benchmarking.
  - `GreedyInsertionSolver` (`greedy`): Fair-sorted feasible insertion minimizing incremental objective cost.
  - `OrToolsVrpSolver` (`ortools_gls`): Google OR-Tools Vehicle Routing Problem with Guided Local Search (`GUIDED_LOCAL_SEARCH`).
  - `HybridSolver` (`hybrid`, default): Runs both `GreedyInsertionSolver` and `OrToolsVrpSolver` within the configured time budget and selects the candidate with the lower unified objective score.

### Scheduling Flow

```mermaid
flowchart LR
  Req["Booking / Optimization Request"] --> Val["Constraint & Compatibility Check"]
  Val --> Elig["Eligible Instructors, Shifts & Vehicles"]
  Elig --> Cand["Candidate Slot & Travel Matrix"]
  Cand --> Opt["Hybrid Solver\n(Greedy + OR-Tools GLS)"]
  Opt --> Ver["Independent Solution Validator\n+ DB Exclusion Lock"]
  Ver --> Conf["Confirmed Booking / Proposal"]
```

### Verified Route Optimization Benchmarks

Executed deterministically (`seed=42`, `GeographicFallbackRoutingProvider`, `backend/app/optimization/benchmarks.py`):

| Scenario | Fleet / Req | Solver | Served | Violations | Deadhead km | Idle min | Solver ms | Matrix ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Single vehicle | 1 / 5 | `naive` | 4/5 | 0 | 41.40 | 511 | 0.83 | 1.02 |
| Single vehicle | 1 / 5 | `greedy` | 5/5 | 0 | 42.13 | 415 | 2.74 | 0.67 |
| Single vehicle | 1 / 5 | `ortools_gls` | 5/5 | 0 | 42.13 | 415 | 1.35 | 0.14 |
| Small fleet | 3 / 14 | `naive` | 6/14 | 0 | 40.94 | 680 | 1.46 | 10.62 |
| Small fleet | 3 / 14 | `greedy` | 11/14 | 0 | 62.12 | 1127 | 6.16 | 6.61 |
| Small fleet | 3 / 14 | `ortools_gls` | 11/14 | 0 | 62.12 | 1127 | 11.06 | 2.37 |
| Medium fleet | 6 / 28 | `naive` | 19/28 | 0 | 119.46 | 2914 | 6.87 | 38.82 |
| Medium fleet | 6 / 28 | `greedy` | 21/28 | 0 | 57.15 | 2384 | 30.72 | 41.67 |
| Medium fleet | 6 / 28 | `ortools_gls` | 21/28 | 0 | 44.15 | 2968 | 803.79 | 42.32 |
| FirstGear fleet | 18 / 72 | `naive` | 43/72 | 0 | 312.45 | 3550 | 22.50 | 277.89 |
| FirstGear fleet | 18 / 72 | `greedy` | 72/72 | 0 | 155.57 | 6884 | 200.39 | 219.58 |
| FirstGear fleet | 18 / 72 | `ortools_gls` | 72/72 | 0 | 155.57 | 6884 | 202.73 | 268.42 |
| Larger fleet | 50 / 150 | `naive` | 131/150 | 0 | 880.96 | 18744 | 128.84 | 1241.98 |
| Larger fleet | 50 / 150 | `greedy` | 150/150 | 0 | 238.54 | 13346 | 1214.07 | 1203.13 |
| Larger fleet | 50 / 150 | `ortools_gls` | 150/150 | 0 | 238.54 | 13346 | 1760.37 | 1211.69 |

See [optimization-benchmarks.md](docs/optimization-benchmarks.md) and [route-optimization.md](docs/route-optimization.md) for full details. Re-run with:

```sh
cd backend && uv run python -m app.optimization.benchmarks
```

---

## 6. Technology Stack

| Layer | Technologies & Verified Versions |
| --- | --- |
| Frontend | Next.js (`^16`), React (`^19`), TypeScript (`^5`), Tailwind CSS (`^4`), Lucide (`^1.94.0`), Apache ECharts (`^6.1.0`), `libphonenumber-js` (`^1.13.19`), `qrcode` (`^1.5.4`) |
| Backend API | Python (`>=3.12`), FastAPI (`>=0.115,<1`), Uvicorn (`>=0.34,<1`), Pydantic Settings (`>=2,<3`), SQLAlchemy (`>=2.0,<2.1`), Alembic (`>=1.14,<2`), `psycopg[binary]` (`>=3.2,<4`) |
| Security & Validation | `argon2-cffi` (`>=23`), `pyjwt` (`>=2.10,<3`), `phonenumbers` (`>=8.13,<10`), `email-validator` (`>=2`) |
| Optimization & Email | Google OR-Tools (`>=9.11,<10`), Resend (`>=2,<4`), Jinja2 (`>=3.1`) |
| Database | Native PostgreSQL (tested with PostgreSQL 18) with `btree_gist` exclusion constraints |
| Mock Transport Service | Independent FastAPI service (`services/mock-morth`, Python `>=3.12`, FastAPI `>=0.115,<1`) |

---

## 7. External Integrations

| Integration | Mode & Behavior |
| --- | --- |
| **Razorpay** | Configured in `razorpay_mode=test` via `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET` and `RAZORPAY_WEBHOOK_SECRET` (`backend/app/integrations/payments.py`). Supports order creation, HMAC-SHA256 signature verification and webhook reconciliation. |
| **Resend** | Transactional email delivery (`EMAIL_PROVIDER=resend` with `RESEND_API_KEY` and verified `EMAIL_FROM`). Local development defaults to `EMAIL_PROVIDER=development`, writing JSON messages to `backend/.outbox/`. |
| **OSRM** | Road-network travel-time and distance matrices via `OSRM_BASE_URL`, cached in PostgreSQL `travel_matrix_cache`. Falls back deterministically to geographic circuity (`is_approximate=True`) when `OSRM_BASE_URL` is unset. |
| **Mock MoRTH Service** | Independent synthetic FastAPI service (`services/mock-morth/`, port `8001`) simulating VAHAN, SARATHI and eChallan endpoints. Does **not** connect to live government databases or official RTO/NAPIX APIs. |
| **Document OCR** | Embedded PDF extraction via Poppler `pdftotext` (plus optional PyMuPDF), with optional local `tesseract` CLI fallback (`backend/app/integrations/doc_processor.py`). |

---

## 8. Screenshots

| Dashboard | Scheduling Calendar |
| --- | --- |
| ![Dashboard](docs/screenshots/dashboard.png) | ![Schedule](docs/screenshots/schedule.png) |

| Finance & Payments | Reports & Analytics |
| --- | --- |
| ![Finance](docs/screenshots/finance.png) | ![Reports](docs/screenshots/reports.png) |

| Multi-Branch Operations | Staff Payroll |
| --- | --- |
| ![Branches](docs/screenshots/branches.png) | ![Payroll](docs/screenshots/payroll.png) |

| Advanced Accounting | Simulator Management |
| --- | --- |
| ![Accounting](docs/screenshots/accounting.png) | ![Simulators](docs/screenshots/simulators.png) |

Mobile responsive dashboard (`390x844`):

![Mobile Dashboard](docs/screenshots/mobile-dashboard.png)

---

## 9. Repository Structure

```text
.
├── backend/
│   ├── alembic/                  # Database migrations
│   ├── app/
│   │   ├── core/                 # Config, permissions, security, extensions, compatibility
│   │   ├── db/                   # SQLAlchemy models and session management
│   │   ├── integrations/         # Razorpay, Resend, OSRM, Mock MoRTH, OCR
│   │   ├── modules/              # Versioned FastAPI routers & business services
│   │   ├── optimization/         # Route solvers (Naive, Greedy, OR-Tools GLS, Hybrid) & validator
│   │   ├── scripts/              # Developer CLI scripts (e.g. seed_extensions_demo.py)
│   │   ├── main.py               # FastAPI entrypoint, middleware & health probes
│   │   ├── seed.py               # Standard development school seeder
│   │   └── worker.py             # Native background worker (recovery & 24h reminders)
│   └── tests/                    # PostgreSQL-backed pytest suite
├── frontend/
│   └── src/
│       ├── app/(protected)/      # Authenticated workspaces (dashboard, schedule, finance, etc.)
│       ├── app/interest/         # Public Expression of Interest forms
│       ├── components/           # Shared UI primitives, shell, command palette, EChart wrapper
│       └── lib/                  # API client, navigation/widget registry, theme helpers
├── services/
│   └── mock-morth/               # Independent synthetic VAHAN / SARATHI / eChallan FastAPI service
├── deploy/                       # Reference systemd and nginx templates
├── docs/                         # Architecture, benchmarks, security, guides & screenshots
└── scripts/                      # Native dev launcher, backup/restore and smoke scripts
```

---

## 10. Installation and Local Development

Use Linux, Python 3.12+ (tested with 3.13), `uv`, Node 24 LTS with `npm`, OpenSSL and native PostgreSQL (tested with 18).

### PostgreSQL Setup

On Ubuntu / Debian:

```sh
sudo apt update
sudo apt install postgresql postgresql-client
sudo systemctl enable --now postgresql
```

On Fedora:

```sh
sudo dnf install postgresql-server postgresql
sudo postgresql-setup --initdb
sudo systemctl enable --now postgresql
```

Create unprivileged development and test roles and databases:

```sh
sudo -u postgres createuser --pwprompt driving_school
sudo -u postgres createuser --pwprompt driving_school_test
sudo -u postgres createdb -O driving_school driving_school
sudo -u postgres createdb -O driving_school_test driving_school_test
sudo -u postgres psql -c 'REVOKE CONNECT ON DATABASE driving_school FROM PUBLIC'
sudo -u postgres psql -c 'REVOKE CONNECT ON DATABASE driving_school_test FROM PUBLIC'
sudo -u postgres psql -c 'GRANT CONNECT ON DATABASE driving_school TO driving_school'
sudo -u postgres psql -c 'GRANT CONNECT ON DATABASE driving_school_test TO driving_school_test'
```

### Configure and Migrate

```sh
cd backend
uv sync --locked
cp .env.example .env
chmod 600 .env
sed -i "s/^JWT_SECRET_KEY=.*/JWT_SECRET_KEY=$(openssl rand -hex 32)/" .env
# Edit DATABASE_URL in backend/.env with your local role password
uv run alembic upgrade head
uv run alembic check
uv run python -m app.seed

cd ../services/mock-morth
uv sync --locked
cp .env.example .env

cd ../../frontend
npm ci
cp .env.example .env.local
```

### Start Services

Run all core services from the repository root with `python3 scripts/dev.py`, or start each process in its own terminal:

```sh
cd backend && uv run uvicorn app.main:app --reload --port 8000
cd frontend && npm run dev
cd services/mock-morth && uv run uvicorn app.main:app --reload --port 8001
# Optional background worker for disruption recovery and 24h reminders:
cd backend && uv run python -m app.worker
```

Endpoints:
- Web app: `http://localhost:3000`
- Backend OpenAPI docs: `http://localhost:8000/docs`
- Mock MoRTH docs: `http://localhost:8001/docs`

---

## 11. Environment Configuration

| Variable | Required | Default / Example | Purpose |
| --- | --- | --- | --- |
| `DATABASE_URL` | Yes | `postgresql+psycopg://...` | PostgreSQL connection string (`backend/.env`) |
| `JWT_SECRET_KEY` | Yes | 64-char hex (`openssl rand -hex 32`) | JWT session signing key |
| `APP_ENV` | Yes | `development` | `development`, `test`, `staging`, or `production` |
| `ALLOW_PUBLIC_SCHOOL_REGISTRATION` | No | `true` | Enable or disable public `/register-school` onboarding |
| `FRONTEND_URL` | Yes | `http://localhost:3000` | Trusted browser origin (no trailing slash) |
| `TRUSTED_ORIGINS_CSV` | No | `""` | Additional comma-separated trusted origins |
| `EMAIL_PROVIDER` | Yes | `development` | `development` (`.outbox/`), `test`, or `resend` |
| `RESEND_API_KEY` | If `resend` | `""` | Resend API key |
| `EMAIL_FROM` | If `resend` | `""` | Verified sender address |
| `MORTH_API_BASE_URL` | Yes | `http://localhost:8001` | Mock MoRTH service base URL |
| `OSRM_BASE_URL` | No | `""` | Self-hosted OSRM URL (falls back to geographic circuity if unset) |
| `PAYMENT_PROVIDER` | No | `razorpay` | `razorpay` or `test` |
| `RAZORPAY_MODE` | No | `test` | `test` or `live` |
| `RAZORPAY_KEY_ID` | If Razorpay | `""` | Razorpay key ID |
| `RAZORPAY_KEY_SECRET` | If Razorpay | `""` | Razorpay key secret |
| `RAZORPAY_WEBHOOK_SECRET` | No | `""` | Razorpay webhook HMAC secret |
| `NEXT_PUBLIC_API_URL` | Yes (FE) | `http://localhost:8000/api/v1` | Public API base URL (`frontend/.env.local`) |
| `NEXT_PUBLIC_APP_DEBUG_UI` | No (FE) | `false` | Enables developer diagnostics UI when `true` |

---

## 12. Demo Provisioning

All demonstration seeders are restricted to non-production environments and populate synthetic data only.

### Standard Demonstration School (`FirstGear Driving School`)

```sh
cd backend && uv run python -m app.seed
```

- Seeds `firstgear` (open registration enabled) and `hilltop` (tenant isolation verification) with the default local development password `Gear-demo-2026!`. See [docs/demo-guide.md](docs/demo-guide.md).

### Multi-Branch Extension Demonstration School (`FirstGear Driving Academy`)

```sh
cd backend && uv run python -m app.scripts.seed_extensions_demo
```

- Seeds `Kakkanad — Main Branch`, `Edappally Branch` and `Aluva Branch`, 8 role accounts, 6 months of historical records and reconciled accounting entries (configurable password via `EXTENSIONS_DEMO_PASSWORD`; default local development password `Gear-ext-2026!`). See [docs/extensions-demo-guide.md](docs/extensions-demo-guide.md).
- **Destructive reset (demonstration tenant only)**: Pass `--reset` only when you intentionally want to wipe and re-create `FirstGear Driving Academy` records (`uv run python -m app.scripts.seed_extensions_demo --reset`). It is scoped to the `FirstGear Driving Academy` tenant and should not be used as the default provisioning command.

For production deployment instructions, see [docs/deployment.md](docs/deployment.md).

---

## 13. Testing and Benchmarks

```sh
# Backend PostgreSQL-backed suite
cd backend
TEST_DATABASE_URL='postgresql+psycopg://driving_school_test:YOUR_TEST_PASSWORD@localhost:5432/driving_school_test' uv run pytest -q

# Mock MoRTH service tests
cd ../services/mock-morth
uv run pytest -q

# Frontend lint, typecheck and production build
cd ../../frontend
npm run lint && npm run typecheck && npm run build
```

See [testing.md](docs/testing.md) and [performance-results.md](docs/performance-results.md) for detailed test and benchmark records.

---

## 14. Security and Data Integrity

- **Password hashing**: Argon2id (`argon2-cffi`).
- **Session management**: HTTP-only `SameSite=Lax` JWT cookies with `session.version` revocation on password change or account deactivation.
- **CSRF & Origin checks**: All state-changing requests enforce trusted `Origin` and `X-CSRF: 1` header validation (public interest forms allow anonymous submission from trusted origins).
- **Tenant & branch isolation**: Every operational query filters by `school_id`; composite foreign keys prevent cross-school references; `BranchMembership` restricts branch-scoped staff to assigned branches.
- **Scheduling conflict prevention**: PostgreSQL `btree_gist` exclusion constraints + advisory locking prevent concurrent double-booking.
- **Financial & payment integrity**: Integer-paise monetary arithmetic, server-calculated invoice balances, HMAC-SHA256 Razorpay signature verification, and balanced double-entry journal postings with immutable posted entries and explicit reversals.
- **Audit trail**: Append-only `audit_log` records security, membership, financial, scheduling and administrative mutations with request ID and actor metadata.

---

## 15. Documentation

- [Architecture](docs/architecture.md) · [Database Schema](docs/database.md) · [Frontend Architecture](docs/frontend-architecture.md) · [Design System](docs/design-system.md)
- [Authentication](docs/authentication.md) · [Security Review](docs/security-review.md) · [Extension Architecture](docs/extension-architecture.md)
- [Route Optimization](docs/route-optimization.md) · [Optimization Benchmarks](docs/optimization-benchmarks.md) · [Performance Results](docs/performance-results.md)
- [Implementation Status](docs/implementation-status.md) · [Testing](docs/testing.md) · [Deployment](docs/deployment.md) · [Backup & Recovery](docs/backup-and-recovery.md)
- [Demo Guide](docs/demo-guide.md) · [Extensions Demo Guide](docs/extensions-demo-guide.md) · [Mock MoRTH Contracts](docs/mock-api-contracts.md)

---

## 16. Known Limitations

- **Synthetic Government Service**: `services/mock-morth` serves synthetic VAHAN, SARATHI and eChallan data; official NAPIX/RTO connectivity is not enabled.
- **Payment Gateway**: Verified in Razorpay Test Mode using a platform-wide Razorpay configuration; newly registered schools default to `online_payments_enabled=False` so they do not silently route payments into another school's merchant account (manual/offline payment recording remains available). Live merchant settlement requires production Razorpay credentials and KYC approval.
- **Routing & OCR Dependencies**: Live road-network routing requires a self-hosted OSRM instance (`OSRM_BASE_URL`); otherwise approximate geographic circuity is used. Image OCR requires `tesseract-ocr` installed on the host.
- **Platform Support**: Responsive web application only; native iOS and Android applications are not implemented.
- **Statutory Scope**: Accounting and payroll modules support operational tracking and double-entry reconciliation, not statutory GST e-filing or automated bank salary disbursements.

---

## 17. Contributors and License

Developed for the FirstGear Driving School Management System project. Refer to the repository metadata for licensing and contribution details.
