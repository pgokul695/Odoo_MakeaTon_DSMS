# Entitlement Reservation, Consumption & Cancellation Policies

- **Ledger Columns (`EnrollmentEntitlement`)**: `purchased_count`, `adjusted_count`, `reserved_count`, `consumed_count`, with DB constraint `purchased_count + adjusted_count - reserved_count - consumed_count >= 0`.
- **Reservation**: Booking an enrollment-backed lesson increments `reserved_count += 1` under row lock.
- **Completion / No-Show**: Atomically decrements `reserved_count -= 1` and increments `consumed_count += 1` (guarded by `entitlement_consumed` flag to prevent duplicate consumption).
- **Cancellation Policy (`cancellation_hours_snapshot`)**: Frozen from `course_snapshot` at booking time (default `3h`). Timely or school-initiated cancellations release `reserved_count` without penalty; late learner/parent cancellations consume 1 credit and log an `EntitlementAdjustment` audit entry.
