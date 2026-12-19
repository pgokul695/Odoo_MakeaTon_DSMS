# Cross-Module Integration Workflows

## 1. Learner Lifecycle
1. **Enquiry (`crm.py`) -> Enrollment (`enrollments.py`)**: Conversion transfers learner contact, preferred timings, pickup details, and `referral_code_id` without re-entry, creating an immutable `course_snapshot` and `EnrollmentEntitlement` rows.
2. **Document Review (`documents.py`) -> Learner & Licence (`licences.py`)**: Approving extracted `learner_licence` or `driving_licence` fields with `apply_to_learner=True` updates `Learner` status and syncs `ll_number`, `ll_issue_date`, `ll_expiry_date`, `dl_earliest_eligible_date`, and `stage` onto the learner's active `LicenceJourney`.
3. **Booking & Execution (`scheduling.py`) -> Learning & Compensation (`learning.py`, `compensation.py`)**:
   - Booking reserves 1 entitlement under `btree_gist` non-overlap constraints.
   - `complete_lesson` consumes the reserved entitlement once (`entitlement_consumed=True`) and exposes the lesson in `/learning/pending-assessments`.
   - Recording `LessonAssessment` does not consume additional credits.
   - `calculate_instructor_earnings` idempotently generates `InstructorEarning` rows keyed by `lesson_id`.
4. **RTO Test Allocation & Recovery (`licences.py`)**: Scheduling an RTO appointment optionally reserves a school vehicle/instructor via `create_lesson_booking` (`activity_type="DRIVING_TEST"`). Recording a failed `DrivingTestAttempt` updates the `LicenceJourney` and surfaces recovery recommendations.

## 2. Fleet, Breakdown, Recovery & Finance
1. Reporting a breakdown (`fleet.py`) restricts the vehicle's `operational_status`, resolves maintenance responsibility, and triggers `ScheduleRecoveryCase` (`recovery.py`).
2. When the `garage` extension is enabled, work orders (`garage.py`) separate repair completion from post-repair safety inspection/release before clearing restrictions.
3. Vehicle fuel and maintenance expenses (`VehicleExpense`) flow into `finance.py` and `analytics.py` without double-counting.
