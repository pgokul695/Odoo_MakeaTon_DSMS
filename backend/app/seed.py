from datetime import date, timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.permissions import join
from app.core.security import audit, now
from app.db.session import engine
from app.db.models import (
    Competency,
    Course,
    CourseActivityRequirement,
    Enquiry,
    EnquiryStatusHistory,
    Enrollment,
    EnrollmentAgreement,
    EnrollmentEntitlement,
    EnrollmentStatusHistory,
    FollowUp,
    Guardian,
    Instructor,
    InstructorQualification,
    InstructorShift,
    InterestForm,
    InterestFormSubmission,
    InventoryPart,
    Invoice,
    Learner,
    LicenceJourney,
    MaintenanceRecord,
    Membership,
    Payment,
    Question,
    QuestionVersion,
    ReferralCode,
    ScheduleOptimizationProposal,
    ScheduledLesson,
    School,
    SchoolBillingConfig,
    SchoolExtension,
    User,
    Vehicle,
    VehicleCustodianAssignment,
    VehicleExpense,
    VehicleIncident,
    VehicleInspection,
    WorkOrder,
)
from app.modules.auth import create, identity

DEFAULT_COURSES = [
    {
        "code": "TWO-WHEELER",
        "name": "Two-Wheeler",
        "description": "Ten 30-minute riding lessons and road signs training.",
        "vehicle_category": "two_wheeler",
        "pricing_model": "package",
        "base_price_paise": 350000,
        "practical_lesson_count": 10,
        "lesson_duration_minutes": 30,
        "additional_sessions": {"road_signs_training": True},
        "included_services": ["Road signs training"],
    },
    {
        "code": "CAR-LEARNER",
        "name": "Car Learner",
        "description": "Twenty 45-minute driving lessons, theory classes, home pick-up, and four simulator sessions.",
        "vehicle_category": "car",
        "pricing_model": "package",
        "base_price_paise": 750000,
        "practical_lesson_count": 20,
        "lesson_duration_minutes": 45,
        "additional_sessions": {"theory_classes": True, "simulator_sessions": 4},
        "included_services": ["Home pick-up", "Theory classes", "4 simulator sessions"],
    },
    {
        "code": "CAR-LICENCE",
        "name": "Car + Licence",
        "description": "Car Learner package plus licence application assistance, RTO booking assistance, and test vehicle allocation.",
        "vehicle_category": "car",
        "pricing_model": "package",
        "base_price_paise": 1050000,
        "practical_lesson_count": 20,
        "lesson_duration_minutes": 45,
        "additional_sessions": {"theory_classes": True, "simulator_sessions": 4},
        "included_services": [
            "Home pick-up",
            "Theory classes",
            "4 simulator sessions",
            "Licence application assistance",
            "RTO test booking assistance",
            "Test vehicle allocation",
        ],
    },
    {
        "code": "REFRESHER",
        "name": "Refresher",
        "description": "One-hour practical refresher lesson for existing licence holders.",
        "vehicle_category": "refresher",
        "pricing_model": "per_lesson",
        "base_price_paise": 70000,
        "practical_lesson_count": 1,
        "lesson_duration_minutes": 60,
        "additional_sessions": {},
        "included_services": ["Flexible lesson quantity"],
    },
]


