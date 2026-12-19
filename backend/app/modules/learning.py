from datetime import date, datetime, timedelta, timezone
import random
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.core.capabilities import effective_permissions
from app.core.pagination import paginate_rows
from app.core.permissions import Actor, Member, roles
from app.core.security import audit, require
from app.db.models import (
    Competency,
    CurriculumTemplate,
    CurriculumVersion,
    Enrollment,
    Guardian,
    Learner,
    LessonAssessment,
    LessonRecommendation,
    Membership,
    PracticalMockTest,
    Question,
    QuestionVersion,
    ReadinessAssessment,
    ScheduledLesson,
    TestAttempt,
    TestConfiguration,
    User,
)
from app.db.session import DB

router = APIRouter(prefix="/schools/{school_id}")

PROFICIENCY_ORDER = {
    "NOT_ASSESSED": 0,
    "INTRODUCED": 1,
    "REQUIRES_ASSISTANCE": 2,
    "DEVELOPING": 3,
    "COMPETENT": 4,
    "CONSISTENT": 5,
}


def _require_perm(db: DB, m: Member, perm: str) -> None:
    require(perm in effective_permissions(db, m), 403, "Insufficient learning permissions")


def _can_access_learner_learning(db: DB, m: Member, learner_id: UUID) -> bool:
    r = roles(db, m)
    if r & {"owner", "admin", "office", "instructor"}:
        return True
    if "student" in r and learner_id == m.id:
        return True
    if "parent" in r:
        g = db.scalar(
            select(Guardian.id).filter_by(
                school_id=m.school_id, parent_id=m.id, learner_id=learner_id, active=True
            )
        )
        return g is not None
    return False


class CompetencyCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(..., min_length=2, max_length=40)
    name: str = Field(..., min_length=2, max_length=120)
    description: str | None = Field(None, max_length=500)
    category: str = Field(..., min_length=2, max_length=60)
    vehicle_category: str = Field("car", max_length=32)
    critical: bool = False


class CurriculumCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(..., min_length=2, max_length=40)
    name: str = Field(..., min_length=2, max_length=120)
    course_id: UUID | None = None
    vehicle_category: str = Field("car", max_length=32)
    requirements: list[dict] = Field(default_factory=list)


class LessonAssessmentItemInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    competency_id: UUID
    proficiency_level: Literal[
        "NOT_ASSESSED",
        "INTRODUCED",
        "REQUIRES_ASSISTANCE",
        "DEVELOPING",
        "COMPETENT",
        "CONSISTENT",
    ]
    difficulties: str | None = Field(None, max_length=400)
    feedback: str | None = Field(None, max_length=600)
    recommended_focus: str | None = Field(None, max_length=300)
    follow_up_required: bool = False


class LessonAssessmentBatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lesson_id: UUID
    items: list[LessonAssessmentItemInput] = Field(..., min_length=1, max_length=30)


class RecommendationRespondInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["ACCEPTED", "OVERRIDDEN", "DISMISSED"]
    override_reason: str | None = Field(None, max_length=300)


class QuestionCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: str = Field(..., min_length=2, max_length=60)
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    vehicle_category: str = Field("all", max_length=32)
    jurisdiction: str = Field("IN-GEN", max_length=24)
    source_reference: str = Field("Original Practice Question", max_length=160)
    is_official_sample: bool = False
    prompt: str = Field(..., min_length=5, max_length=1000)
    options: list[str] = Field(..., min_length=2, max_length=6)
    correct_index: int = Field(..., ge=0, le=5)
    explanation: str = Field(..., min_length=2, max_length=1000)


class TestConfigCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(..., min_length=2, max_length=120)
    mode: Literal["practice", "mock"] = "mock"
    question_count: int = Field(10, ge=1, le=50)
    duration_minutes: int = Field(15, ge=1, le=120)
    pass_percentage: int = Field(60, ge=1, le=100)
    category: str | None = Field(None, max_length=60)


class TestAttemptStartInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    learner_id: UUID | None = None
    config_id: UUID | None = None
    mode: Literal["practice", "mock"] = "practice"
    category: str | None = None
    question_count: int = Field(5, ge=1, le=50)
    duration_minutes: int = Field(15, ge=1, le=120)


class TestAttemptSubmitInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answers: dict[str, int]


class PracticalMockTestInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    learner_id: UUID
    enrollment_id: UUID | None = None
    lesson_id: UUID | None = None
    vehicle_category: str = Field("car", max_length=32)
    criteria_results: list[dict] = Field(default_factory=list)
    overall_result: Literal["PASS", "NEEDS_PRACTICE", "FAIL"]
    feedback: str | None = Field(None, max_length=1000)
    recommended_extra_lessons: int = Field(0, ge=0, le=20)


class ReadinessOverrideInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal[
        "INSUFFICIENT_DATA",
        "TRAINING_REQUIRED",
        "APPROACHING_READY",
        "INSTRUCTOR_REVIEW_REQUIRED",
        "SCHOOL_ASSESSED_READY",
    ]
    override_reason: str = Field(..., min_length=3, max_length=400)


@router.get("/competencies")
def list_competencies(db: DB, m: Member, vehicle_category: str = ""):
    _require_perm(db, m, "learning.read")
    stmt = select(Competency).filter_by(school_id=m.school_id, active=True)
    if vehicle_category:
        stmt = stmt.filter(Competency.vehicle_category == vehicle_category)
    rows = db.scalars(stmt.order_by(Competency.category, Competency.name)).all()
    return {
        "items": [
            {
                "id": str(c.id),
                "code": c.code,
                "name": c.name,
                "description": c.description,
                "category": c.category,
                "vehicle_category": c.vehicle_category,
                "critical": c.critical,
            }
            for c in rows
        ]
    }


@router.post("/competencies", status_code=201)
def create_competency(
    data: CompetencyCreateInput, db: DB, m: Member, actor: Actor
):
    _require_perm(db, m, "learning.manage")
    code = data.code.strip().upper()
    dup = db.scalar(select(Competency.id).filter_by(school_id=m.school_id, code=code))
    require(dup is None, 409, "Competency code already exists")
    comp = Competency(
        school_id=m.school_id,
        code=code,
        name=data.name.strip(),
        description=data.description,
        category=data.category.strip(),
        vehicle_category=data.vehicle_category,
        critical=data.critical,
    )
    db.add(comp)
    db.flush()
    audit(db, "learning.competency_created", comp, actor, m.school_id, code=code)
    return {"id": str(comp.id), "code": comp.code}


@router.get("/curricula")
def list_curricula(db: DB, m: Member):
    _require_perm(db, m, "learning.read")
    rows = db.scalars(
        select(CurriculumTemplate).filter_by(school_id=m.school_id, active=True)
    ).all()
    out = []
    for cur in rows:
        ver = db.scalar(
            select(CurriculumVersion).filter_by(
                school_id=m.school_id,
                curriculum_id=cur.id,
                version_number=cur.current_version,
            )
        )
        out.append(
            {
                "id": str(cur.id),
                "code": cur.code,
                "name": cur.name,
                "course_id": str(cur.course_id) if cur.course_id else None,
                "vehicle_category": cur.vehicle_category,
                "current_version": cur.current_version,
                "requirements": ver.requirements_snapshot if ver else [],
            }
        )
    return {"items": out}


@router.post("/curricula", status_code=201)
def create_curriculum(
    data: CurriculumCreateInput, db: DB, m: Member, actor: Actor
):
    _require_perm(db, m, "learning.manage")
    code = data.code.strip().upper()
    dup = db.scalar(
        select(CurriculumTemplate.id).filter_by(school_id=m.school_id, code=code)
    )
    require(dup is None, 409, "Curriculum code already exists")
    cur = CurriculumTemplate(
        school_id=m.school_id,
        code=code,
        name=data.name.strip(),
        course_id=data.course_id,
        vehicle_category=data.vehicle_category,
        current_version=1,
    )
    db.add(cur)
    db.flush()
    db.add(
        CurriculumVersion(
            school_id=m.school_id,
            curriculum_id=cur.id,
            version_number=1,
            requirements_snapshot=data.requirements,
        )
    )
    audit(db, "learning.curriculum_created", cur, actor, m.school_id, code=code)
    return {"id": str(cur.id), "version": 1}


