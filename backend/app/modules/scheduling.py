from datetime import date, datetime, time, timedelta, timezone
import math
from typing import Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.capabilities import effective_permissions
from app.core.pagination import paginate_scalars, resolve_sort
from app.core.permissions import Actor, Member, member, roles
from app.core.preferences import (
    InstructorPreference,
    instructor_matches_preference,
    is_learner_eligible_for_woman_preference,
    resolve_effective_preference,
    validate_preference_eligibility,
)
from app.core.security import audit, lock, require
from app.core.vehicle_compatibility import (
    instructor_supports_vehicle,
    is_vehicle_compatible,
)
from app.db.models import (
    Course,
    Enrollment,
    EnrollmentEntitlement,
    EntitlementAdjustment,
    Guardian,
    Instructor,
    InstructorAvailabilityException,
    InstructorQualification,
    InstructorShift,
    Learner,
    LessonStatusHistory,
    Membership,
    ResourceAvailabilityRestriction,
    ResourceReservation,
    ScheduledLesson,
    ScheduledReminder,
    ScheduleRecoveryCase,
    School,
    TrialRequest,
    User,
    Vehicle,
)
from app.db.session import DB
from app.integrations.routing import CachedRoutingService, GeoPoint
from app.modules.notifications import notify

router = APIRouter(prefix="/schools/{school_id}")

PRACTICAL_ACTIVITIES = {
    "practical_driving",
    "practical_riding",
    "refresher_lesson",
    "extra_lesson",
    "trial_lesson",
    "mock_driving_test",
    "actual_driving_test_vehicle",
}


def _require_perm(db: DB, m: Member, perm: str) -> None:
    require(perm in effective_permissions(db, m), 403, "Insufficient scheduling permissions")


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


def _serialize_lesson(
    l: ScheduledLesson,
    learner_name: str | None = None,
    instructor_name: str | None = None,
    vehicle_label: str | None = None,
    hide_private_locations: bool = False,
) -> dict:
    return {
        "id": str(l.id),
        "lesson_code": l.lesson_code,
        "activity_type": l.activity_type,
        "booking_source": l.booking_source,
        "status": l.status,
        "planned_start_at": l.planned_start_at,
        "planned_end_at": l.planned_end_at,
        "actual_start_at": l.actual_start_at,
        "actual_end_at": l.actual_end_at,
        "learner_id": str(l.learner_id),
        "learner_name": learner_name,
        "enrollment_id": str(l.enrollment_id) if l.enrollment_id else None,
        "trial_request_id": str(l.trial_request_id) if l.trial_request_id else None,
        "instructor_id": str(l.instructor_id) if l.instructor_id else None,
        "instructor_name": instructor_name,
        "vehicle_id": str(l.vehicle_id) if l.vehicle_id else None,
        "vehicle_label": vehicle_label,
        "group_session_id": str(l.group_session_id) if l.group_session_id else None,
        "max_participants": l.max_participants,
        "pickup_label": None if hide_private_locations else l.pickup_label,
        "pickup_lat": None if hide_private_locations else l.pickup_lat,
        "pickup_lon": None if hide_private_locations else l.pickup_lon,
        "dropoff_label": None if hide_private_locations else l.dropoff_label,
        "dropoff_estimated": l.dropoff_estimated,
        "cancellation_hours_snapshot": l.cancellation_hours_snapshot,
        "entitlement_reserved": l.entitlement_reserved,
        "entitlement_consumed": l.entitlement_consumed,
        "locked": l.locked,
        "schedule_version": l.schedule_version,
        "rescheduled_from_lesson_id": str(l.rescheduled_from_lesson_id)
        if l.rescheduled_from_lesson_id
        else None,
        "cancellation_reason": l.cancellation_reason,
        "cancelled_by_category": l.cancelled_by_category,
        "execution_notes": l.execution_notes,
        "instructor_preference_snapshot": l.instructor_preference_snapshot,
        "preference_exception_accepted": l.preference_exception_accepted,
        "preference_exception_note": l.preference_exception_note,
        "created": l.created,
    }


def _travel_minutes_between(
    db: DB,
    p1: GeoPoint | None,
    p2: GeoPoint | None,
    profile: str = "driving",
) -> int:
    if p1 is None or p2 is None or p1.key == p2.key:
        return 0
    svc = CachedRoutingService()
    mat = svc.get_matrix(db, [p1, p2], profile=profile)
    dur_s = mat.durations_s[0][1]
    if dur_s is None:
        return 9999
    return math.ceil(dur_s / 60.0)


def _check_adjacent_travel(
    db: DB,
    school: School,
    resource_type: str,
    resource_id: UUID,
    start_at: datetime,
    end_at: datetime,
    pickup_pt: GeoPoint | None,
    dropoff_pt: GeoPoint | None,
    profile: str,
    exclude_lesson_id: UUID | None = None,
) -> None:
    turnaround = timedelta(minutes=school.default_turnaround_minutes)
    col_attr = (
        ScheduledLesson.instructor_id
        if resource_type == "instructor"
        else ScheduledLesson.vehicle_id
    )
    active_statuses = ["CONFIRMED", "CHECK_IN_PENDING", "IN_PROGRESS"]
    prev_stmt = select(ScheduledLesson).filter(
        ScheduledLesson.school_id == school.id,
        col_attr == resource_id,
        ScheduledLesson.status.in_(active_statuses),
        ScheduledLesson.planned_end_at <= start_at,
    )
    next_stmt = select(ScheduledLesson).filter(
        ScheduledLesson.school_id == school.id,
        col_attr == resource_id,
        ScheduledLesson.status.in_(active_statuses),
        ScheduledLesson.planned_start_at >= end_at,
    )
    if exclude_lesson_id:
        prev_stmt = prev_stmt.filter(ScheduledLesson.id != exclude_lesson_id)
        next_stmt = next_stmt.filter(ScheduledLesson.id != exclude_lesson_id)

    prev_l = db.scalar(prev_stmt.order_by(ScheduledLesson.planned_end_at.desc()).limit(1))
    if prev_l and prev_l.planned_end_at.date() == start_at.date():
        p_lat = prev_l.dropoff_lat if prev_l.dropoff_lat is not None else prev_l.pickup_lat
        p_lon = prev_l.dropoff_lon if prev_l.dropoff_lon is not None else prev_l.pickup_lon
        prev_pt = GeoPoint(p_lat, p_lon) if p_lat is not None and p_lon is not None else None
        t_min = _travel_minutes_between(db, prev_pt, pickup_pt, profile=profile)
        require(
            prev_l.planned_end_at + turnaround + timedelta(minutes=t_min) <= start_at,
            409,
            f"Insufficient travel/turnaround time ({t_min}m travel + {school.default_turnaround_minutes}m buffer) after previous {resource_type} lesson",
        )

    next_l = db.scalar(next_stmt.order_by(ScheduledLesson.planned_start_at.asc()).limit(1))
    if next_l and next_l.planned_start_at.date() == end_at.date():
        next_pt = (
            GeoPoint(next_l.pickup_lat, next_l.pickup_lon)
            if next_l.pickup_lat is not None and next_l.pickup_lon is not None
            else None
        )
        t_min = _travel_minutes_between(db, dropoff_pt, next_pt, profile=profile)
        require(
            end_at + turnaround + timedelta(minutes=t_min) <= next_l.planned_start_at,
            409,
            f"Insufficient travel/turnaround time ({t_min}m travel + {school.default_turnaround_minutes}m buffer) before next {resource_type} lesson",
        )


