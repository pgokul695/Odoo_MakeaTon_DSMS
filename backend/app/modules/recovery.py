from datetime import date, datetime, time, timedelta, timezone
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.capabilities import effective_permissions
from app.core.permissions import Actor, Member, member
from app.core.preferences import instructor_matches_preference
from app.core.security import audit, lock, require
from app.db.models import (
    Instructor,
    LessonStatusHistory,
    ResourceReservation,
    ScheduledLesson,
    ScheduledReminder,
    ScheduleOptimizationProposal,
    ScheduleRecoveryCase,
    School,
)
from app.db.session import DB
from app.integrations.routing import CachedRoutingService, GeoPoint
from app.modules.notifications import notify
from app.modules.scheduling import (
    LessonCreateInput,
    _find_compatible_pair,
    _validate_instructor_and_vehicle,
    create_lesson_booking,
)
from app.optimization.models import SolverConfig, TrainingRequestInput
from app.optimization.solvers import solve_fleet_routes

router = APIRouter(prefix="/schools/{school_id}")


def _require_perm(db: DB, m: Member, perm: str) -> None:
    require(perm in effective_permissions(db, m), 403, "Insufficient scheduling permissions")


def enqueue_recovery_for_resource(
    db: Session,
    school_id: UUID,
    trigger_type: str,
    resource_type: str,  # vehicle | instructor
    resource_id: UUID,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
) -> int:
    now_utc = datetime.now(timezone.utc)
    eff_start = max(now_utc, start_at) if start_at else now_utc
    stmt = select(ScheduledLesson).filter(
        ScheduledLesson.school_id == school_id,
        ScheduledLesson.status.in_(["CONFIRMED", "CHECK_IN_PENDING"]),
        ScheduledLesson.planned_end_at > eff_start,
    )
    if end_at is not None:
        stmt = stmt.filter(ScheduledLesson.planned_start_at < end_at)
    if resource_type == "vehicle":
        stmt = stmt.filter(ScheduledLesson.vehicle_id == resource_id)
    else:
        stmt = stmt.filter(ScheduledLesson.instructor_id == resource_id)

    affected = db.scalars(stmt.order_by(ScheduledLesson.planned_start_at.asc())).all()
    created = 0
    for l in affected:
        idem = f"{trigger_type}:{resource_type}:{resource_id}:{l.id}:{l.schedule_version}"
        if db.scalar(
            select(ScheduleRecoveryCase.id).filter_by(
                school_id=school_id, idempotency_key=idem
            )
        ):
            continue
        old_status = l.status
        l.status = "DISRUPTED"
        db.add(
            LessonStatusHistory(
                school_id=school_id,
                lesson_id=l.id,
                from_status=old_status,
                to_status="DISRUPTED",
                changed_by_member_id=l.created_by_member_id,
                note=f"Resource unavailable ({trigger_type})",
            )
        )
        db.add(
            ScheduleRecoveryCase(
                school_id=school_id,
                trigger_type=trigger_type,
                trigger_resource_type=resource_type,
                trigger_resource_id=resource_id,
                affected_lesson_id=l.id,
                status="PENDING",
                idempotency_key=idem,
            )
        )
        created += 1
    return created


