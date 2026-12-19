import csv
import io
from datetime import date, datetime, time, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select

from app.core.permissions import Actor, Member, roles
from app.core.security import audit, now, require
from app.db.models import (
    InstructorEarning,
    Membership,
    PayrollLineItem,
    PayrollRun,
    Role,
    ScheduledLesson,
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
    compensation_mode: Literal["fixed", "hourly", "per_lesson", "hybrid"] = "fixed"
    base_salary_paise: int = Field(0, ge=0)
    hourly_rate_paise: int = Field(0, ge=0)
    per_lesson_bonus_paise: int = Field(0, ge=0)
    effective_from: date | None = None
    active: bool = True


class PayrollRunCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    period_start: date
    period_end: date


class PayrollAdjustInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    adjustment_paise: int = 0
    deductions_paise: int = Field(0, ge=0)
    adjustment_reason: str = Field(min_length=3, max_length=300)


class PayrollPayInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    payment_reference: str = Field(default="BANK-NEFT-BATCH", min_length=2, max_length=120)
    payment_method: Literal["bank_transfer", "upi", "cash", "cheque"] = "bank_transfer"


def _compute_member_period_metrics(
    db: DB,
    school_id: UUID,
    prof: StaffPayrollProfile,
    start_dt: datetime,
    end_dt: datetime,
) -> dict:
    lessons = db.scalars(
        select(ScheduledLesson).filter(
            ScheduledLesson.school_id == school_id,
            ScheduledLesson.instructor_id == prof.member_id,
            ScheduledLesson.status == "COMPLETED",
            ScheduledLesson.planned_start_at >= start_dt,
            ScheduledLesson.planned_start_at <= end_dt,
        )
    ).all()
    completed_lessons_count = len(lessons)
    teaching_hours = round(
        sum(
            max(0.0, (l.planned_end_at - l.planned_start_at).total_seconds() / 3600.0)
            for l in lessons
        ),
        2,
    )
    lesson_days = {l.planned_start_at.date() for l in lessons}
    # Non-instructor staff with fixed/hybrid profiles have standard working days attendance
    attendance_days = (
        len(lesson_days)
        if completed_lessons_count > 0
        else (22 if prof.compensation_mode in ("fixed", "hybrid") else 0)
    )

    earning_sum = int(
        db.scalar(
            select(func.coalesce(func.sum(InstructorEarning.amount_paise), 0)).filter(
                InstructorEarning.school_id == school_id,
                InstructorEarning.instructor_id == prof.member_id,
                InstructorEarning.created >= start_dt,
                InstructorEarning.created <= end_dt,
            )
        )
        or 0
    )

    base_paise = (
        prof.base_salary_paise
        if prof.compensation_mode in ("fixed", "hybrid")
        else 0
    )
    hourly_earnings_paise = (
        int(round(teaching_hours * prof.hourly_rate_paise))
        if prof.compensation_mode in ("hourly", "hybrid")
        else 0
    )
    if prof.compensation_mode in ("per_lesson", "hybrid"):
        lesson_earnings_paise = (
            earning_sum
            if earning_sum > 0
            else completed_lessons_count * prof.per_lesson_bonus_paise
        )
    elif prof.compensation_mode == "fixed" and earning_sum > 0:
        lesson_earnings_paise = earning_sum
    else:
        lesson_earnings_paise = 0

    net_paise = base_paise + hourly_earnings_paise + lesson_earnings_paise
    return {
        "attendance_days": attendance_days,
        "teaching_hours": teaching_hours,
        "completed_lessons_count": completed_lessons_count,
        "base_paise": base_paise,
        "hourly_earnings_paise": hourly_earnings_paise,
        "lesson_earnings_paise": lesson_earnings_paise,
        "net_paise": net_paise,
    }


@router.get("/overview")
def payroll_overview(db: DB, m: Member):
    _require_payroll_access(db, m)
    active_staff = (
        db.scalar(
            select(func.count(StaffPayrollProfile.id)).filter_by(
                school_id=m.school_id, active=True
            )
        )
        or 0
    )
    runs = db.scalars(
        select(PayrollRun)
        .filter_by(school_id=m.school_id)
        .order_by(PayrollRun.period_start.desc())
    ).all()

    pending_approvals = sum(1 for r in runs if r.status in ("DRAFT", "REVIEW"))
    total_paid = sum(r.total_gross_paise for r in runs if r.status == "PAID")
    outstanding_salary = sum(r.total_gross_paise for r in runs if r.status == "APPROVED")
    monthly_obligation = runs[0].total_gross_paise if runs else 0

    return {
        "active_staff_count": int(active_staff),
        "monthly_obligation_paise": int(monthly_obligation),
        "pending_approvals_count": int(pending_approvals),
        "total_paid_paise": int(total_paid),
        "outstanding_salary_paise": int(outstanding_salary),
        "monthly_history": [
            {
                "period": f"{r.period_start.isoformat()} → {r.period_end.isoformat()}",
                "period_start": r.period_start.isoformat(),
                "status": r.status,
                "total_gross_paise": r.total_gross_paise,
            }
            for r in reversed(runs[:8])
        ],
    }


@router.get("/profiles")
def list_profiles(
    db: DB,
    m: Member,
    q: str = Query("", max_length=100),
    compensation_mode: str = Query(""),
    branch_id: UUID | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
):
    _require_payroll_access(db, m)
    # List all non-student/non-parent active staff memberships along with any payroll profile
    staff_roles = {"owner", "admin", "office", "instructor", "mechanic"}
    role_rows = db.execute(
        select(Role.member_id, Role.role).filter(
            Role.school_id == m.school_id, Role.role.in_(staff_roles)
        )
    ).all()
    roles_by_member: dict[UUID, list[str]] = {}
    for mid, rname in role_rows:
        roles_by_member.setdefault(mid, []).append(rname)

    staff_member_ids = set(roles_by_member.keys())
    if not staff_member_ids:
        return {"items": [], "total": 0, "page": page, "page_size": page_size}

    stmt = (
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .filter(
            Membership.school_id == m.school_id,
            Membership.active.is_(True),
            Membership.id.in_(staff_member_ids),
        )
    )
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.filter(or_(User.name.ilike(like), User.email.ilike(like)))

    all_staff = db.execute(stmt.order_by(User.name.asc())).all()
    profiles_by_member = {
        p.member_id: p
        for p in db.scalars(
            select(StaffPayrollProfile).filter_by(school_id=m.school_id)
        ).all()
    }

    # Recent 30-day teaching hours & completed lessons per instructor
    since_dt = now().replace(hour=0, minute=0, second=0, microsecond=0)
    from datetime import timedelta

    since_30 = since_dt - timedelta(days=30)
    recent_lessons = db.scalars(
        select(ScheduledLesson).filter(
            ScheduledLesson.school_id == m.school_id,
            ScheduledLesson.status == "COMPLETED",
            ScheduledLesson.planned_start_at >= since_30,
        )
    ).all()
    lessons_by_inst: dict[UUID, list[ScheduledLesson]] = {}
    for l in recent_lessons:
        if l.instructor_id:
            lessons_by_inst.setdefault(l.instructor_id, []).append(l)

    filtered = []
    for mem, user in all_staff:
        prof = profiles_by_member.get(mem.id)
        if compensation_mode and (not prof or prof.compensation_mode != compensation_mode):
            continue
        if branch_id and (not prof or prof.branch_id != branch_id):
            continue
        lsns = lessons_by_inst.get(mem.id, [])
        hrs = round(
            sum(
                max(0.0, (l.planned_end_at - l.planned_start_at).total_seconds() / 3600.0)
                for l in lsns
            ),
            1,
        )
        filtered.append(
            {
                "id": str(prof.id) if prof else None,
                "member_id": str(mem.id),
                "staff_name": user.name,
                "staff_email": user.email,
                "roles": sorted(roles_by_member.get(mem.id, [])),
                "branch_id": str(prof.branch_id) if prof and prof.branch_id else None,
                "employment_type": prof.employment_type if prof else "full_time",
                "compensation_mode": prof.compensation_mode if prof else "fixed",
                "base_salary_paise": prof.base_salary_paise if prof else 0,
                "hourly_rate_paise": prof.hourly_rate_paise if prof else 0,
                "per_lesson_bonus_paise": prof.per_lesson_bonus_paise if prof else 0,
                "effective_from": prof.effective_from.isoformat()
                if prof and prof.effective_from
                else None,
                "active": prof.active if prof else False,
                "recent_30d_lessons": len(lsns),
                "recent_30d_hours": hrs,
            }
        )

    total = len(filtered)
    start = (page - 1) * page_size
    return {
        "items": filtered[start : start + page_size],
        "total": total,
        "page": page,
        "page_size": page_size,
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
    prof.compensation_mode = data.compensation_mode
    prof.base_salary_paise = data.base_salary_paise
    prof.hourly_rate_paise = data.hourly_rate_paise
    prof.per_lesson_bonus_paise = data.per_lesson_bonus_paise
    prof.effective_from = data.effective_from
    prof.active = data.active
    db.flush()
    audit(db, "payroll.profile_updated", prof, actor, m.school_id)
    return {"id": str(prof.id), "member_id": str(prof.member_id)}


@router.post("/runs/preview")
def preview_run(data: PayrollRunCreateInput, db: DB, m: Member):
    _require_payroll_access(db, m)
    require(data.period_end >= data.period_start, 422, "period_end must be >= period_start")
    start_dt = datetime.combine(data.period_start, time.min, tzinfo=timezone.utc)
    end_dt = datetime.combine(data.period_end, time.max, tzinfo=timezone.utc)

    profiles = db.scalars(
        select(StaffPayrollProfile).filter_by(school_id=m.school_id, active=True)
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
    total_gross = 0
    for prof in profiles:
        calc = _compute_member_period_metrics(db, m.school_id, prof, start_dt, end_dt)
        total_gross += calc["net_paise"]
        items.append(
            {
                "member_id": str(prof.member_id),
                "staff_name": names.get(prof.member_id),
                "compensation_mode": prof.compensation_mode,
                **calc,
            }
        )
    return {"total_gross_paise": total_gross, "items": items}


@router.get("/runs")
def list_runs(
    db: DB,
    m: Member,
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=50),
):
    _require_payroll_access(db, m)
    total = (
        db.scalar(
            select(func.count(PayrollRun.id)).filter_by(school_id=m.school_id)
        )
        or 0
    )
    runs = db.scalars(
        select(PayrollRun)
        .filter_by(school_id=m.school_id)
        .order_by(PayrollRun.period_start.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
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
                "approved_at": run.approved_at.isoformat() if run.approved_at else None,
                "payment_reference": run.payment_reference,
                "payment_method": run.payment_method,
                "paid_at": run.paid_at.isoformat() if run.paid_at else None,
                "line_items": [
                    {
                        "id": str(li.id),
                        "member_id": str(li.member_id),
                        "staff_name": names.get(li.member_id),
                        "branch_id": str(li.branch_id) if li.branch_id else None,
                        "attendance_days": li.attendance_days,
                        "teaching_hours": li.teaching_hours,
                        "completed_lessons_count": li.completed_lessons_count,
                        "base_paise": li.base_paise,
                        "hourly_earnings_paise": li.hourly_earnings_paise,
                        "lesson_earnings_paise": li.lesson_earnings_paise,
                        "adjustment_paise": li.adjustment_paise,
                        "adjustment_reason": li.adjustment_reason,
                        "deductions_paise": li.deductions_paise,
                        "net_paise": li.net_paise,
                        "payslip_number": li.payslip_number,
                        "status": li.status,
                    }
                    for li in lines
                ],
            }
        )
    return {"items": items, "total": int(total), "page": page, "page_size": page_size}


@router.post("/runs", status_code=201)
def create_run(data: PayrollRunCreateInput, db: DB, m: Member, actor: Actor):
    _require_payroll_access(db, m)
    require(data.period_end >= data.period_start, 422, "period_end must be >= period_start")
    overlap = db.scalar(
        select(PayrollRun).filter(
            PayrollRun.school_id == m.school_id,
            PayrollRun.period_start <= data.period_end,
            PayrollRun.period_end >= data.period_start,
        )
    )
    require(
        overlap is None,
        409,
        "A payroll run already exists covering part or all of this pay period",
    )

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
    for idx, prof in enumerate(profiles, start=1):
        calc = _compute_member_period_metrics(db, m.school_id, prof, start_dt, end_dt)
        total_gross += calc["net_paise"]
        slip_no = f"PAY-{data.period_start.strftime('%Y%m')}-{idx:03d}"
        db.add(
            PayrollLineItem(
                school_id=m.school_id,
                run_id=run.id,
                member_id=prof.member_id,
                branch_id=prof.branch_id,
                attendance_days=calc["attendance_days"],
                teaching_hours=calc["teaching_hours"],
                completed_lessons_count=calc["completed_lessons_count"],
                base_paise=calc["base_paise"],
                hourly_earnings_paise=calc["hourly_earnings_paise"],
                lesson_earnings_paise=calc["lesson_earnings_paise"],
                adjustment_paise=0,
                deductions_paise=0,
                net_paise=calc["net_paise"],
                payslip_number=slip_no,
                status="PENDING",
            )
        )
    run.total_gross_paise = total_gross
    audit(db, "payroll.run_created", run, actor, m.school_id, total_gross_paise=total_gross)
    return {"id": str(run.id), "status": run.status, "total_gross_paise": total_gross}


@router.post("/runs/{run_id}/submit-review")
def submit_run_for_review(run_id: UUID, db: DB, m: Member, actor: Actor):
    _require_payroll_access(db, m)
    run = db.scalar(select(PayrollRun).filter_by(school_id=m.school_id, id=run_id))
    require(run is not None, 404, "Payroll run not found")
    require(run.status == "DRAFT", 409, f"Cannot submit run in status {run.status}")
    run.status = "REVIEW"
    audit(db, "payroll.run_submitted_for_review", run, actor, m.school_id)
    return {"ok": True, "status": run.status}


@router.post("/runs/{run_id}/items/{item_id}/adjust")
def adjust_line_item(
    run_id: UUID,
    item_id: UUID,
    data: PayrollAdjustInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_payroll_access(db, m)
    run = db.scalar(select(PayrollRun).filter_by(school_id=m.school_id, id=run_id))
    require(run is not None, 404, "Payroll run not found")
    require(
        run.status in ("DRAFT", "REVIEW"),
        409,
        "Cannot adjust line items after payroll approval",
    )
    li = db.scalar(
        select(PayrollLineItem).filter_by(
            school_id=m.school_id, run_id=run_id, id=item_id
        )
    )
    require(li is not None, 404, "Payroll line item not found")

    new_net = (
        li.base_paise
        + li.hourly_earnings_paise
        + li.lesson_earnings_paise
        + data.adjustment_paise
        - data.deductions_paise
    )
    require(new_net >= 0, 422, "Net pay cannot be negative")
    li.adjustment_paise = data.adjustment_paise
    li.deductions_paise = data.deductions_paise
    li.adjustment_reason = data.adjustment_reason.strip()
    li.net_paise = new_net

    all_lines = db.scalars(
        select(PayrollLineItem).filter_by(school_id=m.school_id, run_id=run.id)
    ).all()
    run.total_gross_paise = sum(x.net_paise for x in all_lines)
    audit(
        db,
        "payroll.line_adjusted",
        li,
        actor,
        m.school_id,
        adjustment_paise=data.adjustment_paise,
        deductions_paise=data.deductions_paise,
        reason=li.adjustment_reason,
    )
    return {"ok": True, "net_paise": li.net_paise, "total_gross_paise": run.total_gross_paise}


@router.post("/runs/{run_id}/approve")
def approve_run(run_id: UUID, db: DB, m: Member, actor: Actor):
    _require_payroll_access(db, m)
    run = db.scalar(select(PayrollRun).filter_by(school_id=m.school_id, id=run_id))
    require(run is not None, 404, "Payroll run not found")
    require(
        run.status in ("DRAFT", "REVIEW"),
        409,
        f"Cannot approve run in status {run.status}",
    )
    run.status = "APPROVED"
    run.approved_by_member_id = m.id
    run.approved_at = now()
    db.flush()

    from app.modules.accounting import post_payroll_accrual_if_enabled

    post_payroll_accrual_if_enabled(db, m.school_id, run, m.id)
    audit(db, "payroll.run_approved", run, actor, m.school_id)
    return {"ok": True, "status": run.status}


@router.post("/runs/{run_id}/mark-paid")
def mark_run_paid(
    run_id: UUID,
    db: DB,
    m: Member,
    actor: Actor,
    data: PayrollPayInput | None = None,
):
    _require_payroll_access(db, m)
    run = db.scalar(select(PayrollRun).filter_by(school_id=m.school_id, id=run_id))
    require(run is not None, 404, "Payroll run not found")
    require(run.status == "APPROVED", 409, "Payroll run must be approved before marking paid")
    payload = data or PayrollPayInput()
    run.status = "PAID"
    run.payment_reference = payload.payment_reference
    run.payment_method = payload.payment_method
    run.paid_by_member_id = m.id
    run.paid_at = now()
    for li in db.scalars(
        select(PayrollLineItem).filter_by(school_id=m.school_id, run_id=run.id)
    ).all():
        li.status = "PAID"
    db.flush()

    from app.modules.accounting import post_payroll_payment_if_enabled

    post_payroll_payment_if_enabled(db, m.school_id, run, m.id)
    audit(
        db,
        "payroll.run_paid",
        run,
        actor,
        m.school_id,
        payment_reference=run.payment_reference,
    )
    return {"ok": True, "status": run.status, "payment_reference": run.payment_reference}


@router.get("/runs/{run_id}/items/{item_id}/payslip")
def get_payslip(run_id: UUID, item_id: UUID, db: DB, m: Member):
    _require_payroll_access(db, m)
    run = db.scalar(select(PayrollRun).filter_by(school_id=m.school_id, id=run_id))
    require(run is not None, 404, "Payroll run not found")
    li = db.scalar(
        select(PayrollLineItem).filter_by(
            school_id=m.school_id, run_id=run_id, id=item_id
        )
    )
    require(li is not None, 404, "Payroll line item not found")
    row = db.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .filter(Membership.school_id == m.school_id, Membership.id == li.member_id)
    ).first()
    staff_name = row[1].name if row else "Staff member"
    staff_email = row[1].email if row else ""
    return {
        "payslip_number": li.payslip_number or f"PAY-{str(li.id)[:8].upper()}",
        "run_id": str(run.id),
        "period_start": run.period_start.isoformat(),
        "period_end": run.period_end.isoformat(),
        "run_status": run.status,
        "payment_reference": run.payment_reference,
        "paid_at": run.paid_at.isoformat() if run.paid_at else None,
        "staff_name": staff_name,
        "staff_email": staff_email,
        "attendance_days": li.attendance_days,
        "teaching_hours": li.teaching_hours,
        "completed_lessons_count": li.completed_lessons_count,
        "base_paise": li.base_paise,
        "hourly_earnings_paise": li.hourly_earnings_paise,
        "lesson_earnings_paise": li.lesson_earnings_paise,
        "adjustment_paise": li.adjustment_paise,
        "adjustment_reason": li.adjustment_reason,
        "deductions_paise": li.deductions_paise,
        "net_paise": li.net_paise,
    }


@router.get("/runs/{run_id}/export.csv")
def export_run_csv(run_id: UUID, db: DB, m: Member):
    _require_payroll_access(db, m)
    run = db.scalar(select(PayrollRun).filter_by(school_id=m.school_id, id=run_id))
    require(run is not None, 404, "Payroll run not found")
    lines = db.scalars(
        select(PayrollLineItem).filter_by(school_id=m.school_id, run_id=run.id)
    ).all()
    names = {
        mem.id: u.name
        for mem, u in db.execute(
            select(Membership, User)
            .join(User, User.id == Membership.user_id)
            .filter(Membership.school_id == m.school_id)
        ).all()
    }
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Payslip",
            "Staff Name",
            "Attendance Days",
            "Teaching Hours",
            "Lessons",
            "Base (INR)",
            "Hourly (INR)",
            "Lesson Earnings (INR)",
            "Adjustment (INR)",
            "Deductions (INR)",
            "Net Pay (INR)",
            "Status",
        ]
    )
    for li in lines:
        writer.writerow(
            [
                li.payslip_number or "",
                names.get(li.member_id, ""),
                li.attendance_days,
                li.teaching_hours,
                li.completed_lessons_count,
                f"{li.base_paise / 100:.2f}",
                f"{li.hourly_earnings_paise / 100:.2f}",
                f"{li.lesson_earnings_paise / 100:.2f}",
                f"{li.adjustment_paise / 100:.2f}",
                f"{li.deductions_paise / 100:.2f}",
                f"{li.net_paise / 100:.2f}",
                li.status,
            ]
        )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="payroll-{run.period_start}-{run.period_end}.csv"'
        },
    )