def _seed_phase3_school_data(db: Session, s: School, ids: dict, owner: User) -> None:
    if not db.scalar(select(Course).filter_by(school_id=s.id)):
        courses_by_code = {}
        for item in DEFAULT_COURSES:
            c = Course(school_id=s.id, **item)
            db.add(c)
            db.flush()
            courses_by_code[c.code] = c
    else:
        courses_by_code = {
            c.code: c
            for c in db.scalars(select(Course).filter_by(school_id=s.id)).all()
        }

    if not db.scalar(select(ReferralCode).filter_by(school_id=s.id)):
        ref = ReferralCode(
            school_id=s.id,
            owner_member_id=ids["isha"],
            code=f"{s.slug.upper()}-ISHA",
            source_type="instructor",
            label="Isha Instructor Referral",
        )
        db.add(ref)
        db.flush()
    else:
        ref = db.scalar(select(ReferralCode).filter_by(school_id=s.id))

    if not db.scalar(select(Enquiry).filter_by(school_id=s.id)):
        car_course = courses_by_code.get("CAR-LEARNER")
        e1 = Enquiry(
            school_id=s.id,
            enquiry_code=f"ENQ-{s.slug[:3].upper()}-101",
            name=f"Kabir {s.slug.title()}",
            phone="+919876543210",
            phone_normalized="9876543210",
            preferred_contact="phone",
            source="instructor_referral",
            vehicle_interest="car",
            course_id=car_course.id if car_course else None,
            assigned_member_id=ids["office"],
            referral_code_id=ref.id if ref else None,
            status="CONTACTED",
            next_followup_at=now() + timedelta(days=1),
            notes="Interested in morning car learner batch.",
        )
        db.add(e1)
        db.flush()
        db.add(
            EnquiryStatusHistory(
                school_id=s.id,
                enquiry_id=e1.id,
                from_status=None,
                to_status="CONTACTED",
                changed_by_member_id=ids["office"],
                note="Initial seeded enquiry",
            )
        )
        db.add(
            FollowUp(
                school_id=s.id,
                enquiry_id=e1.id,
                assigned_member_id=ids["office"],
                due_at=now() + timedelta(days=1),
                contact_method="phone",
                notes="Confirm preferred morning slot.",
            )
        )

    if not db.scalar(select(Enrollment).filter_by(school_id=s.id)):
        car_course = courses_by_code.get("CAR-LEARNER")
        if car_course:
            enr = Enrollment(
                school_id=s.id,
                enrollment_code=f"ENR-{s.slug[:3].upper()}-101",
                learner_id=ids["arya"],
                course_id=car_course.id,
                course_snapshot={
                    "course_id": str(car_course.id),
                    "code": car_course.code,
                    "name": car_course.name,
                    "version": car_course.version,
                    "vehicle_category": car_course.vehicle_category,
                    "pricing_model": car_course.pricing_model,
                    "base_price_paise": car_course.base_price_paise,
                    "practical_lesson_count": car_course.practical_lesson_count,
                    "lesson_duration_minutes": car_course.lesson_duration_minutes,
                    "additional_sessions": car_course.additional_sessions,
                    "included_services": car_course.included_services,
                },
                agreed_price_paise=car_course.base_price_paise,
                status="ACTIVE",
                preferred_instructor_id=ids["isha"],
                created_by_member_id=ids["office"],
                approved_by_member_id=ids["owner"],
                approved_at=now(),
            )
            db.add(enr)
            db.flush()
            db.add(
                EnrollmentStatusHistory(
                    school_id=s.id,
                    enrollment_id=enr.id,
                    from_status=None,
                    to_status="ACTIVE",
                    changed_by_member_id=ids["owner"],
                    note="Seeded active enrollment",
                )
            )
            db.add(
                EnrollmentAgreement(
                    school_id=s.id,
                    enrollment_id=enr.id,
                    agreement_version="v1.0-internal",
                    terms_snapshot={"course": enr.course_snapshot},
                    accepted_by_user_id=owner.id,
                    signature_name="Arya",
                )
            )


