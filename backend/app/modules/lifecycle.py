from datetime import date, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select

from app.core.permissions import Actor, Member, roles
from app.core.security import audit, lock, now, require
from app.db.models import (
    Audit,
    ResourceAvailabilityRestriction,
    Course,
    LearnerDocument,
    Enquiry,
    Enrollment,
    EnrollmentEntitlement,
    Guardian,
    Instructor,
    InstructorEarning,
    InstructorShift,
    InterestForm,
    InterestFormSubmission,
    Invoice,
    Learner,
    LessonAssessment,
    LicenceJourney,
    MaintenanceRecord,
    Membership,
    Payment,
    PracticalMockTest,
    ReferralCode,
    Role,
    ScheduledLesson,
    User,
    Vehicle,
    VehicleCustodianAssignment,
    VehicleExpense,
    VehicleIncident,
    VehicleInspection,
    WorkOrder,
)
from app.db.session import DB

router = APIRouter(prefix="/schools/{school_id}/lifecycle")


def _require_staff(db: DB, m: Member, allowed: set[str] | None = None) -> set[str]:
    r = roles(db, m)
    target = allowed or {"owner", "admin", "office"}
    require(bool(r & target), 403, "Insufficient permissions for lifecycle management")
    return r


class InstructorTransitionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_status: Literal["active", "suspended", "inactive"]
    reason: str = Field(min_length=3, max_length=300)
    effective_at: datetime | None = None
    notes: str | None = Field(None, max_length=500)
    lesson_action: Literal["none", "cancel", "reassign"] = "none"
    reassign_to_instructor_id: UUID | None = None
    revoke_membership: bool = False


class LearnerTransitionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_status: Literal["active", "suspended", "withdrawn", "archived"]
    reason: str = Field(min_length=3, max_length=300)
    effective_at: datetime | None = None
    notes: str | None = Field(None, max_length=500)
    cancel_upcoming_lessons: bool = True
    revoke_membership: bool = False


class VehicleTransitionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_status: Literal[
        "available",
        "unavailable",
        "maintenance",
        "out_of_service",
        "retired",
        "disposed",
        "archived",
    ]
    reason: str = Field(min_length=3, max_length=300)
    effective_at: datetime | None = None
    notes: str | None = Field(None, max_length=500)
    disposal_date: date | None = None
    disposal_notes: str | None = Field(None, max_length=500)
    lesson_action: Literal["none", "cancel", "reassign"] = "none"
    reassign_to_vehicle_id: UUID | None = None


class BulkLifecycleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[UUID] = Field(min_length=1, max_length=100)
    target_status: str = Field(min_length=2, max_length=32)
    reason: str = Field(min_length=3, max_length=300)
    notes: str | None = Field(None, max_length=500)


class SimpleStatusTransitionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_status: str = Field(min_length=2, max_length=32)
    reason: str = Field(min_length=3, max_length=300)


def _restore_entitlement_for_cancelled_lesson(db: DB, lsn: ScheduledLesson) -> None:
    if lsn.enrollment_id is None:
        return
    ent = db.scalar(
        select(EnrollmentEntitlement).filter_by(
            school_id=lsn.school_id,
            enrollment_id=lsn.enrollment_id,
            activity_type=lsn.activity_type,
        )
    )
    if ent and ent.reserved_count > 0:
        ent.reserved_count -= 1


def inspect_instructor_impact(db: DB, school_id: UUID, member_id: UUID) -> dict:
    ts = now()
    upcoming = db.scalars(
        select(ScheduledLesson)
        .filter(
            ScheduledLesson.school_id == school_id,
            ScheduledLesson.instructor_id == member_id,
            ScheduledLesson.status == "CONFIRMED",
            ScheduledLesson.planned_end_at >= ts,
        )
        .order_by(ScheduledLesson.planned_start_at.asc())
    ).all()
    historical = (
        db.scalar(
            select(func.count(ScheduledLesson.id)).filter(
                ScheduledLesson.school_id == school_id,
                ScheduledLesson.instructor_id == member_id,
                ScheduledLesson.status.in_(["COMPLETED", "CANCELLED", "NO_SHOW"]),
            )
        )
        or 0
    )
    assigned_learners = (
        db.scalar(
            select(func.count(Learner.id)).filter_by(
                school_id=school_id, instructor_id=member_id
            )
        )
        or 0
    )
    assigned_vehicles = (
        db.scalar(
            select(func.count(VehicleCustodianAssignment.id)).filter_by(
                school_id=school_id, member_id=member_id, active=True
            )
        )
        or 0
    )
    assessments = (
        (
            db.scalar(
                select(func.count(LessonAssessment.id)).filter_by(
                    school_id=school_id, instructor_id=member_id
                )
            )
            or 0
        )
        + (
            db.scalar(
                select(func.count(PracticalMockTest.id)).filter_by(
                    school_id=school_id, instructor_id=member_id
                )
            )
            or 0
        )
    )
    earnings = (
        db.scalar(
            select(func.count(InstructorEarning.id)).filter_by(
                school_id=school_id, instructor_id=member_id
            )
        )
        or 0
    )
    blockers = []
    if len(upcoming) > 0:
        blockers.append(f"{len(upcoming)} upcoming confirmed lesson(s)")
    if historical > 0:
        blockers.append(f"{historical} historical lesson(s)")
    if assessments > 0:
        blockers.append(f"{assessments} assessment(s)")
    if earnings > 0:
        blockers.append(f"{earnings} instructor earning record(s)")
    if assigned_learners > 0:
        blockers.append(f"{assigned_learners} assigned learner(s)")
    if assigned_vehicles > 0:
        blockers.append(f"{assigned_vehicles} active vehicle custodian assignment(s)")

    return {
        "upcoming_lessons": len(upcoming),
        "upcoming_lesson_items": [
            {
                "id": str(l.id),
                "lesson_code": l.lesson_code,
                "planned_start_at": l.planned_start_at.isoformat(),
                "learner_id": str(l.learner_id),
                "vehicle_id": str(l.vehicle_id) if l.vehicle_id else None,
            }
            for l in upcoming[:20]
        ],
        "historical_lessons": int(historical),
        "assigned_learners": int(assigned_learners),
        "assigned_vehicles": int(assigned_vehicles),
        "assessments": int(assessments),
        "earnings": int(earnings),
        "can_delete": len(blockers) == 0,
        "blockers": blockers,
    }


