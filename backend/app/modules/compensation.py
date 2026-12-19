from datetime import date, datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.core.capabilities import effective_permissions
from app.core.permissions import Actor, Member, roles
from app.core.security import audit, require
from app.db.models import (
    CompensationRate,
    CompensationStatement,
    InstructorEarning,
    MaintenanceRecord,
    Membership,
    ScheduledLesson,
    User,
    Vehicle,
    VehicleExpense,
    WorkOrder,
)
from app.db.session import DB

router = APIRouter(prefix="/schools/{school_id}")


def _require_perm(db: DB, m: Member, perm: str) -> None:
    require(perm in effective_permissions(db, m), 403, "Insufficient finance permissions")


class CompensationRateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    instructor_id: UUID | None = None
    activity_type: str = Field(..., min_length=2, max_length=40)
    rate_type: Literal["per_lesson", "hourly"] = "per_lesson"
    rate_paise: int = Field(..., ge=0)


class StatementCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    instructor_id: UUID
    period_start: date
    period_end: date


@router.get("/compensation/rates")
def list_compensation_rates(db: DB, m: Member):
    _require_perm(db, m, "finance.read")
    rows = db.scalars(
        select(CompensationRate)
        .filter_by(school_id=m.school_id, active=True)
        .order_by(CompensationRate.activity_type)
    ).all()
    return {
        "items": [
            {
                "id": str(r.id),
                "instructor_id": str(r.instructor_id) if r.instructor_id else None,
                "activity_type": r.activity_type,
                "rate_type": r.rate_type,
                "rate_paise": r.rate_paise,
            }
            for r in rows
        ]
    }


@router.post("/compensation/rates", status_code=201)
def create_compensation_rate(
    data: CompensationRateInput, db: DB, m: Member, actor: Actor
):
    _require_perm(db, m, "finance.manage")
    for prev in db.scalars(
        select(CompensationRate).filter_by(
            school_id=m.school_id,
            instructor_id=data.instructor_id,
            activity_type=data.activity_type,
            active=True,
        )
    ).all():
        prev.active = False
    rate = CompensationRate(
        school_id=m.school_id,
        instructor_id=data.instructor_id,
        activity_type=data.activity_type,
        rate_type=data.rate_type,
        rate_paise=data.rate_paise,
        active=True,
    )
    db.add(rate)
    db.flush()
    audit(db, "finance.compensation_rate_set", rate, actor, m.school_id, rate_paise=data.rate_paise)
    return {"id": str(rate.id), "rate_paise": rate.rate_paise}