def _validate_instructor_and_vehicle(
    db: DB,
    school: School,
    instructor_id: UUID | None,
    vehicle_id: UUID | None,
    start_at: datetime,
    end_at: datetime,
    activity_type: str,
    pickup_pt: GeoPoint | None,
    dropoff_pt: GeoPoint | None,
    exclude_lesson_id: UUID | None = None,
    require_dual_control: bool = False,
) -> tuple[Instructor | None, Vehicle | None]:
    tz = ZoneInfo(school.timezone)
    local_start = start_at.astimezone(tz)
    local_end = end_at.astimezone(tz)
    require(
        local_start.date() == local_end.date(),
        422,
        "Lessons cannot span across midnight in school timezone",
    )

    op_sh, op_sm = map(int, school.operating_start_time.split(":"))
    op_eh, op_em = map(int, school.operating_end_time.split(":"))
    start_hm = local_start.hour * 60 + local_start.minute
    end_hm = local_end.hour * 60 + local_end.minute
    require(
        start_hm >= op_sh * 60 + op_sm and end_hm <= op_eh * 60 + op_em,
        422,
        f"Lesson must fall within school operating hours ({school.operating_start_time}–{school.operating_end_time})",
    )

    inst: Instructor | None = None
    veh: Vehicle | None = None
    is_practical = activity_type in PRACTICAL_ACTIVITIES

    if is_practical:
        require(instructor_id is not None, 422, "Instructor is required for practical lessons")
        require(vehicle_id is not None, 422, "Vehicle is required for practical lessons")

    if instructor_id is not None:
        inst = db.scalar(
            select(Instructor).filter_by(school_id=school.id, member_id=instructor_id)
        )
        require(inst is not None, 404, "Instructor not found")
        mem = member(db, school.id, instructor_id)
        require(mem.active and inst.engagement_status == "active", 409, "Instructor is not active")

        inst_restr = db.scalar(
            select(ResourceAvailabilityRestriction.id).filter(
                ResourceAvailabilityRestriction.school_id == school.id,
                ResourceAvailabilityRestriction.instructor_id == instructor_id,
                ResourceAvailabilityRestriction.active.is_(True),
                ResourceAvailabilityRestriction.start_at < end_at,
                (
                    ResourceAvailabilityRestriction.end_at.is_(None)
                    | (ResourceAvailabilityRestriction.end_at > start_at)
                ),
            )
        )
        require(inst_restr is None, 409, "Instructor has an active availability restriction")

        # Shift check (if instructor has shifts configured for that weekday)
        dow = local_start.weekday()
        shifts = db.scalars(
            select(InstructorShift).filter_by(
                school_id=school.id, instructor_id=instructor_id, day_of_week=dow, active=True
            )
        ).all()
        if shifts:
            fits_shift = any(
                (int(s.start_time.split(":")[0]) * 60 + int(s.start_time.split(":")[1])) <= start_hm
                and end_hm <= (int(s.end_time.split(":")[0]) * 60 + int(s.end_time.split(":")[1]))
                for s in shifts
            )
            require(fits_shift, 409, "Requested time is outside instructor's working shifts")

        leave = db.scalar(
            select(InstructorAvailabilityException.id).filter(
                InstructorAvailabilityException.school_id == school.id,
                InstructorAvailabilityException.instructor_id == instructor_id,
                InstructorAvailabilityException.kind != "custom_available",
                InstructorAvailabilityException.approval_status.in_(["APPROVED", "PENDING"]),
                InstructorAvailabilityException.start_at < end_at,
                InstructorAvailabilityException.end_at > start_at,
            )
        )
        require(leave is None, 409, "Instructor has leave/absence during requested interval")

    if vehicle_id is not None:
        veh = db.scalar(select(Vehicle).filter_by(school_id=school.id, id=vehicle_id))
        require(veh is not None, 404, "Vehicle not found")
        require(
            veh.operational_status == "available",
            409,
            f"Vehicle {veh.fleet_code} is currently {veh.operational_status.replace('_', ' ')}",
        )
        if require_dual_control and veh.vehicle_category == "car":
            require(veh.dual_control, 422, "Dual-control car is required for this lesson")

        veh_restr = db.scalar(
            select(ResourceAvailabilityRestriction.id).filter(
                ResourceAvailabilityRestriction.school_id == school.id,
                ResourceAvailabilityRestriction.vehicle_id == vehicle_id,
                ResourceAvailabilityRestriction.active.is_(True),
                ResourceAvailabilityRestriction.start_at < end_at,
                (
                    ResourceAvailabilityRestriction.end_at.is_(None)
                    | (ResourceAvailabilityRestriction.end_at > start_at)
                ),
            )
        )
        require(veh_restr is None, 409, "Vehicle has an active safety/maintenance restriction")

        if inst is not None:
            require(
                instructor_supports_vehicle(
                    inst.vehicle_categories, veh.vehicle_category, veh.transmission
                ),
                422,
                f"Instructor is not qualified for {veh.transmission} {veh.vehicle_category} vehicles",
            )

    profile = "scooter" if (veh and veh.vehicle_category == "two_wheeler") else "driving"
    if instructor_id is not None and is_practical:
        _check_adjacent_travel(
            db, school, "instructor", instructor_id, start_at, end_at, pickup_pt, dropoff_pt, profile, exclude_lesson_id
        )
    if vehicle_id is not None:
        _check_adjacent_travel(
            db, school, "vehicle", vehicle_id, start_at, end_at, pickup_pt, dropoff_pt, profile, exclude_lesson_id
        )
    return inst, veh


class LessonCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    learner_id: UUID
    enrollment_id: UUID | None = None
    trial_request_id: UUID | None = None
    activity_type: str = Field("practical_driving", min_length=2, max_length=50)
    planned_start_at: datetime
    duration_minutes: int = Field(45, ge=10, le=240)
    instructor_id: UUID | None = None
    vehicle_id: UUID | None = None
    group_session_id: UUID | None = None
    max_participants: int = Field(1, ge=1, le=50)
    pickup_label: str | None = Field(None, max_length=200)
    pickup_lat: float | None = None
    pickup_lon: float | None = None
    dropoff_label: str | None = Field(None, max_length=200)
    dropoff_lat: float | None = None
    dropoff_lon: float | None = None
    locked: bool = False
    instructor_preference: InstructorPreference | None = None
    accept_preference_exception: bool = False
    preference_exception_note: str | None = Field(None, max_length=300)
    idempotency_key: str | None = Field(None, max_length=100)


class BatchLessonInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    atomic: bool = False
    items: list[LessonCreateInput] = Field(..., min_length=1, max_length=20)


class LessonCancelInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cancelled_by_category: Literal[
        "learner", "parent", "school", "instructor", "vehicle_breakdown"
    ] = "learner"
    reason: str = Field(..., min_length=2, max_length=300)


class LessonRescheduleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    planned_start_at: datetime
    duration_minutes: int | None = Field(None, ge=10, le=240)
    instructor_id: UUID | None = None
    vehicle_id: UUID | None = None


class LessonExecutionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    notes: str | None = Field(None, max_length=1000)
    delay_minutes: int | None = Field(None, ge=1, le=240)


