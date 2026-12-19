# Resource Allocation Contracts (Phase 6 Prep)

- **Query Endpoint**: `GET /api/v1/schools/{school_id}/scheduling/resources` (`backend/app/modules/scheduling_prep.py`).
- **Returned Structures**:
  - `course_requirements`: `CourseActivityRequirement` records.
  - `eligible_instructors`: active instructors with `qualifications`, `shifts`, `exceptions`, `active_restrictions`, and computed `eligible_now`.
  - `compatible_vehicles`: vehicles with `operational_status`, `compliance_status`, `dual_control`, `active_restrictions`, and computed `eligible_now`.
  - `pending_trial_requests_count` & `active_entitlements_count`.
- **Domain Events (`ResourceDomainEvent`)**: Outbox records emitted for `CourseRequirementsChanged`, `InstructorAvailabilityChanged`, `VehicleStatusChanged`, `VehicleBreakdownReported`, and `WorkOrderCreated`.
- **Route Optimization Preview (`POST /api/v1/schools/{school_id}/route-optimization/preview`)**: Accepts candidate requests and returns `OptimizationResult` (`routes`, `unserved_requests`, `constraint_violations`, `objective`, `is_candidate_only=True`) executed in a bounded `ThreadPoolExecutor` without mutating bookings or entitlements.
