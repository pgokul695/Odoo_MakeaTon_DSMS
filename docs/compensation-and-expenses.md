# Instructor Compensation & Vehicle Operating Costs

- **Compensation (`backend/app/modules/compensation.py`)**: `CompensationRate` supports `per_lesson` and `hourly` activity rates while preserving rate history. `InstructorEarning` is generated idempotently (`UniqueConstraint("school_id", "lesson_id")`) from `COMPLETED` lessons (`CALCULATED` -> `APPROVED` -> `PAID`).
- **Vehicle Operating Costs (`GET /finance/vehicle-costs`)**: Aggregates `VehicleExpense` records plus unlinked `MaintenanceRecord.actual_cost_paise` (excluding linked `maintenance_record_id` rows so repairs are never double-counted) and computes `cost_per_lesson_paise` against `COMPLETED` lessons.