def create_lesson_booking(
    db: DB,
    school: School,
    actor_member: Member,
    actor: Actor,
    data: LessonCreateInput,
    booking_source: str,
    skip_entitlement_reserve: bool = False,
    rescheduled_from_id: UUID | None = None,
) -> ScheduledLesson:
    if data.idempotency_key:
        existing = db.scalar(
            select(ScheduledLesson).filter_by(
                school_id=school.id, idempotency_key=data.idempotency_key
            )
        )
        if existing:
            return existing

    # Deterministic lock order: school schedule lock, then sorted resource IDs
    lock(db, f"sched:{school.id}")
    res_ids = sorted(
        [str(x) for x in (data.learner_id, data.instructor_id, data.vehicle_id) if x]
    )
    for rid in res_ids:
        lock(db, f"res:{rid}")

    lr = db.scalar(
        select(Learner).filter_by(school_id=school.id, member_id=data.learner_id)
    )
    require(lr is not None, 404, "Learner not found in school")
    lr_mem = member(db, school.id, data.learner_id)
    require(lr_mem.active, 409, "Learner membership is inactive")
    require(
        lr.lifecycle_status == "active",
        409,
        f"Learner profile is {lr.lifecycle_status} and cannot receive new bookings",
    )

    end_at = data.planned_start_at + timedelta(minutes=data.duration_minutes)

    enr: Enrollment | None = None
    if data.enrollment_id is not None:
        enr = db.scalar(
            select(Enrollment).filter_by(
                school_id=school.id, id=data.enrollment_id, learner_id=data.learner_id
            )
        )
        require(enr is not None, 404, "Enrollment not found for learner")
        require(enr.status == "ACTIVE", 409, "Enrollment must be ACTIVE to book lessons")

    eff_pref = resolve_effective_preference(
        enr.instructor_preference if enr else None,
        lr.instructor_preference,
        data.instructor_preference,
    )
    if lr.preference_review_required and eff_pref in ("prefer_woman", "woman_only"):
        require(
            False,
            409,
            "Learner instructor preference requires review before creating new bookings.",
        )
    eff_pref = validate_preference_eligibility(lr.gender, eff_pref)

    # Default coordinates from learner or school if omitted
    p_lat = data.pickup_lat if data.pickup_lat is not None else (lr.latitude if lr.latitude is not None else school.latitude)
    p_lon = data.pickup_lon if data.pickup_lon is not None else (lr.longitude if lr.longitude is not None else school.longitude)
    d_lat = data.dropoff_lat if data.dropoff_lat is not None else p_lat
    d_lon = data.dropoff_lon if data.dropoff_lon is not None else p_lon
    pickup_pt = GeoPoint(p_lat, p_lon) if p_lat is not None and p_lon is not None else None
    dropoff_pt = GeoPoint(d_lat, d_lon) if d_lat is not None and d_lon is not None else None

    inst_id = data.instructor_id
    veh_id = data.vehicle_id
    exception_accepted = False
    if (
        data.activity_type in PRACTICAL_ACTIVITIES
        and (inst_id is None or veh_id is None)
    ):
        # Auto-assign compatible available instructor + vehicle respecting learner preference
        candidates = _find_compatible_pair(
            db,
            school,
            data.planned_start_at,
            end_at,
            data.activity_type,
            pickup_pt,
            dropoff_pt,
            inst_id,
            veh_id,
            instructor_preference=eff_pref,
        )
        if candidates is None and eff_pref == "woman_only":
            require(
                False,
                409,
                "No eligible woman instructor is available for the requested slot. Try another time or contact school staff.",
            )
        require(
            candidates is not None,
            409,
            "No compatible instructor and vehicle available for the requested slot",
        )
        inst_id, veh_id = candidates

    if data.activity_type in PRACTICAL_ACTIVITIES and inst_id is not None:
        assigned_inst = db.scalar(
            select(Instructor).filter_by(school_id=school.id, member_id=inst_id)
        )
        if assigned_inst is not None and not instructor_matches_preference(
            assigned_inst.gender,
            eff_pref,
            accommodation_participating=assigned_inst.accommodation_participating,
        ):
            if eff_pref == "woman_only":
                require(
                    False,
                    409,
                    "Learner has a strict 'Woman instructor only' preference; selected instructor is not eligible",
                )
            elif eff_pref == "prefer_woman":
                require(
                    data.accept_preference_exception,
                    409,
                    "No woman instructor assigned for this slot. Confirm exception to proceed with an alternative instructor.",
                )
                exception_accepted = True

    _validate_instructor_and_vehicle(
        db,
        school,
        inst_id,
        veh_id,
        data.planned_start_at,
        end_at,
        data.activity_type,
        pickup_pt,
        dropoff_pt,
    )

    entitlement_reserved = False
    cancel_hours = 3
    if enr is not None:
        if enr.course_snapshot and isinstance(enr.course_snapshot, dict):
            cancel_hours = int(enr.course_snapshot.get("cancellation_hours", 3))

        if not skip_entitlement_reserve and data.trial_request_id is None:
            ent = db.scalar(
                select(EnrollmentEntitlement)
                .filter_by(
                    school_id=school.id,
                    enrollment_id=enr.id,
                    activity_type=data.activity_type,
                )
                .with_for_update()
            )
            if ent is not None:
                avail_bal = (
                    ent.purchased_count
                    + ent.adjusted_count
                    - ent.reserved_count
                    - ent.consumed_count
                )
                require(avail_bal >= 1, 409, "Insufficient remaining lesson entitlement")
                ent.reserved_count += 1
                entitlement_reserved = True

    if data.group_session_id is not None and data.max_participants > 1:
        cur_count = (
            db.scalar(
                select(func.count(ScheduledLesson.id)).filter(
                    ScheduledLesson.school_id == school.id,
                    ScheduledLesson.group_session_id == data.group_session_id,
                    ScheduledLesson.status.in_(["CONFIRMED", "CHECK_IN_PENDING", "IN_PROGRESS"]),
                )
            )
            or 0
        )
        require(
            cur_count < data.max_participants,
            409,
            "Group session has reached maximum participant capacity",
        )

    lesson_count = (
        db.scalar(
            select(func.count(ScheduledLesson.id)).filter_by(school_id=school.id)
        )
        or 0
    )
    lesson_code = f"LES-{lesson_count + 1:05d}-{uuid4().hex[:4].upper()}"

    lesson = ScheduledLesson(
        school_id=school.id,
        lesson_code=lesson_code,
        activity_type=data.activity_type,
        booking_source=booking_source,
        status="CONFIRMED",
        planned_start_at=data.planned_start_at,
        planned_end_at=end_at,
        learner_id=data.learner_id,
        enrollment_id=data.enrollment_id,
        trial_request_id=data.trial_request_id,
        instructor_id=inst_id,
        vehicle_id=veh_id,
        group_session_id=data.group_session_id,
        max_participants=data.max_participants,
        pickup_label=data.pickup_label or lr.pickup_address or lr.location_label,
        pickup_lat=p_lat,
        pickup_lon=p_lon,
        dropoff_label=data.dropoff_label,
        dropoff_lat=d_lat,
        dropoff_lon=d_lon,
        dropoff_estimated=(data.dropoff_lat is None or data.dropoff_lon is None),
        cancellation_hours_snapshot=cancel_hours,
        entitlement_reserved=entitlement_reserved or skip_entitlement_reserve,
        locked=data.locked,
        schedule_version=school.schedule_version,
        rescheduled_from_lesson_id=rescheduled_from_id,
        instructor_preference_snapshot=eff_pref,
        preference_exception_accepted=exception_accepted,
        preference_exception_note=(
            (data.preference_exception_note or "Alternative instructor confirmed for flexible preference")
            if exception_accepted
            else None
        ),
        created_by_member_id=actor_member.id,
        idempotency_key=data.idempotency_key,
    )
    db.add(lesson)
    try:
        db.flush()
    except IntegrityError as exc:
        raise ValueError("Concurrent booking conflict detected") from exc

    # Create PostgreSQL exclusion-guarded reservations
    cap_grp = data.group_session_id if data.max_participants > 1 else None
    reservations = [
        ResourceReservation(
            school_id=school.id,
            lesson_id=lesson.id,
            resource_type="learner",
            resource_id=data.learner_id,
            start_at=data.planned_start_at,
            end_at=end_at,
            reservation_kind="teaching",
            capacity_group_id=None,  # Learner can never double-book
            active=True,
        )
    ]
    if inst_id is not None:
        reservations.append(
            ResourceReservation(
                school_id=school.id,
                lesson_id=lesson.id,
                resource_type="instructor",
                resource_id=inst_id,
                start_at=data.planned_start_at,
                end_at=end_at,
                reservation_kind="teaching",
                capacity_group_id=cap_grp,
                active=True,
            )
        )
    if veh_id is not None:
        reservations.append(
            ResourceReservation(
                school_id=school.id,
                lesson_id=lesson.id,
                resource_type="vehicle",
                resource_id=veh_id,
                start_at=data.planned_start_at,
                end_at=end_at,
                reservation_kind="teaching",
                capacity_group_id=None,
                active=True,
            )
        )

    for res_row in reservations:
        db.add(res_row)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        require(
            False,
            409,
            "Selected time slot conflicts with an existing reservation for learner, instructor, or vehicle.",
        )

    if data.trial_request_id is not None:
        tr = db.scalar(
            select(TrialRequest).filter_by(school_id=school.id, id=data.trial_request_id)
        )
        if tr:
            tr.scheduled_lesson_id = lesson.id
            tr.status = "SCHEDULED"

    db.add(
        LessonStatusHistory(
            school_id=school.id,
            lesson_id=lesson.id,
            from_status=None,
            to_status="CONFIRMED",
            changed_by_member_id=actor_member.id,
            note=f"Booked via {booking_source}",
        )
    )
    remind_at = data.planned_start_at - timedelta(hours=24)
    db.add(
        ScheduledReminder(
            school_id=school.id,
            lesson_id=lesson.id,
            schedule_version=lesson.schedule_version,
            recipient_user_id=lr_mem.user_id,
            remind_at=remind_at,
            status="PENDING",
        )
    )
    school.schedule_version += 1
    audit(
        db,
        "lesson.booked",
        lesson,
        actor,
        school.id,
        lesson_code=lesson_code,
        booking_source=booking_source,
    )
    notify(
        db,
        lr_mem.user_id,
        "lesson.confirmed",
        f"Lesson confirmed: {data.activity_type.replace('_', ' ')}",
        f"Scheduled for {data.planned_start_at.isoformat()} ({lesson_code}).",
        school_id=school.id,
        route="/schedule",
        entity_type="scheduled_lessons",
        entity_id=lesson.id,
    )
    return lesson


