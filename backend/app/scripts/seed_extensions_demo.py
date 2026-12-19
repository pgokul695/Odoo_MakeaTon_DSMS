"""Developer CLI script to seed an independent multi-branch demonstration school.

Usage:
    python -m app.scripts.seed_extensions_demo
    python -m app.scripts.seed_extensions_demo --reset
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import date, datetime, time, timedelta, timezone
from uuid import UUID

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.permissions import join
from app.core.security import now
from app.db.models import (
    Audit,
    Branch,
    BranchMembership,
    CashHandover,
    ChartAccount,
    Course,
    CourseActivityRequirement,
    Enquiry,
    Enrollment,
    EnrollmentEntitlement,
    FinancialAdjustment,
    Guardian,
    Instructor,
    InstructorEarning,
    Invoice,
    JournalEntry,
    JournalLine,
    Learner,
    Membership,
    Payment,
    PayrollLineItem,
    PayrollRun,
    School,
    SchoolExtension,
    ScheduledLesson,
    SimulatorBay,
    SimulatorSession,
    StaffPayrollProfile,
    User,
    Vehicle,
    VehicleBranchTransfer,
    VehicleExpense,
    WorkOrder,
)
from app.db.session import engine
from app.modules.accounting import ensure_default_chart_of_accounts, post_balanced_journal
from app.modules.auth import create, identity
from app.modules.branches import seed_multi_branch_demo
from app.seed import DEFAULT_COURSES

ACADEMY_NAME = "FirstGear Driving Academy"
ACADEMY_SLUG = "firstgear-academy"
ACADEMY_CODE = "FGA26"


def _assert_dev_environment() -> None:
    env_val = (
        os.getenv("APP_ENV")
        or os.getenv("ENVIRONMENT")
        or getattr(settings, "env", "development")
    ).lower()
    if env_val in ("prod", "production"):
        print("ERROR: Refusing to run demo seeder in production environment.", file=sys.stderr)
        sys.exit(1)


def _reset_academy_tenant(db: Session, school_id: UUID) -> None:
    """Delete ONLY records scoped to FirstGear Driving Academy (never touches other schools)."""
    tables_in_order = [
        "journal_lines",
        "journal_entries",
        "chart_accounts",
        "payroll_line_items",
        "payroll_runs",
        "staff_payroll_profiles",
        "simulator_sessions",
        "simulator_bays",
        "vehicle_branch_transfers",
        "instructor_earnings",
        "financial_adjustments",
        "financial_journal_lines",
        "financial_journal_entries",
        "cash_handover_items",
        "cash_handovers",
        "payments",
        "invoices",
        "work_orders",
        "vehicle_expenses",
        "scheduled_lessons",
        "enrollment_status_history",
        "enrollment_entitlements",
        "enrollment_agreements",
        "enrollments",
        "enquiry_status_history",
        "follow_ups",
        "trial_requests",
        "enquiries",
        "course_activity_requirements",
        "courses",
        "guardian_links",
        "learners",
        "instructors",
        "vehicles",
        "branch_memberships",
        "branches",
        "workspace_preferences",
        "school_extensions",
        "roles",
        "memberships",
        "audits",
    ]
    for tbl in tables_in_order:
        db.execute(text(f"DELETE FROM {tbl} WHERE school_id = :sid"), {"sid": school_id})
    db.execute(text("DELETE FROM schools WHERE id = :sid"), {"sid": school_id})
    db.flush()


def _month_bounds(months_ago: int) -> tuple[date, date]:
    today = date.today()
    y = today.year
    m = today.month - months_ago
    while m <= 0:
        m += 12
        y -= 1
    start_d = date(y, m, 1)
    nm = m + 1 if m < 12 else 1
    ny = y if m < 12 else y + 1
    end_d = date(ny, nm, 1) - timedelta(days=1)
    if end_d > today:
        end_d = today
    return start_d, end_d


def seed_academy(reset: bool = False) -> dict[str, int]:
    _assert_dev_environment()
    demo_password = os.getenv("EXTENSIONS_DEMO_PASSWORD", "Gear-ext-2026!")

    # Suppress outbound email delivery during synthetic seeding
    os.environ["EMAIL_PROVIDER"] = "development"

    counts: dict[str, int] = {}
    with Session(engine) as db:
        existing = db.scalar(select(School).filter_by(slug=ACADEMY_SLUG))
        if existing is not None:
            if not reset:
                print(
                    f"School '{ACADEMY_NAME}' (slug={ACADEMY_SLUG}) already exists. "
                    "Pass --reset to cleanly rebuild only this demonstration tenant."
                )
                return {"already_exists": 1}
            print(f"Resetting tenant '{ACADEMY_NAME}' ({existing.id})...")
            _reset_academy_tenant(db, existing.id)

        # 1. Core demo accounts
        def ensure_user(email: str, full_name: str) -> User:
            u = identity(db, email)
            if u is None:
                u = create(db, email, full_name, demo_password, True)
            else:
                u.active = True
                u.verified = True
            return u

        owner_u = ensure_user("extensions.owner@example.com", "Aarav Menon (Owner)")
        admin_u = ensure_user("extensions.admin@example.com", "Meera Nair (Admin)")
        mgr_u = ensure_user("extensions.manager@example.com", "Rohan Varma (Branch Manager)")
        office_u = ensure_user("extensions.office@example.com", "Divya Krishnan (Office)")
        inst_u = ensure_user("extensions.instructor@example.com", "Karthik Pillai (Lead Instructor)")
        mech_u = ensure_user("extensions.mechanic@example.com", "Suresh Babu (Lead Mechanic)")
        learner_u = ensure_user("extensions.learner@example.com", "Ananya Thomas (Learner)")
        parent_u = ensure_user("extensions.parent@example.com", "Thomas Mathew (Parent)")

        school = School(
            name=ACADEMY_NAME,
            slug=ACADEMY_SLUG,
            timezone="Asia/Kolkata",
            registration=False,
        )
        db.add(school)
        db.flush()

        # Enable all implemented extensions
        for ext_id in ("multi_branch", "simulator", "payroll", "accounting_advanced", "garage"):
            db.add(
                SchoolExtension(
                    school_id=school.id,
                    extension_id=ext_id,
                    enabled=True,
                    config={},
                )
            )
        db.flush()

        # Memberships
        owner_m = join(db, school.id, owner_u, "owner", owner_u)
        admin_m = join(db, school.id, admin_u, "admin", owner_u)
        mgr_m = join(db, school.id, mgr_u, "office", owner_u)
        office_m = join(db, school.id, office_u, "office", owner_u)
        inst_m = join(db, school.id, inst_u, "instructor", owner_u)
        mech_m = join(db, school.id, mech_u, "mechanic", owner_u)
        learner_m = join(db, school.id, learner_u, "student", owner_u)
        parent_m = join(db, school.id, parent_u, "parent", owner_u)

        # 2. Branches (Kakkanad — Main Branch, Edappally Branch, Aluva Branch)
        branch_res = seed_multi_branch_demo(db, school.id)
        branches = db.scalars(
            select(Branch).filter_by(school_id=school.id).order_by(Branch.is_primary.desc())
        ).all()
        kakkanad = next(b for b in branches if b.code == "KAKKANAD")
        edappally = next(b for b in branches if b.code == "EDAPPALLY")
        aluva = next(b for b in branches if b.code == "ALUVA")
        counts["branches"] = len(branches)

        # Assign branch memberships for manager (Kakkanad) and office (Edappally)
        def ensure_bm(br_id: UUID, mem_id: UUID, b_role: str, primary: bool = True) -> None:
            bm = db.scalar(
                select(BranchMembership).filter_by(
                    school_id=school.id, branch_id=br_id, member_id=mem_id
                )
            )
            if bm is None:
                bm = BranchMembership(
                    school_id=school.id,
                    branch_id=br_id,
                    member_id=mem_id,
                    branch_role=b_role,
                    is_primary=primary,
                    active=True,
                )
                db.add(bm)
            else:
                bm.branch_role = b_role
                bm.is_primary = primary
                bm.active = True

        # Remove default Kakkanad assignment for office_m so office_m is restricted to Edappally
        db.execute(
            delete(BranchMembership).where(
                BranchMembership.school_id == school.id,
                BranchMembership.member_id == office_m.id,
            )
        )
        ensure_bm(kakkanad.id, mgr_m.id, "branch_manager", True)
        ensure_bm(edappally.id, office_m.id, "office", True)
        ensure_bm(kakkanad.id, inst_m.id, "instructor", True)
        ensure_bm(kakkanad.id, mech_m.id, "mechanic", True)

        # 3. Courses & requirements
        courses: list[Course] = []
        for item in DEFAULT_COURSES:
            c = Course(school_id=school.id, **item)
            db.add(c)
            courses.append(c)
        db.flush()
        for c in courses:
            if c.practical_lesson_count > 0:
                db.add(
                    CourseActivityRequirement(
                        school_id=school.id,
                        course_id=c.id,
                        activity_type="practical",
                        session_count=c.practical_lesson_count,
                        duration_minutes=c.lesson_duration_minutes,
                    )
                )
        counts["courses"] = len(courses)

        # 4. 18 Instructors across 3 branches (9 Kakkanad, 5 Edappally, 4 Aluva)
        branch_alloc_inst = [kakkanad] * 9 + [edappally] * 5 + [aluva] * 4
        instructors: list[Instructor] = []
        inst_members: list[Membership] = []
        for idx in range(18):
            if idx == 0:
                u = inst_u
                mem = inst_m
            else:
                u = ensure_user(
                    f"ext.inst{idx + 1}@example.com",
                    f"Instructor {idx + 1:02d} Academy",
                )
                mem = join(db, school.id, u, "instructor", owner_u)
            br = branch_alloc_inst[idx]
            if idx > 0:
                db.add(
                    BranchMembership(
                        school_id=school.id,
                        branch_id=br.id,
                        member_id=mem.id,
                        branch_role="instructor",
                        is_primary=True,
                        active=True,
                    )
                )
            inst_obj = db.scalar(
                select(Instructor).filter_by(school_id=school.id, member_id=mem.id)
            )
            if inst_obj is None:
                inst_obj = Instructor(school_id=school.id, member_id=mem.id)
                db.add(inst_obj)
            inst_obj.branch_id = br.id
            inst_obj.gender = "woman" if idx % 3 == 1 else "man"
            inst_obj.vehicle_categories = (
                ["car", "two_wheeler"] if idx % 4 != 0 else ["car", "heavy_vehicle"]
            )
            inst_obj.service_areas = br.service_areas
            inst_obj.engagement_status = "active"
            instructors.append(inst_obj)
            inst_members.append(mem)
        counts["instructors"] = len(instructors)

        # 5. 3 Mechanics across branches
        mech_members: list[Membership] = [mech_m]
        for idx, br in enumerate([edappally, aluva], start=2):
            mu = ensure_user(f"ext.mech{idx}@example.com", f"Mechanic {idx:02d} Academy")
            mm = join(db, school.id, mu, "mechanic", owner_u)
            db.add(
                BranchMembership(
                    school_id=school.id,
                    branch_id=br.id,
                    member_id=mm.id,
                    branch_role="mechanic",
                    is_primary=True,
                    active=True,
                )
            )
            mech_members.append(mm)
        counts["mechanics"] = len(mech_members)

        # 6. 24 Vehicles across 3 branches (12 Kakkanad, 7 Edappally, 5 Aluva)
        branch_alloc_veh = [kakkanad] * 12 + [edappally] * 7 + [aluva] * 5
        cats = ["car", "car", "two_wheeler", "heavy_vehicle"]
        vehicles: list[Vehicle] = []
        for idx, br in enumerate(branch_alloc_veh):
            cat = cats[idx % len(cats)]
            v = Vehicle(
                school_id=school.id,
                branch_id=br.id,
                fleet_code=f"FGA-V-{idx + 1:03d}",
                registration_number=f"KL-07-FG-{1100 + idx}",
                manufacturer="Maruti Suzuki" if cat == "car" else ("Honda" if cat == "two_wheeler" else "Tata"),
                model="Swift" if cat == "car" else ("Activa" if cat == "two_wheeler" else "LPT"),
                vehicle_category=cat,
                transmission="automatic" if (cat == "car" and idx % 3 == 0) else "manual",
                dual_control=(cat == "car"),
                odometer_km=12000 + idx * 850,
                operational_status="maintenance" if idx == 23 else "available",
                location_label=br.name,
                latitude=br.lat,
                longitude=br.lon,
            )
            db.add(v)
            vehicles.append(v)
        db.flush()
        for t_idx in range(4):
            db.add(
                VehicleBranchTransfer(
                    school_id=school.id,
                    vehicle_id=vehicles[t_idx].id,
                    from_branch_id=kakkanad.id,
                    to_branch_id=edappally.id if t_idx % 2 == 0 else aluva.id,
                    transferred_by_member_id=owner_m.id,
                    odometer_km=vehicles[t_idx].odometer_km,
                    status="COMPLETED",
                    notes="Periodic fleet rebalancing across Kochi branches",
                )
            )
        counts["vehicles"] = len(vehicles)

        # 7. 6 Simulators across 3 branches (5 ACTIVE, 1 MAINTENANCE)
        sim_specs = [
            ("SIM-01", "Kakkanad Car Sim A", "car", kakkanad, "ACTIVE"),
            ("SIM-02", "Kakkanad Car Sim B", "car", kakkanad, "ACTIVE"),
            ("SIM-03", "Kakkanad Two-Wheeler Sim", "two_wheeler", kakkanad, "ACTIVE"),
            ("SIM-04", "Edappally Car Sim A", "car", edappally, "ACTIVE"),
            ("SIM-05", "Edappally Heavy Vehicle Sim", "heavy_vehicle", edappally, "MAINTENANCE"),
            ("SIM-06", "Aluva Car Sim A", "car", aluva, "ACTIVE"),
        ]
        bays: list[SimulatorBay] = []
        for code, name, cat, br, st in sim_specs:
            bay = SimulatorBay(
                school_id=school.id,
                branch_id=br.id,
                code=code,
                name=name,
                vehicle_category=cat,
                status=st,
                notes="Routine calibration" if st == "MAINTENANCE" else "Operational",
            )
            db.add(bay)
            bays.append(bay)
        db.flush()
        counts["simulators"] = len(bays)

        # 8. 151 Learners + Guardian link for extensions.parent@example.com
        learners: list[Learner] = []
        learner_members: list[Membership] = []
        for idx in range(151):
            if idx == 0:
                u = learner_u
                mem = learner_m
            else:
                u = ensure_user(
                    f"ext.learner{idx + 1:03d}@example.com",
                    f"Learner {idx + 1:03d} Academy",
                )
                mem = join(db, school.id, u, "student", owner_u)
            lr = db.scalar(
                select(Learner).filter_by(school_id=school.id, member_id=mem.id)
            )
            if lr is None:
                lr = Learner(school_id=school.id, member_id=mem.id)
                db.add(lr)
            lr.phone = f"+919847{100000 + idx}"
            lr.gender = "woman" if idx % 2 == 0 else "man"
            lr.instructor_preference = "prefer_woman" if idx % 6 == 0 else "no_preference"
            learners.append(lr)
            learner_members.append(mem)
        db.flush()
        db.add(
            Guardian(
                school_id=school.id,
                parent_id=parent_m.id,
                learner_id=learner_m.id,
                relationship_type="parent",
                can_pay_fees=True,
                can_manage_enrollment=True,
                can_view_progress=True,
                active=True,
            )
        )
        counts["learners"] = len(learners)

        # 9. 204 Enquiries over 6 months (50% Kakkanad, 30% Edappally, 20% Aluva)
        today = date.today()
        enquiries: list[Enquiry] = []
        statuses_pool = ["CONVERTED", "CONVERTED", "CONVERTED", "NEW", "CONTACTED", "FOLLOW_UP_DUE", "TRIAL_REQUESTED", "NOT_INTERESTED"]
        for idx in range(204):
            br = kakkanad if idx % 10 < 5 else (edappally if idx % 10 < 8 else aluva)
            days_ago = (idx * 175) // 204
            created_dt = datetime.combine(today - timedelta(days=days_ago), time(10, 0), tzinfo=timezone.utc)
            st = "CONVERTED" if idx < 126 else statuses_pool[idx % len(statuses_pool)]
            enq = Enquiry(
                school_id=school.id,
                branch_id=br.id,
                enquiry_code=f"FGA-ENQ-{idx + 1:04d}",
                course_id=courses[idx % len(courses)].id,
                name=f"Prospect {idx + 1:03d}" if idx >= 151 else f"Learner {idx + 1:03d} Academy",
                phone=f"+919847{100000 + idx}",
                phone_normalized=f"+919847{100000 + idx}",
                email=f"ext.prospect{idx + 1:03d}@example.com",
                source="walk_in" if idx % 3 == 0 else ("referral" if idx % 3 == 1 else "interest_form"),
                status=st,
                created=created_dt,
            )
            db.add(enq)
            enquiries.append(enq)
        db.flush()
        counts["enquiries"] = len(enquiries)

        # 10. 126 Enrollments over 6 months
        enrollments: list[Enrollment] = []
        for idx in range(126):
            enq = enquiries[idx]
            course = courses[idx % len(courses)]
            lr_mem = learner_members[idx]
            enr = Enrollment(
                school_id=school.id,
                branch_id=enq.branch_id,
                enrollment_code=f"FGA-ENR-{idx + 1:04d}",
                learner_id=lr_mem.id,
                enquiry_id=enq.id,
                course_id=course.id,
                agreed_price_paise=course.base_price_paise,
                status="ACTIVE" if idx < 110 else ("COMPLETED" if idx < 120 else "PENDING_APPROVAL"),
                created_by_member_id=owner_m.id,
                created=enq.created,
            )
            db.add(enr)
            enrollments.append(enr)
        db.flush()
        for enr in enrollments:
            db.add(
                EnrollmentEntitlement(
                    school_id=school.id,
                    enrollment_id=enr.id,
                    activity_type="practical",
                    purchased_count=20,
                    reserved_count=1 if enr.status == "ACTIVE" else 0,
                    consumed_count=4 if enr.status == "ACTIVE" else (20 if enr.status == "COMPLETED" else 0),
                )
            )
        counts["enrollments"] = len(enrollments)

        # 11. Non-overlapping Lessons (historical COMPLETED + upcoming CONFIRMED) + InstructorEarnings
        ensure_default_chart_of_accounts(db, school.id)
        lesson_count = 0
        earning_count = 0
        # Use distinct (day, hour_slot, instructor_idx) so zero double-booking!
        for l_idx in range(180):
            enr = enrollments[l_idx % 110]
            br_id = enr.branch_id
            # Pick instructor & vehicle matching branch
            inst_idx = l_idx % 18
            inst_m_id = inst_members[inst_idx].id
            veh = vehicles[l_idx % 23]  # skip maintenance vehicle 23
            is_future = l_idx >= 150
            day_offset = (l_idx - 149) if is_future else -((l_idx // 18) * 7 + 1)
            slot_hour = 7 + (l_idx % 10)
            start_dt = datetime.combine(today + timedelta(days=day_offset), time(slot_hour, 0), tzinfo=timezone.utc)
            end_dt = start_dt + timedelta(hours=1)
            lsn = ScheduledLesson(
                school_id=school.id,
                branch_id=br_id,
                lesson_code=f"FGA-LSN-{l_idx + 1:04d}",
                activity_type="practical",
                booking_source="office",
                status="CONFIRMED" if is_future else "COMPLETED",
                planned_start_at=start_dt,
                planned_end_at=end_dt,
                actual_start_at=None if is_future else start_dt,
                actual_end_at=None if is_future else end_dt,
                learner_id=enr.learner_id,
                enrollment_id=enr.id,
                instructor_id=inst_m_id,
                vehicle_id=veh.id,
                created_by_member_id=owner_m.id,
            )
            db.add(lsn)
            db.flush()
            lesson_count += 1
            if not is_future:
                db.add(
                    InstructorEarning(
                        school_id=school.id,
                        instructor_id=inst_m_id,
                        lesson_id=lsn.id,
                        activity_type="practical",
                        planned_minutes=60,
                        actual_minutes=60,
                        amount_paise=35000,
                        status="POSTED",
                        created=end_dt,
                    )
                )
                earning_count += 1
        counts["lessons"] = lesson_count
        counts["instructor_earnings"] = earning_count

        # 12. Simulator Sessions across active bays (non-overlapping)
        active_bays = [b for b in bays if b.status == "ACTIVE"]
        sim_count = 0
        for s_idx in range(36):
            bay = active_bays[s_idx % len(active_bays)]
            enr = enrollments[s_idx]
            inst_m_id = inst_members[s_idx % 18].id
            is_future = s_idx >= 28
            is_cancelled = 24 <= s_idx < 28
            day_off = (s_idx - 27) if is_future else -(s_idx + 2)
            s_start = datetime.combine(today + timedelta(days=day_off), time(9 + (s_idx % 6), 0), tzinfo=timezone.utc)
            s_end = s_start + timedelta(minutes=45)
            db.add(
                SimulatorSession(
                    school_id=school.id,
                    bay_id=bay.id,
                    learner_id=enr.learner_id,
                    enrollment_id=enr.id,
                    instructor_id=inst_m_id,
                    scheduled_start=s_start,
                    scheduled_end=s_end,
                    status="SCHEDULED" if is_future else ("CANCELLED" if is_cancelled else "COMPLETED"),
                    competency_score=None if (is_future or is_cancelled) else (76 + (s_idx % 20)),
                    notes="Simulator training module" if is_future else "Completed drill",
                )
            )
            sim_count += 1
        counts["simulator_sessions"] = sim_count

        # 13. Invoices, Payments, Credit Notes, Expenses, Work Orders & Balanced Accounting
        # Opening balance journal entry
        post_balanced_journal(
            db=db,
            school_id=school.id,
            entry_date=today - timedelta(days=180),
            description="Opening balance for FirstGear Driving Academy",
            created_by_member_id=owner_m.id,
            lines=[
                ("1010", 50000000, 0, kakkanad.id, "Opening bank balance"),
                ("1000", 5000000, 0, kakkanad.id, "Opening branch cash float"),
                ("3000", 0, 55000000, kakkanad.id, "Owner opening equity"),
            ],
            source_type="OPENING_BALANCE",
            branch_id=kakkanad.id,
        )

        inv_count = 0
        pay_count = 0
        for idx, enr in enumerate(enrollments[:115]):
            total_p = enr.agreed_price_paise
            sub_p = int(round(total_p / 1.18))
            tax_p = total_p - sub_p
            issue_d = enr.created.date()
            # Mix: 70 paid, 25 partial, 10 unpaid current, 10 overdue
            if idx < 70:
                paid_p = total_p
                p_status = "PAID"
                due_d = issue_d + timedelta(days=15)
            elif idx < 95:
                paid_p = total_p // 2
                p_status = "PARTIALLY_PAID"
                due_d = issue_d + timedelta(days=15)
            elif idx < 105:
                paid_p = 0
                p_status = "UNPAID"
                due_d = today + timedelta(days=15)
            else:
                paid_p = 0
                p_status = "OVERDUE"
                due_d = today - timedelta(days=25 + (idx - 105) * 5)

            inv = Invoice(
                school_id=school.id,
                branch_id=enr.branch_id,
                invoice_number=f"FGA-INV-{idx + 1:04d}",
                learner_id=enr.learner_id,
                enrollment_id=enr.id,
                issue_date=issue_d,
                due_date=due_d,
                subtotal_paise=sub_p,
                tax_paise=tax_p,
                total_paise=total_p,
                paid_paise=paid_p,
                document_status="ISSUED",
                created_by_member_id=owner_m.id,
            )
            db.add(inv)
            db.flush()
            inv_count += 1

            post_balanced_journal(
                db=db,
                school_id=school.id,
                entry_date=issue_d,
                description=f"Invoice {inv.invoice_number} issued",
                created_by_member_id=owner_m.id,
                lines=[
                    ("1100", total_p, 0, enr.branch_id, "Accounts receivable"),
                    ("4000", 0, sub_p, enr.branch_id, "Course tuition revenue"),
                    ("2200", 0, tax_p, enr.branch_id, "GST payable"),
                ],
                source_type="INVOICE",
                source_id=inv.id,
                branch_id=enr.branch_id,
            )

            if paid_p > 0:
                is_cash = idx % 3 == 0
                is_demo_online = idx % 3 == 1
                pmt = Payment(
                    school_id=school.id,
                    branch_id=enr.branch_id,
                    invoice_id=inv.id,
                    learner_id=enr.learner_id,
                    amount_paise=paid_p,
                    allocated_paise=paid_p,
                    unapplied_paise=0,
                    method="cash" if is_cash else ("upi" if is_demo_online else "bank_transfer"),
                    source="demo_online_fixture" if is_demo_online else "office_manual",
                    confirmation_status="CONFIRMED",
                    received_at=datetime.combine(issue_d + timedelta(days=1), time(12, 0), tzinfo=timezone.utc),
                    receipt_number=f"FGA-RCPT-{idx + 1:04d}",
                    recorded_by_member_id=owner_m.id,
                )
                db.add(pmt)
                db.flush()
                pay_count += 1
                post_balanced_journal(
                    db=db,
                    school_id=school.id,
                    entry_date=issue_d + timedelta(days=1),
                    description=f"Payment {pmt.receipt_number} ({pmt.method})",
                    created_by_member_id=owner_m.id,
                    lines=[
                        ("1000" if is_cash else "1010", paid_p, 0, enr.branch_id, "Fee collection"),
                        ("1100", 0, paid_p, enr.branch_id, "AR settled"),
                    ],
                    source_type="PAYMENT",
                    source_id=pmt.id,
                    branch_id=enr.branch_id,
                )

        # Add 2 Credit Notes on unpaid invoices
        for cn_idx, inv_offset in enumerate([95, 96], start=1):
            target_inv = db.scalar(
                select(Invoice).filter_by(school_id=school.id, invoice_number=f"FGA-INV-{inv_offset + 1:04d}")
            )
            if target_inv and target_inv.total_paise - target_inv.paid_paise >= 50000:
                cn_amt = 50000
                adj = FinancialAdjustment(
                    school_id=school.id,
                    invoice_id=target_inv.id,
                    adjustment_type="CREDIT_NOTE",
                    amount_paise=cn_amt,
                    reason="Early-bird fee concession",
                    created_by_member_id=owner_m.id,
                )
                db.add(adj)
                target_inv.total_paise -= cn_amt
                post_balanced_journal(
                    db=db,
                    school_id=school.id,
                    entry_date=today - timedelta(days=10),
                    description=f"Credit note on {target_inv.invoice_number}",
                    created_by_member_id=owner_m.id,
                    lines=[
                        ("4900", cn_amt, 0, target_inv.branch_id, "Credit note contra-revenue"),
                        ("1100", 0, cn_amt, target_inv.branch_id, "AR adjusted"),
                    ],
                    source_type="CREDIT_NOTE",
                    source_id=adj.id,
                    branch_id=target_inv.branch_id,
                )

        # Cash handover
        db.add(
            CashHandover(
                school_id=school.id,
                collector_member_id=office_m.id,
                receiver_member_id=owner_m.id,
                expected_paise=2500000,
                actual_paise=2500000,
                difference_paise=0,
                status="RECONCILED",
            )
        )

        # Vehicle & Branch Operating Expenses + Garage Work Orders
        exp_count = 0
        for m_ago in range(6):
            s_d, _ = _month_bounds(m_ago)
            for b_idx, br in enumerate([kakkanad, edappally, aluva]):
                fuel_amt = (1800000 if b_idx == 0 else (1100000 if b_idx == 1 else 750000))
                maint_amt = (650000 if b_idx == 0 else (420000 if b_idx == 1 else 280000))
                veh = vehicles[b_idx * 5]
                db.add(
                    VehicleExpense(
                        school_id=school.id,
                        branch_id=br.id,
                        vehicle_id=veh.id,
                        category="fuel",
                        amount_paise=fuel_amt,
                        occurred_at=datetime.combine(s_d + timedelta(days=10), time(12, 0), tzinfo=timezone.utc),
                        notes=f"Monthly fleet fuel · {br.code}",
                        recorded_by_member_id=owner_m.id,
                    )
                )
                db.add(
                    VehicleExpense(
                        school_id=school.id,
                        branch_id=br.id,
                        vehicle_id=veh.id,
                        category="maintenance",
                        amount_paise=maint_amt,
                        occurred_at=datetime.combine(s_d + timedelta(days=15), time(12, 0), tzinfo=timezone.utc),
                        notes=f"Routine servicing & garage parts · {br.code}",
                        recorded_by_member_id=owner_m.id,
                    )
                )
                exp_count += 2
                post_balanced_journal(
                    db=db,
                    school_id=school.id,
                    entry_date=s_d + timedelta(days=10),
                    description=f"Fuel & maintenance expenses ({br.code} {s_d.strftime('%Y-%m')})",
                    created_by_member_id=owner_m.id,
                    lines=[
                        ("5100", fuel_amt, 0, br.id, "Fuel expense"),
                        ("5200", maint_amt, 0, br.id, "Maintenance & garage expense"),
                        ("1010", 0, fuel_amt + maint_amt, br.id, "Bank disbursement"),
                    ],
                    source_type="EXPENSE",
                    branch_id=br.id,
                )

        db.add(
            WorkOrder(
                school_id=school.id,
                vehicle_id=vehicles[23].id,
                work_order_code="FGA-WO-0001",
                reported_problem="Clutch plate & brake pad replacement",
                status="IN_PROGRESS",
                priority="high",
                assigned_mechanic_id=mech_members[0].id,
            )
        )
        counts["invoices"] = inv_count
        counts["payments"] = pay_count
        counts["expenses"] = exp_count

        # 14. Payroll Profiles (fixed, hourly, per_lesson, hybrid) + 7 Payroll Runs
        all_staff_mems: list[tuple[Membership, Branch, str]] = [
            (owner_m, kakkanad, "fixed"),
            (admin_m, kakkanad, "fixed"),
            (mgr_m, kakkanad, "fixed"),
            (office_m, edappally, "fixed"),
        ]
        for idx, im in enumerate(inst_members):
            mode = ["hybrid", "per_lesson", "hourly", "fixed"][idx % 4]
            all_staff_mems.append((im, branch_alloc_inst[idx], mode))
        for idx, mm in enumerate(mech_members):
            all_staff_mems.append((mm, [kakkanad, edappally, aluva][idx], "fixed"))

        profiles: list[StaffPayrollProfile] = []
        for idx, (mem, br, mode) in enumerate(all_staff_mems):
            prof = StaffPayrollProfile(
                school_id=school.id,
                member_id=mem.id,
                branch_id=br.id,
                employment_type="full_time" if mode in ("fixed", "hybrid") else "part_time",
                compensation_mode=mode,
                base_salary_paise=2800000 if mode == "fixed" else (1800000 if mode == "hybrid" else 0),
                hourly_rate_paise=45000 if mode in ("hourly", "hybrid") else 0,
                per_lesson_bonus_paise=35000 if mode in ("per_lesson", "hybrid") else 0,
                effective_from=today - timedelta(days=180),
                active=True,
            )
            db.add(prof)
            profiles.append(prof)
        db.flush()

        # 7 runs: months_ago 6,5,4,3,2 = PAID; months_ago 1 = APPROVED (awaiting payment); months_ago 0 = REVIEW
        run_specs = [
            (6, "PAID"),
            (5, "PAID"),
            (4, "PAID"),
            (3, "PAID"),
            (2, "PAID"),
            (1, "APPROVED"),
            (0, "REVIEW"),
        ]
        for m_ago, target_status in run_specs:
            p_start, p_end = _month_bounds(m_ago)
            run = PayrollRun(
                school_id=school.id,
                period_start=p_start,
                period_end=p_end,
                status=target_status,
                total_gross_paise=0,
                created_by_member_id=owner_m.id,
                approved_by_member_id=owner_m.id if target_status in ("APPROVED", "PAID") else None,
                approved_at=datetime.combine(p_end, time(17, 0), tzinfo=timezone.utc) if target_status in ("APPROVED", "PAID") else None,
                payment_reference=f"NEFT-FGA-{p_start.strftime('%Y%m')}" if target_status == "PAID" else None,
                payment_method="bank_transfer" if target_status == "PAID" else None,
                paid_by_member_id=owner_m.id if target_status == "PAID" else None,
                paid_at=datetime.combine(p_end, time(18, 0), tzinfo=timezone.utc) if target_status == "PAID" else None,
            )
            db.add(run)
            db.flush()

            gross = 0
            for idx, prof in enumerate(profiles):
                base_p = prof.base_salary_paise
                hrs = 12.0 if prof.compensation_mode in ("hourly", "hybrid") else 0.0
                hr_p = int(hrs * prof.hourly_rate_paise)
                lsns = 8 if prof.compensation_mode in ("per_lesson", "hybrid") else 0
                lsn_p = lsns * prof.per_lesson_bonus_paise
                net_p = base_p + hr_p + lsn_p
                gross += net_p
                db.add(
                    PayrollLineItem(
                        school_id=school.id,
                        run_id=run.id,
                        member_id=prof.member_id,
                        branch_id=prof.branch_id,
                        attendance_days=22,
                        teaching_hours=hrs,
                        completed_lessons_count=lsns,
                        base_paise=base_p,
                        hourly_earnings_paise=hr_p,
                        lesson_earnings_paise=lsn_p,
                        adjustment_paise=0,
                        deductions_paise=0,
                        net_paise=net_p,
                        payslip_number=f"PAY-{p_start.strftime('%Y%m')}-{idx + 1:03d}",
                        status="PAID" if target_status == "PAID" else "PENDING",
                    )
                )
            run.total_gross_paise = gross
            if target_status in ("APPROVED", "PAID"):
                post_balanced_journal(
                    db=db,
                    school_id=school.id,
                    entry_date=p_end,
                    description=f"Payroll accrual {p_start} to {p_end}",
                    created_by_member_id=owner_m.id,
                    lines=[
                        ("5000", gross, 0, kakkanad.id, "Staff payroll expense"),
                        ("2100", 0, gross, kakkanad.id, "Payroll liability accrued"),
                    ],
                    source_type="PAYROLL",
                    source_id=run.id,
                )
            if target_status == "PAID":
                post_balanced_journal(
                    db=db,
                    school_id=school.id,
                    entry_date=p_end,
                    description=f"Payroll disbursement {run.payment_reference}",
                    created_by_member_id=owner_m.id,
                    lines=[
                        ("2100", gross, 0, kakkanad.id, "Payroll liability settled"),
                        ("1010", 0, gross, kakkanad.id, "Bank transfer disbursement"),
                    ],
                    source_type="PAYROLL",
                    source_id=run.id,
                )

        counts["payroll_profiles"] = len(profiles)
        counts["payroll_runs"] = len(run_specs)

        db.commit()
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed FirstGear Driving Academy demo tenant.")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Reset ONLY FirstGear Driving Academy before seeding.",
    )
    args = parser.parse_args()
    counts = seed_academy(reset=args.reset)
    print("FirstGear Driving Academy seed summary:")
    for k, v in counts.items():
        print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