@router.put("/curricula/{curriculum_id}")
def update_curriculum_version(
    curriculum_id: UUID,
    data: CurriculumCreateInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_perm(db, m, "learning.manage")
    cur = db.scalar(
        select(CurriculumTemplate).filter_by(school_id=m.school_id, id=curriculum_id)
    )
    require(cur is not None, 404, "Curriculum not found")
    cur.name = data.name.strip()
    cur.current_version += 1
    db.add(
        CurriculumVersion(
            school_id=m.school_id,
            curriculum_id=cur.id,
            version_number=cur.current_version,
            requirements_snapshot=data.requirements,
        )
    )
    audit(db, "learning.curriculum_versioned", cur, actor, m.school_id, version=cur.current_version)
    return {"id": str(cur.id), "version": cur.current_version}


@router.get("/learning/pending-assessments")
def list_pending_assessments(db: DB, m: Member):
    _require_perm(db, m, "learning.assess")
    r = roles(db, m)
    stmt = select(ScheduledLesson).filter(
        ScheduledLesson.school_id == m.school_id,
        ScheduledLesson.status == "COMPLETED",
    )
    if not (r & {"owner", "admin", "office"}):
        stmt = stmt.filter(ScheduledLesson.instructor_id == m.id)
    completed = db.scalars(stmt.order_by(ScheduledLesson.planned_start_at.desc()).limit(50)).all()
    assessed_lids = set(
        db.scalars(
            select(LessonAssessment.lesson_id).filter_by(school_id=m.school_id)
        ).all()
    )
    return {
        "items": [
            {
                "lesson_id": str(l.id),
                "lesson_code": l.lesson_code,
                "learner_id": str(l.learner_id),
                "activity_type": l.activity_type,
                "planned_start_at": l.planned_start_at,
            }
            for l in completed
            if l.id not in assessed_lids
        ]
    }


@router.post("/assessments", status_code=201)
def record_lesson_assessments(
    data: LessonAssessmentBatchInput, db: DB, m: Member, actor: Actor
):
    _require_perm(db, m, "learning.assess")
    lesson = db.scalar(
        select(ScheduledLesson).filter_by(school_id=m.school_id, id=data.lesson_id)
    )
    require(lesson is not None, 404, "Lesson not found")
    r = roles(db, m)
    if not (r & {"owner", "admin", "office"}):
        require(
            lesson.instructor_id == m.id,
            403,
            "Only the assigned instructor or school staff can assess this lesson",
        )
    require(
        lesson.status in {"COMPLETED", "IN_PROGRESS"},
        409,
        "Assessments can only be recorded for in-progress or completed lessons",
    )

    saved = 0
    for item in data.items:
        comp = db.scalar(
            select(Competency).filter_by(school_id=m.school_id, id=item.competency_id)
        )
        require(comp is not None, 404, "Competency not found")
        existing = db.scalar(
            select(LessonAssessment).filter_by(
                school_id=m.school_id, lesson_id=lesson.id, competency_id=comp.id
            )
        )
        if existing:
            existing.proficiency_level = item.proficiency_level
            existing.difficulties = item.difficulties
            existing.feedback = item.feedback
            existing.recommended_focus = item.recommended_focus
            existing.follow_up_required = item.follow_up_required
            existing.assessed_at = datetime.now(timezone.utc)
        else:
            db.add(
                LessonAssessment(
                    school_id=m.school_id,
                    lesson_id=lesson.id,
                    learner_id=lesson.learner_id,
                    enrollment_id=lesson.enrollment_id,
                    instructor_id=lesson.instructor_id or m.id,
                    competency_id=comp.id,
                    proficiency_level=item.proficiency_level,
                    difficulties=item.difficulties,
                    feedback=item.feedback,
                    recommended_focus=item.recommended_focus,
                    follow_up_required=item.follow_up_required,
                )
            )
        saved += 1
    db.flush()
    audit(
        db,
        "learning.assessment_recorded",
        lesson,
        actor,
        m.school_id,
        competency_count=saved,
    )
    return {"saved": saved, "lesson_id": str(lesson.id)}


@router.get("/learning/learners/{learner_id}/profile")
def get_learner_competency_profile(learner_id: UUID, db: DB, m: Member):
    require(_can_access_learner_learning(db, m, learner_id), 403, "Access denied")
    r = roles(db, m)
    is_staff_or_inst = bool(r & {"owner", "admin", "office", "instructor"})

    comps = db.scalars(
        select(Competency).filter_by(school_id=m.school_id, active=True)
    ).all()
    assessments = db.scalars(
        select(LessonAssessment)
        .filter_by(school_id=m.school_id, learner_id=learner_id)
        .order_by(LessonAssessment.assessed_at.desc())
    ).all()

    # Latest valid assessment per competency (never hides deterioration)
    latest_by_comp: dict[UUID, LessonAssessment] = {}
    for a in assessments:
        if a.competency_id not in latest_by_comp:
            latest_by_comp[a.competency_id] = a

    skills = []
    assessed_count = 0
    competent_count = 0
    for c in comps:
        lat = latest_by_comp.get(c.id)
        lvl = lat.proficiency_level if lat else "NOT_ASSESSED"
        if lvl != "NOT_ASSESSED":
            assessed_count += 1
        if PROFICIENCY_ORDER.get(lvl, 0) >= PROFICIENCY_ORDER["COMPETENT"]:
            competent_count += 1
        skills.append(
            {
                "competency_id": str(c.id),
                "code": c.code,
                "name": c.name,
                "category": c.category,
                "vehicle_category": c.vehicle_category,
                "critical": c.critical,
                "proficiency_level": lvl,
                "last_assessed_at": lat.assessed_at if lat else None,
                "recommended_focus": lat.recommended_focus if lat else None,
                "feedback": (lat.feedback if (lat and is_staff_or_inst) else None),
            }
        )

    completed_lessons = len(
        db.scalars(
            select(ScheduledLesson.id).filter_by(
                school_id=m.school_id, learner_id=learner_id, status="COMPLETED"
            )
        ).all()
    )
    recs = db.scalars(
        select(LessonRecommendation)
        .filter_by(school_id=m.school_id, learner_id=learner_id)
        .order_by(LessonRecommendation.created.desc())
        .limit(5)
    ).all()
    attempts = db.scalars(
        select(TestAttempt)
        .filter_by(school_id=m.school_id, learner_id=learner_id, status="SUBMITTED")
        .order_by(TestAttempt.submitted_at.desc())
        .limit(10)
    ).all()

    return {
        "learner_id": str(learner_id),
        "completed_lessons_count": completed_lessons,
        "curriculum_coverage_pct": round((assessed_count / len(comps)) * 100.0, 1) if comps else 0.0,
        "competent_skills_count": competent_count,
        "total_skills_count": len(comps),
        "skills": skills,
        "recommendations": [
            {
                "id": str(rec.id),
                "recommended_activity_type": rec.recommended_activity_type,
                "focus_competency_codes": rec.focus_competency_codes,
                "reason": rec.reason,
                "status": rec.status,
                "override_reason": rec.override_reason,
            }
            for rec in recs
        ],
        "recent_tests": [
            {
                "id": str(t.id),
                "mode": t.mode,
                "score_count": t.score_count,
                "total_count": t.total_count,
                "passed": t.passed,
                "submitted_at": t.submitted_at,
            }
            for t in attempts
        ],
    }


@router.post("/learning/learners/{learner_id}/recommendations/generate", status_code=201)
def generate_recommendation(learner_id: UUID, db: DB, m: Member, actor: Actor):
    require(_can_access_learner_learning(db, m, learner_id), 403, "Access denied")
    comps = db.scalars(
        select(Competency).filter_by(school_id=m.school_id, active=True)
    ).all()
    assessments = db.scalars(
        select(LessonAssessment)
        .filter_by(school_id=m.school_id, learner_id=learner_id)
        .order_by(LessonAssessment.assessed_at.desc())
    ).all()
    latest: dict[UUID, LessonAssessment] = {}
    for a in assessments:
        if a.competency_id not in latest:
            latest[a.competency_id] = a

    weak = []
    unassessed_critical = []
    developing = []
    for c in comps:
        lat = latest.get(c.id)
        if not lat or lat.proficiency_level == "NOT_ASSESSED":
            if c.critical:
                unassessed_critical.append(c)
        elif lat.proficiency_level in {"REQUIRES_ASSISTANCE", "INTRODUCED"}:
            weak.append(c)
        elif lat.proficiency_level == "DEVELOPING":
            developing.append(c)

    chosen = (weak + unassessed_critical + developing)[:3]
    if not chosen:
        chosen = comps[:2]
    codes = [c.code for c in chosen]
    names = ", ".join(c.name for c in chosen)
    if weak:
        reason = f"Recent instructor assessments indicate assistance needed on: {names}."
    elif unassessed_critical:
        reason = f"Critical curriculum skills not yet assessed: {names}."
    else:
        reason = f"Consolidate developing skills: {names}."

    rec = LessonRecommendation(
        school_id=m.school_id,
        learner_id=learner_id,
        recommended_activity_type="practical_driving",
        focus_competency_codes=codes,
        reason=reason,
        priority=1 if weak else 2,
        status="SUGGESTED",
    )
    db.add(rec)
    db.flush()
    audit(db, "learning.recommendation_generated", rec, actor, m.school_id, codes=codes)
    return {
        "id": str(rec.id),
        "focus_competency_codes": codes,
        "reason": reason,
        "status": rec.status,
    }


@router.post("/learning/recommendations/{rec_id}/respond")
def respond_to_recommendation(
    rec_id: UUID, data: RecommendationRespondInput, db: DB, m: Member, actor: Actor
):
    _require_perm(db, m, "learning.assess")
    rec = db.scalar(
        select(LessonRecommendation).filter_by(school_id=m.school_id, id=rec_id)
    )
    require(rec is not None, 404, "Recommendation not found")
    rec.status = data.status
    rec.override_reason = data.override_reason
    rec.instructor_id = m.id
    audit(db, "learning.recommendation_responded", rec, actor, m.school_id, status=data.status)
    return {"id": str(rec.id), "status": rec.status}


@router.get("/questions")
def list_questions(db: DB, m: Member, category: str = ""):
    _require_perm(db, m, "learning.read")
    is_staff = bool(roles(db, m) & {"owner", "admin", "office", "instructor"})
    stmt = select(Question).filter_by(school_id=m.school_id, active=True)
    if category:
        stmt = stmt.filter(Question.category == category)
    rows = db.scalars(stmt.order_by(Question.category, Question.created)).all()
    out = []
    for q in rows:
        qv = db.scalar(
            select(QuestionVersion).filter_by(
                school_id=m.school_id, question_id=q.id, version_number=q.current_version
            )
        )
        if not qv:
            continue
        item = {
            "id": str(q.id),
            "category": q.category,
            "difficulty": q.difficulty,
            "source_reference": q.source_reference,
            "is_official_sample": q.is_official_sample,
            "version": q.current_version,
            "prompt": qv.prompt,
            "options": qv.options,
        }
        if is_staff:
            item["correct_index"] = qv.correct_index
            item["explanation"] = qv.explanation
        out.append(item)
    return {"items": out}


@router.post("/questions", status_code=201)
def create_question(data: QuestionCreateInput, db: DB, m: Member, actor: Actor):
    _require_perm(db, m, "learning.manage")
    require(data.correct_index < len(data.options), 422, "correct_index out of range")
    q = Question(
        school_id=m.school_id,
        category=data.category.strip(),
        difficulty=data.difficulty,
        vehicle_category=data.vehicle_category,
        jurisdiction=data.jurisdiction,
        source_reference=data.source_reference,
        is_official_sample=data.is_official_sample,
        current_version=1,
    )
    db.add(q)
    db.flush()
    db.add(
        QuestionVersion(
            school_id=m.school_id,
            question_id=q.id,
            version_number=1,
            prompt=data.prompt.strip(),
            options=data.options,
            correct_index=data.correct_index,
            explanation=data.explanation.strip(),
        )
    )
    audit(db, "learning.question_created", q, actor, m.school_id)
    return {"id": str(q.id), "version": 1}


@router.put("/questions/{question_id}")
def update_question_version(
    question_id: UUID, data: QuestionCreateInput, db: DB, m: Member, actor: Actor
):
    _require_perm(db, m, "learning.manage")
    require(data.correct_index < len(data.options), 422, "correct_index out of range")
    q = db.scalar(select(Question).filter_by(school_id=m.school_id, id=question_id))
    require(q is not None, 404, "Question not found")
    q.current_version += 1
    db.add(
        QuestionVersion(
            school_id=m.school_id,
            question_id=q.id,
            version_number=q.current_version,
            prompt=data.prompt.strip(),
            options=data.options,
            correct_index=data.correct_index,
            explanation=data.explanation.strip(),
        )
    )
    audit(db, "learning.question_versioned", q, actor, m.school_id, version=q.current_version)
    return {"id": str(q.id), "version": q.current_version}


@router.post("/test-attempts", status_code=201)
def start_test_attempt(data: TestAttemptStartInput, db: DB, m: Member):
    _require_perm(db, m, "learning.read")
    lid = data.learner_id or m.id
    require(_can_access_learner_learning(db, m, lid), 403, "Access denied")

    q_stmt = select(Question).filter_by(school_id=m.school_id, active=True, review_status="PUBLISHED")
    if data.category:
        q_stmt = q_stmt.filter(Question.category == data.category)
    questions = db.scalars(q_stmt).all()
    require(len(questions) > 0, 404, "No published questions available")

    selected = random.sample(questions, min(data.question_count, len(questions)))
    qvs = []
    for q in selected:
        qv = db.scalar(
            select(QuestionVersion).filter_by(
                school_id=m.school_id, question_id=q.id, version_number=q.current_version
            )
        )
        if qv:
            qvs.append(qv)

    now_utc = datetime.now(timezone.utc)
    expires = now_utc + timedelta(minutes=data.duration_minutes) if data.mode == "mock" else None
    att = TestAttempt(
        school_id=m.school_id,
        learner_id=lid,
        config_id=data.config_id,
        mode=data.mode,
        status="IN_PROGRESS",
        question_version_ids=[str(qv.id) for qv in qvs],
        total_count=len(qvs),
        started_at=now_utc,
        expires_at=expires,
    )
    db.add(att)
    db.flush()

    # Never expose correct_index or explanation before submission!
    return {
        "attempt_id": str(att.id),
        "mode": att.mode,
        "started_at": att.started_at,
        "expires_at": att.expires_at,
        "questions": [
            {
                "question_version_id": str(qv.id),
                "prompt": qv.prompt,
                "options": qv.options,
            }
            for qv in qvs
        ],
    }


@router.post("/test-attempts/{attempt_id}/submit")
def submit_test_attempt(
    attempt_id: UUID, data: TestAttemptSubmitInput, db: DB, m: Member
):
    att = db.scalar(
        select(TestAttempt)
        .filter_by(school_id=m.school_id, id=attempt_id)
        .with_for_update()
    )
    require(att is not None, 404, "Test attempt not found")
    require(_can_access_learner_learning(db, m, att.learner_id), 403, "Access denied")
    require(att.status == "IN_PROGRESS", 409, "Test attempt already submitted")

    now_utc = datetime.now(timezone.utc)
    if att.expires_at and now_utc > att.expires_at + timedelta(seconds=15):
        att.status = "EXPIRED"
        require(False, 409, "Mock test time limit has expired")

    qv_ids = [UUID(x) for x in att.question_version_ids]
    qvs = {
        str(qv.id): qv
        for qv in db.scalars(
            select(QuestionVersion).filter(
                QuestionVersion.school_id == m.school_id, QuestionVersion.id.in_(qv_ids)
            )
        ).all()
    }

    score = 0
    review = []
    for qvid_str in att.question_version_ids:
        qv = qvs.get(qvid_str)
        if not qv:
            continue
        chosen = data.answers.get(qvid_str)
        correct = chosen is not None and chosen == qv.correct_index
        if correct:
            score += 1
        review.append(
            {
                "question_version_id": qvid_str,
                "chosen_index": chosen,
                "correct_index": qv.correct_index,
                "is_correct": correct,
                "explanation": qv.explanation,
            }
        )

    pct = (score / att.total_count * 100.0) if att.total_count > 0 else 0.0
    att.answers = data.answers
    att.score_count = score
    att.passed = pct >= 60.0
    att.status = "SUBMITTED"
    att.submitted_at = now_utc
    return {
        "attempt_id": str(att.id),
        "score_count": score,
        "total_count": att.total_count,
        "percentage": round(pct, 1),
        "passed": att.passed,
        "review": review,
    }


@router.post("/practical-mock-tests", status_code=201)
def record_practical_mock_test(
    data: PracticalMockTestInput, db: DB, m: Member, actor: Actor
):
    _require_perm(db, m, "learning.assess")
    pmt = PracticalMockTest(
        school_id=m.school_id,
        learner_id=data.learner_id,
        enrollment_id=data.enrollment_id,
        instructor_id=m.id,
        lesson_id=data.lesson_id,
        vehicle_category=data.vehicle_category,
        test_date=date.today(),
        criteria_results=data.criteria_results,
        overall_result=data.overall_result,
        feedback=data.feedback,
        recommended_extra_lessons=data.recommended_extra_lessons,
    )
    db.add(pmt)
    db.flush()
    audit(db, "learning.practical_mock_recorded", pmt, actor, m.school_id, result=data.overall_result)
    return {"id": str(pmt.id), "overall_result": pmt.overall_result}


@router.post("/readiness/evaluate/{learner_id}", status_code=201)
def evaluate_test_readiness(learner_id: UUID, db: DB, m: Member, actor: Actor):
    require(_can_access_learner_learning(db, m, learner_id), 403, "Access denied")
    comps = db.scalars(
        select(Competency).filter_by(school_id=m.school_id, active=True)
    ).all()
    assessments = db.scalars(
        select(LessonAssessment)
        .filter_by(school_id=m.school_id, learner_id=learner_id)
        .order_by(LessonAssessment.assessed_at.desc())
    ).all()
    latest: dict[UUID, LessonAssessment] = {}
    for a in assessments:
        if a.competency_id not in latest:
            latest[a.competency_id] = a

    latest_mock = db.scalar(
        select(TestAttempt)
        .filter_by(school_id=m.school_id, learner_id=learner_id, mode="mock", status="SUBMITTED")
        .order_by(TestAttempt.submitted_at.desc())
        .limit(1)
    )
    theory_ready = bool(latest_mock and latest_mock.passed)

    critical_comps = [c for c in comps if c.critical]
    unassessed_critical = [
        c.name
        for c in critical_comps
        if c.id not in latest or latest[c.id].proficiency_level == "NOT_ASSESSED"
    ]
    weak_critical = [
        c.name
        for c in critical_comps
        if c.id in latest
        and PROFICIENCY_ORDER.get(latest[c.id].proficiency_level, 0)
        < PROFICIENCY_ORDER["COMPETENT"]
    ]

    if not assessments and not latest_mock:
        status = "INSUFFICIENT_DATA"
        practical_ready = False
        rationale = "No practical assessments or mock theory tests recorded yet."
    elif unassessed_critical or weak_critical:
        status = "TRAINING_REQUIRED"
        practical_ready = False
        issues = unassessed_critical + weak_critical
        rationale = f"Critical practical competencies require training/assessment: {', '.join(issues[:4])}."
    elif not theory_ready:
        status = "APPROACHING_READY"
        practical_ready = True
        rationale = "Practical competencies meet threshold, but a passing theory mock test is still pending."
    else:
        status = "SCHOOL_ASSESSED_READY"
        practical_ready = True
        rationale = "All critical practical competencies assessed as competent and mock theory test passed (internal school assessment only)."

    ra = ReadinessAssessment(
        school_id=m.school_id,
        learner_id=learner_id,
        status=status,
        theory_ready=theory_ready,
        practical_ready=practical_ready,
        rationale=rationale,
        reviewed_by_member_id=m.id,
    )
    db.add(ra)
    db.flush()
    audit(db, "learning.readiness_evaluated", ra, actor, m.school_id, status=status)
    return {
        "id": str(ra.id),
        "status": status,
        "theory_ready": theory_ready,
        "practical_ready": practical_ready,
        "rationale": rationale,
    }


@router.post("/readiness/{readiness_id}/override")
def override_readiness(
    readiness_id: UUID, data: ReadinessOverrideInput, db: DB, m: Member, actor: Actor
):
    _require_perm(db, m, "learning.assess")
    ra = db.scalar(
        select(ReadinessAssessment).filter_by(school_id=m.school_id, id=readiness_id)
    )
    require(ra is not None, 404, "Readiness assessment not found")
    ra.status = data.status
    ra.override_reason = data.override_reason
    ra.reviewed_by_member_id = m.id
    audit(db, "learning.readiness_overridden", ra, actor, m.school_id, status=data.status)
    return {"id": str(ra.id), "status": ra.status}


@router.get("/learning/learners/paged")
def list_learning_learners_paged(
    db: DB,
    m: Member,
    q: str = Query("", max_length=120),
    readiness: str = Query("all"),
    pending_only: bool = Query(False),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
):
    _require_perm(db, m, "learning.read")
    r = roles(db, m)
    stmt = (
        select(Learner, User.name)
        .join(Membership, Membership.id == Learner.member_id)
        .join(User, User.id == Membership.user_id)
        .filter(Learner.school_id == m.school_id)
    )
    if not (r & {"owner", "admin", "office"}):
        if r & {"instructor"}:
            stmt = stmt.filter(Learner.instructor_id == m.id)
        elif r & {"parent"}:
            linked = db.scalars(
                select(Guardian.learner_id).filter_by(
                    school_id=m.school_id, guardian_member_id=m.id, active=True
                )
            ).all()
            stmt = stmt.filter(Learner.member_id.in_(linked)) if linked else stmt.filter(False)
        else:
            stmt = stmt.filter(Learner.member_id == m.id)

    if q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.filter((Learner.display_name.ilike(pat)) | (User.name.ilike(pat)))

    if readiness != "all":
        if readiness == "NOT_EVALUATED":
            all_ra = select(ReadinessAssessment.learner_id).filter_by(school_id=m.school_id)
            stmt = stmt.filter(~Learner.member_id.in_(all_ra))
        else:
            ra_sub = select(ReadinessAssessment.learner_id).filter_by(school_id=m.school_id, status=readiness)
            stmt = stmt.filter(Learner.member_id.in_(ra_sub))

    rows, meta = paginate_rows(db, stmt.order_by(User.name.asc(), Learner.member_id.asc()), page=page, page_size=page_size)
    if not rows:
        return {"items": [], **meta}

    learner_ids = [lr.member_id for lr, _ in rows]
    completed_lessons = db.execute(
        select(ScheduledLesson.learner_id, func.count(ScheduledLesson.id))
        .filter(
            ScheduledLesson.school_id == m.school_id,
            ScheduledLesson.learner_id.in_(learner_ids),
            ScheduledLesson.status == "COMPLETED",
        )
        .group_by(ScheduledLesson.learner_id)
    ).all()
    comp_map = {lid: cnt for lid, cnt in completed_lessons}

    assessed_lessons = db.execute(
        select(LessonAssessment.learner_id, func.count(func.distinct(LessonAssessment.lesson_id)))
        .filter(
            LessonAssessment.school_id == m.school_id,
            LessonAssessment.learner_id.in_(learner_ids),
        )
        .group_by(LessonAssessment.learner_id)
    ).all()
    ass_map = {lid: cnt for lid, cnt in assessed_lessons}

    readiness_rows = db.scalars(
        select(ReadinessAssessment)
        .filter(
            ReadinessAssessment.school_id == m.school_id,
            ReadinessAssessment.learner_id.in_(learner_ids),
        )
        .order_by(ReadinessAssessment.created.desc())
    ).all()
    readiness_map: dict[UUID, str] = {}
    for rr in readiness_rows:
        if rr.learner_id not in readiness_map:
            readiness_map[rr.learner_id] = rr.status

    items = []
    for lr, uname in rows:
        comp_cnt = comp_map.get(lr.member_id, 0)
        ass_cnt = ass_map.get(lr.member_id, 0)
        pending_cnt = max(0, comp_cnt - ass_cnt)
        r_status = readiness_map.get(lr.member_id, "NOT_EVALUATED")
        items.append(
            {
                "learner_id": str(lr.member_id),
                "name": lr.display_name or uname,
                "completed_lessons": comp_cnt,
                "assessed_lessons": ass_cnt,
                "pending_assessments": pending_cnt,
                "readiness_status": r_status,
            }
        )

    return {
        "items": items,
        **meta,
    }
