import csv
import io
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.capabilities import effective_permissions
from app.core.permissions import Actor, Member, roles
from app.core.security import require
from app.db.models import (
    CashHandover,
    Course,
    DrivingTestAttempt,
    Enquiry,
    Enrollment,
    EnrollmentEntitlement,
    Instructor,
    InstructorAvailabilityException,
    InstructorEarning,
    InstructorShift,
    Invoice,
    Learner,
    LicenceJourney,
    Membership,
    Payment,
    ReadinessAssessment,
    ReferralCode,
    Refund,
    ScheduledLesson,
    School,
    TestAttempt,
    TrialRequest,
    User,
    Vehicle,
    VehicleExpense,
    VehicleIncident,
)
from app.db.session import DB

router = APIRouter(prefix="/schools/{school_id}/analytics")


def _parse_time(val: time | str) -> time:
    if isinstance(val, time):
        return val
    return time.fromisoformat(str(val))


def _require_analytics(db: Session, m: Member) -> None:
    perms = effective_permissions(db, m)
    require(
        "analytics.read" in perms or bool(roles(db, m) & {"owner", "admin", "office"}),
        403,
        "Analytics access denied",
    )


def _resolve_period(
    db: Session,
    m: Member,
    period: Literal["today", "week", "month", "custom"],
    start_date: date | None,
    end_date: date | None,
) -> tuple[datetime, datetime, date, date]:
    school = db.scalar(select(School).filter_by(id=m.school_id))
    tz = ZoneInfo(school.timezone if school else "Asia/Kolkata")
    local_today = datetime.now(tz).date()

    if period == "today":
        s_date, e_date = local_today, local_today
    elif period == "week":
        s_date = local_today - timedelta(days=local_today.weekday())
        e_date = local_today
    elif period == "month":
        s_date = local_today.replace(day=1)
        e_date = local_today
    else:
        s_date = start_date or (local_today - timedelta(days=30))
        e_date = end_date or local_today
        if e_date < s_date:
            s_date, e_date = e_date, s_date

    start_dt = datetime.combine(s_date, time.min, tzinfo=tz).astimezone(timezone.utc)
    end_dt = datetime.combine(e_date + timedelta(days=1), time.min, tzinfo=tz).astimezone(timezone.utc)
    return start_dt, end_dt, s_date, e_date