def _seed_phase5_school_data(db: Session, s: School, ids: dict, owner: User) -> None:
    courses = db.scalars(select(Course).filter_by(school_id=s.id)).all()
    for c in courses:
        has_reqs = db.scalar(
            select(CourseActivityRequirement.id).filter_by(
                school_id=s.id, course_id=c.id
            )
        )
        if not has_reqs:
            if c.code == "TWO-WHEELER":
                reqs = [
                    ("practical_riding", 10, 30, "two_wheeler", "instructor_two_wheeler", "vehicle_and_instructor", False, True),
                    ("road_signs_training", 1, 60, "any", None, "classroom", False, False),
                ]
            elif c.code == "CAR-LEARNER":
                reqs = [
                    ("practical_driving", 20, 45, "car", "instructor_lmv", "vehicle_and_instructor", True, True),
                    ("theory", 2, 60, "any", None, "classroom", False, False),
                    ("simulator_training", 4, 30, "any", None, "simulator", False, False),
                ]
            elif c.code == "CAR-LICENCE":
                reqs = [
                    ("practical_driving", 20, 45, "car", "instructor_lmv", "vehicle_and_instructor", True, True),
                    ("theory", 2, 60, "any", None, "classroom", False, False),
                    ("simulator_training", 4, 30, "any", None, "simulator", False, False),
                    ("actual_driving_test_vehicle", 1, 60, "car", "instructor_lmv", "vehicle_and_instructor", False, False),
                ]
            else:
                reqs = [
                    ("refresher_lesson", 1, 60, "car", "instructor_lmv", "vehicle_and_instructor", False, True),
                ]
            for act, cnt, dur, vcat, qual, rtype, pickup, consumes in reqs:
                db.add(
                    CourseActivityRequirement(
                        school_id=s.id,
                        course_id=c.id,
                        activity_type=act,
                        session_count=cnt,
                        duration_minutes=dur,
                        vehicle_category=vcat,
                        required_qualification=qual,
                        resource_type=rtype,
                        pickup_supported=pickup,
                        consumes_entitlement=consumes,
                    )
                )

    for enr in db.scalars(select(Enrollment).filter_by(school_id=s.id, status="ACTIVE")).all():
        has_ent = db.scalar(
            select(EnrollmentEntitlement.id).filter_by(
                school_id=s.id, enrollment_id=enr.id
            )
        )
        if not has_ent and enr.course_id:
            reqs = db.scalars(
                select(CourseActivityRequirement).filter_by(
                    school_id=s.id, course_id=enr.course_id, consumes_entitlement=True
                )
            ).all()
            for r in reqs:
                db.add(
                    EnrollmentEntitlement(
                        school_id=s.id,
                        enrollment_id=enr.id,
                        activity_type=r.activity_type,
                        purchased_count=r.session_count,
                        consumed_count=0,
                        adjusted_count=0,
                    )
                )

    if s.slug != "firstgear":
        return

    extra_instructors = [
        ("meera", "Meera Nair", "female", ["car", "two_wheeler"]),
        ("arjun", "Arjun Menon", "male", ["car"]),
        ("priya", "Priya Sharma", "female", ["car", "two_wheeler"]),
        ("vikram", "Vikram Rao", "male", ["car"]),
        ("neha", "Neha Joshi", "female", ["two_wheeler"]),
        ("kiran", "Kiran Das", "male", ["car", "two_wheeler"]),
        ("ananya", "Ananya Iyer", "female", ["car"]),
        ("rohan", "Rohan Kulkarni", "male", ["car", "two_wheeler"]),
    ]
    for alias, full_name, gender, cats in extra_instructors:
        if alias not in ids:
            email = f"firstgear.{alias}@example.com"
            u = identity(db, email) or create(db, email, full_name, "Gear-demo-2026!", True)
            mem = join(db, s.id, u, "instructor", owner)
            ids[alias] = mem.id
            inst = db.scalar(select(Instructor).filter_by(school_id=s.id, member_id=mem.id))
            if inst:
                inst.gender = gender
                inst.vehicle_categories = cats
                inst.licence_review_status = "reviewed"
                inst.licence_source_type = "MANUAL_ENTRY"

    all_inst_rows = db.scalars(select(Instructor).filter_by(school_id=s.id)).all()
    for inst in all_inst_rows:
        has_shift = db.scalar(
            select(InstructorShift.id).filter_by(
                school_id=s.id, instructor_id=inst.member_id
            )
        )
        if not has_shift:
            for dow in range(6):
                db.add(
                    InstructorShift(
                        school_id=s.id,
                        instructor_id=inst.member_id,
                        day_of_week=dow,
                        start_time="06:00",
                        end_time="10:00",
                        shift_label="Morning",
                    )
                )
                db.add(
                    InstructorShift(
                        school_id=s.id,
                        instructor_id=inst.member_id,
                        day_of_week=dow,
                        start_time="16:00",
                        end_time="20:00",
                        shift_label="Evening",
                    )
                )
        has_qual = db.scalar(
            select(InstructorQualification.id).filter_by(
                school_id=s.id, instructor_id=inst.member_id
            )
        )
        if not has_qual:
            for vcat in inst.vehicle_categories or ["car"]:
                db.add(
                    InstructorQualification(
                        school_id=s.id,
                        instructor_id=inst.member_id,
                        vehicle_category=vcat,
                        qualification_code="instructor_lmv" if vcat == "car" else "instructor_two_wheeler",
                        review_status="APPROVED",
                    )
                )

    if not db.scalar(select(Vehicle).filter_by(school_id=s.id)):
        today = date.today()
        cars = []
        for idx in range(1, 13):
            v = Vehicle(
                school_id=s.id,
                fleet_code=f"FG-CAR-{idx:02d}",
                registration_number=f"KL07FG{1000 + idx}",
                manufacturer="Maruti Suzuki" if idx % 2 else "Hyundai",
                model="Swift" if idx % 2 else "i10 Nios",
                vehicle_category="car",
                fuel_type="petrol",
                transmission="manual" if idx <= 10 else "automatic",
                dual_control=True,
                odometer_km=12000 + idx * 1450,
                registration_date=today - timedelta(days=700),
                registration_valid_upto=today + timedelta(days=900),
                insurance_valid_upto=today + timedelta(days=12 if idx == 3 else 220),
                puc_valid_upto=today + timedelta(days=120),
                fitness_valid_upto=today + timedelta(days=400),
                operational_status="available" if idx != 12 else "under_maintenance",
                source_type="MANUAL_ENTRY",
            )
            db.add(v)
            cars.append(v)
        for idx in range(1, 7):
            v = Vehicle(
                school_id=s.id,
                fleet_code=f"FG-SC-{idx:02d}",
                registration_number=f"KL07FG20{idx:02d}",
                manufacturer="Honda",
                model="Activa 6G",
                vehicle_category="two_wheeler",
                fuel_type="petrol",
                transmission="automatic",
                dual_control=False,
                odometer_km=4500 + idx * 600,
                registration_date=today - timedelta(days=400),
                registration_valid_upto=today + timedelta(days=1100),
                insurance_valid_upto=today + timedelta(days=250),
                puc_valid_upto=today + timedelta(days=150),
                operational_status="available",
                source_type="MANUAL_ENTRY",
            )
            db.add(v)
        db.flush()
        db.add(
            VehicleCustodianAssignment(
                school_id=s.id,
                vehicle_id=cars[0].id,
                member_id=ids["isha"],
                role_type="primary_custodian",
            )
        )
        db.add(
            VehicleInspection(
                school_id=s.id,
                vehicle_id=cars[0].id,
                inspector_member_id=ids["isha"],
                odometer_km=cars[0].odometer_km,
                checklist=[{"item": "Dual-control brakes", "ok": True}],
                overall_outcome="pass",
                serious_defect=False,
            )
        )
        inc = VehicleIncident(
            school_id=s.id,
            vehicle_id=cars[11].id,
            reported_by_member_id=ids["rahul"],
            responsible_member_id=ids["office"],
            assignment_reason="office_coordinator",
            severity="medium",
            vehicle_operational=False,
            description="Clutch cable wear noticed during afternoon session.",
            status="OPEN",
        )
        db.add(inc)
        db.flush()
        mr = MaintenanceRecord(
            school_id=s.id,
            vehicle_id=cars[11].id,
            incident_id=inc.id,
            title="Clutch cable replacement",
            service_provider="FirstGear In-House Garage",
            status="IN_PROGRESS",
            planned_date=today,
            estimated_cost_paise=180000,
            requires_inspection=True,
        )
        db.add(mr)
        db.flush()

        ext = db.scalar(
            select(SchoolExtension).filter_by(school_id=s.id, extension_id="garage")
        )
        if not ext:
            db.add(SchoolExtension(school_id=s.id, extension_id="garage", enabled=True))
        elif not ext.enabled:
            ext.enabled = True

        if "mechanic" not in ids:
            mech_u = identity(db, "firstgear.mechanic@example.com") or create(
                db, "firstgear.mechanic@example.com", "Suresh Mechanic", "Gear-demo-2026!", True
            )
            ids["mechanic"] = join(db, s.id, mech_u, "mechanic", owner).id

        db.add(
            WorkOrder(
                school_id=s.id,
                work_order_code="WO-0001",
                vehicle_id=cars[11].id,
                incident_id=inc.id,
                maintenance_record_id=mr.id,
                assigned_mechanic_id=ids["mechanic"],
                priority="high",
                status="IN_PROGRESS",
                reported_problem="Clutch cable wear noticed during afternoon session.",
                planned_work="Replace clutch cable and adjust dual-control linkage.",
                estimated_cost_paise=180000,
                requires_inspection=True,
            )
        )
        for pcode, pname, qty, min_q, cost in [
            ("CLUTCH-SWF-01", "Swift Clutch Cable", 4, 2, 65000),
            ("BRAKE-PAD-02", "Front Brake Pad Set", 1, 2, 120000),
            ("ENG-OIL-5W30", "Synthetic Engine Oil 1L", 12, 4, 48000),
        ]:
            db.add(
                InventoryPart(
                    school_id=s.id,
                    part_code=pcode,
                    name=pname,
                    vehicle_category="car",
                    quantity=qty,
                    unit="pcs",
                    min_quantity=min_q,
                    unit_cost_paise=cost,
                )
            )


