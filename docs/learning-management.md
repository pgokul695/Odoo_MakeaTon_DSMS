# Learning Management (Phase 8)

## Overview

Phase 8 introduces the structured learning, competency tracking, adaptive lesson planning, theory/practical mock testing, and readiness evaluation layer under `backend/app/modules/learning.py` and `/learning` in the frontend.

## Capabilities & Permissions

- Capability: `core.learning` (core capability enabled for schools).
- Permissions:
  - `learning.read`: View curricula, competency profiles, recommendations, practice/mock tests, readiness assessments, and practical mock results.
  - `learning.assess`: Record lesson-linked assessments, accept/override recommendations, evaluate/override readiness, and record practical mock test results.
  - `learning.manage`: Create/update competencies, versioned curricula, and versioned theory questions.

## Core Concepts

1. **Competencies (`Competency`)**: School-scoped skills categorized by vehicle category (`LMV`, `MCWG`, `MCWOG`, etc.) and skill category.
2. **Versioned Curricula (`CurriculumTemplate`, `CurriculumVersion`)**: Templates maintain immutable versioned snapshots (`CurriculumVersion`) of required skills and target proficiency levels (`COMPETENT` / `CONSISTENT`), ensuring historical assessments remain tied to the curriculum version active when recorded.
3. **Training Completion vs. Readiness vs. Official Test**:
   - Purchased lesson consumption (Phase 5/6) tracks entitlement usage.
   - Competency proficiency tracks instructor-observed skill progress.
   - Readiness (`ReadinessAssessment`) evaluates both training and mock-test thresholds.
   - Official RTO test outcomes (`DrivingTestAttempt`) are tracked separately under `licences.py`.
