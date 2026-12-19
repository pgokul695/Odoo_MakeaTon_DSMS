# Lesson Lifecycle & Execution

- **States**: `REQUESTED`, `CONFIRMED`, `CHECK_IN_PENDING`, `IN_PROGRESS`, `COMPLETED`, `CANCELLED`, `NO_SHOW`, `DISRUPTED`, `RESCHEDULING_REQUIRED`.
- **Execution Safeguards**:
  - Instructors can only start/complete lessons assigned to them (`instructor_id == m.id` unless staff).
  - Overlapping `IN_PROGRESS` lessons on the same instructor are blocked (`409`).
  - `COMPLETED` lessons cannot be restarted or modified via normal operations.
  - Upstream lesson delays (`POST /lessons/{id}/delay`) automatically create `ScheduleRecoveryCase` rows for impacted downstream bookings.
- **Atomic Rescheduling**: `POST /lessons/{id}/reschedule` reserves the replacement slot inside the same transaction; any conflict rolls back cleanly, preserving the original booking.
