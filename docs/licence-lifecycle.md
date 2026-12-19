# Licence Lifecycle, Certificates & Feedback (Phase 8)

## Licence Journey (`LicenceJourney`, `LicenceStatusHistory`)

Tracks the learner's progression through:
- `NOT_STARTED` -> `LL_APPLIED` -> `LL_ISSUED` -> `DL_ELIGIBLE` -> `DL_APPLIED` -> `DL_TEST_SCHEDULED` -> `DL_PASSED` / `DL_FAILED` -> `DL_ISSUED`.
- Every status transition appends an immutable `LicenceStatusHistory` entry.

## Configurable Eligibility & Expiry Rules

- **Learner Licence (LL) Expiry**: Computed using exact calendar months (`dateutil.relativedelta(months=ll_validity_months)`, default 6 months).
- **Driving Licence (DL) Minimum Holding Period**: Computed as `ll_issue_date + timedelta(days=min_ll_holding_days)` (default 30 days).
- Action Centre notifications surface LLs nearing expiry or recently expired.

## RTO Appointments & Test-Day Vehicle Allocation (`RTOAppointment`)

- Scheduling an RTO driving test (`POST /api/v1/licences/appointments`) optionally reserves a school vehicle and instructor via Phase 6's `create_lesson_booking` (`activity_type="DRIVING_TEST"`), preventing double-booking against regular lessons or maintenance.

## Failed-Test Recovery & Pass Rate Analytics

- Recording a failed `DrivingTestAttempt` updates the `LicenceJourney` to `DL_FAILED` and surfaces recovery recommendations (additional practice / mock test).
- `GET /api/v1/licences/analytics/pass-rate` computes **first-attempt official pass rate** across learners with at least one recorded official `DrivingTestAttempt`.

## Internal Training Certificates (`TrainingCertificate`) & Learner Feedback (`LearnerFeedback`)

- Issued upon course/training completion as school-scoped records with printable HTML rendering (`GET /api/v1/licences/certificates/{certificate_id}/html`).
- Explicitly labelled as internal driving school training completion certificates, distinct from official government driving licences.
- Learners can submit course/instructor feedback (`POST /api/v1/licences/feedback`).
