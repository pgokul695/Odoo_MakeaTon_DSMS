# FirstGear — Extensions & Multi-Branch Demonstration Guide

> **Development & Demonstration Only** — Do not run the demo seeder or expose these credentials in production (`APP_ENV=production` is explicitly blocked).

## 1. Seeding Command

Run against the isolated extension database (`gear_ext`):

```bash
cd backend
DATABASE_URL="postgresql+psycopg://gear@/gear_ext?host=/tmp/gearpg&port=55438" \
  .venv/bin/python -m app.scripts.seed_extensions_demo --reset
```

- **Configurable password**: set `EXTENSIONS_DEMO_PASSWORD` in the environment before running the script (default in development: `Gear-ext-2026!`).
- **Tenant-scoped reset**: `--reset` removes and rebuilds **only** `FirstGear Driving Academy` (`firstgear-academy`), leaving `FirstGear Driving School` (`firstgear`) and all other tenants untouched.
- **Email suppression**: outbound email delivery is suppressed during seeding (`EMAIL_PROVIDER=development`).

## 2. Demonstration Accounts (`FirstGear Driving Academy`)

| Email | Role | Scope / Responsibilities |
| --- | --- | --- |
| `extensions.owner@example.com` | Organization Owner | Full access across all 3 Kochi branches, Payroll, Accounting, Simulators, and Garage |
| `extensions.admin@example.com` | Organization Admin | School-wide administration, branches, payroll, and accounting |
| `extensions.manager@example.com` | Branch Manager | Restricted to `Kakkanad — Main Branch` via `BranchMembership` |
| `extensions.office@example.com` | Office Staff | Restricted to `Edappally Branch` via `BranchMembership` |
| `extensions.instructor@example.com` | Instructor | Assigned to `Kakkanad — Main Branch` with completed & upcoming lessons |
| `extensions.mechanic@example.com` | Mechanic | Assigned to `Kakkanad — Main Branch` with active garage work order |
| `extensions.learner@example.com` | Learner | Active enrollment, simulator sessions, and invoices |
| `extensions.parent@example.com` | Linked Parent | Linked via `Guardian` to `extensions.learner@example.com` |

Default development password (unless overridden by `EXTENSIONS_DEMO_PASSWORD`): `Gear-ext-2026!`.

## 3. Seeded Branches & Workflows

- **Branches**: `Kakkanad — Main Branch` (`KAKKANAD`), `Edappally Branch` (`EDAPPALLY`), `Aluva Branch` (`ALUVA`).
- **Cross-extension dataflows**:
  - **Multi-Branch**: Filter any operational module via the header branch selector; open `/branches/[id]` to edit hours/service areas, assign staff/vehicles, and transfer vehicles or learners.
  - **Payroll**: Review 5 `PAID` historical runs, 1 `APPROVED` run awaiting payment, and 1 `REVIEW` run pending approval; configure `fixed`, `hourly`, `per_lesson`, and `hybrid` profiles, adjust pay with documented reasons, view payslips, and export CSV.
  - **Advanced Accounting**: Inspect Chart of Accounts, Journal Entries (including manual adjusting entries and reversals), General Ledger, Trial Balance, P&L, Balance Sheet, Receivables Ageing, Cash & Bank, and automated Cross-Module Reconciliation.
  - **Simulators**: Manage 6 simulator bays (`5 ACTIVE`, `1 MAINTENANCE`), book non-conflicting sessions without consuming road-lesson credits, and record competency assessments.