def inspect_learner_impact(db: DB, school_id: UUID, member_id: UUID) -> dict:
    ts = now()
    active_enr = (
        db.scalar(
            select(func.count(Enrollment.id)).filter(
                Enrollment.school_id == school_id,
                Enrollment.learner_id == member_id,
                Enrollment.status.in_(
                    ["DRAFT", "PENDING_DOCUMENTS", "PENDING_AGREEMENT", "PENDING_APPROVAL", "APPROVED", "ACTIVE"]
                ),
            )
        )
        or 0
    )
    total_enr = (
        db.scalar(
            select(func.count(Enrollment.id)).filter_by(
                school_id=school_id, learner_id=member_id
            )
        )
        or 0
    )
    upcoming = (
        db.scalar(
            select(func.count(ScheduledLesson.id)).filter(
                ScheduledLesson.school_id == school_id,
                ScheduledLesson.learner_id == member_id,
                ScheduledLesson.status == "CONFIRMED",
                ScheduledLesson.planned_end_at >= ts,
            )
        )
        or 0
    )
    historical = (
        db.scalar(
            select(func.count(ScheduledLesson.id)).filter(
                ScheduledLesson.school_id == school_id,
                ScheduledLesson.learner_id == member_id,
                ScheduledLesson.status.in_(["COMPLETED", "CANCELLED", "NO_SHOW"]),
            )
        )
        or 0
    )
    invoices = db.scalars(
        select(Invoice).filter(
            Invoice.school_id == school_id,
            Invoice.learner_id == member_id,
            Invoice.document_status != "VOID",
        )
    ).all()
    outstanding_paise = sum(max(0, i.total_paise - i.paid_paise) for i in invoices)
    payments = (
        db.scalar(
            select(func.count(Payment.id)).filter_by(
                school_id=school_id, learner_id=member_id
            )
        )
        or 0
    )
    docs = (
        db.scalar(
            select(func.count(LearnerDocument.id)).filter_by(
                school_id=school_id, learner_id=member_id
            )
        )
        or 0
    )
    licences = (
        db.scalar(
            select(func.count(LicenceJourney.id)).filter_by(
                school_id=school_id, learner_id=member_id
            )
        )
        or 0
    )
    guardians = (
        db.scalar(
            select(func.count(Guardian.id)).filter_by(
                school_id=school_id, learner_id=member_id, active=True
            )
        )
        or 0
    )
    blockers = []
    if total_enr > 0:
        blockers.append(f"{total_enr} enrollment(s)")
    if upcoming > 0 or historical > 0:
        blockers.append(f"{upcoming + historical} lesson record(s)")
    if len(invoices) > 0:
        blockers.append(f"{len(invoices)} invoice(s)")
    if payments > 0:
        blockers.append(f"{payments} payment(s)")
    if docs > 0:
        blockers.append(f"{docs} document(s)")
    if licences > 0:
        blockers.append(f"{licences} licence journey record(s)")

    return {
        "active_enrollments": int(active_enr),
        "total_enrollments": int(total_enr),
        "upcoming_lessons": int(upcoming),
        "historical_lessons": int(historical),
        "invoices_count": len(invoices),
        "outstanding_paise": int(outstanding_paise),
        "payments_count": int(payments),
        "documents_count": int(docs),
        "licence_journeys_count": int(licences),
        "guardian_links_count": int(guardians),
        "can_delete": len(blockers) == 0,
        "blockers": blockers,
    }