def _find_compatible_pair(
    db: DB,
    school: School,
    start_at: datetime,
    end_at: datetime,
    activity_type: str,
    pickup_pt: GeoPoint | None,
    dropoff_pt: GeoPoint | None,
    preferred_inst_id: UUID | None = None,
    preferred_veh_id: UUID | None = None,
    exclude_lesson_id: UUID | None = None,
    instructor_preference: str = "no_preference",
) -> tuple[UUID, UUID] | None:
    req_cat = "two_wheeler" if "riding" in activity_type else "car"
    insts = db.scalars(
        select(Instructor).filter_by(school_id=school.id, engagement_status="active")
    ).all()
    if preferred_inst_id:
        insts = [i for i in insts if i.member_id == preferred_inst_id]
    if instructor_preference == "woman_only":
        insts = [
            i
            for i in insts
            if instructor_matches_preference(
                i.gender,
                "woman_only",
                accommodation_participating=i.accommodation_participating,
            )
        ]
    elif instructor_preference == "prefer_woman":
        insts = sorted(
            insts,
            key=lambda i: (
                0
                if instructor_matches_preference(
                    i.gender,
                    "woman_only",
                    accommodation_participating=i.accommodation_participating,
                )
                else 1
            ),
        )

    vehs = db.scalars(
        select(Vehicle).filter_by(
            school_id=school.id, operational_status="available", vehicle_category=req_cat
        )
    ).all()
    if preferred_veh_id:
        vehs = [v for v in vehs if v.id == preferred_veh_id]

    req_tr: str | None = None
    if preferred_veh_id:
        pv = db.scalar(select(Vehicle).filter_by(school_id=school.id, id=preferred_veh_id))
        if pv:
            req_tr = pv.transmission

    for inst in insts:
        for veh in vehs:
            if not instructor_supports_vehicle(
                inst.vehicle_categories, veh.vehicle_category, veh.transmission
            ):
                continue
            compat_ok, _ = is_vehicle_compatible(
                req_category=req_cat,
                req_transmission=req_tr,
                veh_category=veh.vehicle_category,
                veh_transmission=veh.transmission,
            )
            if not compat_ok:
                continue
            # Check no overlapping active reservation
            res_stmt = select(ResourceReservation.id).filter(
                ResourceReservation.school_id == school.id,
                ResourceReservation.active.is_(True),
                ResourceReservation.capacity_group_id.is_(None),
                ResourceReservation.start_at < end_at,
                ResourceReservation.end_at > start_at,
                (
                    ((ResourceReservation.resource_type == "instructor") & (ResourceReservation.resource_id == inst.member_id))
                    | ((ResourceReservation.resource_type == "vehicle") & (ResourceReservation.resource_id == veh.id))
                ),
            )
            if exclude_lesson_id is not None:
                res_stmt = res_stmt.filter(ResourceReservation.lesson_id != exclude_lesson_id)
            conflict = db.scalar(res_stmt)
            if conflict:
                continue
            try:
                _validate_instructor_and_vehicle(
                    db,
                    school,
                    inst.member_id,
                    veh.id,
                    start_at,
                    end_at,
                    activity_type,
                    pickup_pt,
                    dropoff_pt,
                    exclude_lesson_id=exclude_lesson_id,
                )
                return inst.member_id, veh.id
            except Exception:
                continue
    return None