def _seed_phase8_school_data(db: Session, s: School, ids: dict) -> None:
    if not db.scalar(select(Competency).filter_by(school_id=s.id)):
        comp_defs = [
            ("CAR-STEER", "Steering & lane control", "Vehicle Control", "car", True),
            ("CAR-CLUTCH", "Clutch & gear shifting", "Vehicle Control", "car", True),
            ("CAR-MIRROR", "Observation & mirror usage", "Road Awareness", "car", True),
            ("CAR-REVPARK", "Reverse parking", "Manoeuvres", "car", True),
            ("CAR-HILL", "Hill starts & gradient control", "Manoeuvres", "car", True),
            ("CAR-SIGNS", "Road sign understanding", "Traffic Rules", "car", False),
            ("TW-BAL", "Balance & low-speed manoeuvring", "Vehicle Control", "two_wheeler", True),
            ("TW-BRAKE", "Braking & throttle control", "Vehicle Control", "two_wheeler", True),
        ]
        for code, name, cat, vcat, crit in comp_defs:
            db.add(
                Competency(
                    school_id=s.id,
                    code=code,
                    name=name,
                    category=cat,
                    vehicle_category=vcat,
                    critical=crit,
                )
            )

    if not db.scalar(select(Question).filter_by(school_id=s.id)):
        q_defs = [
            (
                "traffic_signs",
                "What does an octagonal red road sign indicate?",
                ["Stop completely before the stop line", "Give way to oncoming traffic", "No entry for motor vehicles", "Speed limit ahead"],
                0,
                "An octagonal red sign universally indicates STOP.",
            ),
            (
                "traffic_signs",
                "What does an inverted triangular sign with a red border signify?",
                ["Mandatory stop", "Give way / Yield", "School zone ahead", "One-way street"],
                1,
                "An inverted triangle with a red border means Give Way.",
            ),
            (
                "traffic_rules",
                "When overtaking another vehicle on a two-lane road, on which side should you normally overtake in India?",
                ["Left side", "Right side", "Either side", "Shoulder lane"],
                1,
                "In left-hand traffic (India), overtaking is normally done from the right.",
            ),
            (
                "traffic_signals",
                "What should a driver do when a traffic signal turns amber/yellow?",
                ["Accelerate to clear the junction", "Stop safely before the stop line unless already too close", "Sound the horn continuously", "Reverse immediately"],
                1,
                "Amber warns that the signal is about to turn red; stop safely before the line.",
            ),
            (
                "safe_driving",
                "Before starting a vehicle from a parked position, what is the first safety check?",
                ["Check mirrors, blind spots, and signal intent", "Shift directly into second gear", "Flash high-beam headlights", "Turn off hazard lights"],
                0,
                "Always check mirrors, blind spots, and signal before moving off.",
            ),
            (
                "road_markings",
                "What does a continuous solid white or yellow centre line on a road indicate?",
                ["Overtaking is permitted anytime", "Do not cross or straddle the line to overtake", "Parking zone", "Pedestrian crossing"],
                1,
                "A continuous solid centre line prohibits crossing into the opposing lane.",
            ),
        ]
        for cat, prompt, opts, corr, expl in q_defs:
            q = Question(
                school_id=s.id,
                category=cat,
                difficulty="medium",
                source_reference="Original Practice Question (CMVR / IRC Road Signs)",
                is_official_sample=False,
                current_version=1,
            )
            db.add(q)
            db.flush()
            db.add(
                QuestionVersion(
                    school_id=s.id,
                    question_id=q.id,
                    version_number=1,
                    prompt=prompt,
                    options=opts,
                    correct_index=corr,
                    explanation=expl,
                )
            )

    if s.slug == "firstgear" and "arya" in ids and not db.scalar(select(LicenceJourney).filter_by(school_id=s.id)):
        today = date.today()
        db.add(
            LicenceJourney(
                school_id=s.id,
                learner_id=ids["arya"],
                vehicle_category="car",
                journey_type="existing_ll_to_dl",
                stage="WAITING_FOR_DL_ELIGIBILITY",
                ll_number="KL07-2026-0001234",
                ll_issue_date=today - timedelta(days=20),
                ll_expiry_date=today + timedelta(days=160),
                dl_earliest_eligible_date=today + timedelta(days=10),
                source_type="MANUAL_ENTRY",
                coordinator_member_id=ids.get("office"),
            )
        )