def inspect_vehicle_impact(db: DB, school_id: UUID, vehicle_id: UUID) -> dict:
    ts = now()
    upcoming = db.scalars(
        select(ScheduledLesson)
        .filter(
            ScheduledLesson.school_id == school_id,
            ScheduledLesson.vehicle_id == vehicle_id,
            ScheduledLesson.status == "CONFIRMED",
            ScheduledLesson.planned_end_at >= ts,
        )
        .order_by(ScheduledLesson.planned_start_at.asc())
    ).all()
    historical = (
        db.scalar(
            select(func.count(ScheduledLesson.id)).filter(
                ScheduledLesson.school_id == school_id,
                ScheduledLesson.vehicle_id == vehicle_id,
                ScheduledLesson.status.in_(["COMPLETED", "CANCELLED", "NO_SHOW"]),
            )
        )
        or 0
    )
    work_orders = (
        db.scalar(
            select(func.count(WorkOrder.id)).filter_by(
                school_id=school_id, vehicle_id=vehicle_id
            )
        )
        or 0
    )
    active_work_orders = (
        db.scalar(
            select(func.count(WorkOrder.id)).filter(
                WorkOrder.school_id == school_id,
                WorkOrder.vehicle_id == vehicle_id,
                WorkOrder.status.in_(["OPEN", "ASSIGNED", "IN_PROGRESS"]),
            )
        )
        or 0
    )
    maintenance = (
        db.scalar(
            select(func.count(MaintenanceRecord.id)).filter_by(
                school_id=school_id, vehicle_id=vehicle_id
            )
        )
        or 0
    )
    inspections = (
        db.scalar(
            select(func.count(VehicleInspection.id)).filter_by(
                school_id=school_id, vehicle_id=vehicle_id
            )
        )
        or 0
    )
    expenses = (
        db.scalar(
            select(func.count(VehicleExpense.id)).filter_by(
                school_id=school_id, vehicle_id=vehicle_id
            )
        )
        or 0
    )
    incidents = (
        db.scalar(
            select(func.count(VehicleIncident.id)).filter_by(
                school_id=school_id, vehicle_id=vehicle_id
            )
        )
        or 0
    )
    custodians = (
        db.scalar(
            select(func.count(VehicleCustodianAssignment.id)).filter_by(
                school_id=school_id, vehicle_id=vehicle_id, active=True
            )
        )
        or 0
    )
    active_restrictions = (
        db.scalar(
            select(func.count(ResourceAvailabilityRestriction.id)).filter_by(
                school_id=school_id,
                resource_type="vehicle",
                vehicle_id=vehicle_id,
                active=True,
            )
        )
        or 0
    )

    blockers = []
    if len(upcoming) > 0:
        blockers.append(f"{len(upcoming)} upcoming confirmed lesson(s)")
    if historical > 0:
        blockers.append(f"{historical} historical lesson(s)")
    if work_orders > 0:
        blockers.append(f"{work_orders} work order(s)")
    if maintenance > 0:
        blockers.append(f"{maintenance} maintenance record(s)")
    if inspections > 0:
        blockers.append(f"{inspections} inspection(s)")
    if expenses > 0:
        blockers.append(f"{expenses} expense record(s)")
    if incidents > 0:
        blockers.append(f"{incidents} incident(s)")
    if custodians > 0:
        blockers.append(f"{custodians} active custodian assignment(s)")

    return {
        "upcoming_lessons": len(upcoming),
        "upcoming_lesson_items": [
            {
                "id": str(l.id),
                "lesson_code": l.lesson_code,
                "planned_start_at": l.planned_start_at.isoformat(),
                "learner_id": str(l.learner_id),
                "instructor_id": str(l.instructor_id) if l.instructor_id else None,
            }
            for l in upcoming[:20]
        ],
        "historical_lessons": int(historical),
        "work_orders": int(work_orders),
        "active_work_orders": int(active_work_orders),
        "maintenance_records": int(maintenance),
        "inspections": int(inspections),
        "expenses": int(expenses),
        "incidents": int(incidents),
        "active_custodians": int(custodians),
        "active_restrictions": int(active_restrictions),
        "can_delete": len(blockers) == 0,
        "blockers": blockers,
    }


@router.get("/instructors/{member_id}/impact")
def get_instructor_impact(member_id: UUID, db: DB, m: Member):
    _require_staff(db, m, {"owner", "admin"})
    inst = db.scalar(
        select(Instructor).filter_by(school_id=m.school_id, member_id=member_id)
    )
    require(inst is not None, 404, "Instructor profile not found")
    return {
        "member_id": str(member_id),
        "engagement_status": inst.engagement_status,
        **inspect_instructor_impact(db, m.school_id, member_id),
    }