@router.post("/compensation/calculate")
def calculate_instructor_earnings(db: DB, m: Member, actor: Actor):
    _require_perm(db, m, "finance.manage")
    completed = db.scalars(
        select(ScheduledLesson).filter(
            ScheduledLesson.school_id == m.school_id,
            ScheduledLesson.status == "COMPLETED",
            ScheduledLesson.instructor_id.is_not(None),
        )
    ).all()
    rates = db.scalars(
        select(CompensationRate).filter_by(school_id=m.school_id, active=True)
    ).all()

    created = 0
    for l in completed:
        if db.scalar(
            select(InstructorEarning.id).filter_by(
                school_id=m.school_id, lesson_id=l.id
            )
        ):
            continue
        # Specific instructor rate overrides school default activity rate
        rate = next(
            (r for r in rates if r.instructor_id == l.instructor_id and r.activity_type == l.activity_type),
            None,
        ) or next(
            (r for r in rates if r.instructor_id is None and r.activity_type == l.activity_type),
            None,
        )
        if not rate:
            continue
        planned_min = int((l.planned_end_at - l.planned_start_at).total_seconds() // 60)
        actual_min = (
            int((l.actual_end_at - l.actual_start_at).total_seconds() // 60)
            if l.actual_start_at and l.actual_end_at
            else planned_min
        )
        if rate.rate_type == "hourly":
            amt = int(round(rate.rate_paise * (planned_min / 60.0)))
        else:
            amt = rate.rate_paise
        db.add(
            InstructorEarning(
                school_id=m.school_id,
                instructor_id=l.instructor_id,
                lesson_id=l.id,
                compensation_rate_id=rate.id,
                activity_type=l.activity_type,
                planned_minutes=planned_min,
                actual_minutes=max(0, actual_min),
                amount_paise=amt,
                status="CALCULATED",
            )
        )
        created += 1
    db.flush()
    audit(db, "finance.compensation_calculated", m, actor, m.school_id, created=created)
    return {"calculated_count": created}


@router.get("/compensation/earnings")
def list_instructor_earnings(db: DB, m: Member):
    r = roles(db, m)
    stmt = select(InstructorEarning).filter_by(school_id=m.school_id)
    if r & {"owner", "admin", "office"}:
        pass
    elif "instructor" in r:
        stmt = stmt.filter(InstructorEarning.instructor_id == m.id)
    else:
        require(False, 403, "Access denied")
    rows = db.scalars(stmt.order_by(InstructorEarning.created.desc()).limit(100)).all()
    return {
        "items": [
            {
                "id": str(e.id),
                "instructor_id": str(e.instructor_id),
                "lesson_id": str(e.lesson_id),
                "activity_type": e.activity_type,
                "planned_minutes": e.planned_minutes,
                "actual_minutes": e.actual_minutes,
                "amount_paise": e.amount_paise,
                "status": e.status,
            }
            for e in rows
        ]
    }


@router.post("/compensation/earnings/{earning_id}/approve")
def approve_earning(earning_id: UUID, db: DB, m: Member, actor: Actor):
    _require_perm(db, m, "finance.manage")
    e = db.scalar(
        select(InstructorEarning).filter_by(school_id=m.school_id, id=earning_id)
    )
    require(e is not None, 404, "Earning record not found")
    e.status = "APPROVED"
    e.approved_by_member_id = m.id
    audit(db, "finance.earning_approved", e, actor, m.school_id)
    return {"ok": True}


@router.get("/finance/vehicle-costs")
def vehicle_operating_costs(db: DB, m: Member):
    """
    Aggregates authoritative vehicle operating costs while preventing double counting
    across linked VehicleExpense, MaintenanceRecord, and WorkOrder records.
    """
    _require_perm(db, m, "finance.read")
    vehicles = db.scalars(
        select(Vehicle).filter_by(school_id=m.school_id).order_by(Vehicle.fleet_code)
    ).all()
    expenses = db.scalars(select(VehicleExpense).filter_by(school_id=m.school_id)).all()
    maint = db.scalars(select(MaintenanceRecord).filter_by(school_id=m.school_id)).all()
    completed_lessons = db.scalars(
        select(ScheduledLesson).filter_by(school_id=m.school_id, status="COMPLETED")
    ).all()

    linked_maint_ids = {e.maintenance_record_id for e in expenses if e.maintenance_record_id}
    exp_by_vid: dict[UUID, dict[str, int]] = {}
    for e in expenses:
        bucket = exp_by_vid.setdefault(e.vehicle_id, {"fuel_paise": 0, "maintenance_paise": 0, "other_paise": 0})
        if e.category == "fuel":
            bucket["fuel_paise"] += e.amount_paise
        elif e.category in {"maintenance", "repair"}:
            bucket["maintenance_paise"] += e.amount_paise
        else:
            bucket["other_paise"] += e.amount_paise

    # Include unlinked completed MaintenanceRecord actual_cost_paise without double-counting
    for mr in maint:
        if mr.id in linked_maint_ids or mr.actual_cost_paise <= 0:
            continue
        bucket = exp_by_vid.setdefault(mr.vehicle_id, {"fuel_paise": 0, "maintenance_paise": 0, "other_paise": 0})
        bucket["maintenance_paise"] += mr.actual_cost_paise

    lessons_by_vid: dict[UUID, int] = {}
    for l in completed_lessons:
        if l.vehicle_id:
            lessons_by_vid[l.vehicle_id] = lessons_by_vid.get(l.vehicle_id, 0) + 1

    items = []
    for v in vehicles:
        b = exp_by_vid.get(v.id, {"fuel_paise": 0, "maintenance_paise": 0, "other_paise": 0})
        total = b["fuel_paise"] + b["maintenance_paise"] + b["other_paise"]
        l_cnt = lessons_by_vid.get(v.id, 0)
        items.append(
            {
                "vehicle_id": str(v.id),
                "fleet_code": v.fleet_code,
                "registration_number": v.registration_number,
                "fuel_paise": b["fuel_paise"],
                "maintenance_paise": b["maintenance_paise"],
                "other_paise": b["other_paise"],
                "total_cost_paise": total,
                "completed_lessons": l_cnt,
                "cost_per_lesson_paise": int(round(total / l_cnt)) if l_cnt > 0 else None,
            }
        )
    return {"items": items}
