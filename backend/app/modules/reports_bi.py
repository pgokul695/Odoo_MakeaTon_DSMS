from collections import defaultdict
import csv
import io
from datetime import date, datetime, time, timedelta, timezone
from time import monotonic
from typing import Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query
from fastapi.responses import Response
from sqlalchemy import Integer, cast, case, extract, func, select
from sqlalchemy.orm import Session

from app.core.capabilities import effective_permissions, enabled_school_extensions
from app.core.permissions import Member, roles
from app.core.security import now, require
from app.db.models import (
    CashHandover,
    Competency,
    Course,
    DrivingTestAttempt,
    Enquiry,
    Enrollment,
    Instructor,
    InstructorEarning,
    InstructorShift,
    InterestForm,
    InterestFormSubmission,
    InventoryPart,
    Invoice,
    Learner,
    LearnerDocument,
    LessonAssessment,
    LicenceJourney,
    Membership,
    Payment,
    ReadinessAssessment,
    ReferralCode,
    Refund,
    ScheduleOptimizationProposal,
    ScheduleRecoveryCase,
    ScheduledLesson,
    School,
    TestAttempt,
    TrialRequest,
    User,
    Vehicle,
    VehicleExpense,
    VehicleIncident,
    WorkOrder,
)
from app.db.session import DB
from app.modules.fleet import _compliance_status

router = APIRouter(prefix="/schools/{school_id}/reports")

# Bounded short-lived in-process cache keyed by (school_id, report, params, role_scope)
_REPORT_CACHE: dict[tuple, tuple[float, dict]] = {}
_CACHE_TTL_SEC = 15.0
_CACHE_MAX_ENTRIES = 256


def _cache_get(key: tuple) -> dict | None:
    entry = _REPORT_CACHE.get(key)
    if not entry:
        return None
    ts, data = entry
    if monotonic() - ts > _CACHE_TTL_SEC:
        _REPORT_CACHE.pop(key, None)
        return None
    return data


def _cache_set(key: tuple, val: dict) -> None:
    if len(_REPORT_CACHE) >= _CACHE_MAX_ENTRIES:
        _REPORT_CACHE.clear()
    _REPORT_CACHE[key] = (monotonic(), val)


def _require_reports(db: Session, m: Member) -> set[str]:
    perms = effective_permissions(db, m)
    r = roles(db, m)
    require("analytics.read" in perms or bool(r & {"owner", "admin", "office"}), 403, "Reports access denied")
    return perms


