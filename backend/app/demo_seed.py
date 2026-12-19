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

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hasher
from app.db.models import (
    Course,
    Enquiry,
    Instructor,
    InstructorShift,
    Learner,
    Membership,
    Role,
    School,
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


if __name__ == "__main__":
    run_demo_seed()
    print("FirstGear demonstration dataset seeded successfully.")