def process_pending_recovery_cases(db: Session, school_id: UUID | None = None) -> dict:
    stmt = select(ScheduleRecoveryCase).filter(
        ScheduleRecoveryCase.status == "PENDING",
        ScheduleRecoveryCase.attempts < 3,
    )
    if school_id is not None:
        stmt = stmt.filter(ScheduleRecoveryCase.school_id == school_id)
    cases = db.scalars(stmt.order_by(ScheduleRecoveryCase.created.asc()).limit(50)).all()

    recovered = 0
    proposals = 0
    escalated = 0

    for c in cases:
        c.attempts += 1
        try:
            school = db.scalar(select(School).filter_by(id=c.school_id))
            l = db.scalar(
                select(ScheduledLesson).filter_by(
                    school_id=c.school_id, id=c.affected_lesson_id
                )
            )
            if not school or not l or l.status in {"COMPLETED", "CANCELLED", "IN_PROGRESS"}:
                c.status = "RESOLVED"
                c.resolution_note = "Lesson already completed, cancelled, or in progress"
                c.resolved_at = datetime.now(timezone.utc)
                continue

            pickup_pt = (
                GeoPoint(l.pickup_lat, l.pickup_lon)
                if l.pickup_lat is not None and l.pickup_lon is not None
                else None
            )
            dropoff_pt = (
                GeoPoint(l.dropoff_lat, l.dropoff_lon)
                if l.dropoff_lat is not None and l.dropoff_lon is not None
                else pickup_pt
            )

            # Scope 1: Replace only the failed resource at the exact same planned time
            pref_inst = None if c.trigger_resource_type == "instructor" else l.instructor_id
            pref_veh = None if c.trigger_resource_type == "vehicle" else l.vehicle_id
            eff_pref = l.instructor_preference_snapshot or "no_preference"

            # Deactivate existing reservation for the failed resource while testing replacement
            for res in db.scalars(
                select(ResourceReservation).filter_by(
                    school_id=c.school_id, lesson_id=l.id, active=True
                )
            ).all():
                if res.resource_type == c.trigger_resource_type:
                    res.active = False
            db.flush()

            pair = _find_compatible_pair(
                db,
                school,
                l.planned_start_at,
                l.planned_end_at,
                l.activity_type,
                pickup_pt,
                dropoff_pt,
                preferred_inst_id=pref_inst,
                preferred_veh_id=pref_veh,
                exclude_lesson_id=l.id,
                instructor_preference=eff_pref,
            )
            if pair is not None:
                new_inst_id, new_veh_id = pair
                cand_inst = db.scalar(
                    select(Instructor).filter_by(school_id=c.school_id, member_id=new_inst_id)
                )
                pref_ok = instructor_matches_preference(
                    cand_inst.gender if cand_inst else None, eff_pref
                )
                if eff_pref == "prefer_woman" and not pref_ok:
                    c.proposed_start_at = l.planned_start_at
                    c.proposed_end_at = l.planned_end_at
                    c.proposed_instructor_id = new_inst_id
                    c.proposed_vehicle_id = new_veh_id
                    c.requires_preference_confirmation = True
                    c.preference_exception_note = "Flexible preference: alternative instructor proposed"
                    c.status = "PROPOSAL_READY"
                    c.resolution_note = "Alternative instructor proposed; awaiting preference confirmation"
                    l.status = "RESCHEDULING_REQUIRED"
                    proposals += 1
                    continue
                # Ensure old reservations for lesson are replaced cleanly
                for res in db.scalars(
                    select(ResourceReservation).filter_by(
                        school_id=c.school_id, lesson_id=l.id, active=True
                    )
                ).all():
                    if res.resource_type in {"instructor", "vehicle"}:
                        res.active = False
                db.flush()

                db.add(
                    ResourceReservation(
                        school_id=c.school_id,
                        lesson_id=l.id,
                        resource_type="instructor",
                        resource_id=new_inst_id,
                        start_at=l.planned_start_at,
                        end_at=l.planned_end_at,
                        reservation_kind="teaching",
                        active=True,
                    )
                )
                db.add(
                    ResourceReservation(
                        school_id=c.school_id,
                        lesson_id=l.id,
                        resource_type="vehicle",
                        resource_id=new_veh_id,
                        start_at=l.planned_start_at,
                        end_at=l.planned_end_at,
                        reservation_kind="teaching",
                        active=True,
                    )
                )
                l.instructor_id = new_inst_id
                l.vehicle_id = new_veh_id
                l.status = "CONFIRMED"
                l.schedule_version += 1
                for rem in db.scalars(
                    select(ScheduledReminder).filter_by(
                        school_id=c.school_id, lesson_id=l.id, status="PENDING"
                    )
                ).all():
                    rem.schedule_version = l.schedule_version
                school.schedule_version += 1
                c.status = "RECOVERED"
                c.resolution_note = f"Replaced {c.trigger_resource_type} automatically at original slot"
                c.resolved_at = datetime.now(timezone.utc)
                lr_m = member(db, c.school_id, l.learner_id)
                notify(
                    db,
                    lr_m.user_id,
                    "lesson.resource_substituted",
                    f"Lesson updated: {l.lesson_code}",
                    f"Your {c.trigger_resource_type} was updated for your scheduled lesson; time remains unchanged.",
                    school_id=c.school_id,
                    route="/schedule",
                    entity_type="scheduled_lessons",
                    entity_id=l.id,
                )
                recovered += 1
                continue

            # Scope 2: Propose alternative time (+- 2 hours) requiring approval
            dur = int((l.planned_end_at - l.planned_start_at).total_seconds() // 60)
            alt_found = None
            for offset_min in (30, -30, 60, -60, 90, -90, 120, -120):
                cand_start = l.planned_start_at + timedelta(minutes=offset_min)
                cand_end = cand_start + timedelta(minutes=dur)
                if cand_start <= datetime.now(timezone.utc):
                    continue
                alt_pair = _find_compatible_pair(
                    db,
                    school,
                    cand_start,
                    cand_end,
                    l.activity_type,
                    pickup_pt,
                    dropoff_pt,
                    instructor_preference=eff_pref,
                )
                if alt_pair is not None:
                    alt_inst = db.scalar(
                        select(Instructor).filter_by(school_id=c.school_id, member_id=alt_pair[0])
                    )
                    if eff_pref == "prefer_woman" and not instructor_matches_preference(
                        alt_inst.gender if alt_inst else None, eff_pref
                    ):
                        c.requires_preference_confirmation = True
                        c.preference_exception_note = "Flexible preference: alternative instructor proposed"
                    alt_found = (cand_start, cand_end, alt_pair[0], alt_pair[1])
                    break

            if alt_found is not None:
                c.proposed_start_at, c.proposed_end_at, c.proposed_instructor_id, c.proposed_vehicle_id = alt_found
                c.status = "PROPOSAL_READY"
                c.resolution_note = "Alternative time slot proposed; awaiting confirmation"
                l.status = "RESCHEDULING_REQUIRED"
                proposals += 1
            else:
                c.status = "ESCALATED"
                c.resolution_note = "No automatic replacement or nearby slot available; escalated to office staff"
                l.status = "RESCHEDULING_REQUIRED"
                escalated += 1
        except Exception as exc:
            c.last_error = str(exc)[:300]
            if c.attempts >= 3:
                c.status = "FAILED"

    db.flush()
    return {"recovered": recovered, "proposals": proposals, "escalated": escalated}


@router.get("/scheduling/recovery-cases")
def list_recovery_cases(db: DB, m: Member):
    _require_perm(db, m, "scheduling.read")
    rows = db.scalars(
        select(ScheduleRecoveryCase)
        .filter_by(school_id=m.school_id)
        .order_by(ScheduleRecoveryCase.created.desc())
        .limit(50)
    ).all()
    return {
        "items": [
            {
                "id": str(c.id),
                "trigger_type": c.trigger_type,
                "trigger_resource_type": c.trigger_resource_type,
                "trigger_resource_id": str(c.trigger_resource_id),
                "affected_lesson_id": str(c.affected_lesson_id),
                "status": c.status,
                "attempts": c.attempts,
                "proposed_start_at": c.proposed_start_at,
                "proposed_end_at": c.proposed_end_at,
                "proposed_instructor_id": str(c.proposed_instructor_id) if c.proposed_instructor_id else None,
                "proposed_vehicle_id": str(c.proposed_vehicle_id) if c.proposed_vehicle_id else None,
                "resolution_note": c.resolution_note,
                "created": c.created,
            }
            for c in rows
        ]
    }


@router.post("/scheduling/recovery-cases/process")
def run_recovery_now(db: DB, m: Member):
    _require_perm(db, m, "scheduling.manage")
    return process_pending_recovery_cases(db, m.school_id)


@router.post("/scheduling/recovery-cases/{case_id}/approve")
def approve_recovery_proposal(case_id: UUID, db: DB, m: Member, actor: Actor):
    _require_perm(db, m, "scheduling.manage")
    c = db.scalar(
        select(ScheduleRecoveryCase).filter_by(school_id=m.school_id, id=case_id)
    )
    require(c is not None, 404, "Recovery case not found")
    require(
        c.status == "PROPOSAL_READY" and c.proposed_start_at is not None,
        409,
        "Recovery case has no pending time proposal",
    )
    l = db.scalar(
        select(ScheduledLesson).filter_by(
            school_id=m.school_id, id=c.affected_lesson_id
        )
    )
    require(l is not None, 404, "Affected lesson not found")
    school = db.scalar(select(School).filter_by(id=m.school_id))
    require(school is not None, 404, "School not found")

    for res in db.scalars(
        select(ResourceReservation).filter_by(school_id=m.school_id, lesson_id=l.id, active=True)
    ).all():
        res.active = False
    db.flush()

    dur = int((l.planned_end_at - l.planned_start_at).total_seconds() // 60)
    new_l = create_lesson_booking(
        db,
        school,
        m,
        actor,
        LessonCreateInput(
            learner_id=l.learner_id,
            enrollment_id=l.enrollment_id,
            trial_request_id=l.trial_request_id,
            activity_type=l.activity_type,
            planned_start_at=c.proposed_start_at,
            duration_minutes=dur,
            instructor_id=c.proposed_instructor_id,
            vehicle_id=c.proposed_vehicle_id,
            pickup_label=l.pickup_label,
            pickup_lat=l.pickup_lat,
            pickup_lon=l.pickup_lon,
            dropoff_label=l.dropoff_label,
            dropoff_lat=l.dropoff_lat,
            dropoff_lon=l.dropoff_lon,
            instructor_preference=l.instructor_preference_snapshot,
            accept_preference_exception=c.requires_preference_confirmation,
            preference_exception_note=c.preference_exception_note,
        ),
        booking_source="recovery",
        skip_entitlement_reserve=l.entitlement_reserved,
        rescheduled_from_id=l.id,
    )
    l.status = "CANCELLED"
    l.cancellation_reason = f"Recovered to {new_l.lesson_code}"
    l.cancelled_by_category = "school"
    l.entitlement_reserved = False
    c.status = "RESOLVED"
    c.resolved_at = datetime.now(timezone.utc)
    audit(db, "recovery.proposal_approved", c, actor, m.school_id, new_lesson_id=str(new_l.id))
    return {"ok": True, "new_lesson_id": str(new_l.id)}


class HorizonProposalInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_date: date
    time_limit_ms: int = Field(1500, ge=100, le=10000)


@router.post("/scheduling/proposals", status_code=201)
def create_rolling_horizon_proposal(
    data: HorizonProposalInput, db: DB, m: Member, actor: Actor
):
    _require_perm(db, m, "scheduling.optimize")
    school = db.scalar(select(School).filter_by(id=m.school_id))
    require(school is not None, 404, "School not found")
    tz = ZoneInfo(school.timezone)
    day_start = datetime.combine(data.target_date, time.min, tzinfo=tz)
    day_end = datetime.combine(data.target_date, time.max, tzinfo=tz)
    freeze_cutoff = datetime.now(timezone.utc) + timedelta(hours=school.booking_freeze_hours)

    from app.modules.routing import _load_school_resources

    resources = _load_school_resources(db, school.id)
    lessons = db.scalars(
        select(ScheduledLesson).filter(
            ScheduledLesson.school_id == school.id,
            ScheduledLesson.status == "CONFIRMED",
            ScheduledLesson.planned_start_at >= day_start,
            ScheduledLesson.planned_start_at <= day_end,
        )
    ).all()

    base_lat = school.latitude if school.latitude is not None else 9.9312
    base_lon = school.longitude if school.longitude is not None else 76.2673
    reqs: list[TrainingRequestInput] = []
    lesson_by_id: dict[str, ScheduledLesson] = {}

    for l in lessons:
        if l.vehicle_id is None:
            continue
        local_st = l.planned_start_at.astimezone(tz)
        st_min = local_st.hour * 60 + local_st.minute
        dur = int((l.planned_end_at - l.planned_start_at).total_seconds() // 60)
        is_locked = l.locked or l.planned_start_at <= freeze_cutoff
        lesson_by_id[str(l.id)] = l
        reqs.append(
            TrainingRequestInput(
                request_id=str(l.id),
                learner_id=str(l.learner_id),
                pickup_lat=l.pickup_lat if l.pickup_lat is not None else base_lat,
                pickup_lon=l.pickup_lon if l.pickup_lon is not None else base_lon,
                dropoff_lat=l.dropoff_lat,
                dropoff_lon=l.dropoff_lon,
                earliest_start_min=st_min if is_locked else max(360, st_min - 60),
                latest_start_min=st_min if is_locked else min(1140, st_min + 60),
                duration_minutes=dur,
                vehicle_category="two_wheeler" if "riding" in l.activity_type else "car",
                locked=is_locked,
                locked_vehicle_id=str(l.vehicle_id) if is_locked else None,
                locked_instructor_id=str(l.instructor_id) if (is_locked and l.instructor_id) else None,
                locked_start_min=st_min if is_locked else None,
            )
        )

    svc = CachedRoutingService()
    opt = solve_fleet_routes(
        db,
        svc,
        reqs,
        resources,
        SolverConfig(solver_name="ortools_gls", time_limit_ms=data.time_limit_ms),
    )

    changes: list[dict] = []
    for rt in opt.routes:
        for st in rt.stops:
            orig = lesson_by_id.get(st.request_id)
            if not orig:
                continue
            new_start_dt = day_start + timedelta(minutes=st.start_min)
            if (
                str(orig.vehicle_id) != rt.vehicle_id
                or str(orig.instructor_id) != rt.instructor_id
                or abs((orig.planned_start_at - new_start_dt).total_seconds()) >= 60
            ):
                changes.append(
                    {
                        "lesson_id": str(orig.id),
                        "lesson_code": orig.lesson_code,
                        "old_vehicle_id": str(orig.vehicle_id),
                        "new_vehicle_id": rt.vehicle_id,
                        "old_instructor_id": str(orig.instructor_id),
                        "new_instructor_id": rt.instructor_id,
                        "old_start_at": orig.planned_start_at.isoformat(),
                        "new_start_at": new_start_dt.isoformat(),
                        "new_end_at": (new_start_dt + timedelta(minutes=st.end_min - st.start_min)).isoformat(),
                    }
                )

    prop = ScheduleOptimizationProposal(
        school_id=school.id,
        target_date=data.target_date,
        horizon_end=data.target_date,
        status="DRAFT",
        baseline_summary={"lessons_evaluated": len(reqs)},
        proposed_summary={
            "served_count": sum(len(rt.stops) for rt in opt.routes),
            "deadhead_km": round(sum(rt.total_deadhead_m for rt in opt.routes) / 1000.0, 2),
            "idle_minutes": sum(rt.total_idle_min for rt in opt.routes),
            "solver_ms": opt.solver_ms,
        },
        changes=changes,
        base_schedule_version=school.schedule_version,
        created_by_member_id=m.id,
    )
    db.add(prop)
    db.flush()
    audit(db, "scheduling.proposal_created", prop, actor, school.id, changes=len(changes))
    return {
        "id": str(prop.id),
        "status": prop.status,
        "base_schedule_version": prop.base_schedule_version,
        "proposed_summary": prop.proposed_summary,
        "changes": prop.changes,
    }


@router.get("/scheduling/proposals")
def list_proposals(db: DB, m: Member):
    _require_perm(db, m, "scheduling.read")
    rows = db.scalars(
        select(ScheduleOptimizationProposal)
        .filter_by(school_id=m.school_id)
        .order_by(ScheduleOptimizationProposal.created.desc())
        .limit(20)
    ).all()
    return {
        "items": [
            {
                "id": str(p.id),
                "target_date": p.target_date,
                "status": p.status,
                "base_schedule_version": p.base_schedule_version,
                "proposed_summary": p.proposed_summary,
                "changes": p.changes,
                "created": p.created,
            }
            for p in rows
        ]
    }


@router.post("/scheduling/proposals/{proposal_id}/apply")
def apply_proposal(proposal_id: UUID, db: DB, m: Member, actor: Actor):
    _require_perm(db, m, "scheduling.optimize")
    lock(db, f"sched:{m.school_id}")
    school = db.scalar(select(School).filter_by(id=m.school_id))
    require(school is not None, 404, "School not found")
    prop = db.scalar(
        select(ScheduleOptimizationProposal).filter_by(
            school_id=m.school_id, id=proposal_id
        )
    )
    require(prop is not None, 404, "Optimization proposal not found")
    require(prop.status == "DRAFT", 409, f"Proposal is already {prop.status}")

    if school.schedule_version != prop.base_schedule_version:
        prop.status = "STALE"
        require(
            False,
            409,
            "Schedule has changed since this proposal was generated; please generate a fresh proposal.",
        )

    for ch in prop.changes:
        lid = UUID(ch["lesson_id"])
        l = db.scalar(
            select(ScheduledLesson).filter_by(school_id=m.school_id, id=lid)
        )
        require(l is not None and l.status == "CONFIRMED" and not l.locked, 409, "Lesson is no longer eligible")
        new_st = datetime.fromisoformat(ch["new_start_at"])
        new_end = datetime.fromisoformat(ch["new_end_at"])
        new_vid = UUID(ch["new_vehicle_id"])
        new_iid = UUID(ch["new_instructor_id"])

        for res in db.scalars(
            select(ResourceReservation).filter_by(school_id=m.school_id, lesson_id=l.id, active=True)
        ).all():
            res.active = False
        db.flush()

        _validate_instructor_and_vehicle(
            db, school, new_iid, new_vid, new_st, new_end, l.activity_type, None, None, exclude_lesson_id=l.id
        )
        l.vehicle_id = new_vid
        l.instructor_id = new_iid
        l.planned_start_at = new_st
        l.planned_end_at = new_end
        l.schedule_version += 1

        for rtype, rid in (("learner", l.learner_id), ("instructor", new_iid), ("vehicle", new_vid)):
            db.add(
                ResourceReservation(
                    school_id=m.school_id,
                    lesson_id=l.id,
                    resource_type=rtype,
                    resource_id=rid,
                    start_at=new_st,
                    end_at=new_end,
                    reservation_kind="teaching",
                    active=True,
                )
            )
        db.flush()

    prop.status = "APPLIED"
    prop.applied_by_member_id = m.id
    prop.applied_at = datetime.now(timezone.utc)
    school.schedule_version += 1
    audit(db, "scheduling.proposal_applied", prop, actor, m.school_id, changes=len(prop.changes))
    return {"ok": True, "applied_changes": len(prop.changes)}
