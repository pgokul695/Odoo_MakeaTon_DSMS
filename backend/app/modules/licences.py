from datetime import date, datetime, timedelta, timezone
from html import escape
from typing import Literal
from uuid import UUID

from dateutil.relativedelta import relativedelta
from fastapi import APIRouter, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select

from app.core.capabilities import effective_permissions
from app.core.pagination import paginate_scalars, resolve_sort
from app.core.permissions import Actor, Member, member, roles
from app.core.security import audit, require
from app.db.models import (
    DrivingTestAttempt,
    Enrollment,
    Guardian,
    Learner,
    LearnerFeedback,
    LessonRecommendation,
    LicenceJourney,
    LicenceStatusHistory,
    Membership,
    RTOAppointment,
    ScheduledLesson,
    School,
    TrainingCertificate,
    User,
    Vehicle,
)
from app.db.session import DB
from app.modules.notifications import notify
from app.modules.scheduling import LessonCreateInput, create_lesson_booking

router = APIRouter(prefix="/schools/{school_id}")

LICENCE_STAGES = {
    "DOCUMENTS_PENDING",
    "APPLICATION_PREPARATION",
    "APPLICATION_SUBMITTED",
    "LL_TEST_PENDING",
    "LEARNER_LICENCE_ISSUED",
    "WAITING_FOR_DL_ELIGIBILITY",
    "DRIVING_TEST_PENDING",
    "DRIVING_TEST_BOOKED",
    "DRIVING_TEST_RESULT_PENDING",
    "DRIVING_TEST_PASSED",
    "LICENCE_COMPLETED",
}


def _require_perm(db: DB, m: Member, perm: str) -> None:
    require(perm in effective_permissions(db, m), 403, "Insufficient licence permissions")


def _can_access_learner(db: DB, m: Member, learner_id: UUID) -> bool:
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


def _compute_ll_dates(
    issue_date: date | None,
    explicit_expiry: date | None,
    waiting_days: int,
    validity_months: int,
) -> tuple[date | None, date | None]:
    if not issue_date:
        return explicit_expiry, None
    expiry = explicit_expiry or (issue_date + relativedelta(months=validity_months))
    earliest_dl = issue_date + timedelta(days=waiting_days)
    return expiry, earliest_dl


def _serialize_journey(j: LicenceJourney, learner_name: str | None = None) -> dict:
    today = date.today()
    ll_expiring_soon = bool(
        j.ll_expiry_date and today <= j.ll_expiry_date <= today + timedelta(days=30)
    )
    ll_expired = bool(j.ll_expiry_date and j.ll_expiry_date < today)
    dl_eligible_now = bool(
        j.dl_earliest_eligible_date
        and j.dl_earliest_eligible_date <= today
        and not ll_expired
    )
    return {
        "id": str(j.id),
        "learner_id": str(j.learner_id),
        "learner_name": learner_name,
        "enrollment_id": str(j.enrollment_id) if j.enrollment_id else None,
        "vehicle_category": j.vehicle_category,
        "journey_type": j.journey_type,
        "stage": j.stage,
        "ll_number": j.ll_number,
        "ll_issue_date": j.ll_issue_date,
        "ll_expiry_date": j.ll_expiry_date,
        "dl_earliest_eligible_date": j.dl_earliest_eligible_date,
        "ll_expiring_soon": ll_expiring_soon,
        "ll_expired": ll_expired,
        "dl_eligible_now": dl_eligible_now,
        "application_number": j.application_number,
        "source_type": j.source_type,
        "synthetic": j.synthetic,
        "notes": j.notes,
        "updated": j.updated,
    }


class LicenceJourneyCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    learner_id: UUID
    enrollment_id: UUID | None = None
    vehicle_category: str = Field("car", max_length=32)
    journey_type: Literal["new_ll_and_dl", "existing_ll_to_dl", "refresher_existing_dl"] = "new_ll_and_dl"
    stage: str = "DOCUMENTS_PENDING"
    ll_number: str | None = Field(None, max_length=40)
    ll_issue_date: date | None = None
    ll_expiry_date: date | None = None
    ll_waiting_days_rule: int = Field(30, ge=0, le=180)
    ll_validity_months_rule: int = Field(6, ge=1, le=24)
    application_number: str | None = Field(None, max_length=64)
    source_type: str = Field("MANUAL_ENTRY", max_length=40)
    synthetic: bool = False
    notes: str | None = Field(None, max_length=1000)


class LicenceJourneyUpdateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stage: str | None = None
    ll_number: str | None = Field(None, max_length=40)
    ll_issue_date: date | None = None
    ll_expiry_date: date | None = None
    application_number: str | None = Field(None, max_length=64)
    notes: str | None = Field(None, max_length=1000)


class RTOAppointmentCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    journey_id: UUID
    appointment_ref: str | None = Field(None, max_length=64)
    appointment_at: datetime
    rto_location: str = Field(..., min_length=2, max_length=160)
    test_category: Literal["LL", "DL"] = "DL"
    vehicle_id: UUID | None = None
    instructor_id: UUID | None = None
    duration_minutes: int = Field(60, ge=30, le=180)
    source_type: str = Field("MANUAL_ENTRY", max_length=40)
    synthetic: bool = False


class DrivingTestOutcomeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    journey_id: UUID
    appointment_id: UUID | None = None
    test_date: date
    outcome: Literal["AWAITING_RESULT", "PASSED", "FAILED", "ABSENT", "CANCELLED"]
    observations: str | None = Field(None, max_length=1000)
    recommended_extra_lessons: int = Field(0, ge=0, le=20)
    source_type: str = Field("MANUAL_ENTRY", max_length=40)
    synthetic: bool = False


class CertificateCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    learner_id: UUID
    enrollment_id: UUID | None = None
    certificate_type: Literal["school_completion", "form_5_register", "form_14_register"] = "school_completion"


class FeedbackCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enrollment_id: UUID | None = None
    rating: int | None = Field(None, ge=1, le=5)
    categories: list[str] = Field(default_factory=list)
    comments: str | None = Field(None, max_length=1000)


@router.get("/licence-journeys")
def list_licence_journeys(
    db: DB, m: Member, stage: str = "", expiring_only: bool = False
):
    r = roles(db, m)
    stmt = select(LicenceJourney).filter_by(school_id=m.school_id)
    if r & {"owner", "admin", "office", "instructor"}:
        pass
    elif "student" in r:
        stmt = stmt.filter(LicenceJourney.learner_id == m.id)
    elif "parent" in r:
        linked = list(
            db.scalars(
                select(Guardian.learner_id).filter_by(
                    school_id=m.school_id, parent_id=m.id, active=True
                )
            ).all()
        )
        stmt = stmt.filter(LicenceJourney.learner_id.in_(linked)) if linked else stmt.filter(False)
    else:
        require(False, 403, "Access denied")

    if stage:
        stmt = stmt.filter(LicenceJourney.stage == stage)
    rows = db.scalars(stmt.order_by(LicenceJourney.updated.desc())).all()
    l_ids = list({j.learner_id for j in rows})
    names = (
        {
            mem.id: u.name
            for mem, u in db.execute(
                select(Membership, User)
                .join(User, User.id == Membership.user_id)
                .filter(Membership.school_id == m.school_id, Membership.id.in_(l_ids))
            ).all()
        }
        if l_ids
        else {}
    )
    items = [_serialize_journey(j, names.get(j.learner_id)) for j in rows]
    if expiring_only:
        items = [i for i in items if i["ll_expiring_soon"] or i["ll_expired"]]
    return {"items": items}


