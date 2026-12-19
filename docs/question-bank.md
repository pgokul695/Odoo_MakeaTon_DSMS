# Question Bank & Mock Testing (Phase 8)

## Versioned Question Bank (`Question`, `QuestionVersion`)

- Questions are school-scoped and versioned (`QuestionVersion`) so edits to question text, options, or correct answers do not retroactively alter historical `TestAttempt` records.
- Practice and timed mock tests draw from active `QuestionVersion` records.

## Anti-Leakage & Server-Side Scoring (`TestAttempt`)

- When a learner starts a test attempt (`POST /api/v1/learning/tests/attempts`), the API returns questions and choices **without** `correct_option_index` or `explanation`.
- Answers are submitted to `POST /api/v1/learning/tests/attempts/{attempt_id}/submit` and scored strictly on the server against the pinned `QuestionVersion` snapshots.
- Explanations and correct answers are revealed only after the attempt is submitted and scored.