@router.post("/instructors/{member_id}/transition")
def transition_instructor(
    member_id: UUID,
    data: InstructorTransitionInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_staff(db, m, {"owner", "admin"})
    inst = db.scalar(
        select(Instructor)
        .filter_by(school_id=m.school_id, member_id=member_id)
        .with_for_update()
    )
    require(inst is not None, 404, "Instructor profile not found")
    prev_status = inst.engagement_status
    ts = now()
    upcoming = db.scalars(
        select(ScheduledLesson).filter(
            ScheduledLesson.school_id == m.school_id,
            ScheduledLesson.instructor_id == member_id,
            ScheduledLesson.status == "CONFIRMED",
            ScheduledLesson.planned_end_at >= ts,
        )
    ).all()

    affected_count = len(upcoming)
    if data.target_status in ("suspended", "inactive") and affected_count > 0:
        require(
            data.lesson_action != "none",
            409,
            f"Instructor has {affected_count} upcoming confirmed lesson(s). Choose cancel or reassign before changing status.",
        )
        if data.lesson_action == "cancel":
            for lsn in upcoming:
                lsn.status = "CANCELLED"
                _restore_entitlement_for_cancelled_lesson(db, lsn)
        elif data.lesson_action == "reassign":
            require(
                data.reassign_to_instructor_id is not None
                and data.reassign_to_instructor_id != member_id,
                422,
                "Select a different active target instructor for reassignment",
            )
            target_inst = db.scalar(
                select(Instructor).filter_by(
                    school_id=m.school_id,
                    member_id=data.reassign_to_instructor_id,
                    engagement_status="active",
                )
            )
            require(
                target_inst is not None,
                404,
                "Target replacement instructor not found or inactive",
            )
            for lsn in upcoming:
                lsn.instructor_id = target_inst.member_id

    inst.engagement_status = data.target_status
    inst.status_reason = data.reason.strip()
    inst.status_effective_at = data.effective_at or ts
    inst.status_notes = data.notes

    if data.revoke_membership and data.target_status in ("suspended", "inactive"):
        mem = db.scalar(
            select(Membership).filter_by(school_id=m.school_id, id=member_id)
        )
        if mem:
            mem.active = False
            mem.status = "revoked" if data.target_status == "inactive" else "suspended"

    audit(
        db,
        "instructor.lifecycle_changed",
        inst,
        actor,
        m.school_id,
        from_status=prev_status,
        to_status=data.target_status,
        reason=inst.status_reason,
        affected_lessons=affected_count,
        lesson_action=data.lesson_action,
    )
    return {
        "ok": True,
        "member_id": str(member_id),
        "engagement_status": inst.engagement_status,
        "affected_lessons": affected_count,
    }


@router.delete("/instructors/{member_id}")
def delete_instructor_profile(member_id: UUID, db: DB, m: Member, actor: Actor):
    _require_staff(db, m, {"owner", "admin"})
    lock(db, f"lifecycle:instructor:{m.school_id}:{member_id}")
    inst = db.scalar(
        select(Instructor)
        .filter_by(school_id=m.school_id, member_id=member_id)
        .with_for_update()
    )
    require(inst is not None, 404, "Instructor profile not found")
    impact = inspect_instructor_impact(db, m.school_id, member_id)
    require(
        impact["can_delete"],
        409,
        f"Cannot permanently delete instructor: {', '.join(impact['blockers'])}. Deactivate instead.",
    )
    db.execute(
        delete(InstructorShift).where(
            InstructorShift.school_id == m.school_id,
            InstructorShift.instructor_id == member_id,
        )
    )
    db.execute(
        delete(ResourceAvailabilityRestriction).where(
            ResourceAvailabilityRestriction.school_id == m.school_id,
            ResourceAvailabilityRestriction.resource_type == "instructor",
            ResourceAvailabilityRestriction.instructor_id == member_id,
        )
    )
    db.execute(
        delete(Role).where(
            Role.school_id == m.school_id,
            Role.member_id == member_id,
            Role.role == "instructor",
        )
    )
    db.delete(inst)
    audit(db, "instructor.deleted", inst, actor, m.school_id, member_id=str(member_id))
    return {"ok": True, "deleted": True}


@router.post("/instructors/bulk")
def bulk_instructor_lifecycle(data: BulkLifecycleInput, db: DB, m: Member, actor: Actor):
    _require_staff(db, m, {"owner", "admin"})
    require(
        data.target_status in ("active", "suspended", "inactive"),
        422,
        "Invalid instructor target_status",
    )
    ts = now()
    updated = []
    skipped = []
    for mid in data.ids:
        inst = db.scalar(
            select(Instructor)
            .filter_by(school_id=m.school_id, member_id=mid)
            .with_for_update()
        )
        if not inst:
            skipped.append({"id": str(mid), "reason": "Not found"})
            continue
        if data.target_status in ("suspended", "inactive"):
            up_cnt = (
                db.scalar(
                    select(func.count(ScheduledLesson.id)).filter(
                        ScheduledLesson.school_id == m.school_id,
                        ScheduledLesson.instructor_id == mid,
                        ScheduledLesson.status == "CONFIRMED",
                        ScheduledLesson.planned_end_at >= ts,
                    )
                )
                or 0
            )
            if up_cnt > 0:
                skipped.append(
                    {"id": str(mid), "reason": f"Has {up_cnt} upcoming confirmed lesson(s)"}
                )
                continue
        prev = inst.engagement_status
        inst.engagement_status = data.target_status
        inst.status_reason = data.reason.strip()
        inst.status_effective_at = ts
        inst.status_notes = data.notes
        audit(
            db,
            "instructor.lifecycle_changed",
            inst,
            actor,
            m.school_id,
            from_status=prev,
            to_status=data.target_status,
            reason=inst.status_reason,
            bulk=True,
        )
        updated.append(str(mid))
    return {"updated": updated, "skipped": skipped}


@router.get("/learners/{member_id}/impact")
def get_learner_impact(member_id: UUID, db: DB, m: Member):
    _require_staff(db, m, {"owner", "admin", "office"})
    lr = db.scalar(select(Learner).filter_by(school_id=m.school_id, member_id=member_id))
    require(lr is not None, 404, "Learner profile not found")
    return {
        "member_id": str(member_id),
        "lifecycle_status": lr.lifecycle_status,
        **inspect_learner_impact(db, m.school_id, member_id),
    }


@router.post("/learners/{member_id}/transition")
def transition_learner(
    member_id: UUID,
    data: LearnerTransitionInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_staff(db, m, {"owner", "admin", "office"})
    lr = db.scalar(
        select(Learner)
        .filter_by(school_id=m.school_id, member_id=member_id)
        .with_for_update()
    )
    require(lr is not None, 404, "Learner profile not found")
    prev = lr.lifecycle_status
    ts = now()
    cancelled_lessons = 0
    if data.target_status != "active" and data.cancel_upcoming_lessons:
        upcoming = db.scalars(
            select(ScheduledLesson).filter(
                ScheduledLesson.school_id == m.school_id,
                ScheduledLesson.learner_id == member_id,
                ScheduledLesson.status == "CONFIRMED",
                ScheduledLesson.planned_end_at >= ts,
            )
        ).all()
        for lsn in upcoming:
            lsn.status = "CANCELLED"
            _restore_entitlement_for_cancelled_lesson(db, lsn)
            cancelled_lessons += 1

    lr.lifecycle_status = data.target_status
    lr.status_reason = data.reason.strip()
    lr.status_effective_at = data.effective_at or ts
    lr.status_notes = data.notes

    if data.revoke_membership and data.target_status in ("suspended", "withdrawn", "archived"):
        mem = db.scalar(
            select(Membership).filter_by(school_id=m.school_id, id=member_id)
        )
        if mem:
            mem.active = False
            mem.status = "suspended" if data.target_status == "suspended" else "revoked"

    audit(
        db,
        "learner.lifecycle_changed",
        lr,
        actor,
        m.school_id,
        from_status=prev,
        to_status=data.target_status,
        reason=lr.status_reason,
        cancelled_lessons=cancelled_lessons,
    )
    return {
        "ok": True,
        "member_id": str(member_id),
        "lifecycle_status": lr.lifecycle_status,
        "cancelled_lessons": cancelled_lessons,
    }


@router.delete("/learners/{member_id}")
def delete_learner_profile(member_id: UUID, db: DB, m: Member, actor: Actor):
    _require_staff(db, m, {"owner", "admin"})
    lock(db, f"lifecycle:learner:{m.school_id}:{member_id}")
    lr = db.scalar(
        select(Learner)
        .filter_by(school_id=m.school_id, member_id=member_id)
        .with_for_update()
    )
    require(lr is not None, 404, "Learner profile not found")
    impact = inspect_learner_impact(db, m.school_id, member_id)
    require(
        impact["can_delete"],
        409,
        f"Cannot permanently delete learner: {', '.join(impact['blockers'])}. Archive or withdraw instead.",
    )
    db.execute(
        delete(Guardian).where(
            Guardian.school_id == m.school_id,
            Guardian.learner_id == member_id,
        )
    )
    db.execute(
        delete(Role).where(
            Role.school_id == m.school_id,
            Role.member_id == member_id,
            Role.role == "student",
        )
    )
    db.delete(lr)
    audit(db, "learner.deleted", lr, actor, m.school_id, member_id=str(member_id))
    return {"ok": True, "deleted": True}


@router.post("/learners/bulk")
def bulk_learner_lifecycle(data: BulkLifecycleInput, db: DB, m: Member, actor: Actor):
    _require_staff(db, m, {"owner", "admin", "office"})
    require(
        data.target_status in ("active", "suspended", "withdrawn", "archived"),
        422,
        "Invalid learner target_status",
    )
    ts = now()
    updated = []
    skipped = []
    for mid in data.ids:
        lr = db.scalar(
            select(Learner)
            .filter_by(school_id=m.school_id, member_id=mid)
            .with_for_update()
        )
        if not lr:
            skipped.append({"id": str(mid), "reason": "Not found"})
            continue
        prev = lr.lifecycle_status
        lr.lifecycle_status = data.target_status
        lr.status_reason = data.reason.strip()
        lr.status_effective_at = ts
        lr.status_notes = data.notes
        audit(
            db,
            "learner.lifecycle_changed",
            lr,
            actor,
            m.school_id,
            from_status=prev,
            to_status=data.target_status,
            reason=lr.status_reason,
            bulk=True,
        )
        updated.append(str(mid))
    return {"updated": updated, "skipped": skipped}


@router.get("/vehicles/{vehicle_id}/impact")
def get_vehicle_impact(vehicle_id: UUID, db: DB, m: Member):
    _require_staff(db, m, {"owner", "admin", "office"})
    veh = db.scalar(select(Vehicle).filter_by(school_id=m.school_id, id=vehicle_id))
    require(veh is not None, 404, "Vehicle not found")
    return {
        "vehicle_id": str(vehicle_id),
        "operational_status": veh.operational_status,
        **inspect_vehicle_impact(db, m.school_id, vehicle_id),
    }


@router.post("/vehicles/{vehicle_id}/transition")
def transition_vehicle(
    vehicle_id: UUID,
    data: VehicleTransitionInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_staff(db, m, {"owner", "admin", "office"})
    veh = db.scalar(
        select(Vehicle)
        .filter_by(school_id=m.school_id, id=vehicle_id)
        .with_for_update()
    )
    require(veh is not None, 404, "Vehicle not found")
    prev = veh.operational_status
    ts = now()

    if data.target_status == "available":
        active_restr = (
            db.scalar(
                select(func.count(ResourceAvailabilityRestriction.id)).filter_by(
                    school_id=m.school_id,
                    resource_type="vehicle",
                    vehicle_id=vehicle_id,
                    active=True,
                )
            )
            or 0
        )
        require(
            active_restr == 0,
            409,
            "Cannot return vehicle to service while active safety/breakdown restrictions remain unresolved",
        )
        open_wo = (
            db.scalar(
                select(func.count(WorkOrder.id)).filter(
                    WorkOrder.school_id == m.school_id,
                    WorkOrder.vehicle_id == vehicle_id,
                    WorkOrder.status.in_(["OPEN", "ASSIGNED", "IN_PROGRESS"]),
                )
            )
            or 0
        )
        require(
            open_wo == 0,
            409,
            "Cannot return vehicle to service while active maintenance work orders remain open",
        )
    else:
        upcoming = db.scalars(
            select(ScheduledLesson).filter(
                ScheduledLesson.school_id == m.school_id,
                ScheduledLesson.vehicle_id == vehicle_id,
                ScheduledLesson.status == "CONFIRMED",
                ScheduledLesson.planned_end_at >= ts,
            )
        ).all()
        if len(upcoming) > 0:
            require(
                data.lesson_action != "none",
                409,
                f"Vehicle has {len(upcoming)} upcoming confirmed lesson(s). Choose cancel or reassign first.",
            )
            if data.lesson_action == "cancel":
                for lsn in upcoming:
                    lsn.status = "CANCELLED"
                    _restore_entitlement_for_cancelled_lesson(db, lsn)
            elif data.lesson_action == "reassign":
                require(
                    data.reassign_to_vehicle_id is not None
                    and data.reassign_to_vehicle_id != vehicle_id,
                    422,
                    "Select a different available replacement vehicle",
                )
                target_v = db.scalar(
                    select(Vehicle).filter_by(
                        school_id=m.school_id,
                        id=data.reassign_to_vehicle_id,
                        operational_status="available",
                    )
                )
                require(target_v is not None, 404, "Target replacement vehicle not found or unavailable")
                for lsn in upcoming:
                    lsn.vehicle_id = target_v.id

    veh.operational_status = data.target_status
    veh.status_reason = data.reason.strip()
    veh.status_effective_at = data.effective_at or ts
    veh.status_notes = data.notes
    if data.disposal_date is not None:
        veh.disposal_date = data.disposal_date
    if data.disposal_notes is not None:
        veh.disposal_notes = data.disposal_notes

    audit(
        db,
        "vehicle.lifecycle_changed",
        veh,
        actor,
        m.school_id,
        from_status=prev,
        to_status=data.target_status,
        reason=veh.status_reason,
    )
    return {"ok": True, "vehicle_id": str(vehicle_id), "operational_status": veh.operational_status}


@router.delete("/vehicles/{vehicle_id}")
def delete_vehicle_record(vehicle_id: UUID, db: DB, m: Member, actor: Actor):
    _require_staff(db, m, {"owner", "admin"})
    lock(db, f"lifecycle:vehicle:{m.school_id}:{vehicle_id}")
    veh = db.scalar(
        select(Vehicle).filter_by(school_id=m.school_id, id=vehicle_id).with_for_update()
    )
    require(veh is not None, 404, "Vehicle not found")
    impact = inspect_vehicle_impact(db, m.school_id, vehicle_id)
    require(
        impact["can_delete"],
        409,
        f"Cannot permanently delete vehicle: {', '.join(impact['blockers'])}. Retire or archive instead.",
    )
    db.delete(veh)
    audit(db, "vehicle.deleted", veh, actor, m.school_id, fleet_code=veh.fleet_code)
    return {"ok": True, "deleted": True}


@router.post("/vehicles/bulk")
def bulk_vehicle_lifecycle(data: BulkLifecycleInput, db: DB, m: Member, actor: Actor):
    _require_staff(db, m, {"owner", "admin", "office"})
    require(
        data.target_status
        in ("available", "unavailable", "maintenance", "out_of_service", "retired", "disposed", "archived"),
        422,
        "Invalid vehicle target_status",
    )
    ts = now()
    updated = []
    skipped = []
    for vid in data.ids:
        veh = db.scalar(
            select(Vehicle).filter_by(school_id=m.school_id, id=vid).with_for_update()
        )
        if not veh:
            skipped.append({"id": str(vid), "reason": "Not found"})
            continue
        if data.target_status == "available":
            active_restr = (
                db.scalar(
                    select(func.count(ResourceAvailabilityRestriction.id)).filter_by(
                        school_id=m.school_id,
                        resource_type="vehicle",
                        vehicle_id=vid,
                        active=True,
                    )
                )
                or 0
            )
            if active_restr > 0:
                skipped.append({"id": str(vid), "reason": "Has unresolved safety restriction"})
                continue
        else:
            up_cnt = (
                db.scalar(
                    select(func.count(ScheduledLesson.id)).filter(
                        ScheduledLesson.school_id == m.school_id,
                        ScheduledLesson.vehicle_id == vid,
                        ScheduledLesson.status == "CONFIRMED",
                        ScheduledLesson.planned_end_at >= ts,
                    )
                )
                or 0
            )
            if up_cnt > 0:
                skipped.append({"id": str(vid), "reason": f"Has {up_cnt} upcoming confirmed lesson(s)"})
                continue
        prev = veh.operational_status
        veh.operational_status = data.target_status
        veh.status_reason = data.reason.strip()
        veh.status_effective_at = ts
        veh.status_notes = data.notes
        audit(
            db,
            "vehicle.lifecycle_changed",
            veh,
            actor,
            m.school_id,
            from_status=prev,
            to_status=data.target_status,
            reason=veh.status_reason,
            bulk=True,
        )
        updated.append(str(vid))
    return {"updated": updated, "skipped": skipped}


@router.post("/courses/{course_id}/transition")
def transition_course(
    course_id: UUID,
    data: SimpleStatusTransitionInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_staff(db, m, {"owner", "admin"})
    require(data.target_status in ("active", "paused", "archived"), 422, "Invalid course status")
    c = db.scalar(select(Course).filter_by(school_id=m.school_id, id=course_id).with_for_update())
    require(c is not None, 404, "Course not found")
    prev = c.lifecycle_status
    c.lifecycle_status = data.target_status
    c.active = data.target_status == "active"
    audit(db, "course.lifecycle_changed", c, actor, m.school_id, from_status=prev, to_status=c.lifecycle_status, reason=data.reason)
    return {"ok": True, "lifecycle_status": c.lifecycle_status, "active": c.active}


@router.delete("/courses/{course_id}")
def delete_course(course_id: UUID, db: DB, m: Member, actor: Actor):
    _require_staff(db, m, {"owner", "admin"})
    c = db.scalar(select(Course).filter_by(school_id=m.school_id, id=course_id).with_for_update())
    require(c is not None, 404, "Course not found")
    enr_cnt = db.scalar(select(func.count(Enrollment.id)).filter_by(school_id=m.school_id, course_id=course_id)) or 0
    enq_cnt = db.scalar(select(func.count(Enquiry.id)).filter_by(school_id=m.school_id, course_id=course_id)) or 0
    require(enr_cnt == 0 and enq_cnt == 0, 409, "Cannot delete course with existing enquiries or enrollments. Archive instead.")
    db.delete(c)
    audit(db, "course.deleted", c, actor, m.school_id, code=c.code)
    return {"ok": True, "deleted": True}


@router.post("/referrals/{referral_id}/transition")
def transition_referral(
    referral_id: UUID,
    data: SimpleStatusTransitionInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_staff(db, m, {"owner", "admin", "office"})
    require(data.target_status in ("active", "disabled"), 422, "Invalid referral status")
    ref = db.scalar(select(ReferralCode).filter_by(school_id=m.school_id, id=referral_id).with_for_update())
    require(ref is not None, 404, "Referral code not found")
    prev = "active" if ref.active else "disabled"
    ref.active = data.target_status == "active"
    audit(db, "referral.lifecycle_changed", ref, actor, m.school_id, from_status=prev, to_status=data.target_status, reason=data.reason)
    return {"ok": True, "active": ref.active}


@router.delete("/referrals/{referral_id}")
def delete_referral(referral_id: UUID, db: DB, m: Member, actor: Actor):
    _require_staff(db, m, {"owner", "admin"})
    ref = db.scalar(select(ReferralCode).filter_by(school_id=m.school_id, id=referral_id).with_for_update())
    require(ref is not None, 404, "Referral code not found")
    enr_cnt = db.scalar(select(func.count(Enrollment.id)).filter_by(school_id=m.school_id, referral_code_id=referral_id)) or 0
    enq_cnt = db.scalar(select(func.count(Enquiry.id)).filter_by(school_id=m.school_id, referral_code_id=referral_id)) or 0
    require(enr_cnt == 0 and enq_cnt == 0, 409, "Cannot delete referral link with historical enquiries or enrollments. Disable instead.")
    db.delete(ref)
    audit(db, "referral.deleted", ref, actor, m.school_id, code=ref.code)
    return {"ok": True, "deleted": True}


@router.post("/interest-forms/{form_id}/transition")
def transition_interest_form(
    form_id: UUID,
    data: SimpleStatusTransitionInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_staff(db, m, {"owner", "admin", "office"})
    require(data.target_status in ("draft", "published", "archived"), 422, "Invalid form status")
    frm = db.scalar(select(InterestForm).filter_by(school_id=m.school_id, id=form_id).with_for_update())
    require(frm is not None, 404, "Interest form not found")
    prev = frm.status
    frm.status = data.target_status
    audit(db, "interest_form.lifecycle_changed", frm, actor, m.school_id, from_status=prev, to_status=frm.status, reason=data.reason)
    return {"ok": True, "status": frm.status}


@router.delete("/interest-forms/{form_id}")
def delete_interest_form(form_id: UUID, db: DB, m: Member, actor: Actor):
    _require_staff(db, m, {"owner", "admin"})
    frm = db.scalar(select(InterestForm).filter_by(school_id=m.school_id, id=form_id).with_for_update())
    require(frm is not None, 404, "Interest form not found")
    sub_cnt = db.scalar(select(func.count(InterestFormSubmission.id)).filter_by(school_id=m.school_id, form_id=form_id)) or 0
    require(sub_cnt == 0, 409, "Cannot delete interest form with existing submissions. Archive instead.")
    db.delete(frm)
    audit(db, "interest_form.deleted", frm, actor, m.school_id, slug=frm.slug)
    return {"ok": True, "deleted": True}


@router.post("/members/{member_id}/transition")
def transition_member(
    member_id: UUID,
    data: SimpleStatusTransitionInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_staff(db, m, {"owner", "admin"})
    require(data.target_status in ("active", "suspended", "revoked"), 422, "Invalid membership status")
    target = db.scalar(select(Membership).filter_by(school_id=m.school_id, id=member_id).with_for_update())
    require(target is not None, 404, "School membership not found")

    if data.target_status != "active":
        target_roles = set(db.scalars(select(Role.role).filter_by(school_id=m.school_id, member_id=member_id)).all())
        if "owner" in target_roles:
            other_active_owners = (
                db.scalar(
                    select(func.count(Membership.id))
                    .join(Role, (Role.school_id == Membership.school_id) & (Role.member_id == Membership.id))
                    .filter(
                        Membership.school_id == m.school_id,
                        Membership.active.is_(True),
                        Membership.id != member_id,
                        Role.role == "owner",
                    )
                )
                or 0
            )
            require(other_active_owners > 0, 409, "Cannot suspend or revoke the last active organization owner")

    prev = target.status
    target.status = data.target_status
    target.active = data.target_status == "active"
    audit(db, "membership.lifecycle_changed", target, actor, m.school_id, from_status=prev, to_status=target.status, reason=data.reason)
    return {"ok": True, "status": target.status, "active": target.active}


@router.get("/audit/{entity_id}")
def get_entity_lifecycle_audit(entity_id: UUID, db: DB, m: Member):
    _require_staff(db, m, {"owner", "admin", "office"})
    target_ids = {entity_id}
    inst = db.scalar(select(Instructor).filter_by(school_id=m.school_id, member_id=entity_id))
    if inst:
        target_ids.add(inst.id)
    lr = db.scalar(select(Learner).filter_by(school_id=m.school_id, member_id=entity_id))
    if lr:
        target_ids.add(lr.id)
    rows = db.scalars(
        select(Audit)
        .filter(Audit.school_id == m.school_id, Audit.target_id.in_(target_ids))
        .order_by(Audit.created.desc())
        .limit(50)
    ).all()
    return {
        "items": [
            {
                "id": str(a.id),
                "action": a.event,
                "actor_id": str(a.actor) if a.actor else None,
                "data": a.details or {},
                "created": a.created.isoformat(),
            }
            for a in rows
        ]
    }