def _seed_interest_forms_data(db: Session, s: School, ids: dict, owner):
    from app.modules.interest_forms import default_fields_config

    if db.scalar(select(InterestForm).filter_by(school_id=s.id, slug="general-admissions")):
        return

    car_course = db.scalar(select(Course).filter_by(school_id=s.id, code="CAR-STD"))
    ref_isha = db.scalar(select(ReferralCode).filter_by(school_id=s.id, owner_member_id=ids["isha"]))

    f_gen = InterestForm(
        school_id=s.id,
        slug="general-admissions",
        title="General Driving Admissions",
        introduction="Tell us what you would like to learn and our admissions desk will reach out.",
        status="published",
        published_version=1,
        campaign_name="Website Admissions",
        source_tag="public_interest_form",
        default_assignee_member_id=ids["office"],
        fields_config=default_fields_config(),
        created_by_member_id=ids["owner"],
    )
    f_car = InterestForm(
        school_id=s.id,
        slug="car-learner-camp",
        title="Car Learner Campus Drive",
        introduction="Special batch for college learners with home pickup.",
        status="published",
        published_version=1,
        campaign_name="College Drive 2026",
        source_tag="public_interest_form",
        default_assignee_member_id=ids["office"],
        default_referral_code_id=ref_isha.id if ref_isha else None,
        eligible_course_ids=[str(car_course.id)] if car_course else [],
        fields_config=default_fields_config(),
        created_by_member_id=ids["owner"],
    )
    f_draft = InterestForm(
        school_id=s.id,
        slug="weekend-refresher",
        title="Weekend Refresher Batch (Draft)",
        introduction="Draft form for upcoming weekend refresher sessions.",
        status="draft",
        campaign_name="Weekend Promo",
        fields_config=default_fields_config(),
        created_by_member_id=ids["owner"],
    )
    db.add_all([f_gen, f_car, f_draft])
    db.flush()

    e_new = Enquiry(
        school_id=s.id,
        enquiry_code="ENQ-EOI-01",
        name="Neha Menon",
        phone="9847011223",
        phone_normalized="9847011223",
        email="neha.menon@example.com",
        source="public_interest_form",
        vehicle_interest="car",
        course_id=car_course.id if car_course else None,
        assigned_member_id=ids["office"],
        referral_code_id=ref_isha.id if ref_isha else None,
        interest_form_id=f_car.id,
        campaign_name=f_car.campaign_name,
        status="NEW",
    )
    e_conv = Enquiry(
        school_id=s.id,
        enquiry_code="ENQ-EOI-02",
        name="Rohan Nair",
        phone="9847099887",
        phone_normalized="9847099887",
        email="rohan.nair@example.com",
        source="public_interest_form",
        vehicle_interest="car",
        course_id=car_course.id if car_course else None,
        assigned_member_id=ids["office"],
        interest_form_id=f_gen.id,
        campaign_name=f_gen.campaign_name,
        status="CONVERTED",
    )
    db.add_all([e_new, e_conv])
    db.flush()

    db.add_all([
        InterestFormSubmission(
            school_id=s.id,
            form_id=f_car.id,
            form_version=1,
            enquiry_id=e_new.id,
            referral_code_id=ref_isha.id if ref_isha else None,
            submitted_payload={"full_name": "Neha Menon", "phone": "9847011223"},
        ),
        InterestFormSubmission(
            school_id=s.id,
            form_id=f_gen.id,
            form_version=1,
            enquiry_id=e_conv.id,
            submitted_payload={"full_name": "Rohan Nair", "phone": "9847099887"},
        ),
    ])


