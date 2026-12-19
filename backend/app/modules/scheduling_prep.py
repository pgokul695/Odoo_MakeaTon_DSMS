from datetime import date, datetime, timezone
from uuid import UUID

from fastapi import APIRouter
from sqlalchemy import select

from app.core.capabilities import effective_permissions
from app.core.permissions import Member
from app.core.security import require
from app.db.models import (
    Course,
    CourseActivityRequirement,
    EnrollmentEntitlement,
    Instructor,
    InstructorAvailabilityException,
    InstructorQualification,
    InstructorShift,
    Membership,
    ResourceAvailabilityRestriction,
    School,
    TrialRequest,
    User,
    Vehicle,
)
from app.db.session import DB
from app.modules.fleet import _compliance_status

router = APIRouter(prefix="/schools/{school_id}/scheduling")


@router.get("/resources")
def get_scheduling_resources(
    db: DB,
    m: Member,
    course_id: UUID | None = None,
    activity_type: str | None = None,
    target_date: date | None = None,
):
    perms = set(effective_permissions(db, m))
    require(
        "fleet.read" in perms or "availability.read" in perms,
        403,
        "Insufficient permissions to inspect scheduling resources",
    )

    school = db.scalar(select(School).filter_by(id=m.school_id))
    req_stmt = select(CourseActivityRequirement).filter_by(school_id=m.school_id)
    if course_id:
        req_stmt = req_stmt.filter(CourseActivityRequirement.course_id == course_id)
    if activity_type:
        req_stmt = req_stmt.filter(
            CourseActivityRequirement.activity_type == activity_type
        )
    reqs = db.scalars(req_stmt.order_by(CourseActivityRequirement.created)).all()

    inst_rows = db.execute(
        select(Instructor, Membership, User)
        .join(
            Membership,
            (Membership.school_id == Instructor.school_id)
            & (Membership.id == Instructor.member_id),
        )
        .join(User, User.id == Membership.user_id)
        .filter(Instructor.school_id == m.school_id, Membership.active.is_(True))
        .order_by(User.name)
    ).all()

    quals = db.scalars(
        select(InstructorQualification).filter_by(school_id=m.school_id)
    ).all()
    shifts = db.scalars(
        select(InstructorShift).filter_by(school_id=m.school_id, active=True)
    ).all()
    exceptions = db.scalars(
        select(InstructorAvailabilityException).filter(
            InstructorAvailabilityException.school_id == m.school_id,
            InstructorAvailabilityException.approval_status != "REJECTED",
        )
    ).all()
    restrictions = db.scalars(
        select(ResourceAvailabilityRestriction).filter_by(
            school_id=m.school_id, active=True
        )
    ).all()

    qual_map: dict[UUID, list[dict]] = {}
    for q in quals:
        qual_map.setdefault(q.instructor_id, []).append(
            {
                "vehicle_category": q.vehicle_category,
                "qualification_code": q.qualification_code,
                "review_status": q.review_status,
            }
        )

    shift_map: dict[UUID, list[dict]] = {}
    target_dow = target_date.weekday() if target_date else None
    for s in shifts:
        if target_dow is not None and s.day_of_week != target_dow:
            continue
        shift_map.setdefault(s.instructor_id, []).append(
            {
                "day_of_week": s.day_of_week,
                "start_time": s.start_time,
                "end_time": s.end_time,
                "shift_label": s.shift_label,
            }
        )

    exc_map: dict[UUID, list[dict]] = {}
    for ex in exceptions:
        if target_date is not None:
            if ex.start_at.date() > target_date or ex.end_at.date() < target_date:
                continue
        exc_map.setdefault(ex.instructor_id, []).append(
            {
                "kind": ex.kind,
                "approval_status": ex.approval_status,
                "start_at": ex.start_at,
                "end_at": ex.end_at,
            }
        )

    inst_restr_map: dict[UUID, list[str]] = {}
    veh_restr_map: dict[UUID, list[str]] = {}
    for r in restrictions:
        if r.instructor_id:
            inst_restr_map.setdefault(r.instructor_id, []).append(r.reason_code)
        if r.vehicle_id:
            veh_restr_map.setdefault(r.vehicle_id, []).append(r.reason_code)

    eligible_instructors = []
    for inst, _, u in inst_rows:
        i_restr = inst_restr_map.get(inst.member_id, [])
        i_exc = exc_map.get(inst.member_id, [])
        blocking_leave = any(
            e["kind"] != "custom_available"
            and e["approval_status"] in {"APPROVED", "PENDING"}
            for e in i_exc
        )
        eligible_now = (
            inst.engagement_status == "active"
            and not i_restr
            and (target_date is None or not blocking_leave)
        )
        eligible_instructors.append(
            {
                "instructor_id": str(inst.member_id),
                "name": inst.display_name or u.name,
                "gender": inst.gender,
                "engagement_status": inst.engagement_status,
                "licence_review_status": inst.licence_review_status,
                "vehicle_categories": inst.vehicle_categories or [],
                "qualifications": qual_map.get(inst.member_id, []),
                "shifts": shift_map.get(inst.member_id, []),
                "exceptions": i_exc,
                "active_restrictions": i_restr,
                "eligible_now": eligible_now,
            }
        )

    vehicles = db.scalars(
        select(Vehicle)
        .filter_by(school_id=m.school_id)
        .order_by(Vehicle.fleet_code)
    ).all()
    today = target_date or date.today()
    compatible_vehicles = []
    for v in vehicles:
        comp = _compliance_status(v, today=today)
        v_restr = veh_restr_map.get(v.id, [])
        eligible_now = (
            v.operational_status == "available"
            and comp != "expired"
            and not v_restr
        )
        compatible_vehicles.append(
            {
                "vehicle_id": str(v.id),
                "fleet_code": v.fleet_code,
                "registration_number": v.registration_number,
                "vehicle_category": v.vehicle_category,
                "dual_control": v.dual_control,
                "operational_status": v.operational_status,
                "compliance_status": comp,
                "active_restrictions": v_restr,
                "eligible_now": eligible_now,
            }
        )

    pending_trials = db.scalars(
        select(TrialRequest).filter(
            TrialRequest.school_id == m.school_id,
            TrialRequest.status.in_(["REQUESTED", "REVIEWING", "SCHEDULED"]),
        )
    ).all()

    entitlements = db.scalars(
        select(EnrollmentEntitlement).filter_by(school_id=m.school_id)
    ).all()

    return {
        "school_timezone": school.timezone if school else "Asia/Kolkata",
        "target_date": target_date,
        "course_requirements": [
            {
                "id": str(r.id),
                "course_id": str(r.course_id),
                "activity_type": r.activity_type,
                "session_count": r.session_count,
                "duration_minutes": r.duration_minutes,
                "vehicle_category": r.vehicle_category,
                "required_qualification": r.required_qualification,
                "resource_type": r.resource_type,
                "pickup_supported": r.pickup_supported,
                "consumes_entitlement": r.consumes_entitlement,
            }
            for r in reqs
        ],
        "eligible_instructors": eligible_instructors,
        "compatible_vehicles": compatible_vehicles,
        "pending_trial_requests_count": len(pending_trials),
        "active_entitlements_count": sum(
            1
            for e in entitlements
            if (e.purchased_count + e.adjusted_count - e.consumed_count) > 0
        ),
    }