@router.get("/scheduling/availability")
def discover_availability(
    db: DB,
    m: Member,
    target_date: date,
    activity_type: str = Query("practical_driving", max_length=50),
    duration_minutes: int = Query(45, ge=10, le=240),
    learner_id: UUID | None = None,
    enrollment_id: UUID | None = None,
    instructor_id: UUID | None = None,
    instructor_preference: InstructorPreference | None = None,
    woman_only: bool = Query(False),
):
    perms = set(effective_permissions(db, m))
    require(
        "scheduling.read" in perms or "scheduling.book.self" in perms,
        403,
        "Insufficient permissions",
    )
    school = db.scalar(select(School).filter_by(id=m.school_id))
    require(school is not None, 404, "School not found")
    tz = ZoneInfo(school.timezone)
    op_sh, op_sm = map(int, school.operating_start_time.split(":"))
    op_eh, op_em = map(int, school.operating_end_time.split(":"))
    inc = max(5, school.slot_increment_minutes)

    day_start_local = datetime.combine(target_date, time(op_sh, op_sm), tzinfo=tz)
    day_end_local = datetime.combine(target_date, time(op_eh, op_em), tzinfo=tz)

    pickup_pt = (
        GeoPoint(school.latitude, school.longitude)
        if school.latitude is not None and school.longitude is not None
        else None
    )
    learner_pref: str | None = None
    enr_pref: str | None = None
    learner_gender: str | None = None
    if learner_id and _can_access_learner(db, m, learner_id):
        lr = db.scalar(select(Learner).filter_by(school_id=m.school_id, member_id=learner_id))
        if lr:
            learner_pref = lr.instructor_preference
            learner_gender = lr.gender
            if lr.latitude is not None and lr.longitude is not None:
                pickup_pt = GeoPoint(lr.latitude, lr.longitude)
    if enrollment_id:
        enr = db.scalar(select(Enrollment).filter_by(school_id=m.school_id, id=enrollment_id))
        if enr and _can_access_learner(db, m, enr.learner_id):
            enr_pref = enr.instructor_preference
            if learner_gender is None:
                enr_lr = db.scalar(
                    select(Learner).filter_by(school_id=m.school_id, member_id=enr.learner_id)
                )
                if enr_lr:
                    learner_gender = enr_lr.gender

    requested_pref = (
        "woman_only"
        if woman_only
        else resolve_effective_preference(enr_pref, learner_pref, instructor_preference)
    )
    if requested_pref in ("prefer_woman", "woman_only"):
        if woman_only or instructor_preference in ("prefer_woman", "woman_only"):
            validate_preference_eligibility(learner_gender, requested_pref)
        elif not is_learner_eligible_for_woman_preference(learner_gender):
            requested_pref = "no_preference"
    eff_pref = requested_pref

    inst_rows = db.execute(
        select(Instructor, Membership, User)
        .join(
            Membership,
            (Membership.school_id == Instructor.school_id)
            & (Membership.id == Instructor.member_id),
        )
        .join(User, User.id == Membership.user_id)
        .filter(
            Instructor.school_id == m.school_id,
            Membership.active.is_(True),
            Instructor.engagement_status == "active",
        )
        .order_by(User.name)
    ).all()
    quals_map: dict[UUID, list[str]] = {}
    for q in db.scalars(
        select(InstructorQualification).filter_by(
            school_id=m.school_id, review_status="APPROVED"
        )
    ).all():
        quals_map.setdefault(q.instructor_id, []).append(q.qualification_code)

    is_staff = bool(roles(db, m) & {"owner", "admin", "office"})
    inst_meta_map = {
        inst.member_id: (inst.gender, inst.accommodation_participating)
        for inst, _, _ in inst_rows
    }
    eligible_instructors = [
        {
            "id": str(inst.member_id),
            "name": inst.display_name or u.name,
            **({"gender": inst.gender} if is_staff else {}),
            "vehicle_categories": inst.vehicle_categories or [],
            "qualifications": quals_map.get(inst.member_id, []),
        }
        for inst, _, u in inst_rows
        if (
            eff_pref != "woman_only"
            or instructor_matches_preference(
                inst.gender,
                "woman_only",
                accommodation_participating=inst.accommodation_participating,
            )
        )
    ]

    slots = []
    cur = day_start_local
    while cur + timedelta(minutes=duration_minutes) <= day_end_local:
        end_dt = cur + timedelta(minutes=duration_minutes)
        if activity_type in PRACTICAL_ACTIVITIES:
            pair = _find_compatible_pair(
                db,
                school,
                cur,
                end_dt,
                activity_type,
                pickup_pt,
                pickup_pt,
                instructor_id,
                None,
                instructor_preference=eff_pref,
            )
            if pair is not None:
                # Check learner non-overlap if learner_id given
                learner_busy = False
                if learner_id:
                    learner_busy = (
                        db.scalar(
                            select(ResourceReservation.id).filter(
                                ResourceReservation.school_id == m.school_id,
                                ResourceReservation.resource_type == "learner",
                                ResourceReservation.resource_id == learner_id,
                                ResourceReservation.active.is_(True),
                                ResourceReservation.start_at < end_dt,
                                ResourceReservation.end_at > cur,
                            )
                        )
                        is not None
                    )
                if not learner_busy:
                    slots.append(
                        {
                            "start_at": cur.isoformat(),
                            "end_at": end_dt.isoformat(),
                            "instructor_id": str(pair[0]),
                            "vehicle_id": str(pair[1]),
                            "pickup_feasible": True,
                            "preference_satisfied": instructor_matches_preference(
                                (inst_meta_map.get(pair[0]) or (None, True))[0],
                                eff_pref,
                                accommodation_participating=(
                                    inst_meta_map.get(pair[0]) or (None, True)
                                )[1],
                            ),
                        }
                    )
        else:
            slots.append(
                {
                    "start_at": cur.isoformat(),
                    "end_at": end_dt.isoformat(),
                    "instructor_id": str(instructor_id) if instructor_id else None,
                    "vehicle_id": None,
                    "pickup_feasible": False,
                    "preference_satisfied": True,
                }
            )
        cur += timedelta(minutes=inc)

    return {
        "target_date": target_date.isoformat(),
        "effective_preference": eff_pref,
        "eligible_instructors": eligible_instructors,
        "slots": slots[:40],
    }


@router.get("/lessons")
def list_lessons(
    db: DB,
    m: Member,
    start_date: date | None = None,
    end_date: date | None = None,
    learner_id: UUID | None = None,
    instructor_id: UUID | None = None,
    vehicle_id: UUID | None = None,
    status: str = Query("", max_length=32),
):
    r = roles(db, m)
    stmt = select(ScheduledLesson).filter_by(school_id=m.school_id)
    hide_private = False

    if r & {"owner", "admin", "office"}:
        pass
    elif "instructor" in r:
        stmt = stmt.filter(ScheduledLesson.instructor_id == m.id)
    elif "student" in r:
        stmt = stmt.filter(ScheduledLesson.learner_id == m.id)
        hide_private = True
    elif "parent" in r:
        linked_ids = list(
            db.scalars(
                select(Guardian.learner_id).filter_by(
                    school_id=m.school_id, parent_id=m.id, active=True
                )
            ).all()
        )
        if not linked_ids:
            return {"items": []}
        stmt = stmt.filter(ScheduledLesson.learner_id.in_(linked_ids))
        hide_private = True
    else:
        require(False, 403, "Access denied")

    if start_date:
        stmt = stmt.filter(
            ScheduledLesson.planned_start_at >= datetime.combine(start_date, time.min, tzinfo=timezone.utc)
        )
    if end_date:
        stmt = stmt.filter(
            ScheduledLesson.planned_start_at <= datetime.combine(end_date, time.max, tzinfo=timezone.utc)
        )
    if learner_id:
        require(_can_access_learner(db, m, learner_id), 403, "Access denied")
        stmt = stmt.filter(ScheduledLesson.learner_id == learner_id)
    if instructor_id:
        stmt = stmt.filter(ScheduledLesson.instructor_id == instructor_id)
    if vehicle_id:
        stmt = stmt.filter(ScheduledLesson.vehicle_id == vehicle_id)
    if status:
        stmt = stmt.filter(ScheduledLesson.status == status)

    rows = db.scalars(stmt.order_by(ScheduledLesson.planned_start_at.asc()).limit(200)).all()
    m_ids = list({x for l in rows for x in (l.learner_id, l.instructor_id) if x})
    name_map = (
        {
            mem.id: u.name
            for mem, u in db.execute(
                select(Membership, User)
                .join(User, User.id == Membership.user_id)
                .filter(Membership.school_id == m.school_id, Membership.id.in_(m_ids))
            ).all()
        }
        if m_ids
        else {}
    )
    v_ids = list({l.vehicle_id for l in rows if l.vehicle_id})
    veh_map = (
        {
            v.id: f"{v.fleet_code} ({v.registration_number})"
            for v in db.scalars(
                select(Vehicle).filter(Vehicle.school_id == m.school_id, Vehicle.id.in_(v_ids))
            ).all()
        }
        if v_ids
        else {}
    )
    return {
        "items": [
            _serialize_lesson(
                l,
                learner_name=name_map.get(l.learner_id),
                instructor_name=name_map.get(l.instructor_id) if l.instructor_id else None,
                vehicle_label=veh_map.get(l.vehicle_id) if l.vehicle_id else None,
                hide_private_locations=hide_private,
            )
            for l in rows
        ]
    }