@router.get("/licence-journeys/paged")
def list_licence_journeys_paged(
    db: DB,
    m: Member,
    q: str = Query("", max_length=120),
    stage: str = Query("all"),
    expiring_only: bool = Query(False),
    sort_by: Literal["updated", "ll_expiry", "stage"] = Query("updated"),
    sort_dir: Literal["asc", "desc"] = Query("desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
):
    r = roles(db, m)
    stmt = select(LicenceJourney).filter_by(school_id=m.school_id)
    if r & {"owner", "admin", "office", "instructor"}:
        pass
    elif "student" in r:
        stmt = stmt.filter(LicenceJourney.learner_id == m.id)
    elif "parent" in r:
        linked = list(
            db.scalars(
                select(Guardian.learner_id).filter_by(
                    school_id=m.school_id, parent_id=m.id, active=True
                )
            ).all()
        )
        stmt = stmt.filter(LicenceJourney.learner_id.in_(linked)) if linked else stmt.filter(False)
    else:
        require(False, 403, "Access denied")

    if stage and stage != "all":
        stmt = stmt.filter(LicenceJourney.stage == stage)
    if expiring_only:
        soon = date.today() + timedelta(days=30)
        stmt = stmt.filter(LicenceJourney.ll_expiry_date.is_not(None), LicenceJourney.ll_expiry_date <= soon)
    if q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.filter(
            or_(
                LicenceJourney.ll_number.ilike(pat),
                LicenceJourney.application_number.ilike(pat),
                LicenceJourney.stage.ilike(pat),
            )
        )

    p_col, s_col = resolve_sort(
        sort_by,
        sort_dir,
        {
            "updated": LicenceJourney.updated,
            "ll_expiry": LicenceJourney.ll_expiry_date,
            "stage": LicenceJourney.stage,
        },
        "updated",
        LicenceJourney.id,
    )
    rows, meta = paginate_scalars(db, stmt.order_by(p_col, s_col), page=page, page_size=page_size)
    l_ids = list({j.learner_id for j in rows})
    names = (
        {
            mem.id: u.name
            for mem, u in db.execute(
                select(Membership, User)
                .join(User, User.id == Membership.user_id)
                .filter(Membership.school_id == m.school_id, Membership.id.in_(l_ids))
            ).all()
        }
        if l_ids
        else {}
    )
    return {
        "items": [_serialize_journey(j, names.get(j.learner_id)) for j in rows],
        **meta,
    }


@router.post("/licence-journeys", status_code=201)
def create_licence_journey(
    data: LicenceJourneyCreateInput, db: DB, m: Member, actor: Actor
):
    _require_perm(db, m, "licences.manage")
    require(data.stage in LICENCE_STAGES, 422, "Invalid licence journey stage")
    member(db, m.school_id, data.learner_id)
    expiry, earliest_dl = _compute_ll_dates(
        data.ll_issue_date,
        data.ll_expiry_date,
        data.ll_waiting_days_rule,
        data.ll_validity_months_rule,
    )
    j = LicenceJourney(
        school_id=m.school_id,
        learner_id=data.learner_id,
        enrollment_id=data.enrollment_id,
        vehicle_category=data.vehicle_category,
        journey_type=data.journey_type,
        stage=data.stage,
        ll_number=data.ll_number,
        ll_issue_date=data.ll_issue_date,
        ll_expiry_date=expiry,
        dl_earliest_eligible_date=earliest_dl,
        ll_waiting_days_rule=data.ll_waiting_days_rule,
        ll_validity_months_rule=data.ll_validity_months_rule,
        application_number=data.application_number,
        source_type=data.source_type,
        synthetic=data.synthetic,
        coordinator_member_id=m.id,
        notes=data.notes,
    )
    db.add(j)
    db.flush()
    db.add(
        LicenceStatusHistory(
            school_id=m.school_id,
            journey_id=j.id,
            from_stage=None,
            to_stage=j.stage,
            changed_by_member_id=m.id,
            note="Journey created",
        )
    )
    audit(db, "licence.journey_created", j, actor, m.school_id, stage=j.stage)
    return _serialize_journey(j)


@router.patch("/licence-journeys/{journey_id}")
def update_licence_journey(
    journey_id: UUID,
    data: LicenceJourneyUpdateInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_perm(db, m, "licences.manage")
    j = db.scalar(
        select(LicenceJourney).filter_by(school_id=m.school_id, id=journey_id)
    )
    require(j is not None, 404, "Licence journey not found")
    old_stage = j.stage
    if data.stage is not None:
        require(data.stage in LICENCE_STAGES, 422, "Invalid licence stage")
        j.stage = data.stage
    for f in ("ll_number", "ll_issue_date", "ll_expiry_date", "application_number", "notes"):
        if f in data.model_fields_set:
            setattr(j, f, getattr(data, f))
    if "ll_issue_date" in data.model_fields_set or "ll_expiry_date" in data.model_fields_set:
        j.ll_expiry_date, j.dl_earliest_eligible_date = _compute_ll_dates(
            j.ll_issue_date,
            j.ll_expiry_date,
            j.ll_waiting_days_rule,
            j.ll_validity_months_rule,
        )
    if data.stage and data.stage != old_stage:
        db.add(
            LicenceStatusHistory(
                school_id=m.school_id,
                journey_id=j.id,
                from_stage=old_stage,
                to_stage=j.stage,
                changed_by_member_id=m.id,
            )
        )
    audit(db, "licence.journey_updated", j, actor, m.school_id, stage=j.stage)
    return _serialize_journey(j)


@router.post("/rto-appointments", status_code=201)
def schedule_rto_appointment(
    data: RTOAppointmentCreateInput, db: DB, m: Member, actor: Actor
):
    _require_perm(db, m, "licences.manage")
    j = db.scalar(
        select(LicenceJourney).filter_by(school_id=m.school_id, id=data.journey_id)
    )
    require(j is not None, 404, "Licence journey not found")
    school = db.scalar(select(School).filter_by(id=m.school_id))
    require(school is not None, 404, "School not found")

    appt_date = data.appointment_at.date()
    if data.test_category == "DL":
        if j.dl_earliest_eligible_date is not None:
            require(
                appt_date >= j.dl_earliest_eligible_date,
                409,
                f"Driving test cannot be scheduled before eligibility date {j.dl_earliest_eligible_date.isoformat()}",
            )
        if j.ll_expiry_date is not None:
            require(
                appt_date <= j.ll_expiry_date,
                409,
                f"Learner licence expires on {j.ll_expiry_date.isoformat()} before appointment",
            )

    # Prefer familiar training vehicle if not explicitly specified
    pref_veh = data.vehicle_id
    if pref_veh is None and data.test_category == "DL":
        last_lesson = db.scalar(
            select(ScheduledLesson)
            .filter(
                ScheduledLesson.school_id == m.school_id,
                ScheduledLesson.learner_id == j.learner_id,
                ScheduledLesson.vehicle_id.is_not(None),
                ScheduledLesson.status == "COMPLETED",
            )
            .order_by(ScheduledLesson.planned_start_at.desc())
            .limit(1)
        )
        if last_lesson:
            pref_veh = last_lesson.vehicle_id

    lesson = create_lesson_booking(
        db,
        school,
        m,
        actor,
        LessonCreateInput(
            learner_id=j.learner_id,
            enrollment_id=j.enrollment_id,
            activity_type="actual_driving_test_vehicle",
            planned_start_at=data.appointment_at,
            duration_minutes=data.duration_minutes,
            instructor_id=data.instructor_id,
            vehicle_id=pref_veh,
            pickup_label=data.rto_location,
        ),
        booking_source="rto_test_coordination",
        skip_entitlement_reserve=True,
    )

    appt = RTOAppointment(
        school_id=m.school_id,
        journey_id=j.id,
        learner_id=j.learner_id,
        appointment_ref=data.appointment_ref,
        appointment_at=data.appointment_at,
        rto_location=data.rto_location,
        test_category=data.test_category,
        scheduled_lesson_id=lesson.id,
        vehicle_id=lesson.vehicle_id,
        instructor_id=lesson.instructor_id,
        status="SCHEDULED",
        source_type=data.source_type,
        synthetic=data.synthetic,
    )
    db.add(appt)
    db.flush()
    if data.test_category == "DL":
        j.stage = "DRIVING_TEST_BOOKED"
    audit(db, "licence.rto_appointment_scheduled", appt, actor, m.school_id)
    return {
        "id": str(appt.id),
        "scheduled_lesson_id": str(lesson.id),
        "vehicle_id": str(lesson.vehicle_id) if lesson.vehicle_id else None,
        "instructor_id": str(lesson.instructor_id) if lesson.instructor_id else None,
    }


@router.post("/driving-tests", status_code=201)
def record_driving_test_outcome(
    data: DrivingTestOutcomeInput, db: DB, m: Member, actor: Actor
):
    _require_perm(db, m, "licences.manage")
    j = db.scalar(
        select(LicenceJourney).filter_by(school_id=m.school_id, id=data.journey_id)
    )
    require(j is not None, 404, "Licence journey not found")

    prev_attempts = db.scalars(
        select(DrivingTestAttempt).filter_by(
            school_id=m.school_id, journey_id=j.id
        )
    ).all()
    prev_valid = [a for a in prev_attempts if a.outcome in {"PASSED", "FAILED"}]
    is_valid_outcome = data.outcome in {"PASSED", "FAILED"}
    is_first_valid = is_valid_outcome and len(prev_valid) == 0

    att = DrivingTestAttempt(
        school_id=m.school_id,
        journey_id=j.id,
        appointment_id=data.appointment_id,
        learner_id=j.learner_id,
        attempt_number=len(prev_attempts) + 1,
        test_date=data.test_date,
        outcome=data.outcome,
        is_first_valid_attempt=is_first_valid,
        observations=data.observations,
        recommended_extra_lessons=data.recommended_extra_lessons,
        source_type=data.source_type,
        synthetic=data.synthetic,
        recorded_by_member_id=m.id,
    )
    db.add(att)
    db.flush()

    if data.outcome == "PASSED":
        j.stage = "DRIVING_TEST_PASSED"
    elif data.outcome == "FAILED":
        j.stage = "DRIVING_TEST_PENDING"
        extra_n = data.recommended_extra_lessons or 2
        db.add(
            LessonRecommendation(
                school_id=m.school_id,
                learner_id=j.learner_id,
                enrollment_id=j.enrollment_id,
                recommended_activity_type="extra_lesson",
                focus_competency_codes=[],
                reason=f"Driving test follow-up: {data.observations or 'Practice recommended'} ({extra_n} extra lessons suggested).",
                priority=1,
                status="SUGGESTED",
            )
        )
        lr_m = member(db, m.school_id, j.learner_id)
        notify(
            db,
            lr_m.user_id,
            "licence.test_followup",
            "Driving test follow-up training recommended",
            f"Recommended {extra_n} refresher/extra lessons before rebooking your driving test.",
            school_id=m.school_id,
            route="/learning",
            entity_type="licence_journeys",
            entity_id=j.id,
        )

    audit(db, "licence.driving_test_recorded", att, actor, m.school_id, outcome=data.outcome)
    return {"id": str(att.id), "outcome": att.outcome, "journey_stage": j.stage}


@router.get("/licences/analytics")
def licence_analytics(db: DB, m: Member):
    _require_perm(db, m, "licences.read")
    journeys = db.scalars(select(LicenceJourney).filter_by(school_id=m.school_id)).all()
    attempts = db.scalars(select(DrivingTestAttempt).filter_by(school_id=m.school_id)).all()

    first_valid = [
        a
        for a in attempts
        if a.is_first_valid_attempt and a.outcome in {"PASSED", "FAILED"}
    ]
    first_passed = sum(1 for a in first_valid if a.outcome == "PASSED")
    first_pass_rate = (
        round((first_passed / len(first_valid)) * 100.0, 1) if first_valid else None
    )
    today = date.today()
    expiring_ll = sum(
        1
        for j in journeys
        if j.ll_expiry_date and today <= j.ll_expiry_date <= today + timedelta(days=30)
    )
    return {
        "total_journeys": len(journeys),
        "expiring_ll_count": expiring_ll,
        "first_valid_attempts_count": len(first_valid),
        "first_attempt_pass_rate_pct": first_pass_rate,
    }


@router.post("/certificates", status_code=201)
def issue_training_certificate(
    data: CertificateCreateInput, db: DB, m: Member, actor: Actor
):
    _require_perm(db, m, "licences.manage")
    school = db.scalar(select(School).filter_by(id=m.school_id))
    lr_m = member(db, m.school_id, data.learner_id)
    u = db.scalar(select(User).filter_by(id=lr_m.user_id))
    completed_count = len(
        db.scalars(
            select(ScheduledLesson.id).filter_by(
                school_id=m.school_id, learner_id=data.learner_id, status="COMPLETED"
            )
        ).all()
    )
    cnt = (
        db.scalar(
            select(func.count(TrainingCertificate.id)).filter_by(school_id=m.school_id)
        )
        or 0
    )
    cert_no = f"CERT-{cnt + 1:05d}"
    cert = TrainingCertificate(
        school_id=m.school_id,
        certificate_number=cert_no,
        learner_id=data.learner_id,
        enrollment_id=data.enrollment_id,
        certificate_type=data.certificate_type,
        issued_date=date.today(),
        issued_by_member_id=m.id,
        snapshot_json={
            "school_name": school.name if school else "",
            "learner_name": u.name if u else "",
            "completed_lessons": completed_count,
            "disclaimer": "Internal school training record; not a government-issued driving licence.",
        },
    )
    db.add(cert)
    db.flush()
    audit(db, "licence.certificate_issued", cert, actor, m.school_id, cert_no=cert_no)
    return {"id": str(cert.id), "certificate_number": cert_no}


@router.get("/certificates/{cert_id}/document", response_class=HTMLResponse)
def get_certificate_html(cert_id: UUID, db: DB, m: Member):
    cert = db.scalar(
        select(TrainingCertificate).filter_by(school_id=m.school_id, id=cert_id)
    )
    require(cert is not None, 404, "Certificate not found")
    require(_can_access_learner(db, m, cert.learner_id), 403, "Access denied")
    snap = cert.snapshot_json or {}
    return HTMLResponse(
        f"<html><body><h1>{escape(str(snap.get('school_name', 'Driving School')))} — "
        f"{escape(cert.certificate_type.replace('_', ' ').title())} ({escape(cert.certificate_number)})</h1>"
        f"<p>Learner: <strong>{escape(str(snap.get('learner_name', '')))}</strong></p>"
        f"<p>Completed Practical Lessons: {int(snap.get('completed_lessons', 0))} · Issued: {cert.issued_date}</p>"
        f"<p><em>{escape(str(snap.get('disclaimer', '')))}</em></p></body></html>"
    )


@router.post("/feedback", status_code=201)
def submit_learner_feedback(
    data: FeedbackCreateInput, db: DB, m: Member, actor: Actor
):
    fb = LearnerFeedback(
        school_id=m.school_id,
        learner_id=m.id,
        enrollment_id=data.enrollment_id,
        rating=data.rating,
        categories=data.categories,
        comments=data.comments,
    )
    db.add(fb)
    db.flush()
    audit(db, "learning.feedback_submitted", fb, actor, m.school_id, rating=data.rating)
    return {"id": str(fb.id), "ok": True}