@router.get("/overview")
def analytics_overview(
    db: DB,
    m: Member,
    period: Literal["today", "week", "month", "custom"] = Query("month"),
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
):
    _require_analytics(db, m)
    start_dt, end_dt, s_date, e_date = _resolve_period(db, m, period, start_date, end_date)
    days_count = max((e_date - s_date).days + 1, 1)

    # 1. Customer Acquisition
    enquiries = db.scalars(
        select(Enquiry).filter(
            Enquiry.school_id == m.school_id,
            Enquiry.created >= start_dt,
            Enquiry.created < end_dt,
        )
    ).all()
    open_enquiries = db.scalars(
        select(Enquiry).filter(
            Enquiry.school_id == m.school_id,
            Enquiry.status.in_(["NEW", "CONTACTED", "FOLLOW_UP", "TRIAL_BOOKED"]),
        )
    ).all()
    converted_enqs = [e for e in enquiries if e.status == "CONVERTED"]
    trials = db.scalars(
        select(TrialRequest).filter(
            TrialRequest.school_id == m.school_id,
            TrialRequest.created >= start_dt,
            TrialRequest.created < end_dt,
        )
    ).all()
    completed_trials = [t for t in trials if t.status == "COMPLETED"]
    converted_trials = [t for t in trials if t.status == "CONVERTED"]

    source_counts = Counter(e.source for e in enquiries)
    ref_codes = {
        rc.id: rc
        for rc in db.scalars(select(ReferralCode).filter_by(school_id=m.school_id)).all()
    }
    instructor_refs = 0
    student_parent_refs = 0
    converted_refs = 0
    for e in enquiries:
        if e.referral_code_id and e.referral_code_id in ref_codes:
            rc = ref_codes[e.referral_code_id]
            if rc.source_type == "instructor":
                instructor_refs += 1
            else:
                student_parent_refs += 1
            if e.status == "CONVERTED":
                converted_refs += 1

    # Average time to enrollment (hours)
    enrollments_in_period = db.scalars(
        select(Enrollment).filter(
            Enrollment.school_id == m.school_id,
            Enrollment.created >= start_dt,
            Enrollment.created < end_dt,
        )
    ).all()
    enq_by_id = {e.id: e for e in enquiries}
    conversion_hours: list[float] = []
    for enr in enrollments_in_period:
        if enr.enquiry_id and enr.enquiry_id in enq_by_id:
            delta_h = (enr.created - enq_by_id[enr.enquiry_id].created).total_seconds() / 3600.0
            if delta_h >= 0:
                conversion_hours.append(round(delta_h, 2))

    # 2. Training Operations
    lessons = db.scalars(
        select(ScheduledLesson).filter(
            ScheduledLesson.school_id == m.school_id,
            ScheduledLesson.planned_start_at >= start_dt,
            ScheduledLesson.planned_start_at < end_dt,
        )
    ).all()
    confirmed_lessons = sum(1 for l in lessons if l.status in ("CONFIRMED", "CHECK_IN_PENDING", "IN_PROGRESS"))
    completed_lessons = [l for l in lessons if l.status == "COMPLETED"]
    cancelled_lessons = sum(1 for l in lessons if l.status == "CANCELLED")
    late_cancellations = sum(1 for l in lessons if l.status == "CANCELLED" and l.late_cancellation)
    no_shows = sum(1 for l in lessons if l.status == "NO_SHOW")
    trial_lessons = sum(1 for l in lessons if l.activity_type == "TRIAL_LESSON")
    requested_lessons = sum(1 for l in lessons if l.status == "REQUESTED")
    terminal_lessons = len(completed_lessons) + cancelled_lessons + no_shows

    all_ents = db.scalars(
        select(EnrollmentEntitlement).filter_by(school_id=m.school_id)
    ).all()

    # 3. Instructor Performance
    instructors = db.scalars(select(Instructor).filter_by(school_id=m.school_id)).all()
    member_user_rows = db.execute(
        select(Membership.id, User.name)
        .join(User, User.id == Membership.user_id)
        .filter(Membership.school_id == m.school_id)
    ).all()
    member_names = {mid: name for mid, name in member_user_rows}
    shifts = db.scalars(
        select(InstructorShift).filter_by(school_id=m.school_id, active=True)
    ).all()
    shifts_by_inst: dict = defaultdict(list)
    for sh in shifts:
        shifts_by_inst[sh.instructor_id].append(sh)

    earnings = db.scalars(
        select(InstructorEarning).filter(
            InstructorEarning.school_id == m.school_id,
            InstructorEarning.created >= start_dt,
            InstructorEarning.created < end_dt,
        )
    ).all()
    earnings_by_inst: dict = defaultdict(int)
    for er in earnings:
        earnings_by_inst[er.instructor_id] += er.amount_paise

    learners = db.scalars(select(Learner).filter_by(school_id=m.school_id)).all()
    assigned_learners_count = Counter(l.instructor_id for l in learners if l.instructor_id)

    weeks_factor = days_count / 7.0
    instructor_perf = []
    for inst in instructors:
        weekly_mins = 0
        for sh in shifts_by_inst.get(inst.member_id, []):
            sh_mins = (
                datetime.combine(date.today(), _parse_time(sh.end_time))
                - datetime.combine(date.today(), _parse_time(sh.start_time))
            ).total_seconds() / 60.0
            weekly_mins += max(sh_mins, 0)
        avail_hours = round((weekly_mins / 60.0) * weeks_factor, 2)
        inst_lessons = [l for l in lessons if l.instructor_id == inst.member_id]
        sched_hours = round(
            sum(
                (l.planned_end_at - l.planned_start_at).total_seconds() / 3600.0
                for l in inst_lessons
                if l.status in ("CONFIRMED", "CHECK_IN_PENDING", "IN_PROGRESS", "COMPLETED")
            ),
            2,
        )
        comp_list = [l for l in inst_lessons if l.status == "COMPLETED"]
        comp_hours = round(
            sum((l.planned_end_at - l.planned_start_at).total_seconds() / 3600.0 for l in comp_list),
            2,
        )
        instructor_perf.append(
            {
                "instructor_id": str(inst.member_id),
                "name": member_names.get(inst.member_id, "Instructor"),
                "available_hours": avail_hours,
                "scheduled_hours": sched_hours,
                "completed_hours": comp_hours,
                "utilization_pct": round((comp_hours / avail_hours) * 100.0, 1) if avail_hours > 0 else 0.0,
                "completed_lessons": len(comp_list),
                "assigned_learners": assigned_learners_count.get(inst.member_id, 0),
                "compensation_payable_paise": earnings_by_inst.get(inst.member_id, 0),
            }
        )

    # 4. Fleet Analytics
    vehicles = db.scalars(select(Vehicle).filter_by(school_id=m.school_id)).all()
    available_vehicles = sum(1 for v in vehicles if v.operational_status == "available")
    restricted_vehicles = sum(1 for v in vehicles if v.operational_status != "available")
    breakdowns = db.scalars(
        select(VehicleIncident).filter(
            VehicleIncident.school_id == m.school_id,
            VehicleIncident.created >= start_dt,
            VehicleIncident.created < end_dt,
        )
    ).all()
    expenses = db.scalars(
        select(VehicleExpense).filter(
            VehicleExpense.school_id == m.school_id,
            VehicleExpense.occurred_at >= start_dt,
            VehicleExpense.occurred_at < end_dt,
        )
    ).all()
    maint_cost = sum(e.amount_paise for e in expenses if e.category == "maintenance")
    fuel_cost = sum(e.amount_paise for e in expenses if e.category == "fuel")
    total_op_exp = sum(e.amount_paise for e in expenses)

    soon_30 = date.today() + timedelta(days=30)
    compliance_deadlines = sum(
        1
        for v in vehicles
        if any(
            d is not None and d <= soon_30
            for d in (v.insurance_valid_upto, v.puc_valid_upto, v.fitness_valid_upto)
        )
    )

    # 5. Learning & Licence Outcomes
    all_enr = db.scalars(select(Enrollment).filter_by(school_id=m.school_id)).all()
    completed_enr = sum(1 for e in all_enr if e.status == "COMPLETED")
    readiness_rows = db.scalars(
        select(ReadinessAssessment).filter_by(school_id=m.school_id)
    ).all()
    readiness_dist = Counter(r.status for r in readiness_rows)
    mock_attempts = db.scalars(
        select(TestAttempt).filter(
            TestAttempt.school_id == m.school_id,
            TestAttempt.submitted_at.is_not(None),
        )
    ).all()
    mock_passed = sum(1 for t in mock_attempts if t.passed)

    official_attempts = db.scalars(
        select(DrivingTestAttempt).filter(
            DrivingTestAttempt.school_id == m.school_id,
        )
    ).all()
    first_attempts = [a for a in official_attempts if a.is_first_valid_attempt and a.outcome in ("PASS", "FAIL")]
    first_pass = sum(1 for a in first_attempts if a.outcome == "PASS")

    expiring_lls = db.scalars(
        select(LicenceJourney).filter(
            LicenceJourney.school_id == m.school_id,
            LicenceJourney.ll_expiry_date.is_not(None),
            LicenceJourney.ll_expiry_date <= soon_30,
        )
    ).all()

    # 6. Finance
    invoices = db.scalars(
        select(Invoice).filter(
            Invoice.school_id == m.school_id,
            Invoice.document_status != "VOID",
            Invoice.created >= start_dt,
            Invoice.created < end_dt,
        )
    ).all()
    all_open_invoices = db.scalars(
        select(Invoice).filter(
            Invoice.school_id == m.school_id,
            Invoice.document_status != "VOID",
            Invoice.paid_paise < Invoice.total_paise,
        )
    ).all()
    payments = db.scalars(
        select(Payment).filter(
            Payment.school_id == m.school_id,
            Payment.received_at >= start_dt,
            Payment.received_at < end_dt,
        )
    ).all()
    refunds = db.scalars(
        select(Refund).filter(
            Refund.school_id == m.school_id,
            Refund.created >= start_dt,
            Refund.created < end_dt,
        )
    ).all()
    pending_cash = db.scalars(
        select(CashHandover).filter(
            CashHandover.school_id == m.school_id,
            CashHandover.status == "SUBMITTED",
        )
    ).all()

    method_totals: dict[str, int] = defaultdict(int)
    for p in payments:
        method_totals[p.method] += p.amount_paise

    courses_by_id = {
        c.id: c.name for c in db.scalars(select(Course).filter_by(school_id=m.school_id)).all()
    }
    enr_course = {e.id: courses_by_id.get(e.course_id, "Other") for e in all_enr}
    collection_by_course: dict[str, int] = defaultdict(int)
    for inv in invoices:
        cname = enr_course.get(inv.enrollment_id, "General") if inv.enrollment_id else "General"
        collection_by_course[cname] += inv.paid_paise

    return {
        "period": period,
        "start_date": s_date.isoformat(),
        "end_date": e_date.isoformat(),
        "customer_acquisition": {
            "total_enquiries": len(enquiries),
            "open_enquiries": len(open_enquiries),
            "converted_enquiries": len(converted_enqs),
            "enquiry_conversion_rate_pct": round((len(converted_enqs) / len(enquiries)) * 100.0, 1) if enquiries else 0.0,
            "trial_requests": len(trials),
            "trial_completed": len(completed_trials),
            "trial_conversion_rate_pct": round((len(converted_trials) / len(trials)) * 100.0, 1) if trials else 0.0,
            "avg_time_to_enrollment_hours": round(sum(conversion_hours) / len(conversion_hours), 2) if conversion_hours else None,
            "sources": dict(source_counts),
            "referrals": {
                "instructor_referrals": instructor_refs,
                "student_parent_referrals": student_parent_refs,
                "converted_referrals": converted_refs,
            },
        },
        "training_operations": {
            "confirmed_lessons": confirmed_lessons,
            "completed_lessons": len(completed_lessons),
            "cancelled_lessons": cancelled_lessons,
            "late_cancellations": late_cancellations,
            "no_shows": no_shows,
            "trial_lessons": trial_lessons,
            "outstanding_requests": requested_lessons,
            "completion_rate_pct": round((len(completed_lessons) / terminal_lessons) * 100.0, 1) if terminal_lessons else 0.0,
            "purchased_entitlements": sum(e.purchased_count for e in all_ents),
            "consumed_entitlements": sum(e.consumed_count for e in all_ents),
        },
        "instructor_performance": instructor_perf,
        "fleet_analytics": {
            "total_vehicles": len(vehicles),
            "available_vehicles": available_vehicles,
            "restricted_vehicles": restricted_vehicles,
            "breakdown_count": len(breakdowns),
            "maintenance_cost_paise": maint_cost,
            "fuel_cost_paise": fuel_cost,
            "total_operating_expenses_paise": total_op_exp,
            "cost_per_completed_lesson_paise": round(total_op_exp / len(completed_lessons)) if completed_lessons else 0,
            "compliance_deadlines_30d": compliance_deadlines,
        },
        "learning_outcomes": {
            "total_enrollments": len(all_enr),
            "completed_enrollments": completed_enr,
            "course_completion_rate_pct": round((completed_enr / len(all_enr)) * 100.0, 1) if all_enr else 0.0,
            "readiness_distribution": dict(readiness_dist),
            "mock_tests_taken": len(mock_attempts),
            "mock_test_pass_rate_pct": round((mock_passed / len(mock_attempts)) * 100.0, 1) if mock_attempts else 0.0,
            "official_first_attempt_count": len(first_attempts),
            "official_first_attempt_pass_rate_pct": round((first_pass / len(first_attempts)) * 100.0, 1) if first_attempts else None,
            "expiring_learner_licences_30d": len(expiring_lls),
        },
        "finance": {
            "accounting_basis": "accrual_invoiced_vs_cash_collected",
            "invoiced_paise": sum(i.total_paise for i in invoices),
            "collected_paise": sum(p.amount_paise for p in payments),
            "outstanding_receivables_paise": sum(max(i.total_paise - i.paid_paise, 0) for i in all_open_invoices),
            "refunds_paise": sum(r.amount_paise for r in refunds),
            "school_service_paise": sum(i.subtotal_paise for i in invoices),
            "government_fees_paise": sum(i.govt_fee_paise for i in invoices),
            "cash_awaiting_handover_paise": sum(c.expected_paise for c in pending_cash),
            "operating_expenses_paise": total_op_exp,
            "compensation_payable_paise": sum(e.amount_paise for e in earnings if e.status != "PAID"),
            "collection_by_method": dict(method_totals),
            "collection_by_course": dict(collection_by_course),
        },
    }