def _seed_6m_analytics_history(db: Session, s: School, ids: dict, owner):
    """Idempotently seed 6 months of coherent operational history for BI charts."""
    if db.scalar(select(Enquiry).filter_by(school_id=s.id, enquiry_code="FG-HIST-ENQ-001")):
        return

    car_course = db.scalar(select(Course).filter_by(school_id=s.id, code="CAR-STD"))
    tw_course = db.scalar(select(Course).filter_by(school_id=s.id, code="TW-STD"))
    veh = db.scalar(select(Vehicle).filter_by(school_id=s.id, vehicle_category="car"))
    ref_isha = db.scalar(select(ReferralCode).filter_by(school_id=s.id, owner_member_id=ids["isha"]))
    base_now = now()

    sources = ["public_interest_form", "referral", "walk_in", "phone"]
    for m_idx in range(6):
        days_ago = 165 - m_idx * 28
        ts = base_now - timedelta(days=days_ago)
        for j in range(4):
            seq = m_idx * 4 + j + 1
            src = sources[(m_idx + j) % 4]
            converted = src in ("referral", "public_interest_form") or j % 2 == 0
            enq = Enquiry(
                school_id=s.id,
                enquiry_code=f"FG-HIST-ENQ-{seq:03d}",
                name=f"Historical Prospect {seq:03d}",
                phone=f"98460{seq:05d}",
                phone_normalized=f"98460{seq:05d}",
                source=src,
                vehicle_interest="car" if j % 3 != 0 else "two_wheeler",
                course_id=car_course.id if (j % 3 != 0 and car_course) else (tw_course.id if tw_course else None),
                assigned_member_id=ids["office"],
                referral_code_id=ref_isha.id if (src == "referral" and ref_isha) else None,
                status="CONVERTED" if converted else ("NOT_INTERESTED" if j == 3 else "CONTACTED"),
                created=ts + timedelta(days=j * 3),
            )
            db.add(enq)

        c_obj = car_course if (m_idx % 2 == 0 and car_course) else (tw_course or car_course)
        if c_obj:
            enr = Enrollment(
                school_id=s.id,
                enrollment_code=f"FG-HIST-ENR-{m_idx + 1:02d}",
                learner_id=ids["arya"] if m_idx % 2 == 0 else ids["dev"],
                course_id=c_obj.id,
                course_snapshot={"name": c_obj.name, "code": c_obj.code},
                agreed_price_paise=c_obj.base_price_paise,
                status="COMPLETED" if m_idx < 4 else "ACTIVE",
                created_by_member_id=ids["owner"],
                created=ts + timedelta(days=4),
            )
            db.add(enr)
            db.flush()

            inv = Invoice(
                school_id=s.id,
                learner_id=enr.learner_id,
                enrollment_id=enr.id,
                invoice_number=f"FG-HIST-INV-{m_idx + 1:02d}",
                billing_category="course_enrollment",
                document_status="ISSUED",
                issue_date=(ts + timedelta(days=4)).date(),
                due_date=(ts + timedelta(days=18)).date(),
                subtotal_paise=c_obj.base_price_paise,
                total_paise=c_obj.base_price_paise,
                paid_paise=c_obj.base_price_paise if m_idx < 5 else c_obj.base_price_paise // 2,
                created_by_member_id=ids["owner"],
                created=ts + timedelta(days=4),
            )
            db.add(inv)
            db.flush()

            db.add(
                Payment(
                    school_id=s.id,
                    learner_id=enr.learner_id,
                    invoice_id=inv.id,
                    receipt_number=f"FG-HIST-RCP-{m_idx + 1:02d}",
                    amount_paise=inv.paid_paise,
                    allocated_paise=inv.paid_paise,
                    method="upi" if m_idx % 2 == 0 else "cash",
                    source="manual_office",
                    received_at=ts + timedelta(days=5),
                    recorded_by_member_id=ids["office"],
                )
            )

            for k, hr in enumerate([8, 9, 17, 18]):
                l_start = (ts + timedelta(days=6 + k)).replace(hour=hr, minute=0, second=0, microsecond=0)
                db.add(
                    ScheduledLesson(
                        school_id=s.id,
                        lesson_code=f"FG-HIST-LSN-{m_idx + 1:02d}-{k + 1}",
                        learner_id=enr.learner_id,
                        enrollment_id=enr.id,
                        instructor_id=ids["isha"] if k % 2 == 0 else ids["rahul"],
                        vehicle_id=veh.id if veh else None,
                        activity_type="practical_driving",
                        planned_start_at=l_start,
                        planned_end_at=l_start + timedelta(minutes=45),
                        status="CANCELLED" if (m_idx == 2 and k == 3) else "COMPLETED",
                        booking_source="staff",
                        created_by_member_id=ids["office"],
                    )
                )

        if veh:
            db.add_all([
                VehicleExpense(
                    school_id=s.id,
                    vehicle_id=veh.id,
                    category="fuel",
                    amount_paise=120000 + m_idx * 15000,
                    occurred_at=(ts + timedelta(days=10)).date(),
                    recorded_by_member_id=ids["office"],
                ),
                VehicleExpense(
                    school_id=s.id,
                    vehicle_id=veh.id,
                    category="maintenance",
                    amount_paise=250000 if m_idx in (1, 4) else 60000,
                    occurred_at=(ts + timedelta(days=12)).date(),
                    recorded_by_member_id=ids["office"],
                ),
            ])

        db.add(
            ScheduleOptimizationProposal(
                school_id=s.id,
                target_date=(ts + timedelta(days=7)).date(),
                horizon_end=(ts + timedelta(days=7)).date(),
                status="APPLIED" if m_idx < 5 else "DRAFT",
                baseline_summary={"deadhead_km": 42.5 + m_idx * 2, "deadhead_minutes": 95, "served_count": 18},
                proposed_summary={"deadhead_km": 24.0 + m_idx, "deadhead_minutes": 56, "served_count": 18},
                changes=[],
                base_schedule_version=1,
                created_by_member_id=ids["owner"],
            )
        )


