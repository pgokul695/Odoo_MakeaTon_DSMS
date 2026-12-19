from datetime import date, datetime, time, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.core.permissions import Actor, Member, roles
from app.core.security import audit, now, require
from app.db.models import (
    InstructorEarning,
    Membership,
    PayrollLineItem,
    PayrollRun,
    SchoolExtension,
    StaffPayrollProfile,
    User,
)
from app.db.session import DB

router = APIRouter(prefix="/schools/{school_id}/payroll")


def _require_payroll_access(db: DB, m: Member) -> None:
    ext = db.scalar(
        select(SchoolExtension).filter_by(
            school_id=m.school_id, extension_id="payroll", enabled=True
        )
    )
    require(ext is not None, 403, "Staff Management & Payroll extension is not enabled")
    r = roles(db, m)
    require(bool(r & {"owner", "admin"}), 403, "Payroll restricted to owner or admin")


class PayrollProfileUpsertInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    branch_id: UUID | None = None
    employment_type: Literal["full_time", "part_time", "contract"] = "full_time"
    base_salary_paise: int = Field(0, ge=0)
    per_lesson_bonus_paise: int = Field(0, ge=0)
    active: bool = True


class PayrollRunCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    period_start: date
    period_end: date


@router.get("/profiles")
def list_profiles(db: DB, m: Member):
    _require_payroll_access(db, m)
    rows = db.scalars(
        select(StaffPayrollProfile).filter_by(school_id=m.school_id)
    ).all()
    names = {
        mem.id: u.name
        for mem, u in db.execute(
            select(Membership, User)
            .join(User, User.id == Membership.user_id)
            .filter(Membership.school_id == m.school_id)
        ).all()
    }
    return {
        "items": [
            {
                "id": str(p.id),
                "member_id": str(p.member_id),
                "staff_name": names.get(p.member_id),
                "branch_id": str(p.branch_id) if p.branch_id else None,
                "employment_type": p.employment_type,
                "base_salary_paise": p.base_salary_paise,
                "per_lesson_bonus_paise": p.per_lesson_bonus_paise,
                "active": p.active,
            }
            for p in rows
        ]
    }