@router.get("/capacity-planning")
def capacity_planning(db: DB, m: Member):
    _require_analytics(db, m)
    now_utc = datetime.now(timezone.utc)
    since = now_utc - timedelta(days=30)

    lessons = db.scalars(
        select(ScheduledLesson).filter(
            ScheduledLesson.school_id == m.school_id,
            ScheduledLesson.planned_start_at >= since,
        )
    ).all()
    school = db.scalar(select(School).filter_by(id=m.school_id))
    tz = ZoneInfo(school.timezone if school else "Asia/Kolkata")

    by_hour: Counter[int] = Counter()
    by_weekday: Counter[str] = Counter()
    unserved_requests = 0
    for l in lessons:
        local_dt = l.planned_start_at.astimezone(tz)
        by_hour[local_dt.hour] += 1
        by_weekday[local_dt.strftime("%a")] += 1
        if l.status == "REQUESTED":
            unserved_requests += 1

    shifts = db.scalars(select(InstructorShift).filter_by(school_id=m.school_id, active=True)).all()
    weekly_shift_hours = 0.0
    for sh in shifts:
        weekly_shift_hours += max(
            (datetime.combine(date.today(), _parse_time(sh.end_time)) - datetime.combine(date.today(), _parse_time(sh.start_time))).total_seconds() / 3600.0,
            0.0,
        )

    approved_leaves = db.scalars(
        select(InstructorAvailabilityException).filter(
            InstructorAvailabilityException.school_id == m.school_id,
            InstructorAvailabilityException.approval_status == "APPROVED",
            InstructorAvailabilityException.end_at >= since,
        )
    ).all()
    leave_hours_lost = round(
        sum((lv.end_at - lv.start_at).total_seconds() / 3600.0 for lv in approved_leaves),
        1,
    )

    vehicles = db.scalars(select(Vehicle).filter_by(school_id=m.school_id)).all()
    active_vehicles = sum(1 for v in vehicles if v.operational_status == "available")
    restricted_vehicles = sum(1 for v in vehicles if v.operational_status != "available")

    pending_ents = db.scalars(select(EnrollmentEntitlement).filter_by(school_id=m.school_id)).all()
    remaining_obligations = sum(
        max(e.purchased_count + e.adjusted_count - e.consumed_count - e.reserved_count, 0)
        for e in pending_ents
    )

    bottleneck = "BALANCED"
    if active_vehicles == 0 or restricted_vehicles > active_vehicles:
        bottleneck = "VEHICLE_AVAILABILITY"
    elif weekly_shift_hours < 20 and remaining_obligations > 10:
        bottleneck = "INSTRUCTOR_CAPACITY"
    elif unserved_requests > 5:
        bottleneck = "TIME_WINDOW_CONCENTRATION"

    return {
        "measurement_window_days": 30,
        "peak_hours": [{"hour": h, "lessons": c} for h, c in sorted(by_hour.items())],
        "demand_by_weekday": dict(by_weekday),
        "weekly_instructor_shift_hours": round(weekly_shift_hours, 1),
        "approved_leave_hours_lost_30d": leave_hours_lost,
        "active_vehicles": active_vehicles,
        "restricted_vehicles": restricted_vehicles,
        "unserved_booking_requests": unserved_requests,
        "remaining_lesson_obligations": remaining_obligations,
        "likely_bottleneck": bottleneck,
        "methodology": "Historical 30-day moving profile from authoritative ScheduledLesson and InstructorShift records.",
    }