@router.get("/lessons/paged")
def list_lessons_paged(
    db: DB,
    m: Member,
    q: str = Query("", max_length=120),
    status: str = Query("all"),
    activity_type: str = Query("all"),
    start_date: date | None = None,
    end_date: date | None = None,
    sort_by: Literal["planned_start_at", "status", "lesson_code"] = Query("planned_start_at"),
    sort_dir: Literal["asc", "desc"] = Query("desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    branch_id: UUID | None = Query(None),
):
    from app.modules.branches import resolve_branch_filter

    r = roles(db, m)
    stmt = select(ScheduledLesson).filter_by(school_id=m.school_id)
    hide_private = False

    if r & {"owner", "admin", "office"}:
        branch_ids = resolve_branch_filter(db, m, branch_id)
        if branch_ids is not None:
            stmt = stmt.filter(ScheduledLesson.branch_id.in_(branch_ids))
    elif "instructor" in r:
        stmt = stmt.filter(ScheduledLesson.instructor_id == m.id)
    elif "student" in r:
        stmt = stmt.filter(ScheduledLesson.learner_id == m.id)
        hide_private = True
    elif "parent" in r:
        linked_ids = list(
            db.scalars(
                select(Guardian.learner_id).filter_by(
                    school_id=m.school_id, parent_id=m.id, active=True
                )
            ).all()
        )
        if not linked_ids:
            return {"items": [], "page": page, "page_size": page_size, "total": 0, "total_pages": 1, "has_next": False, "has_previous": False}
        stmt = stmt.filter(ScheduledLesson.learner_id.in_(linked_ids))
        hide_private = True
    else:
        require(False, 403, "Access denied")

    if status and status != "all":
        stmt = stmt.filter(ScheduledLesson.status == status)
    if activity_type and activity_type != "all":
        stmt = stmt.filter(ScheduledLesson.activity_type == activity_type)
    if start_date:
        stmt = stmt.filter(
            ScheduledLesson.planned_start_at >= datetime.combine(start_date, time.min, tzinfo=timezone.utc)
        )
    if end_date:
        stmt = stmt.filter(
            ScheduledLesson.planned_start_at < datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=timezone.utc)
        )
    if q.strip():
        stmt = stmt.filter(ScheduledLesson.lesson_code.ilike(f"%{q.strip()}%"))

    p_col, s_col = resolve_sort(
        sort_by,
        sort_dir,
        {
            "planned_start_at": ScheduledLesson.planned_start_at,
            "status": ScheduledLesson.status,
            "lesson_code": ScheduledLesson.lesson_code,
        },
        "planned_start_at",
        ScheduledLesson.id,
    )
    rows, meta = paginate_scalars(db, stmt.order_by(p_col, s_col), page=page, page_size=page_size)
    m_ids = list({x for l in rows for x in (l.learner_id, l.instructor_id) if x})
    name_map = (
        {
            mem.id: u.name
            for mem, u in db.execute(
                select(Membership, User)
                .join(User, User.id == Membership.user_id)
                .filter(Membership.school_id == m.school_id, Membership.id.in_(m_ids))
            ).all()
        }
        if m_ids
        else {}
    )
    v_ids = list({l.vehicle_id for l in rows if l.vehicle_id})
    veh_map = (
        {
            v.id: f"{v.fleet_code} ({v.registration_number})"
            for v in db.scalars(
                select(Vehicle).filter(Vehicle.school_id == m.school_id, Vehicle.id.in_(v_ids))
            ).all()
        }
        if v_ids
        else {}
    )
    return {
        "items": [
            _serialize_lesson(
                l,
                learner_name=name_map.get(l.learner_id),
                instructor_name=name_map.get(l.instructor_id) if l.instructor_id else None,
                vehicle_label=veh_map.get(l.vehicle_id) if l.vehicle_id else None,
                hide_private_locations=hide_private,
            )
            for l in rows
        ],
        **meta,
    }


@router.post("/lessons", status_code=201)
def book_lesson(data: LessonCreateInput, db: DB, m: Member, actor: Actor):
    r = roles(db, m)
    require(_can_access_learner(db, m, data.learner_id), 403, "Not authorized to book for this learner")
    if r & {"owner", "admin", "office"}:
        source = "office"
    elif "parent" in r and data.learner_id != m.id:
        source = "parent"
    else:
        source = "student"
        require(not data.locked, 403, "Only staff can create locked bookings")

    school = db.scalar(select(School).filter_by(id=m.school_id))
    require(school is not None, 404, "School not found")
    lesson = create_lesson_booking(db, school, m, actor, data, booking_source=source)
    return _serialize_lesson(lesson)


@router.post("/lessons/batch", status_code=201)
def batch_book_lessons(data: BatchLessonInput, db: DB, m: Member, actor: Actor):
    _require_perm(db, m, "scheduling.book.staff")
    school = db.scalar(select(School).filter_by(id=m.school_id))
    require(school is not None, 404, "School not found")
    created: list[dict] = []
    failed: list[dict] = []
    for idx, item in enumerate(data.items):
        if data.atomic:
            l = create_lesson_booking(db, school, m, actor, item, booking_source="office")
            created.append(_serialize_lesson(l))
        else:
            try:
                with db.begin_nested():
                    l = create_lesson_booking(db, school, m, actor, item, booking_source="office")
                    created.append(_serialize_lesson(l))
            except Exception as exc:
                failed.append({"index": idx, "reason": str(exc)})
    return {"created": created, "failed": failed}


def _get_scoped_lesson(db: DB, m: Member, lesson_id: UUID) -> ScheduledLesson:
    l = db.scalar(select(ScheduledLesson).filter_by(school_id=m.school_id, id=lesson_id))
    require(l is not None, 404, "Lesson not found")
    r = roles(db, m)
    if r & {"owner", "admin", "office"}:
        return l
    if "instructor" in r and l.instructor_id == m.id:
        return l
    require(_can_access_learner(db, m, l.learner_id), 403, "Access denied")
    return l


@router.get("/lessons/{lesson_id}/cancel-preview")
def preview_cancellation(lesson_id: UUID, db: DB, m: Member):
    l = _get_scoped_lesson(db, m, lesson_id)
    now_utc = datetime.now(timezone.utc)
    hours_until = (l.planned_start_at - now_utc).total_seconds() / 3600.0
    will_consume = hours_until < l.cancellation_hours_snapshot and l.entitlement_reserved
    return {
        "lesson_id": str(l.id),
        "cancellation_hours_threshold": l.cancellation_hours_snapshot,
        "hours_until_lesson": round(hours_until, 2),
        "will_consume_credit": will_consume,
        "message": (
            f"This lesson starts in less than {l.cancellation_hours_snapshot} hours. Cancelling now will consume one lesson credit."
            if will_consume
            else "Cancelling now will release your lesson credit back to your balance."
        ),
    }


