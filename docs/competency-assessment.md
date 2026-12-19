# Competency Assessment (Phase 8)

## Ordinal Proficiency Scale

Assessments use an explicit ordinal scale rather than fabricated numeric probabilities:

- `NOT_ASSESSED`
- `INTRODUCED`
- `REQUIRES_ASSISTANCE`
- `DEVELOPING`
- `COMPETENT`
- `CONSISTENT`

## Lesson-Linked Assessments (`LessonAssessment`)

- Assessments are linked to completed or in-progress lessons (`Lesson`) and active `CurriculumVersion` records.
- Recording or updating an assessment does **not** consume additional lesson entitlements or duplicate instructor earnings.
- Pending assessments for completed lessons are surfaced via `/api/v1/learning/assessments/pending` so instructors can complete feedback between lessons.
- **Parent / Guardian Privacy**: When viewed by a `parent` role (or without `learning.assess` / `learning.manage`), private instructor notes (`private_instructor_notes`) are stripped from API responses.