@router.get("/optimization-comparison")
def optimization_comparison(db: DB, m: Member):
    _require_analytics(db, m)
    from dataclasses import asdict
    from app.optimization.benchmarks import run_benchmark_suite

    raw = run_benchmark_suite(
        scenarios=[("Representative 6-vehicle fleet", 6, 18, 800)],
        solvers=("naive", "greedy", "ortools_gls"),
    )
    solvers = [
        {
            "algorithm": r.solver_name,
            "served_requests": r.served_count,
            "unserved_requests": r.unserved_count,
            "deadhead_distance_meters": round(r.deadhead_km * 1000.0),
            "deadhead_duration_seconds": round(r.deadhead_minutes * 60.0),
            "solver_time_ms": r.solver_ms,
        }
        for r in raw
    ]
    return {
        "distance_basis": "estimated_routing_matrix",
        "workload": {"vehicles": 6, "requests": 18},
        "solvers": solvers,
    }


@router.get("/export.csv")
def export_analytics_csv(
    db: DB,
    m: Member,
    scope: Literal["enquiries", "lessons", "finance", "fleet"] = Query("lessons"),
    period: Literal["today", "week", "month", "custom"] = Query("month"),
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
):
    _require_analytics(db, m)
    start_dt, end_dt, s_date, e_date = _resolve_period(db, m, period, start_date, end_date)

    buf = io.StringIO()
    writer = csv.writer(buf)

    if scope == "enquiries":
        writer.writerow(["Enquiry ID", "Name", "Phone", "Source", "Status", "Created At"])
        rows = db.scalars(
            select(Enquiry).filter(
                Enquiry.school_id == m.school_id,
                Enquiry.created >= start_dt,
                Enquiry.created < end_dt,
            )
        ).all()
        for r in rows:
            writer.writerow([str(r.id), r.name, r.phone or "", r.source, r.status, r.created.isoformat()])
    elif scope == "finance":
        writer.writerow(["Invoice Number", "Status", "Subtotal Paise", "Gov Fee Paise", "Total Paise", "Paid Paise", "Created At"])
        rows = db.scalars(
            select(Invoice).filter(
                Invoice.school_id == m.school_id,
                Invoice.created >= start_dt,
                Invoice.created < end_dt,
            )
        ).all()
        for r in rows:
            writer.writerow([r.invoice_number, r.document_status, r.subtotal_paise, r.govt_fee_paise, r.total_paise, r.paid_paise, r.created.isoformat()])
    elif scope == "fleet":
        writer.writerow(["Registration", "Category", "Status", "Insurance Expiry", "PUC Expiry"])
        rows = db.scalars(select(Vehicle).filter_by(school_id=m.school_id)).all()
        for r in rows:
            writer.writerow([r.registration_number, r.vehicle_category, r.operational_status, str(r.insurance_valid_upto or ""), str(r.puc_valid_upto or "")])
    else:
        writer.writerow(["Lesson Code", "Activity Type", "Status", "Planned Start", "Planned End", "Late Cancellation"])
        rows = db.scalars(
            select(ScheduledLesson).filter(
                ScheduledLesson.school_id == m.school_id,
                ScheduledLesson.planned_start_at >= start_dt,
                ScheduledLesson.planned_start_at < end_dt,
            )
        ).all()
        for r in rows:
            writer.writerow([r.lesson_code, r.activity_type, r.status, r.planned_start_at.isoformat(), r.planned_end_at.isoformat(), str(r.late_cancellation)])

    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="firstgear-{scope}-{s_date.isoformat()}-to-{e_date.isoformat()}.csv"'
        },
    )