@router.post("/lessons/{lesson_id}/cancel")
def cancel_lesson(lesson_id: UUID, data: LessonCancelInput, db: DB, m: Member, actor: Actor):
    l = _get_scoped_lesson(db, m, lesson_id)
    require(
        l.status in {"REQUESTED", "CONFIRMED", "CHECK_IN_PENDING", "DISRUPTED", "RESCHEDULING_REQUIRED"},
        409,
        f"Cannot cancel lesson in status {l.status}",
    )
    r = roles(db, m)
    if not (r & {"owner", "admin", "office"}):
        require(
            data.cancelled_by_category in {"learner", "parent"},
            403,
            "Only school staff can record school or resource-fault cancellations",
        )

    old_status = l.status
    now_utc = datetime.now(timezone.utc)
    hours_until = (l.planned_start_at - now_utc).total_seconds() / 3600.0
    late_learner = (
        data.cancelled_by_category in {"learner", "parent"}
        and hours_until < l.cancellation_hours_snapshot
    )

    if l.enrollment_id and l.entitlement_reserved and not l.entitlement_consumed:
        ent = db.scalar(
            select(EnrollmentEntitlement)
            .filter_by(
                school_id=m.school_id,
                enrollment_id=l.enrollment_id,
                activity_type=l.activity_type,
            )
            .with_for_update()
        )
        if ent and ent.reserved_count > 0:
            ent.reserved_count -= 1
            if late_learner:
                ent.consumed_count += 1
                l.entitlement_consumed = True
                db.add(
                    EntitlementAdjustment(
                        school_id=m.school_id,
                        entitlement_id=ent.id,
                        delta=0,
                        reason=f"Late cancellation ({l.lesson_code}) within {l.cancellation_hours_snapshot}h policy",
                        actor_member_id=m.id,
                    )
                )

    for res in db.scalars(
        select(ResourceReservation).filter_by(school_id=m.school_id, lesson_id=l.id, active=True)
    ).all():
        res.active = False

    for rem in db.scalars(
        select(ScheduledReminder).filter_by(school_id=m.school_id, lesson_id=l.id, status="PENDING")
    ).all():
        rem.status = "CANCELLED"

    l.status = "CANCELLED"
    l.cancellation_reason = data.reason
    l.cancelled_by_category = data.cancelled_by_category
    l.schedule_version += 1
    db.add(
        LessonStatusHistory(
            school_id=m.school_id,
            lesson_id=l.id,
            from_status=old_status,
            to_status="CANCELLED",
            changed_by_member_id=m.id,
            note=f"{data.cancelled_by_category}: {data.reason}",
        )
    )
    audit(db, "lesson.cancelled", l, actor, m.school_id, late_penalty=late_learner)
    return _serialize_lesson(l)


