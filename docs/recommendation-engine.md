# Deterministic Adaptive Recommendation Engine (Phase 8)

## Design Principles

- **No external LLM dependency**: Recommendations are generated deterministically from recorded `LessonAssessment` history, curriculum version skill requirements, and upcoming or planned lessons.
- **Explainable rationale**: Every `LessonRecommendation` stores explicit rationale factors (e.g., skills below target threshold, unassessed required skills, or skills needing reinforcement).
- **Instructor control**: Instructors can accept a recommendation or override it with an explicit override reason (`override_reason`), which is audited and persisted.

## API Endpoints

- `GET /api/v1/learning/recommendations/{enrollment_id}`
- `POST /api/v1/learning/recommendations/{enrollment_id}/generate`
- `POST /api/v1/learning/recommendations/{recommendation_id}/decision`
