# Scheduling Architecture

- **Domain Models (`backend/app/db/models.py`)**: `ScheduledLesson`, `ResourceReservation`, `LessonStatusHistory`, `ScheduleRecoveryCase`, `ScheduleOptimizationProposal`, and `ScheduledReminder`.
- **Configurable School Operating Window**: `School.operating_start_time` (`"06:00"`), `operating_end_time` (`"20:00"`), `slot_increment_minutes` (`15`), `default_turnaround_minutes` (`5`), `booking_freeze_hours` (`1`), and `schedule_version`.
- **Role-Adaptive API & UI (`backend/app/modules/scheduling.py`, `frontend/src/app/(protected)/schedule/page.tsx`)**:
  - **Staff**: Full calendar/dispatch, trial booking, recovery & optimization proposals, analytics.
  - **Instructor**: Mobile-first daily shift execution (`start`, `complete`, `no-show`, `delay`).
  - **Student / Parent**: Availability-first booking, linked-learner selector, and cancellation penalty preview.