def _resolve_range(
    tz_name: str,
    preset: str,
    compare: str,
    start_date: date | None,
    end_date: date | None,
) -> dict[str, Any]:
    tz = ZoneInfo(tz_name or "Asia/Kolkata")
    local_now = datetime.now(tz)
    today = local_now.date()

    if preset == "today":
        s_date, e_date = today, today
    elif preset == "last_7d":
        s_date, e_date = today - timedelta(days=6), today
    elif preset == "this_month":
        s_date, e_date = today.replace(day=1), today
    elif preset == "prev_month":
        first_this = today.replace(day=1)
        e_date = first_this - timedelta(days=1)
        s_date = e_date.replace(day=1)
    elif preset == "this_quarter":
        q_month = ((today.month - 1) // 3) * 3 + 1
        s_date, e_date = date(today.year, q_month, 1), today
    elif preset == "this_year":
        s_date, e_date = date(today.year, 1, 1), today
    elif preset == "custom" and start_date and end_date:
        s_date, e_date = min(start_date, end_date), max(start_date, end_date)
    else:
        s_date, e_date = today - timedelta(days=29), today

    span_days = (e_date - s_date).days + 1
    grain = "day" if span_days <= 45 else ("week" if span_days <= 180 else "month")

    start_utc = datetime.combine(s_date, time.min, tzinfo=tz).astimezone(timezone.utc)
    end_utc = datetime.combine(e_date + timedelta(days=1), time.min, tzinfo=tz).astimezone(timezone.utc)

    comp_start_date: date | None = None
    comp_end_date: date | None = None
    if compare == "prev_period":
        comp_end_date = s_date - timedelta(days=1)
        comp_start_date = comp_end_date - timedelta(days=span_days - 1)
    elif compare == "prev_month":
        comp_start_date = (s_date.replace(day=1) - timedelta(days=1)).replace(day=min(s_date.day, 28))
        comp_end_date = comp_start_date + timedelta(days=span_days - 1)
    elif compare == "prev_year":
        comp_start_date = date(s_date.year - 1, s_date.month, min(s_date.day, 28))
        comp_end_date = comp_start_date + timedelta(days=span_days - 1)

    comp_start_utc = (
        datetime.combine(comp_start_date, time.min, tzinfo=tz).astimezone(timezone.utc)
        if comp_start_date
        else None
    )
    comp_end_utc = (
        datetime.combine(comp_end_date + timedelta(days=1), time.min, tzinfo=tz).astimezone(timezone.utc)
        if comp_end_date
        else None
    )

    return {
        "preset": preset,
        "compare": compare,
        "timezone": tz_name,
        "grain": grain,
        "start_date": s_date,
        "end_date": e_date,
        "start_utc": start_utc,
        "end_utc": end_utc,
        "comp_start_date": comp_start_date,
        "comp_end_date": comp_end_date,
        "comp_start_utc": comp_start_utc,
        "comp_end_utc": comp_end_utc,
        "span_days": span_days,
    }


def _pct_delta(cur: float | int, prev: float | int | None) -> float | None:
    if prev is None or prev == 0:
        return None
    return round(((cur - prev) / prev) * 100.0, 1)


def _kpi(
    key: str,
    label: str,
    value: float | int | None,
    previous: float | int | None,
    unit: str,
    drill_down_href: str,
    definition: str,
) -> dict[str, Any]:
    delta_pct = _pct_delta(value, previous) if value is not None and previous is not None else None
    return {
        "key": key,
        "label": label,
        "value": value,
        "previous": previous,
        "delta_pct": delta_pct,
        "unit": unit,
        "drill_down_href": drill_down_href,
        "definition": definition,
    }


def _meta(rng: dict[str, Any], definition: str, basis: str = "observed") -> dict[str, Any]:
    return {
        "preset": rng["preset"],
        "compare": rng["compare"],
        "timezone": rng["timezone"],
        "grain": rng["grain"],
        "start_date": rng["start_date"].isoformat(),
        "end_date": rng["end_date"].isoformat(),
        "comp_start_date": rng["comp_start_date"].isoformat() if rng["comp_start_date"] else None,
        "comp_end_date": rng["comp_end_date"].isoformat() if rng["comp_end_date"] else None,
        "definition": definition,
        "basis": basis,
        "generated_at": now().isoformat(),
    }


def _series_buckets(db: Session, col, grain: str, school_id: UUID, start_utc: datetime, end_utc: datetime, extra_filters: list, agg_expr) -> list[dict]:
    bucket = func.date_trunc(grain, col).label("bucket")
    rows = db.execute(
        select(bucket, agg_expr)
        .filter(col >= start_utc, col < end_utc, *extra_filters)
        .group_by(bucket)
        .order_by(bucket.asc())
    ).all()
    return [{"date": b.date().isoformat() if b else "", "value": int(v or 0)} for b, v in rows]


def _build_overview_insights(
    db: Session,
    school_id: UUID,
    rng: dict[str, Any],
    overdue_paise: int,
    outstanding_paise: int,
    conv_rate: float | None,
    enq_total: int,
) -> list[dict[str, Any]]:
    insights: list[dict[str, Any]] = []
    if outstanding_paise > 0 and overdue_paise / outstanding_paise >= 0.4:
        pct = round((overdue_paise / outstanding_paise) * 100, 1)
        insights.append({
            "id": "overdue-concentration",
            "severity": "high",
            "category": "finance",
            "statement": f"Overdue invoices account for {pct}% of outstanding receivables.",
            "supporting_value": f"₹{overdue_paise / 100:,.0f} overdue of ₹{outstanding_paise / 100:,.0f} open",
            "period_label": "Current open receivables",
            "basis": "observed",
            "suggested_action": "Review overdue accounts and send payment reminders.",
            "drill_down_href": "/finance?payment_status=overdue",
        })

    if enq_total >= 5 and conv_rate is not None and conv_rate < 25.0:
        insights.append({
            "id": "low-enquiry-conversion",
            "severity": "medium",
            "category": "admissions",
            "statement": f"Enquiry-to-enrollment conversion in this cohort is {conv_rate}% ({enq_total} enquiries).",
            "supporting_value": f"{conv_rate}% across {enq_total} cohort enquiries",
            "period_label": f"{rng['start_date']} to {rng['end_date']}",
            "basis": "observed",
            "suggested_action": "Audit overdue follow-ups and trial lesson conversion bottlenecks.",
            "drill_down_href": "/reports/admissions",
        })

    # Check referral vs direct conversion when sample size >= 3
    ref_row = db.execute(
        select(
            func.count(Enquiry.id),
            func.sum(case((Enquiry.status == "CONVERTED", 1), else_=0)),
        ).filter(
            Enquiry.school_id == school_id,
            Enquiry.created >= rng["start_utc"],
            Enquiry.created < rng["end_utc"],
            Enquiry.referral_code_id.is_not(None),
        )
    ).one()
    ref_total, ref_conv = int(ref_row[0] or 0), int(ref_row[1] or 0)
    if ref_total >= 3 and conv_rate is not None:
        ref_rate = round((ref_conv / ref_total) * 100, 1)
        if ref_rate > conv_rate + 5:
            insights.append({
                "id": "referral-outperforms",
                "severity": "info",
                "category": "admissions",
                "statement": f"Referral-attributed enquiries converted at {ref_rate}% vs {conv_rate}% overall.",
                "supporting_value": f"{ref_conv}/{ref_total} referral enquiries converted",
                "period_label": f"{rng['start_date']} to {rng['end_date']}",
                "basis": "observed",
                "suggested_action": "Share instructor & student referral links with public interest forms.",
                "drill_down_href": "/referrals",
            })

    # Maintenance concentration check
    maint_rows = db.execute(
        select(Vehicle.fleet_code, func.sum(VehicleExpense.amount_paise))
        .join(Vehicle, Vehicle.id == VehicleExpense.vehicle_id)
        .filter(
            VehicleExpense.school_id == school_id,
            VehicleExpense.category == "maintenance",
            VehicleExpense.occurred_at >= rng["start_date"],
            VehicleExpense.occurred_at <= rng["end_date"],
        )
        .group_by(Vehicle.fleet_code)
        .order_by(func.sum(VehicleExpense.amount_paise).desc())
    ).all()
    if len(maint_rows) >= 2:
        total_maint = sum(int(r[1] or 0) for r in maint_rows)
        top_code, top_amt = maint_rows[0][0], int(maint_rows[0][1] or 0)
        if total_maint > 0 and top_amt / total_maint >= 0.45:
            insights.append({
                "id": "vehicle-maint-concentration",
                "severity": "medium",
                "category": "fleet",
                "statement": f"{top_code} accounted for {round((top_amt / total_maint) * 100, 1)}% of recorded maintenance spend.",
                "supporting_value": f"₹{top_amt / 100:,.0f} of ₹{total_maint / 100:,.0f}",
                "period_label": f"{rng['start_date']} to {rng['end_date']}",
                "basis": "observed",
                "suggested_action": "Inspect recurring work orders and defect history for this vehicle.",
                "drill_down_href": "/reports/fleet",
            })

    return insights


@router.get("/overview")
def reports_overview(
    school_id: UUID,
    db: DB,
    m: Member,
    preset: str = Query("last_30d"),
    compare: str = Query("prev_period"),
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
):
    require(m.school_id == school_id, 403, "Access denied")
    _require_reports(db, m)
    school = db.scalar(select(School).filter_by(id=school_id))
    require(school is not None, 404, "School not found")

    rng = _resolve_range(school.timezone, preset, compare, start_date, end_date)
    ck = (school_id, "overview", preset, compare, str(start_date), str(end_date))
    cached = _cache_get(ck)
    if cached:
        return cached

    # 1. Collections (confirmed payments)
    coll_cur = int(
        db.scalar(
            select(func.coalesce(func.sum(Payment.amount_paise), 0)).filter(
                Payment.school_id == school_id,
                Payment.received_at >= rng["start_utc"],
                Payment.received_at < rng["end_utc"],
            )
        )
        or 0
    )
    coll_prev = (
        int(
            db.scalar(
                select(func.coalesce(func.sum(Payment.amount_paise), 0)).filter(
                    Payment.school_id == school_id,
                    Payment.received_at >= rng["comp_start_utc"],
                    Payment.received_at < rng["comp_end_utc"],
                )
            )
            or 0
        )
        if rng["comp_start_utc"]
        else None
    )

    # 2. New enrollments
    enr_cur = int(
        db.scalar(
            select(func.count(Enrollment.id)).filter(
                Enrollment.school_id == school_id,
                Enrollment.created >= rng["start_utc"],
                Enrollment.created < rng["end_utc"],
            )
        )
        or 0
    )
    enr_prev = (
        int(
            db.scalar(
                select(func.count(Enrollment.id)).filter(
                    Enrollment.school_id == school_id,
                    Enrollment.created >= rng["comp_start_utc"],
                    Enrollment.created < rng["comp_end_utc"],
                )
            )
            or 0
        )
        if rng["comp_start_utc"]
        else None
    )

    # 3. Completed lessons
    lsn_cur = int(
        db.scalar(
            select(func.count(ScheduledLesson.id)).filter(
                ScheduledLesson.school_id == school_id,
                ScheduledLesson.status == "COMPLETED",
                ScheduledLesson.planned_start_at >= rng["start_utc"],
                ScheduledLesson.planned_start_at < rng["end_utc"],
            )
        )
        or 0
    )
    lsn_prev = (
        int(
            db.scalar(
                select(func.count(ScheduledLesson.id)).filter(
                    ScheduledLesson.school_id == school_id,
                    ScheduledLesson.status == "COMPLETED",
                    ScheduledLesson.planned_start_at >= rng["comp_start_utc"],
                    ScheduledLesson.planned_start_at < rng["comp_end_utc"],
                )
            )
            or 0
        )
        if rng["comp_start_utc"]
        else None
    )

    # 4. Current-state outstanding & overdue receivables
    today = date.today()
    rec_row = db.execute(
        select(
            func.coalesce(func.sum(Invoice.total_paise - Invoice.paid_paise), 0),
            func.coalesce(
                func.sum(
                    case(
                        (
                            (Invoice.due_date < today) & (Invoice.total_paise > Invoice.paid_paise),
                            Invoice.total_paise - Invoice.paid_paise,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
        ).filter(Invoice.school_id == school_id, Invoice.document_status == "ISSUED")
    ).one()
    outstanding_paise, overdue_paise = int(rec_row[0] or 0), int(rec_row[1] or 0)

    # 5. Enquiry cohort conversion
    enq_row = db.execute(
        select(
            func.count(Enquiry.id),
            func.sum(case((Enquiry.status == "CONVERTED", 1), else_=0)),
        ).filter(
            Enquiry.school_id == school_id,
            Enquiry.created >= rng["start_utc"],
            Enquiry.created < rng["end_utc"],
        )
    ).one()
    enq_total, enq_conv = int(enq_row[0] or 0), int(enq_row[1] or 0)
    conv_rate = round((enq_conv / enq_total) * 100.0, 1) if enq_total > 0 else None

    prev_conv_rate = None
    if rng["comp_start_utc"]:
        p_row = db.execute(
            select(
                func.count(Enquiry.id),
                func.sum(case((Enquiry.status == "CONVERTED", 1), else_=0)),
            ).filter(
                Enquiry.school_id == school_id,
                Enquiry.created >= rng["comp_start_utc"],
                Enquiry.created < rng["comp_end_utc"],
            )
        ).one()
        pt, pc = int(p_row[0] or 0), int(p_row[1] or 0)
        prev_conv_rate = round((pc / pt) * 100.0, 1) if pt > 0 else None

    # 6. Operational lesson fulfillment rate (completed vs scheduled non-cancelled)
    lsn_totals = db.execute(
        select(
            func.count(ScheduledLesson.id),
            func.sum(case((ScheduledLesson.status == "COMPLETED", 1), else_=0)),
            func.sum(case((ScheduledLesson.status == "CONFIRMED", 1), else_=0)),
            func.sum(case((ScheduledLesson.status == "CANCELLED", 1), else_=0)),
        ).filter(
            ScheduledLesson.school_id == school_id,
            ScheduledLesson.planned_start_at >= rng["start_utc"],
            ScheduledLesson.planned_start_at < rng["end_utc"],
        )
    ).one()
    total_lsn = int(lsn_totals[0] or 0)
    fulfill_pct = round((lsn_cur / total_lsn) * 100.0, 1) if total_lsn > 0 else None

    # Trends
    coll_trend = _series_buckets(
        db,
        Payment.received_at,
        rng["grain"],
        school_id,
        rng["start_utc"],
        rng["end_utc"],
        [Payment.school_id == school_id],
        func.coalesce(func.sum(Payment.amount_paise), 0),
    )
    enr_trend = _series_buckets(
        db,
        Enrollment.created,
        rng["grain"],
        school_id,
        rng["start_utc"],
        rng["end_utc"],
        [Enrollment.school_id == school_id],
        func.count(Enrollment.id),
    )

    # Course distribution
    course_dist_rows = db.execute(
        select(Course.name, func.count(Enrollment.id))
        .join(Course, Course.id == Enrollment.course_id)
        .filter(
            Enrollment.school_id == school_id,
            Enrollment.created >= rng["start_utc"],
            Enrollment.created < rng["end_utc"],
        )
        .group_by(Course.name)
        .order_by(func.count(Enrollment.id).desc())
    ).all()

    # Funnel stages (cohort)
    funnel_stages = db.execute(
        select(
            func.count(Enquiry.id),
            func.sum(case((Enquiry.status.in_(["CONTACTED", "INTERESTED", "TRIAL_REQUESTED", "TRIAL_COMPLETED", "ENROLLMENT_IN_PROGRESS", "CONVERTED"]), 1), else_=0)),
            func.sum(case((Enquiry.status.in_(["TRIAL_REQUESTED", "TRIAL_COMPLETED", "ENROLLMENT_IN_PROGRESS", "CONVERTED"]), 1), else_=0)),
            func.sum(case((Enquiry.status == "CONVERTED", 1), else_=0)),
        ).filter(
            Enquiry.school_id == school_id,
            Enquiry.created >= rng["start_utc"],
            Enquiry.created < rng["end_utc"],
        )
    ).one()

    res = {
        "meta": _meta(rng, "Executive KPIs and period comparisons using school timezone."),
        "kpis": [
            _kpi("collections", "Collections", coll_cur, coll_prev, "paise", "/reports/finance", "Confirmed payments received in selected period."),
            _kpi("enrollments", "New enrollments", enr_cur, enr_prev, "count", "/reports/admissions", "Enrollments created in selected period."),
            _kpi("completed_lessons", "Completed lessons", lsn_cur, lsn_prev, "count", "/reports/scheduling", "Lessons marked completed in selected period."),
            _kpi("outstanding_fees", "Outstanding fees (current)", outstanding_paise, None, "paise", "/finance?payment_status=overdue", "Current open balance on issued invoices."),
            _kpi("conversion_rate", "Enquiry conversion", conv_rate, prev_conv_rate, "pct", "/reports/admissions", "Share of period enquiries converted to enrollment."),
            _kpi("fulfillment_rate", "Lesson completion share", fulfill_pct, None, "pct", "/reports/scheduling", "Completed lessons as a share of scheduled lessons in period."),
        ],
        "collections_trend": coll_trend,
        "enrollments_trend": enr_trend,
        "admissions_funnel": [
            {"stage": "Enquiries", "count": int(funnel_stages[0] or 0)},
            {"stage": "Engaged / Contacted", "count": int(funnel_stages[1] or 0)},
            {"stage": "Trial / In Progress", "count": int(funnel_stages[2] or 0)},
            {"stage": "Converted", "count": int(funnel_stages[3] or 0)},
        ],
        "course_distribution": [{"name": r[0], "value": int(r[1] or 0)} for r in course_dist_rows],
        "scheduling_summary": {
            "total": total_lsn,
            "completed": lsn_cur,
            "confirmed": int(lsn_totals[2] or 0),
            "cancelled": int(lsn_totals[3] or 0),
        },
        "insights": _build_overview_insights(db, school_id, rng, overdue_paise, outstanding_paise, conv_rate, enq_total),
    }
    _cache_set(ck, res)
    return res


@router.get("/admissions")
def reports_admissions(
    school_id: UUID,
    db: DB,
    m: Member,
    preset: str = Query("last_30d"),
    compare: str = Query("prev_period"),
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
    source: str = Query("all"),
):
    require(m.school_id == school_id, 403, "Access denied")
    _require_reports(db, m)
    school = db.scalar(select(School).filter_by(id=school_id))
    require(school is not None, 404, "School not found")

    rng = _resolve_range(school.timezone, preset, compare, start_date, end_date)
    enq_filters = [
        Enquiry.school_id == school_id,
        Enquiry.created >= rng["start_utc"],
        Enquiry.created < rng["end_utc"],
    ]
    if source != "all":
        enq_filters.append(Enquiry.source == source)

    totals = db.execute(
        select(
            func.count(Enquiry.id),
            func.sum(case((Enquiry.status == "CONVERTED", 1), else_=0)),
            func.sum(case((Enquiry.referral_code_id.is_not(None), 1), else_=0)),
            func.sum(case(((Enquiry.referral_code_id.is_not(None)) & (Enquiry.status == "CONVERTED"), 1), else_=0)),
            func.sum(case((Enquiry.interest_form_id.is_not(None), 1), else_=0)),
            func.sum(case(((Enquiry.interest_form_id.is_not(None)) & (Enquiry.status == "CONVERTED"), 1), else_=0)),
        ).filter(*enq_filters)
    ).one()

    total_enq = int(totals[0] or 0)
    conv_enq = int(totals[1] or 0)
    ref_enq = int(totals[2] or 0)
    ref_conv = int(totals[3] or 0)
    eoi_enq = int(totals[4] or 0)
    eoi_conv = int(totals[5] or 0)

    # Source breakdown
    src_rows = db.execute(
        select(
            Enquiry.source,
            func.count(Enquiry.id),
            func.sum(case((Enquiry.status == "CONVERTED", 1), else_=0)),
        )
        .filter(*enq_filters)
        .group_by(Enquiry.source)
        .order_by(func.count(Enquiry.id).desc())
    ).all()

    # Interest form & campaign performance
    form_rows = db.execute(
        select(
            InterestForm.id,
            InterestForm.title,
            InterestForm.campaign_name,
            func.count(Enquiry.id),
            func.sum(case((Enquiry.status == "CONVERTED", 1), else_=0)),
        )
        .join(Enquiry, (Enquiry.school_id == InterestForm.school_id) & (Enquiry.interest_form_id == InterestForm.id))
        .filter(
            InterestForm.school_id == school_id,
            Enquiry.created >= rng["start_utc"],
            Enquiry.created < rng["end_utc"],
        )
        .group_by(InterestForm.id, InterestForm.title, InterestForm.campaign_name)
        .order_by(func.count(Enquiry.id).desc())
    ).all()

    # Overdue follow-ups (current state)
    overdue_fu = int(
        db.scalar(
            select(func.count(Enquiry.id)).filter(
                Enquiry.school_id == school_id,
                Enquiry.next_followup_at.is_not(None),
                Enquiry.next_followup_at < now(),
                Enquiry.status.notin_(["CONVERTED", "NOT_INTERESTED", "CLOSED"]),
            )
        )
        or 0
    )

    enq_trend = _series_buckets(
        db, Enquiry.created, rng["grain"], school_id, rng["start_utc"], rng["end_utc"], enq_filters[1:], func.count(Enquiry.id)
    )
    enr_trend = _series_buckets(
        db, Enrollment.created, rng["grain"], school_id, rng["start_utc"], rng["end_utc"], [Enrollment.school_id == school_id], func.count(Enrollment.id)
    )

    return {
        "meta": _meta(rng, "Cohort-based enquiry conversion and channel performance."),
        "summary": {
            "total_enquiries": total_enq,
            "converted_enquiries": conv_enq,
            "conversion_rate_pct": round((conv_enq / total_enq) * 100, 1) if total_enq else None,
            "referral_enquiries": ref_enq,
            "referral_conversion_pct": round((ref_conv / ref_enq) * 100, 1) if ref_enq else None,
            "interest_form_enquiries": eoi_enq,
            "interest_form_conversion_pct": round((eoi_conv / eoi_enq) * 100, 1) if eoi_enq else None,
            "overdue_followups_current": overdue_fu,
        },
        "enquiries_trend": enq_trend,
        "enrollments_trend": enr_trend,
        "by_source": [
            {
                "source": r[0],
                "enquiries": int(r[1] or 0),
                "converted": int(r[2] or 0),
                "conversion_rate_pct": round((int(r[2] or 0) / int(r[1])) * 100, 1) if r[1] else 0.0,
            }
            for r in src_rows
        ],
        "interest_forms": [
            {
                "form_id": str(r[0]),
                "title": r[1],
                "campaign_name": r[2],
                "enquiries": int(r[3] or 0),
                "converted": int(r[4] or 0),
                "conversion_rate_pct": round((int(r[4] or 0) / int(r[3])) * 100, 1) if r[3] else 0.0,
            }
            for r in form_rows
        ],
    }


@router.get("/finance")
def reports_finance(
    school_id: UUID,
    db: DB,
    m: Member,
    preset: str = Query("last_30d"),
    compare: str = Query("prev_period"),
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
    payment_method: str = Query("all"),
):
    require(m.school_id == school_id, 403, "Access denied")
    _require_reports(db, m)
    school = db.scalar(select(School).filter_by(id=school_id))
    require(school is not None, 404, "School not found")
    rng = _resolve_range(school.timezone, preset, compare, start_date, end_date)

    invoiced_paise = int(
        db.scalar(
            select(func.coalesce(func.sum(Invoice.total_paise), 0)).filter(
                Invoice.school_id == school_id,
                Invoice.document_status == "ISSUED",
                Invoice.issue_date >= rng["start_date"],
                Invoice.issue_date <= rng["end_date"],
            )
        )
        or 0
    )
    pmt_filters = [
        Payment.school_id == school_id,
        Payment.received_at >= rng["start_utc"],
        Payment.received_at < rng["end_utc"],
    ]
    if payment_method != "all":
        pmt_filters.append(Payment.method == payment_method)

    collected_paise = int(
        db.scalar(select(func.coalesce(func.sum(Payment.amount_paise), 0)).filter(*pmt_filters)) or 0
    )
    refunds_paise = int(
        db.scalar(
            select(func.coalesce(func.sum(Refund.amount_paise), 0)).filter(
                Refund.school_id == school_id,
                Refund.status == "COMPLETED",
                Refund.created >= rng["start_utc"],
                Refund.created < rng["end_utc"],
            )
        )
        or 0
    )
    expenses_paise = int(
        db.scalar(
            select(func.coalesce(func.sum(VehicleExpense.amount_paise), 0)).filter(
                VehicleExpense.school_id == school_id,
                VehicleExpense.occurred_at >= rng["start_date"],
                VehicleExpense.occurred_at <= rng["end_date"],
            )
        )
        or 0
    )
    comp_paise = int(
        db.scalar(
            select(func.coalesce(func.sum(InstructorEarning.amount_paise), 0)).filter(
                InstructorEarning.school_id == school_id,
                InstructorEarning.created >= rng["start_utc"],
                InstructorEarning.created < rng["end_utc"],
            )
        )
        or 0
    )
    completed_lessons = int(
        db.scalar(
            select(func.count(ScheduledLesson.id)).filter(
                ScheduledLesson.school_id == school_id,
                ScheduledLesson.status == "COMPLETED",
                ScheduledLesson.planned_start_at >= rng["start_utc"],
                ScheduledLesson.planned_start_at < rng["end_utc"],
            )
        )
        or 0
    )

    # Receivables aging (current open balance)
    today = date.today()
    bal = Invoice.total_paise - Invoice.paid_paise
    aging_row = db.execute(
        select(
            func.coalesce(func.sum(case((Invoice.due_date >= today, bal), else_=0)), 0),
            func.coalesce(func.sum(case(((Invoice.due_date < today) & (Invoice.due_date >= today - timedelta(days=30)), bal), else_=0)), 0),
            func.coalesce(func.sum(case(((Invoice.due_date < today - timedelta(days=30)) & (Invoice.due_date >= today - timedelta(days=60)), bal), else_=0)), 0),
            func.coalesce(func.sum(case(((Invoice.due_date < today - timedelta(days=60)) & (Invoice.due_date >= today - timedelta(days=90)), bal), else_=0)), 0),
            func.coalesce(func.sum(case((Invoice.due_date < today - timedelta(days=90), bal), else_=0)), 0),
        ).filter(
            Invoice.school_id == school_id,
            Invoice.document_status == "ISSUED",
            Invoice.total_paise > Invoice.paid_paise,
        )
    ).one()

    method_rows = db.execute(
        select(Payment.method, func.coalesce(func.sum(Payment.amount_paise), 0))
        .filter(*pmt_filters)
        .group_by(Payment.method)
    ).all()

    exp_rows = db.execute(
        select(VehicleExpense.category, func.coalesce(func.sum(VehicleExpense.amount_paise), 0))
        .filter(
            VehicleExpense.school_id == school_id,
            VehicleExpense.occurred_at >= rng["start_date"],
            VehicleExpense.occurred_at <= rng["end_date"],
        )
        .group_by(VehicleExpense.category)
    ).all()

    coll_trend = _series_buckets(
        db, Payment.received_at, rng["grain"], school_id, rng["start_utc"], rng["end_utc"], pmt_filters[1:], func.coalesce(func.sum(Payment.amount_paise), 0)
    )
    inv_trend = _series_buckets(
        db,
        Invoice.created,
        rng["grain"],
        school_id,
        rng["start_utc"],
        rng["end_utc"],
        [Invoice.school_id == school_id, Invoice.document_status == "ISSUED"],
        func.coalesce(func.sum(Invoice.total_paise), 0),
    )

    return {
        "meta": _meta(rng, "Cash collections exclude pending checkout attempts and cash handovers; surplus reflects recorded operating costs only."),
        "summary": {
            "invoiced_paise": invoiced_paise,
            "collected_paise": collected_paise,
            "refunds_paise": refunds_paise,
            "recorded_expenses_paise": expenses_paise,
            "instructor_compensation_paise": comp_paise,
            "recorded_operating_surplus_paise": collected_paise - refunds_paise - expenses_paise - comp_paise,
            "revenue_per_completed_lesson_paise": round(collected_paise / completed_lessons) if completed_lessons > 0 else None,
            "recorded_cost_per_completed_lesson_paise": round((expenses_paise + comp_paise) / completed_lessons) if completed_lessons > 0 else None,
            "completed_lessons": completed_lessons,
        },
        "collections_trend": coll_trend,
        "invoiced_trend": inv_trend,
        "by_method": [{"name": r[0].replace("_", " "), "value": int(r[1] or 0)} for r in method_rows],
        "expenses_by_category": [{"name": r[0], "value": int(r[1] or 0)} for r in exp_rows],
        "receivables_aging": [
            {"bucket": "Not yet due", "amount_paise": int(aging_row[0] or 0)},
            {"bucket": "1–30 days", "amount_paise": int(aging_row[1] or 0)},
            {"bucket": "31–60 days", "amount_paise": int(aging_row[2] or 0)},
            {"bucket": "61–90 days", "amount_paise": int(aging_row[3] or 0)},
            {"bucket": "90+ days", "amount_paise": int(aging_row[4] or 0)},
        ],
    }


@router.get("/scheduling")
def reports_scheduling(
    school_id: UUID,
    db: DB,
    m: Member,
    preset: str = Query("last_30d"),
    compare: str = Query("prev_period"),
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
):
    require(m.school_id == school_id, 403, "Access denied")
    _require_reports(db, m)
    school = db.scalar(select(School).filter_by(id=school_id))
    require(school is not None, 404, "School not found")
    rng = _resolve_range(school.timezone, preset, compare, start_date, end_date)

    # Heatmap: day of week (0=Sun..6=Sat) x local hour (6..20)
    local_ts = func.timezone(school.timezone, ScheduledLesson.planned_start_at)
    dow_expr = cast(extract("dow", local_ts), Integer)
    hr_expr = cast(extract("hour", local_ts), Integer)
    hm_rows = db.execute(
        select(dow_expr, hr_expr, func.count(ScheduledLesson.id))
        .filter(
            ScheduledLesson.school_id == school_id,
            ScheduledLesson.planned_start_at >= rng["start_utc"],
            ScheduledLesson.planned_start_at < rng["end_utc"],
            ScheduledLesson.status != "CANCELLED",
        )
        .group_by(dow_expr, hr_expr)
    ).all()

    status_rows = db.execute(
        select(ScheduledLesson.status, func.count(ScheduledLesson.id))
        .filter(
            ScheduledLesson.school_id == school_id,
            ScheduledLesson.planned_start_at >= rng["start_utc"],
            ScheduledLesson.planned_start_at < rng["end_utc"],
        )
        .group_by(ScheduledLesson.status)
    ).all()
    status_map = {r[0]: int(r[1] or 0) for r in status_rows}
    total_lsn = sum(status_map.values())
    cancelled = status_map.get("CANCELLED", 0)
    completed = status_map.get("COMPLETED", 0)
    no_shows = status_map.get("NO_SHOW", 0)

    # Category demand
    cat_rows = db.execute(
        select(Vehicle.vehicle_category, func.count(ScheduledLesson.id))
        .outerjoin(Vehicle, Vehicle.id == ScheduledLesson.vehicle_id)
        .filter(
            ScheduledLesson.school_id == school_id,
            ScheduledLesson.planned_start_at >= rng["start_utc"],
            ScheduledLesson.planned_start_at < rng["end_utc"],
        )
        .group_by(Vehicle.vehicle_category)
    ).all()

    rec_count = int(
        db.scalar(
            select(func.count(ScheduleRecoveryCase.id)).filter(
                ScheduleRecoveryCase.school_id == school_id,
                ScheduleRecoveryCase.created >= rng["start_utc"],
                ScheduleRecoveryCase.created < rng["end_utc"],
            )
        )
        or 0
    )

    pref_rows = db.execute(
        select(
            ScheduledLesson.instructor_preference_snapshot,
            ScheduledLesson.preference_exception_accepted,
            ScheduledLesson.status,
            hr_expr,
        ).filter(
            ScheduledLesson.school_id == school_id,
            ScheduledLesson.planned_start_at >= rng["start_utc"],
            ScheduledLesson.planned_start_at < rng["end_utc"],
            ScheduledLesson.instructor_preference_snapshot.in_(["prefer_woman", "woman_only"]),
        )
    ).all()
    woman_pref_total = len(pref_rows)
    strict_total = sum(1 for p, _, _, _ in pref_rows if p == "woman_only")
    fulfilled_cnt = sum(
        1 for _, exc, st, _ in pref_rows if not exc and st != "RESCHEDULING_REQUIRED"
    )
    unfulfilled_strict = sum(
        1 for p, _, st, _ in pref_rows if p == "woman_only" and st == "RESCHEDULING_REQUIRED"
    )
    morning_req = sum(1 for _, _, _, h in pref_rows if int(h or 0) < 12)
    afternoon_req = sum(1 for _, _, _, h in pref_rows if 12 <= int(h or 0) < 17)
    evening_req = sum(1 for _, _, _, h in pref_rows if int(h or 0) >= 17)

    active_insts = db.scalars(
        select(Instructor).filter_by(school_id=school_id, engagement_status="active")
    ).all()
    woman_inst_count = sum(1 for i in active_insts if i.gender == "woman")

    trend = _series_buckets(
        db,
        ScheduledLesson.planned_start_at,
        rng["grain"],
        school_id,
        rng["start_utc"],
        rng["end_utc"],
        [ScheduledLesson.school_id == school_id, ScheduledLesson.status == "COMPLETED"],
        func.count(ScheduledLesson.id),
    )

    return {
        "meta": _meta(rng, "Lesson demand, completion, cancellations, and temporal heatmap in school timezone."),
        "summary": {
            "total_lessons": total_lsn,
            "completed": completed,
            "cancelled": cancelled,
            "no_shows": no_shows,
            "cancellation_rate_pct": round((cancelled / total_lsn) * 100, 1) if total_lsn else None,
            "recovery_cases": rec_count,
            "woman_preference_lessons": woman_pref_total,
            "preference_fulfilled_pct": round((fulfilled_cnt / woman_pref_total) * 100, 1)
            if woman_pref_total
            else None,
            "unfulfilled_strict_requests": unfulfilled_strict,
            "active_woman_instructors": woman_inst_count,
            "total_active_instructors": len(active_insts),
        },
        "preference_capacity": {
            "woman_preference_lessons": woman_pref_total,
            "strict_woman_lessons": strict_total,
            "fulfilled_count": fulfilled_cnt,
            "fulfilled_pct": round((fulfilled_cnt / woman_pref_total) * 100, 1)
            if woman_pref_total
            else None,
            "unfulfilled_strict_requests": unfulfilled_strict,
            "active_woman_instructors": woman_inst_count,
            "total_active_instructors": len(active_insts),
            "demand_by_shift": [
                {"name": "Morning (<12:00)", "value": morning_req},
                {"name": "Afternoon (12:00-17:00)", "value": afternoon_req},
                {"name": "Evening (17:00+)", "value": evening_req},
            ],
        },
        "heatmap": [{"dow": int(d), "hour": int(h), "count": int(c)} for d, h, c in hm_rows],
        "by_status": [{"name": k.replace("_", " "), "value": v} for k, v in status_map.items()],
        "by_category": [{"name": (r[0] or "simulator_or_theory").replace("_", " "), "value": int(r[1] or 0)} for r in cat_rows],
        "completed_trend": trend,
    }


@router.get("/instructors")
def reports_instructors(
    school_id: UUID,
    db: DB,
    m: Member,
    preset: str = Query("last_30d"),
    compare: str = Query("prev_period"),
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
):
    require(m.school_id == school_id, 403, "Access denied")
    perms = _require_reports(db, m)
    school = db.scalar(select(School).filter_by(id=school_id))
    require(school is not None, 404, "School not found")
    rng = _resolve_range(school.timezone, preset, compare, start_date, end_date)

    insts = db.execute(
        select(Instructor, User)
        .join(Membership, (Membership.school_id == Instructor.school_id) & (Membership.id == Instructor.member_id))
        .join(User, User.id == Membership.user_id)
        .filter(Instructor.school_id == school_id, Membership.active.is_(True))
        .order_by(User.name.asc())
    ).all()

    lsn_aggs = db.execute(
        select(
            ScheduledLesson.instructor_id,
            func.count(ScheduledLesson.id),
            func.sum(case((ScheduledLesson.status == "COMPLETED", 1), else_=0)),
            func.sum(case((ScheduledLesson.status == "CANCELLED", 1), else_=0)),
            func.coalesce(
                func.sum(
                    case(
                        (
                            ScheduledLesson.status == "COMPLETED",
                            extract("epoch", ScheduledLesson.planned_end_at - ScheduledLesson.planned_start_at) / 3600.0,
                        ),
                        else_=0.0,
                    )
                ),
                0.0,
            ),
        )
        .filter(
            ScheduledLesson.school_id == school_id,
            ScheduledLesson.instructor_id.is_not(None),
            ScheduledLesson.planned_start_at >= rng["start_utc"],
            ScheduledLesson.planned_start_at < rng["end_utc"],
        )
        .group_by(ScheduledLesson.instructor_id)
    ).all()
    lsn_map = {r[0]: r for r in lsn_aggs}

    learner_counts = dict(
        db.execute(
            select(Learner.instructor_id, func.count(Learner.member_id))
            .filter(Learner.school_id == school_id, Learner.instructor_id.is_not(None))
            .group_by(Learner.instructor_id)
        ).all()
    )

    can_view_comp = "finance.manage" in perms or "owner" in roles(db, m)
    comp_map: dict[UUID, int] = {}
    if can_view_comp:
        comp_map = dict(
            db.execute(
                select(InstructorEarning.instructor_id, func.coalesce(func.sum(InstructorEarning.amount_paise), 0))
                .filter(
                    InstructorEarning.school_id == school_id,
                    InstructorEarning.created >= rng["start_utc"],
                    InstructorEarning.created < rng["end_utc"],
                )
                .group_by(InstructorEarning.instructor_id)
            ).all()
        )

    items = []
    for inst, u in insts:
        agg = lsn_map.get(inst.member_id)
        booked = int(agg[1] or 0) if agg else 0
        completed = int(agg[2] or 0) if agg else 0
        cancelled = int(agg[3] or 0) if agg else 0
        comp_hrs = round(float(agg[4] or 0.0), 1) if agg else 0.0
        items.append({
            "instructor_id": str(inst.member_id),
            "name": inst.display_name or u.name,
            "engagement_status": inst.engagement_status,
            "assigned_learners": int(learner_counts.get(inst.member_id, 0)),
            "booked_lessons": booked,
            "completed_lessons": completed,
            "cancelled_lessons": cancelled,
            "completed_hours": comp_hrs,
            "compensation_paise": int(comp_map.get(inst.member_id, 0)) if can_view_comp else None,
        })

    return {
        "meta": _meta(rng, "Instructor teaching hours, booked vs completed lessons, and assigned learner counts."),
        "items": items,
    }


@router.get("/fleet")
def reports_fleet(
    school_id: UUID,
    db: DB,
    m: Member,
    preset: str = Query("last_30d"),
    compare: str = Query("prev_period"),
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
):
    require(m.school_id == school_id, 403, "Access denied")
    _require_reports(db, m)
    school = db.scalar(select(School).filter_by(id=school_id))
    require(school is not None, 404, "School not found")
    rng = _resolve_range(school.timezone, preset, compare, start_date, end_date)
    garage_enabled = "garage.work_orders" in enabled_school_extensions(db, school_id)

    vehicles = db.scalars(select(Vehicle).filter_by(school_id=school_id).order_by(Vehicle.fleet_code.asc())).all()
    lsn_counts = dict(
        db.execute(
            select(ScheduledLesson.vehicle_id, func.count(ScheduledLesson.id))
            .filter(
                ScheduledLesson.school_id == school_id,
                ScheduledLesson.vehicle_id.is_not(None),
                ScheduledLesson.status == "COMPLETED",
                ScheduledLesson.planned_start_at >= rng["start_utc"],
                ScheduledLesson.planned_start_at < rng["end_utc"],
            )
            .group_by(ScheduledLesson.vehicle_id)
        ).all()
    )
    exp_rows = db.execute(
        select(VehicleExpense.vehicle_id, VehicleExpense.category, func.coalesce(func.sum(VehicleExpense.amount_paise), 0))
        .filter(
            VehicleExpense.school_id == school_id,
            VehicleExpense.occurred_at >= rng["start_date"],
            VehicleExpense.occurred_at <= rng["end_date"],
        )
        .group_by(VehicleExpense.vehicle_id, VehicleExpense.category)
    ).all()
    exp_map: dict[UUID, dict[str, int]] = defaultdict(lambda: {"fuel": 0, "maintenance": 0, "other": 0})
    for vid, cat, amt in exp_rows:
        bucket = "fuel" if cat == "fuel" else ("maintenance" if cat == "maintenance" else "other")
        exp_map[vid][bucket] += int(amt or 0)

    inc_counts = dict(
        db.execute(
            select(VehicleIncident.vehicle_id, func.count(VehicleIncident.id))
            .filter(
                VehicleIncident.school_id == school_id,
                VehicleIncident.created >= rng["start_utc"],
                VehicleIncident.created < rng["end_utc"],
            )
            .group_by(VehicleIncident.vehicle_id)
        ).all()
    )

    garage_summary = None
    if garage_enabled:
        wo_open = int(
            db.scalar(
                select(func.count(WorkOrder.id)).filter(
                    WorkOrder.school_id == school_id, WorkOrder.status != "CLOSED"
                )
            )
            or 0
        )
        low_parts = int(
            db.scalar(
                select(func.count(InventoryPart.id)).filter(
                    InventoryPart.school_id == school_id, InventoryPart.quantity <= InventoryPart.min_quantity
                )
            )
            or 0
        )
        garage_summary = {"open_work_orders": wo_open, "low_stock_parts": low_parts}

    items = [
        {
            "vehicle_id": str(v.id),
            "fleet_code": v.fleet_code,
            "registration_number": v.registration_number,
            "category": v.vehicle_category,
            "transmission": v.transmission,
            "operational_status": v.operational_status,
            "compliance_status": _compliance_status(v),
            "completed_lessons": int(lsn_counts.get(v.id, 0)),
            "fuel_paise": exp_map[v.id]["fuel"],
            "maintenance_paise": exp_map[v.id]["maintenance"],
            "incidents": int(inc_counts.get(v.id, 0)),
        }
        for v in vehicles
    ]

    return {
        "meta": _meta(rng, "Vehicle utilization, recorded expenses, incidents, and optional garage metrics."),
        "garage_enabled": garage_enabled,
        "garage_summary": garage_summary,
        "items": items,
    }


@router.get("/learning")
def reports_learning(
    school_id: UUID,
    db: DB,
    m: Member,
    preset: str = Query("last_30d"),
    compare: str = Query("prev_period"),
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
):
    require(m.school_id == school_id, 403, "Access denied")
    _require_reports(db, m)
    school = db.scalar(select(School).filter_by(id=school_id))
    require(school is not None, 404, "School not found")
    rng = _resolve_range(school.timezone, preset, compare, start_date, end_date)

    # Competency proficiency counts
    comp_rows = db.execute(
        select(
            Competency.name,
            Competency.vehicle_category,
            LessonAssessment.proficiency_level,
            func.count(LessonAssessment.id),
        )
        .join(Competency, Competency.id == LessonAssessment.competency_id)
        .filter(
            LessonAssessment.school_id == school_id,
            LessonAssessment.assessed_at >= rng["start_utc"],
            LessonAssessment.assessed_at < rng["end_utc"],
        )
        .group_by(Competency.name, Competency.vehicle_category, LessonAssessment.proficiency_level)
    ).all()

    # Licence journey stages
    lj_rows = db.execute(
        select(LicenceJourney.stage, func.count(LicenceJourney.id))
        .filter(LicenceJourney.school_id == school_id)
        .group_by(LicenceJourney.stage)
    ).all()

    # Genuine official driving tests vs simulated
    test_rows = db.execute(
        select(DrivingTestAttempt.outcome, func.count(DrivingTestAttempt.id))
        .filter(
            DrivingTestAttempt.school_id == school_id,
            DrivingTestAttempt.synthetic.is_(False),
            DrivingTestAttempt.source_type != "SYNTHETIC",
        )
        .group_by(DrivingTestAttempt.outcome)
    ).all()
    test_map = {r[0]: int(r[1] or 0) for r in test_rows}
    passed = test_map.get("PASSED", 0)
    failed = test_map.get("FAILED", 0)
    official_total = passed + failed

    mock_avg = db.scalar(
        select((func.sum(TestAttempt.score_count) * 100.0) / func.nullif(func.sum(TestAttempt.total_count), 0)).filter(
            TestAttempt.school_id == school_id,
            TestAttempt.submitted_at.is_not(None),
        )
    )

    ready_count = int(
        db.scalar(
            select(func.count(ReadinessAssessment.id)).filter(
                ReadinessAssessment.school_id == school_id,
                ReadinessAssessment.status == "READY",
            )
        )
        or 0
    )

    return {
        "meta": _meta(rng, "School competency assessments, mock tests, and official (non-synthetic) driving test outcomes."),
        "summary": {
            "mock_test_avg_pct": round(float(mock_avg), 1) if mock_avg is not None else None,
            "school_ready_learners": ready_count,
            "official_tests_recorded": official_total,
            "official_pass_rate_pct": round((passed / official_total) * 100, 1) if official_total > 0 else None,
        },
        "competency_breakdown": [
            {"competency": r[0], "vehicle_category": r[1], "proficiency": r[2], "count": int(r[3] or 0)}
            for r in comp_rows
        ],
        "licence_stages": [{"stage": r[0].replace("_", " "), "count": int(r[1] or 0)} for r in lj_rows],
    }


@router.get("/routing")
def reports_routing(
    school_id: UUID,
    db: DB,
    m: Member,
    preset: str = Query("last_30d"),
    compare: str = Query("prev_period"),
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
):
    require(m.school_id == school_id, 403, "Access denied")
    _require_reports(db, m)
    school = db.scalar(select(School).filter_by(id=school_id))
    require(school is not None, 404, "School not found")
    rng = _resolve_range(school.timezone, preset, compare, start_date, end_date)

    proposals = db.scalars(
        select(ScheduleOptimizationProposal)
        .filter(
            ScheduleOptimizationProposal.school_id == school_id,
            ScheduleOptimizationProposal.created >= rng["start_utc"],
            ScheduleOptimizationProposal.created < rng["end_utc"],
        )
        .order_by(ScheduleOptimizationProposal.created.desc())
        .limit(50)
    ).all()

    runs = []
    for p in proposals:
        b = p.baseline_summary or {}
        opt = p.proposed_summary or {}
        b_km = float(b.get("deadhead_km", b.get("empty_km", 0)) or 0)
        o_km = float(opt.get("deadhead_km", opt.get("empty_km", 0)) or 0)
        b_min = float(b.get("deadhead_minutes", b.get("empty_minutes", 0)) or 0)
        o_min = float(opt.get("deadhead_minutes", opt.get("empty_minutes", 0)) or 0)
        b_served = int(b.get("served_count", b.get("lessons_count", 0)) or 0)
        o_served = int(opt.get("served_count", opt.get("lessons_count", 0)) or 0)
        runs.append({
            "id": str(p.id),
            "target_date": p.target_date.isoformat(),
            "status": p.status,
            "baseline_empty_km": round(b_km, 2),
            "optimized_empty_km": round(o_km, 2),
            "saved_km": round(b_km - o_km, 2),
            "baseline_empty_minutes": round(b_min, 1),
            "optimized_empty_minutes": round(o_min, 1),
            "baseline_served": b_served,
            "optimized_served": o_served,
            "equivalent_workload": b_served == o_served,
        })

    eq_runs = [r for r in runs if r["equivalent_workload"] and r["baseline_empty_km"] > 0]
    total_base_km = sum(r["baseline_empty_km"] for r in eq_runs)
    total_opt_km = sum(r["optimized_empty_km"] for r in eq_runs)
    km_saved = round(total_base_km - total_opt_km, 2)
    pct_saved = round((km_saved / total_base_km) * 100, 1) if total_base_km > 0 else None

    return {
        "meta": _meta(rng, "Comparable baseline vs optimized deadhead metrics; fuel savings are estimates based on 15 km/L & ₹100/L.", basis="estimate"),
        "summary": {
            "total_proposals": len(runs),
            "comparable_proposals": len(eq_runs),
            "baseline_empty_km": round(total_base_km, 2),
            "optimized_empty_km": round(total_opt_km, 2),
            "empty_km_saved": km_saved,
            "empty_km_reduction_pct": pct_saved,
            "estimated_fuel_savings_inr": round((km_saved / 15.0) * 100.0) if km_saved > 0 else 0,
        },
        "runs": runs,
    }


@router.get("/export")
def export_report_csv(
    school_id: UUID,
    db: DB,
    m: Member,
    report: Literal["overview", "admissions", "finance", "scheduling", "instructors", "fleet", "learning", "routing"] = Query("overview"),
    preset: str = Query("last_30d"),
    compare: str = Query("prev_period"),
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
):
    require(m.school_id == school_id, 403, "Access denied")
    _require_reports(db, m)
    school = db.scalar(select(School).filter_by(id=school_id))
    require(school is not None, 404, "School not found")

    buf = io.StringIO()
    w = csv.writer(buf)

    if report == "admissions":
        data = reports_admissions(school_id, db, m, preset, compare, start_date, end_date)
        rows = [[r["source"], r["enquiries"], r["converted"], r["conversion_rate_pct"]] for r in data["by_source"]]
        headers = ["Source", "Enquiries", "Converted", "Conversion %"]
    elif report == "finance":
        data = reports_finance(school_id, db, m, preset, compare, start_date, end_date)
        rows = [[b["bucket"], b["amount_paise"] / 100] for b in data["receivables_aging"]]
        headers = ["Aging Bucket", "Outstanding INR"]
    elif report == "instructors":
        data = reports_instructors(school_id, db, m, preset, compare, start_date, end_date)
        rows = [[i["name"], i["booked_lessons"], i["completed_lessons"], i["completed_hours"], i["assigned_learners"]] for i in data["items"]]
        headers = ["Instructor", "Booked Lessons", "Completed Lessons", "Completed Hours", "Assigned Learners"]
    elif report == "fleet":
        data = reports_fleet(school_id, db, m, preset, compare, start_date, end_date)
        rows = [[v["fleet_code"], v["registration_number"], v["completed_lessons"], v["fuel_paise"] / 100, v["maintenance_paise"] / 100] for v in data["items"]]
        headers = ["Fleet Code", "Registration", "Completed Lessons", "Fuel INR", "Maintenance INR"]
    else:
        data = reports_overview(school_id, db, m, preset, compare, start_date, end_date)
        rows = [[k["label"], k["value"], k["previous"], k["delta_pct"], k["unit"]] for k in data["kpis"]]
        headers = ["KPI", "Value", "Previous", "Delta %", "Unit"]

    meta = data["meta"]
    w.writerow(["# School", school.name])
    w.writerow(["# Report", report])
    w.writerow(["# Date Range", f"{meta['start_date']} to {meta['end_date']}"])
    w.writerow(["# Timezone", meta["timezone"]])
    w.writerow(["# Basis", meta["basis"]])
    w.writerow(["# Generated At", meta["generated_at"]])
    w.writerow([])
    w.writerow(headers)
    w.writerows(rows)

    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="firstgear-{report}-{meta["start_date"]}.csv"'},
    )