@router.put("/profiles/{member_id}")
def upsert_profile(
    member_id: UUID,
    data: PayrollProfileUpsertInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_payroll_access(db, m)
    target = db.scalar(
        select(Membership).filter_by(school_id=m.school_id, id=member_id)
    )
    require(target is not None, 404, "Staff member not found")
    prof = db.scalar(
        select(StaffPayrollProfile).filter_by(
            school_id=m.school_id, member_id=member_id
        )
    )
    if prof is None:
        prof = StaffPayrollProfile(school_id=m.school_id, member_id=member_id)
        db.add(prof)
    prof.branch_id = data.branch_id
    prof.employment_type = data.employment_type
    prof.base_salary_paise = data.base_salary_paise
    prof.per_lesson_bonus_paise = data.per_lesson_bonus_paise
    prof.active = data.active
    db.flush()
    audit(db, "payroll.profile_updated", prof, actor, m.school_id)
    return {"id": str(prof.id), "member_id": str(prof.member_id)}


@router.get("/runs")
def list_runs(db: DB, m: Member):
    _require_payroll_access(db, m)
    runs = db.scalars(
        select(PayrollRun)
        .filter_by(school_id=m.school_id)
        .order_by(PayrollRun.period_start.desc())
    ).all()
    names = {
        mem.id: u.name
        for mem, u in db.execute(
            select(Membership, User)
            .join(User, User.id == Membership.user_id)
            .filter(Membership.school_id == m.school_id)
        ).all()
    }
    items = []
    for run in runs:
        lines = db.scalars(
            select(PayrollLineItem).filter_by(school_id=m.school_id, run_id=run.id)
        ).all()
        items.append(
            {
                "id": str(run.id),
                "period_start": run.period_start.isoformat(),
                "period_end": run.period_end.isoformat(),
                "status": run.status,
                "total_gross_paise": run.total_gross_paise,
                "line_items": [
                    {
                        "id": str(li.id),
                        "member_id": str(li.member_id),
                        "staff_name": names.get(li.member_id),
                        "branch_id": str(li.branch_id) if li.branch_id else None,
                        "base_paise": li.base_paise,
                        "lesson_earnings_paise": li.lesson_earnings_paise,
                        "deductions_paise": li.deductions_paise,
                        "net_paise": li.net_paise,
                        "status": li.status,
                    }
                    for li in lines
                ],
            }
        )
    return {"items": items}


@router.post("/runs", status_code=201)
def create_run(data: PayrollRunCreateInput, db: DB, m: Member, actor: Actor):
    _require_payroll_access(db, m)
    require(data.period_end >= data.period_start, 422, "period_end must be >= period_start")
    dup = db.scalar(
        select(PayrollRun).filter_by(
            school_id=m.school_id,
            period_start=data.period_start,
            period_end=data.period_end,
        )
    )
    require(dup is None, 409, "A payroll run already exists for this pay period")

    start_dt = datetime.combine(data.period_start, time.min, tzinfo=timezone.utc)
    end_dt = datetime.combine(data.period_end, time.max, tzinfo=timezone.utc)

    profiles = db.scalars(
        select(StaffPayrollProfile).filter_by(school_id=m.school_id, active=True)
    ).all()
    require(len(profiles) > 0, 409, "Configure at least one active staff payroll profile first")

    run = PayrollRun(
        school_id=m.school_id,
        period_start=data.period_start,
        period_end=data.period_end,
        status="DRAFT",
        total_gross_paise=0,
        created_by_member_id=m.id,
    )
    db.add(run)
    db.flush()

    total_gross = 0
    for prof in profiles:
        # Aggregate all InstructorEarning across all branches for this member in the period
        lesson_sum = int(
            db.scalar(
                select(func.coalesce(func.sum(InstructorEarning.amount_paise), 0)).filter(
                    InstructorEarning.school_id == m.school_id,
                    InstructorEarning.instructor_id == prof.member_id,
                    InstructorEarning.created >= start_dt,
                    InstructorEarning.created <= end_dt,
                )
            )
            or 0
        )
        net = prof.base_salary_paise + lesson_sum
        total_gross += net
        db.add(
            PayrollLineItem(
                school_id=m.school_id,
                run_id=run.id,
                member_id=prof.member_id,
                branch_id=prof.branch_id,
                base_paise=prof.base_salary_paise,
                lesson_earnings_paise=lesson_sum,
                deductions_paise=0,
                net_paise=net,
                status="PENDING",
            )
        )
    run.total_gross_paise = total_gross
    audit(db, "payroll.run_created", run, actor, m.school_id, total_gross_paise=total_gross)
    return {"id": str(run.id), "status": run.status, "total_gross_paise": total_gross}


@router.post("/runs/{run_id}/approve")
def approve_run(run_id: UUID, db: DB, m: Member, actor: Actor):
    _require_payroll_access(db, m)
    run = db.scalar(select(PayrollRun).filter_by(school_id=m.school_id, id=run_id))
    require(run is not None, 404, "Payroll run not found")
    require(run.status == "DRAFT", 409, f"Cannot approve run in status {run.status}")
    run.status = "APPROVED"
    run.approved_by_member_id = m.id
    run.approved_at = now()
    audit(db, "payroll.run_approved", run, actor, m.school_id)
    return {"ok": True, "status": run.status}


@router.post("/runs/{run_id}/mark-paid")
def mark_run_paid(run_id: UUID, db: DB, m: Member, actor: Actor):
    _require_payroll_access(db, m)
    run = db.scalar(select(PayrollRun).filter_by(school_id=m.school_id, id=run_id))
    require(run is not None, 404, "Payroll run not found")
    require(run.status == "APPROVED", 409, "Payroll run must be approved before marking paid")
    run.status = "PAID"
    for li in db.scalars(
        select(PayrollLineItem).filter_by(school_id=m.school_id, run_id=run.id)
    ).all():
        li.status = "PAID"
    audit(db, "payroll.run_paid", run, actor, m.school_id)
    return {"ok": True, "status": run.status}