def seed(db):
    if settings.app_env not in ("development", "test"):
        raise RuntimeError("Only development and test databases may be seeded")
    for slug, name in [
        ("firstgear", "FirstGear Driving School"),
        ("hilltop", "Hilltop Driving School"),
    ]:
        s = db.scalar(select(School).filter_by(slug=slug))
        if s:
            rows = db.execute(
                select(Membership, User)
                .join(User)
                .filter(Membership.school_id == s.id)
            ).all()
            ids = {u.email.split(".")[1].split("@")[0]: m.id for m, u in rows}
            owner = next((u for _, u in rows if u.email.startswith(f"{slug}.owner@")), None)
            if owner and "arya" in ids and "isha" in ids and "office" in ids:
                _seed_phase3_school_data(db, s, ids, owner)
                _seed_phase5_school_data(db, s, ids, owner)
                _seed_phase8_school_data(db, s, ids)
                _seed_interest_forms_data(db, s, ids, owner)
                _seed_6m_analytics_history(db, s, ids, owner)
            continue
        s = School(
            slug=slug,
            name=name,
            timezone=settings.default_timezone,
            registration=slug == "firstgear",
        )
        db.add(s)
        db.flush()
        db.add(
            SchoolBillingConfig(
                school_id=s.id,
                trading_name=s.name,
                financial_timezone=s.timezone,
                online_payments_enabled=True,
            )
        )
        ids = {}
        for alias, role in [
            ("owner", "owner"),
            ("admin", "admin"),
            ("office", "office"),
            ("isha", "instructor"),
            ("rahul", "instructor"),
            ("arya", "student"),
            ("dev", "student"),
            ("maya", "parent"),
            ("sam", "parent"),
        ]:
            email = f"{slug}.{alias}@example.com"
            if identity(db, email):
                raise RuntimeError("Seed identity already exists")
            u = create(
                db, email, alias.title() + " " + slug.title(), "Gear-demo-2026!", True
            )
            if role == "owner":
                owner = u
            ids[alias] = join(db, s.id, u, role, owner).id
        for parent, student, teacher in [
            ("maya", "arya", "isha"),
            ("sam", "dev", "rahul"),
        ]:
            g = Guardian(school_id=s.id, parent_id=ids[parent], learner_id=ids[student])
            db.add(g)
            db.scalar(
                select(Learner).filter_by(school_id=s.id, member_id=ids[student])
            ).instructor_id = ids[teacher]
            audit(db, "guardian.created", g, owner, s.id)
        _seed_phase3_school_data(db, s, ids, owner)
        _seed_phase5_school_data(db, s, ids, owner)
        _seed_phase8_school_data(db, s, ids)
        _seed_interest_forms_data(db, s, ids, owner)
        _seed_6m_analytics_history(db, s, ids, owner)


if __name__ == "__main__":
    with Session(engine) as db, db.begin():
        seed(db)