@router.post("/lessons/{lesson_id}/reschedule")
def reschedule_lesson(
    lesson_id: UUID, data: LessonRescheduleInput, db: DB, m: Member, actor: Actor
):
    l = _get_scoped_lesson(db, m, lesson_id)
    require(
        l.status in {"CONFIRMED", "CHECK_IN_PENDING", "DISRUPTED", "RESCHEDULING_REQUIRED"},
        409,
        f"Cannot reschedule lesson in status {l.status}",
    )
    school = db.scalar(select(School).filter_by(id=m.school_id))
    require(school is not None, 404, "School not found")

    # Deactivate old reservations inside this transaction (rolled back automatically if new booking fails)
    for res in db.scalars(
        select(ResourceReservation).filter_by(school_id=m.school_id, lesson_id=l.id, active=True)
    ).all():
        res.active = False
    db.flush()

    dur = data.duration_minutes or int((l.planned_end_at - l.planned_start_at).total_seconds() // 60)
    new_lesson = create_lesson_booking(
        db,
        school,
        m,
        actor,
        LessonCreateInput(
            learner_id=l.learner_id,
            enrollment_id=l.enrollment_id,
            trial_request_id=l.trial_request_id,
            activity_type=l.activity_type,
            planned_start_at=data.planned_start_at,
            duration_minutes=dur,
            instructor_id=data.instructor_id or l.instructor_id,
            vehicle_id=data.vehicle_id or l.vehicle_id,
            pickup_label=l.pickup_label,
            pickup_lat=l.pickup_lat,
            pickup_lon=l.pickup_lon,
            dropoff_label=l.dropoff_label,
            dropoff_lat=l.dropoff_lat,
            dropoff_lon=l.dropoff_lon,
        ),
        booking_source=l.booking_source,
        skip_entitlement_reserve=l.entitlement_reserved,
        rescheduled_from_id=l.id,
    )

    l.status = "CANCELLED"
    l.cancellation_reason = f"Rescheduled to {new_lesson.lesson_code}"
    l.cancelled_by_category = "school" if (roles(db, m) & {"owner", "admin", "office"}) else "learner"
    l.entitlement_reserved = False
    for rem in db.scalars(
        select(ScheduledReminder).filter_by(school_id=m.school_id, lesson_id=l.id, status="PENDING")
    ).all():
        rem.status = "CANCELLED"
    db.add(
        LessonStatusHistory(
            school_id=m.school_id,
            lesson_id=l.id,
            from_status="CONFIRMED",
            to_status="CANCELLED",
            changed_by_member_id=m.id,
            note=f"Rescheduled to {new_lesson.lesson_code}",
        )
    )
    audit(db, "lesson.rescheduled", l, actor, m.school_id, new_lesson_id=str(new_lesson.id))
    return _serialize_lesson(new_lesson)


@router.post("/lessons/{lesson_id}/start")
def start_lesson(lesson_id: UUID, db: DB, m: Member, actor: Actor):
    l = _get_scoped_lesson(db, m, lesson_id)
    r = roles(db, m)
    require(
        (r & {"owner", "admin", "office"}) or l.instructor_id == m.id,
        403,
        "Only assigned instructor or staff can start this lesson",
    )
    require(l.status in {"CONFIRMED", "CHECK_IN_PENDING"}, 409, f"Cannot start lesson in status {l.status}")

    if l.instructor_id:
        other_running = db.scalar(
            select(ScheduledLesson.id).filter(
                ScheduledLesson.school_id == m.school_id,
                ScheduledLesson.instructor_id == l.instructor_id,
                ScheduledLesson.status == "IN_PROGRESS",
                ScheduledLesson.id != l.id,
            )
        )
        require(other_running is None, 409, "Instructor already has another lesson in progress")

    l.status = "IN_PROGRESS"
    l.actual_start_at = datetime.now(timezone.utc)
    db.add(
        LessonStatusHistory(
            school_id=m.school_id,
            lesson_id=l.id,
            from_status="CONFIRMED",
            to_status="IN_PROGRESS",
            changed_by_member_id=m.id,
        )
    )
    audit(db, "lesson.started", l, actor, m.school_id)
    return _serialize_lesson(l)


@router.post("/lessons/{lesson_id}/complete")
def complete_lesson(
    lesson_id: UUID, data: LessonExecutionInput, db: DB, m: Member, actor: Actor
):
    l = _get_scoped_lesson(db, m, lesson_id)
    r = roles(db, m)
    require(
        (r & {"owner", "admin", "office"}) or l.instructor_id == m.id,
        403,
        "Only assigned instructor or staff can complete this lesson",
    )
    require(
        l.status in {"IN_PROGRESS", "CONFIRMED", "CHECK_IN_PENDING"},
        409,
        f"Cannot complete lesson in status {l.status}",
    )
    old_status = l.status
    l.status = "COMPLETED"
    l.actual_end_at = datetime.now(timezone.utc)
    if not l.actual_start_at:
        l.actual_start_at = l.planned_start_at
    if data.notes:
        l.execution_notes = data.notes

    if l.enrollment_id and l.entitlement_reserved and not l.entitlement_consumed:
        ent = db.scalar(
            select(EnrollmentEntitlement)
            .filter_by(
                school_id=m.school_id,
                enrollment_id=l.enrollment_id,
                activity_type=l.activity_type,
            )
            .with_for_update()
        )
        if ent:
            if ent.reserved_count > 0:
                ent.reserved_count -= 1
            ent.consumed_count += 1
            l.entitlement_consumed = True

    if l.trial_request_id:
        tr = db.scalar(
            select(TrialRequest).filter_by(school_id=m.school_id, id=l.trial_request_id)
        )
        if tr:
            tr.status = "COMPLETED"
            tr.outcome = data.notes or "Completed"

    db.add(
        LessonStatusHistory(
            school_id=m.school_id,
            lesson_id=l.id,
            from_status=old_status,
            to_status="COMPLETED",
            changed_by_member_id=m.id,
            note=data.notes,
        )
    )
    audit(db, "lesson.completed", l, actor, m.school_id)
    return _serialize_lesson(l)


@router.post("/lessons/{lesson_id}/no-show")
def mark_no_show(
    lesson_id: UUID, data: LessonExecutionInput, db: DB, m: Member, actor: Actor
):
    l = _get_scoped_lesson(db, m, lesson_id)
    r = roles(db, m)
    require(
        (r & {"owner", "admin", "office"}) or l.instructor_id == m.id,
        403,
        "Only assigned instructor or staff can mark no-show",
    )
    require(l.status in {"CONFIRMED", "CHECK_IN_PENDING"}, 409, f"Cannot mark no-show in status {l.status}")
    l.status = "NO_SHOW"
    l.execution_notes = data.notes
    if l.enrollment_id and l.entitlement_reserved and not l.entitlement_consumed:
        ent = db.scalar(
            select(EnrollmentEntitlement)
            .filter_by(
                school_id=m.school_id,
                enrollment_id=l.enrollment_id,
                activity_type=l.activity_type,
            )
            .with_for_update()
        )
        if ent:
            if ent.reserved_count > 0:
                ent.reserved_count -= 1
            ent.consumed_count += 1
            l.entitlement_consumed = True
    for res in db.scalars(
        select(ResourceReservation).filter_by(school_id=m.school_id, lesson_id=l.id, active=True)
    ).all():
        res.active = False
    db.add(
        LessonStatusHistory(
            school_id=m.school_id,
            lesson_id=l.id,
            from_status="CONFIRMED",
            to_status="NO_SHOW",
            changed_by_member_id=m.id,
            note=data.notes,
        )
    )
    audit(db, "lesson.no_show", l, actor, m.school_id)
    return _serialize_lesson(l)


@router.post("/lessons/{lesson_id}/delay")
def report_lesson_delay(
    lesson_id: UUID, data: LessonExecutionInput, db: DB, m: Member, actor: Actor
):
    l = _get_scoped_lesson(db, m, lesson_id)
    r = roles(db, m)
    require(
        (r & {"owner", "admin", "office"}) or l.instructor_id == m.id,
        403,
        "Only assigned instructor or staff can report delay",
    )
    delay_m = data.delay_minutes or 15
    delayed_end = l.planned_end_at + timedelta(minutes=delay_m)
    impacted = db.scalars(
        select(ScheduledLesson).filter(
            ScheduledLesson.school_id == m.school_id,
            ScheduledLesson.id != l.id,
            ScheduledLesson.status.in_(["CONFIRMED", "CHECK_IN_PENDING"]),
            ScheduledLesson.planned_start_at >= l.planned_end_at,
            ScheduledLesson.planned_start_at < delayed_end + timedelta(minutes=15),
            (
                (ScheduledLesson.instructor_id == l.instructor_id)
                | (ScheduledLesson.vehicle_id == l.vehicle_id)
            ),
        )
    ).all()
    created_cases = 0
    for imp in impacted:
        idem = f"delay:{l.id}:{imp.id}"
        if not db.scalar(select(ScheduleRecoveryCase.id).filter_by(school_id=m.school_id, idempotency_key=idem)):
            db.add(
                ScheduleRecoveryCase(
                    school_id=m.school_id,
                    trigger_type="lesson_overrun",
                    trigger_resource_type="instructor" if imp.instructor_id == l.instructor_id else "vehicle",
                    trigger_resource_id=imp.instructor_id or imp.vehicle_id or l.id,
                    affected_lesson_id=imp.id,
                    status="PENDING",
                    resolution_note=data.notes or f"Upstream lesson {l.lesson_code} delayed by {delay_m}m",
                    idempotency_key=idem,
                )
            )
            created_cases += 1
    audit(db, "lesson.delay_reported", l, actor, m.school_id, delay_minutes=delay_m, impacted=created_cases)
    return {"ok": True, "impacted_lessons": len(impacted), "recovery_cases_created": created_cases}


@router.get("/scheduling/analytics")
def scheduling_analytics(db: DB, m: Member):
    _require_perm(db, m, "scheduling.read")
    lessons = db.scalars(select(ScheduledLesson).filter_by(school_id=m.school_id)).all()
    cases = db.scalars(select(ScheduleRecoveryCase).filter_by(school_id=m.school_id)).all()
    vehicles = db.scalars(select(Vehicle).filter_by(school_id=m.school_id)).all()
    shifts = db.scalars(select(InstructorShift).filter_by(school_id=m.school_id, active=True)).all()

    total = len(lessons)
    completed = sum(1 for l in lessons if l.status == "COMPLETED")
    confirmed = sum(1 for l in lessons if l.status in {"CONFIRMED", "CHECK_IN_PENDING", "IN_PROGRESS"})
    cancelled = sum(1 for l in lessons if l.status == "CANCELLED")
    no_show = sum(1 for l in lessons if l.status == "NO_SHOW")
    disrupted = sum(1 for l in lessons if l.status in {"DISRUPTED", "RESCHEDULING_REQUIRED"})

    teaching_min = sum(
        int((l.planned_end_at - l.planned_start_at).total_seconds() // 60)
        for l in lessons
        if l.status in {"CONFIRMED", "IN_PROGRESS", "COMPLETED"}
    )
    weekly_shift_min = sum(
        (int(s.end_time.split(":")[0]) * 60 + int(s.end_time.split(":")[1]))
        - (int(s.start_time.split(":")[0]) * 60 + int(s.start_time.split(":")[1]))
        for s in shifts
    )
    inst_util = round((teaching_min / weekly_shift_min) * 100.0, 1) if weekly_shift_min > 0 else 0.0
    veh_avail_min = sum(1 for v in vehicles if v.operational_status == "available") * 8 * 60
    veh_util = round((teaching_min / veh_avail_min) * 100.0, 1) if veh_avail_min > 0 else 0.0

    recovered_cases = sum(1 for c in cases if c.status in {"RECOVERED", "RESOLVED"})
    recovery_rate = round((recovered_cases / len(cases)) * 100.0, 1) if cases else 100.0

    return {
        "total_lessons": total,
        "confirmed_lessons": confirmed,
        "completed_lessons": completed,
        "cancelled_lessons": cancelled,
        "no_shows": no_show,
        "disrupted_lessons": disrupted,
        "teaching_minutes": teaching_min,
        "instructor_utilization_pct": inst_util,
        "vehicle_utilization_pct": veh_util,
        "recovery_cases_total": len(cases),
        "recovery_rate_pct": recovery_rate,
    }
