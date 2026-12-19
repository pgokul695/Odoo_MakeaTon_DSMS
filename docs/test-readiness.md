# Test Readiness & Practical Mock Tests (Phase 8)

## Practical Mock Tests (`PracticalMockTest`)

- Instructors can record structured practical driving mock tests simulating RTO evaluation criteria, item-level pass/fail notes, and overall mock score/outcome.

## Readiness Evaluation (`ReadinessAssessment`)

- `POST /api/v1/learning/readiness/{enrollment_id}/evaluate` computes an explainable readiness status (`NOT_READY`, `NEEDS_PRACTICE`, `READY`) based on:
  - Minimum required competencies at or above target proficiency.
  - Theory mock test pass status.
  - Practical mock test pass status (where applicable).
- **Instructor Override**: Authorized instructors (`learning.assess`) can override the computed readiness status with a mandatory justification, recorded with actor identity and timestamp.
