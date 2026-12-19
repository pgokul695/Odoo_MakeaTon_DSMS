"""
Reproducible FirstGear Demonstration Dataset (Phase 9).

Populates the problem-statement scale on top of base `app.seed`:
- 12 dual-control cars + 6 scooters
- 10 instructors with active shifts
- 1 mechanic account (with `garage` extension enabled on FirstGear)
- Additional synthetic learners, enquiries, enrollments, fleet expenses, and demo invoices.

Usage (development/demo only):
  cd backend && .venv/bin/python -m app.demo_seed
"""
from datetime import date, datetime, time, timedelta, timezone
import sys
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hasher
from app.db.models import (
    CashHandover,
    Course,
    Enquiry,
    Enrollment,
    EnrollmentEntitlement,
    Instructor,
    InstructorEarning,
    InstructorShift,
    Invoice,
    InvoiceLineItem,
    Learner,
    Membership,
    Payment,
    PaymentAllocation,
    Role,
    ScheduledLesson,
    School,
    SchoolBillingConfig,
    SchoolExtension,
    User,
    Vehicle,
    VehicleExpense,
)
from app.db.session import engine
from app.seed import seed

DEMO_PASSWORD = "Gear-demo-2026!"


def run_demo_seed() -> None:
    if settings.app_env == "production":
        print("ERROR: demo_seed must never run in production.", file=sys.stderr)
        sys.exit(1)

    with Session(engine) as db, db.begin():
        seed(db)
    pw_hash = hasher.hash(DEMO_PASSWORD)

    with Session(engine) as db, db.begin():
        school = db.scalar(select(School).filter_by(slug="firstgear"))
        if not school:
            return

        # Ensure garage extension is enabled for Scenario 5 demonstration
        ext = db.scalar(
            select(SchoolExtension).filter_by(school_id=school.id, extension_id="garage")
        )
        if not ext:
            db.add(SchoolExtension(school_id=school.id, extension_id="garage", enabled=True))

        # Ensure mechanic user exists
        mech_email = "firstgear.mechanic@example.com"
        mech_user = db.scalar(select(User).filter_by(email=mech_email))
        if not mech_user:
            mech_user = User(
                name="Vikram Mechanic",
                email=mech_email,
                password_hash=pw_hash,
                verified=True,
                active=True,
            )
            db.add(mech_user)
            db.flush()
            mech_m = Membership(school_id=school.id, user_id=mech_user.id, active=True)
            db.add(mech_m)
            db.flush()
            db.add(Role(school_id=school.id, member_id=mech_m.id, role="mechanic"))

        # Ensure 10 instructors (2 exist from base seed: isha, rahul; add 8 more)
        existing_insts = db.scalars(select(Instructor).filter_by(school_id=school.id)).all()
        inst_members: list[Membership] = [
            db.scalar(select(Membership).filter_by(id=i.member_id))
            for i in existing_insts
        ]
        inst_members = [m for m in inst_members if m is not None]

        for idx in range(len(existing_insts) + 1, 11):
            email = f"firstgear.instructor{idx}@example.com"
            u = db.scalar(select(User).filter_by(email=email))
            if not u:
                u = User(
                    name=f"Instructor {idx} Firstgear",
                    email=email,
                    password_hash=pw_hash,
                    verified=True,
                    active=True,
                )
                db.add(u)
                db.flush()
            m = db.scalar(select(Membership).filter_by(school_id=school.id, user_id=u.id))
            if not m:
                m = Membership(school_id=school.id, user_id=u.id, active=True)
                db.add(m)
                db.flush()
                db.add(Role(school_id=school.id, member_id=m.id, role="instructor"))
            inst = db.scalar(select(Instructor).filter_by(school_id=school.id, member_id=m.id))
            if not inst:
                db.add(
                    Instructor(
                        school_id=school.id,
                        member_id=m.id,
                        display_name=u.name,
                        vehicle_categories=["car", "two_wheeler"] if idx % 2 == 0 else ["car"],
                        active=True,
                        latitude=12.9716 + (idx * 0.004),
                        longitude=77.5946 + (idx * 0.004),
                        location_label=f"Zone {idx}, Bengaluru",
                        location_source="manual",
                    )
                )
                inst_members.append(m)

        # Ensure active morning & afternoon shifts for instructors
        for m in inst_members:
            has_shift = db.scalar(
                select(InstructorShift).filter_by(school_id=school.id, instructor_id=m.id)
            )
            if not has_shift:
                for dow in range(0, 6):
                    db.add(
                        InstructorShift(
                            school_id=school.id,
                            instructor_id=m.id,
                            day_of_week=dow,
                            start_time="06:00",
                            end_time="14:00",
                            active=True,
                        )
                    )

        owner_m = db.scalar(
            select(Membership)
            .join(Role, Role.member_id == Membership.id)
            .filter(Membership.school_id == school.id, Role.role == "owner")
        )
        # Ensure 12 dual-control cars + 6 scooters
        existing_vehicle_rows = db.scalars(select(Vehicle).filter_by(school_id=school.id)).all()
        existing_vehicles = {v.registration_number: v for v in existing_vehicle_rows}
        existing_fleet_codes = {v.fleet_code for v in existing_vehicle_rows}
        for i in range(1, 13):
            reg = f"ZZ00FG{1000 + i}"
            fcode = f"FG-CAR-{i:02d}"
            if reg not in existing_vehicles and fcode not in existing_fleet_codes:
                v = Vehicle(
                    school_id=school.id,
                    fleet_code=fcode,
                    registration_number=reg,
                    manufacturer="Maruti Suzuki",
                    model="Swift Dual-Control",
                    vehicle_category="car",
                    fuel_type="petrol",
                    dual_control=True,
                    operational_status="available",
                    insurance_valid_upto=date.today() + timedelta(days=180),
                    puc_valid_upto=date.today() + timedelta(days=90),
                    fitness_valid_upto=date.today() + timedelta(days=365),
                    latitude=12.9716 + (i * 0.002),
                    longitude=77.5946 + (i * 0.002),
                    location_label="FirstGear Main Depot",
                    location_source="manual",
                )
                db.add(v)
                db.flush()
                if owner_m:
                    db.add(
                        VehicleExpense(
                            school_id=school.id,
                            vehicle_id=v.id,
                            category="fuel",
                            amount_paise=250000,
                            recorded_by_member_id=owner_m.id,
                            occurred_at=datetime.now(timezone.utc) - timedelta(days=3),
                            notes="Demo monthly fuel fill",
                        )
                    )

        for i in range(1, 7):
            reg = f"ZZ00SC{2000 + i}"
            fcode = f"FG-SC-{i:02d}"
            if reg not in existing_vehicles and fcode not in existing_fleet_codes:
                db.add(
                    Vehicle(
                        school_id=school.id,
                        fleet_code=fcode,
                        registration_number=reg,
                        manufacturer="Honda",
                        model="Activa 6G",
                        vehicle_category="two_wheeler",
                        fuel_type="petrol",
                        dual_control=False,
                        operational_status="available",
                        insurance_valid_upto=date.today() + timedelta(days=150),
                        puc_valid_upto=date.today() + timedelta(days=75),
                        fitness_valid_upto=date.today() + timedelta(days=365),
                        latitude=12.9716,
                        longitude=77.5946,
                        location_label="FirstGear Scooter Bay",
                        location_source="manual",
                    )
                )

        # Ensure sample enquiries for CRM & BI demo
        existing_enq_count = len(db.scalars(select(Enquiry).filter_by(school_id=school.id)).all())
        if existing_enq_count < 6:
            car_course = db.scalar(select(Course).filter_by(school_id=school.id, code="CAR_LEARNER"))
            for i in range(existing_enq_count + 1, 7):
                db.add(
                    Enquiry(
                        school_id=school.id,
                        enquiry_code=f"ENQ-DEMO-{i:03d}",
                        name=f"Demo Prospect {i}",
                        phone=f"+91980000010{i}",
                        email=f"prospect{i}.demo@example.com",
                        source="walk_in" if i % 2 == 0 else "referral",
                        status="NEW" if i <= 3 else "FOLLOW_UP",
                        course_id=car_course.id if car_course else None,
                    )
                )

        # Ensure billing config & real invoices for active enrollments (idempotent)
        cfg = db.scalar(select(SchoolBillingConfig).filter_by(school_id=school.id))
        if not cfg:
            cfg = SchoolBillingConfig(
                school_id=school.id,
                legal_name="FirstGear Driving Academy Pvt Ltd",
                trading_name="FirstGear Driving School",
                gst_enabled=False,
                invoice_prefix="FG-INV",
                receipt_prefix="FG-RCP",
                payment_terms_days=15,
            )
            db.add(cfg)
            db.flush()

        enrollments = db.scalars(select(Enrollment).filter_by(school_id=school.id)).all()
        learners = {l.member_id: l for l in db.scalars(select(Learner).filter_by(school_id=school.id)).all()}
        isha_user = db.scalar(select(User).filter_by(email="firstgear.isha@example.com"))
        isha_m = (
            db.scalar(select(Membership).filter_by(school_id=school.id, user_id=isha_user.id))
            if isha_user
            else None
        )

        for idx, enr in enumerate(enrollments, start=1):
            idem = f"enr:{enr.id}"
            inv = db.scalar(select(Invoice).filter_by(school_id=school.id, idempotency_key=idem))
            if not inv and owner_m:
                inv_no = f"FG-INV-DEMO-{idx:04d}"
                if db.scalar(select(Invoice).filter_by(school_id=school.id, invoice_number=inv_no)):
                    inv_no = f"FG-INV-{uuid4().hex[:6].upper()}"
                total = enr.agreed_price_paise
                learner_row = learners.get(enr.learner_id)
                is_arya = learner_row and "Arya" in (learner_row.display_name or "")
                is_dev = learner_row and "Dev" in (learner_row.display_name or "")

                inv = Invoice(
                    school_id=school.id,
                    invoice_number=inv_no,
                    learner_id=enr.learner_id,
                    enrollment_id=enr.id,
                    subtotal_paise=total,
                    tax_paise=0,
                    govt_fee_paise=0,
                    total_paise=total,
                    paid_paise=0,
                    issue_date=date.today() if is_arya else date.today() - timedelta(days=20),
                    due_date=date.today() + timedelta(days=15) if is_arya else date.today() - timedelta(days=5),
                    document_status="ISSUED",
                    idempotency_key=idem,
                    created_by_member_id=owner_m.id,
                )
                db.add(inv)
                db.flush()
                db.add(
                    InvoiceLineItem(
                        school_id=school.id,
                        invoice_id=inv.id,
                        description=f"Course enrollment ({enr.enrollment_code})",
                        category="course_fee",
                        quantity=1,
                        unit_amount_paise=total,
                        tax_rate_bps=0,
                        tax_paise=0,
                        total_paise=total,
                    )
                )

                # Dev has a partial cash payment collected by Isha (unreconciled cash scenario)
                if is_dev and isha_m and total >= 350000:
                    part_amt = 200000
                    pmt = Payment(
                        school_id=school.id,
                        receipt_number=f"FG-RCP-DEMO-{idx:04d}",
                        learner_id=enr.learner_id,
                        invoice_id=inv.id,
                        method="cash",
                        source="manual",
                        amount_paise=part_amt,
                        allocated_paise=part_amt,
                        collected_by_member_id=isha_m.id,
                        cash_custody_status="HELD_BY_INSTRUCTOR",
                        recorded_by_member_id=isha_m.id,
                        notes="Demo partial cash payment held by instructor",
                    )
                    db.add(pmt)
                    db.flush()
                    db.add(
                        PaymentAllocation(
                            school_id=school.id,
                            payment_id=pmt.id,
                            invoice_id=inv.id,
                            amount_paise=part_amt,
                        )
                    )
                    inv.paid_paise = part_amt

        # Ensure relative-date today & tomorrow lessons for live Schedule demo
        if owner_m and isha_m and existing_vehicle_rows:
            first_car = next((v for v in existing_vehicle_rows if v.vehicle_category == "car"), None)
            first_enr = enrollments[0] if enrollments else None
            today_start = datetime.now(timezone.utc).replace(hour=4, minute=0, second=0, microsecond=0)
            if first_car and first_enr:
                for offset_days, code_suffix, status in [
                    (0, "TODAY-01", "CONFIRMED"),
                    (1, "TMRW-01", "CONFIRMED"),
                ]:
                    lcode = f"LSN-DEMO-{code_suffix}"
                    if not db.scalar(select(ScheduledLesson).filter_by(school_id=school.id, lesson_code=lcode)):
                        st = today_start + timedelta(days=offset_days, hours=3)
                        db.add(
                            ScheduledLesson(
                                school_id=school.id,
                                lesson_code=lcode,
                                learner_id=first_enr.learner_id,
                                enrollment_id=first_enr.id,
                                activity_type="practical_driving",
                                booking_source="staff",
                                status=status,
                                planned_start_at=st,
                                planned_end_at=st + timedelta(minutes=45),
                                instructor_id=isha_m.id,
                                vehicle_id=first_car.id,
                                created_by_member_id=owner_m.id,
                            )
                        )


if __name__ == "__main__":
    run_demo_seed()
    print("FirstGear demonstration dataset seeded successfully.")
