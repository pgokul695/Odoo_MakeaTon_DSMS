from datetime import date, datetime
import re
from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, select

from app.core.permissions import Actor, Member, member, roles
from app.core.security import audit, require
from app.db.models import (
    Instructor,
    InstructorAvailabilityException,
    InstructorQualification,
    InstructorShift,
    ResourceAvailabilityRestriction,
    ResourceDomainEvent,
)
from app.db.session import DB
from app.modules.notifications import notify

router = APIRouter(prefix="/schools/{school_id}/instructors")

TIME_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")


def _get_instructor(db: DB, school_id: UUID, instructor_id: UUID) -> Instructor:
    inst = db.scalar(
        select(Instructor).filter_by(school_id=school_id, member_id=instructor_id)
    )
    require(inst is not None, 404, "Instructor unavailable")
    return inst


class QualificationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    qualification_code: str = Field(min_length=2, max_length=40)
    vehicle_category: Literal["two_wheeler", "car", "simulator", "theory", "other"]
    valid_upto: date | None = None
    review_status: Literal["PENDING", "APPROVED", "REJECTED"] = "APPROVED"


class ShiftInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    day_of_week: int = Field(ge=0, le=6)
    start_time: str
    end_time: str
    shift_label: str | None = Field(None, max_length=40)

    @field_validator("start_time", "end_time")
    @classmethod
    def check_time(cls, v: str) -> str:
        if not TIME_RE.match(v):
            raise ValueError("Use HH:MM 24-hour format")
        return v


class ExceptionCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal[
        "planned_leave",
        "sick_leave",
        "emergency_absence",
        "temporary_unavailability",
        "custom_available",
    ]
    start_at: datetime
    end_at: datetime
    reason: str | None = Field(None, max_length=300)


class ExceptionReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approval_status: Literal["APPROVED", "REJECTED"]


@router.get("/{instructor_id}/availability")
def get_instructor_availability(instructor_id: UUID, db: DB, m: Member):
    require(roles(db, m) & {"owner", "admin", "office", "instructor"}, 403, "Access denied")
    inst = _get_instructor(db, m.school_id, instructor_id)
    quals = db.scalars(
        select(InstructorQualification).filter_by(
            school_id=m.school_id, instructor_id=inst.member_id
        )
    ).all()
    shifts = db.scalars(
        select(InstructorShift)
        .filter_by(school_id=m.school_id, instructor_id=inst.member_id, active=True)
        .order_by(InstructorShift.day_of_week.asc(), InstructorShift.start_time.asc())
    ).all()
    exceptions = db.scalars(
        select(InstructorAvailabilityException)
        .filter_by(school_id=m.school_id, instructor_id=inst.member_id)
        .order_by(InstructorAvailabilityException.start_at.desc())
        .limit(50)
    ).all()
    restrictions = db.scalars(
        select(ResourceAvailabilityRestriction).filter_by(
            school_id=m.school_id,
            resource_type="instructor",
            instructor_id=inst.member_id,
            active=True,
        )
    ).all()
    return {
        "instructor_id": str(inst.member_id),
        "engagement_status": inst.engagement_status,
        "gender": inst.gender,
        "licence_number": inst.licence_number,
        "licence_expiry": inst.licence_expiry,
        "licence_review_status": inst.licence_review_status,
        "qualifications": [
            {
                "id": str(q.id),
                "qualification_code": q.qualification_code,
                "vehicle_category": q.vehicle_category,
                "valid_upto": q.valid_upto,
                "review_status": q.review_status,
            }
            for q in quals
        ],
        "shifts": [
            {
                "id": str(s.id),
                "day_of_week": s.day_of_week,
                "start_time": s.start_time,
                "end_time": s.end_time,
                "shift_label": s.shift_label,
            }
            for s in shifts
        ],
        "exceptions": [
            {
                "id": str(ex.id),
                "kind": ex.kind,
                "start_at": ex.start_at,
                "end_at": ex.end_at,
                "reason": ex.reason,
                "approval_status": ex.approval_status,
            }
            for ex in exceptions
        ],
        "active_restrictions": [
            {
                "id": str(r.id),
                "reason_code": r.reason_code,
                "reason": r.reason,
                "start_at": r.start_at,
                "end_at": r.end_at,
            }
            for r in restrictions
        ],
    }


