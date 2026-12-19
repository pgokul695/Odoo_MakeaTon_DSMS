# Course Management & Enrollment Entitlements

- **Courses (`backend/app/modules/courses.py`)**: Each `Course` stores `base_price_paise`, `extra_lesson_price_paise` (default `45000` / ₹450), `cancellation_hours` (default `3`), and `CourseActivityRequirement` rows (`activity_type`, `session_count`, `duration_minutes`, `vehicle_category`, `required_qualification`, `resource_type`, `pickup_supported`, `consumes_entitlement`).
- **Historical Integrity**: Enrollments freeze `course_snapshot` and `agreed_price_paise` at creation. Updating a course increments `version` and emits `CourseRequirementsChanged` without mutating existing enrollments.
- **Entitlements (`backend/app/modules/enrollments.py`)**: Transitioning an enrollment to `ACTIVE` initializes `EnrollmentEntitlement` rows from consumable course requirements. `EntitlementAdjustment` logs every delta with a non-negative balance check (`purchased_count + adjusted_count - consumed_count >= 0`).
