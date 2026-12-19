# Dynamic Schedule Recovery & Worker

- **Resource-Change Hooks**: Vehicle breakdowns (`fleet.py`), failed safety inspections (`fleet.py`), approved instructor absences (`availability.py`), and lesson delays (`scheduling.py`) enqueue idempotent `ScheduleRecoveryCase` records and mark affected future lessons `DISRUPTED`.
- **Progressive Recovery Scopes (`backend/app/modules/recovery.py`)**:
  1. Replace only the failed resource at the exact original time (`RECOVERED`).
  2. Propose an alternative nearby slot (`±2h`) requiring approval (`PROPOSAL_READY`).
  3. Escalate unresolved cases to Action Centre (`ESCALATED`).
- **Rolling-Horizon Optimization**: `POST /scheduling/proposals` freezes `COMPLETED`, `IN_PROGRESS`, `locked`, and imminent lessons within `booking_freeze_hours`, optimizes remaining slots via OR-Tools GLS, and checks `base_schedule_version` at apply time (`409 STALE` if schedule mutated).
- **Native Worker (`backend/app/worker.py`)**: Run `cd backend && .venv/bin/python -m app.worker --once` (or without `--once` for polling) to process pending recovery cases and due 24-hour `ScheduledReminder` notifications.