@router.post("/{instructor_id}/qualifications", status_code=201)
def add_qualification(
    instructor_id: UUID,
    data: QualificationInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    require(roles(db, m) & {"owner", "admin", "office"}, 403, "Staff authorization required")
    inst = _get_instructor(db, m.school_id, instructor_id)
    q = db.scalar(
        select(InstructorQualification).filter_by(
            school_id=m.school_id,
            instructor_id=inst.member_id,
            qualification_code=data.qualification_code.strip().upper(),
            vehicle_category=data.vehicle_category,
        )
    )
    if not q:
        q = InstructorQualification(
            school_id=m.school_id,
            instructor_id=inst.member_id,
            qualification_code=data.qualification_code.strip().upper(),
            vehicle_category=data.vehicle_category,
        )
        db.add(q)
    q.valid_upto = data.valid_upto
    q.review_status = data.review_status
    audit(db, "instructor.qualification_updated", inst, actor, m.school_id)
    return {"id": str(q.id)}


@router.put("/{instructor_id}/shifts")
def replace_shifts(
    instructor_id: UUID,
    shifts: list[ShiftInput],
    db: DB,
    m: Member,
    actor: Actor,
):
    r = roles(db, m)
    require(
        instructor_id == m.id or bool(r & {"owner", "admin", "office"}),
        403,
        "Cannot modify shifts for this instructor",
    )
    inst = _get_instructor(db, m.school_id, instructor_id)

    # Validate non-overlapping shifts on the same day
    by_day: dict[int, list[tuple[str, str]]] = {}
    for sh in shifts:
        require(sh.end_time > sh.start_time, 422, "Shift end_time must be after start_time")
        day_list = by_day.setdefault(sh.day_of_week, [])
        for existing_s, existing_e in day_list:
            require(
                sh.end_time <= existing_s or sh.start_time >= existing_e,
                409,
                f"Overlapping shifts on day {sh.day_of_week}",
            )
        day_list.append((sh.start_time, sh.end_time))

    db.execute(
        delete(InstructorShift).filter_by(
            school_id=m.school_id, instructor_id=inst.member_id
        )
    )
    for sh in shifts:
        db.add(
            InstructorShift(
                school_id=m.school_id,
                instructor_id=inst.member_id,
                day_of_week=sh.day_of_week,
                start_time=sh.start_time,
                end_time=sh.end_time,
                shift_label=sh.shift_label,
            )
        )
    db.add(
        ResourceDomainEvent(
            school_id=m.school_id,
            event_type="InstructorAvailabilityChanged",
            resource_type="instructor",
            resource_id=inst.member_id,
            payload={"shift_count": len(shifts)},
        )
    )
    audit(db, "instructor.shifts_updated", inst, actor, m.school_id, count=len(shifts))
    return {"ok": True, "count": len(shifts)}


@router.post("/{instructor_id}/exceptions", status_code=201)
def create_exception(
    instructor_id: UUID,
    data: ExceptionCreateInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    r = roles(db, m)
    privileged = bool(r & {"owner", "admin", "office"})
    require(
        instructor_id == m.id or privileged,
        403,
        "Cannot report availability exception for another instructor",
    )
    require(data.end_at > data.start_at, 422, "End time must be after start time")
    inst = _get_instructor(db, m.school_id, instructor_id)

    approval = "APPROVED" if privileged else "PENDING"
    ex = InstructorAvailabilityException(
        school_id=m.school_id,
        instructor_id=inst.member_id,
        kind=data.kind,
        start_at=data.start_at,
        end_at=data.end_at,
        reason=data.reason,
        approval_status=approval,
        reported_by_member_id=m.id,
        approved_by_member_id=m.id if privileged else None,
    )
    db.add(ex)
    db.flush()

    if approval == "APPROVED" and data.kind != "custom_available":
        db.add(
            ResourceAvailabilityRestriction(
                school_id=m.school_id,
                resource_type="instructor",
                instructor_id=inst.member_id,
                reason_code="leave" if "leave" in data.kind else "manual_block",
                reason=data.reason or data.kind.replace("_", " "),
                start_at=data.start_at,
                end_at=data.end_at,
                created_by_member_id=m.id,
            )
        )
        db.add(
            ResourceDomainEvent(
                school_id=m.school_id,
                event_type="InstructorAvailabilityChanged",
                resource_type="instructor",
                resource_id=inst.member_id,
                payload={"exception_id": str(ex.id)},
            )
        )
    audit(
        db,
        "instructor.exception_created",
        inst,
        actor,
        m.school_id,
        kind=data.kind,
        approval_status=approval,
    )
    return {"id": str(ex.id), "approval_status": approval}


@router.post("/exceptions/{exception_id}/review")
def review_exception(
    exception_id: UUID,
    data: ExceptionReviewInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    require(
        roles(db, m) & {"owner", "admin", "office"},
        403,
        "Only staff can approve or reject leave",
    )
    ex = db.scalar(
        select(InstructorAvailabilityException).filter_by(
            school_id=m.school_id, id=exception_id
        )
    )
    require(ex is not None, 404, "Availability exception unavailable")
    ex.approval_status = data.approval_status
    ex.approved_by_member_id = m.id
    if data.approval_status == "APPROVED" and ex.kind != "custom_available":
        db.add(
            ResourceAvailabilityRestriction(
                school_id=m.school_id,
                resource_type="instructor",
                instructor_id=ex.instructor_id,
                reason_code="leave" if "leave" in ex.kind else "manual_block",
                reason=ex.reason or ex.kind.replace("_", " "),
                start_at=ex.start_at,
                end_at=ex.end_at,
                created_by_member_id=m.id,
            )
        )
        db.add(
            ResourceDomainEvent(
                school_id=m.school_id,
                event_type="InstructorAvailabilityChanged",
                resource_type="instructor",
                resource_id=ex.instructor_id,
                payload={"exception_id": str(ex.id)},
            )
        )
        from app.modules.recovery import enqueue_recovery_for_resource

        enqueue_recovery_for_resource(
            db,
            m.school_id,
            "instructor_absence",
            "instructor",
            ex.instructor_id,
            ex.start_at,
            ex.end_at,
        )
    inst = _get_instructor(db, m.school_id, ex.instructor_id)
    audit(
        db,
        "instructor.exception_reviewed",
        inst,
        actor,
        m.school_id,
        status=data.approval_status,
    )
    reporter = member(db, m.school_id, ex.reported_by_member_id)
    notify(
        db,
        reporter.user_id,
        "instructor.leave_reviewed",
        f"Leave {data.approval_status.lower()}",
        f"Your {ex.kind.replace('_', ' ')} request was {data.approval_status.lower()}.",
        school_id=m.school_id,
        route="/availability",
    )
    return {"ok": True, "approval_status": ex.approval_status}
