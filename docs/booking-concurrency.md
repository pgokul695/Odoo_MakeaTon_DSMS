# Booking Concurrency & PostgreSQL Exclusion Constraints

- **Database Exclusion Constraint**: `resource_reservations` enforces `EXCLUDE USING gist (school_id WITH =, resource_type WITH =, resource_id WITH =, tstzrange(start_at, end_at, '[)') WITH &&) WHERE (active = true AND capacity_group_id IS NULL)` using PostgreSQL `btree_gist`.
- **Half-Open Intervals**: `[start_at, end_at)` allows consecutive bookings to touch at exact boundary timestamps when travel/turnaround buffers permit.
- **Shared Group Capacity**: Group theory sessions set `capacity_group_id` on instructor reservations while keeping `capacity_group_id IS NULL` on `learner` reservations so a learner can never double-book.
- **Deterministic Locking & Idempotency**: `create_lesson_booking` acquires `school:{school_id}` and sorted `res:{resource_id}` advisory locks, locks `EnrollmentEntitlement` with `SELECT ... FOR UPDATE`, validates adjacent travel feasibility via `CachedRoutingService`, and supports `idempotency_key`.
