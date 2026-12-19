from datetime import timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.permissions import join
from app.core.security import audit, now
from app.db.session import engine
from app.db.models import (
    Course,
    Enquiry,
    EnquiryStatusHistory,
    Enrollment,
    EnrollmentAgreement,
    EnrollmentStatusHistory,
    FollowUp,
    Guardian,
    Learner,
    Membership,
    ReferralCode,
    School,
    User,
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
            continue
        s = School(
            slug=slug,
            name=name,
            timezone=settings.default_timezone,
            registration=slug == "firstgear",
        )
        db.add(s)
        db.flush()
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


if __name__ == "__main__":
    with Session(engine) as db, db.begin():
        seed(db)
