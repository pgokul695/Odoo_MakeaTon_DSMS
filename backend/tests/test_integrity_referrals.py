from uuid import uuid4

from sqlalchemy import select

from app.core.referral_codes import ALPHABET
from app.core.security import hasher
from app.db.models import (
    Course,
    Enquiry,
    Enrollment,
    InterestForm,
    Learner,
    Membership,
    Role,
    School,
    User,
)
from app.modules.interest_forms import default_fields_config


def _login(client, email: str, password: str = "TestPass123!"):
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text


def _setup_school(db):
    uid = uuid4().hex[:8]
    school = School(name=f"Int School {uid}", slug=f"int-{uid}", timezone="Asia/Kolkata")
    db.add(school)
    db.flush()

    pw = hasher.hash("TestPass123!")
    owner = User(email=f"owner-{uid}@example.com", password_hash=pw, name="Int Owner", verified=True, active=True)
    student = User(email=f"student-{uid}@example.com", password_hash=pw, name="Int Student", verified=True, active=True)
    db.add_all([owner, student])
    db.flush()

    om = Membership(school_id=school.id, user_id=owner.id, active=True)
    sm = Membership(school_id=school.id, user_id=student.id, active=True)
    db.add_all([om, sm])
    db.flush()
    db.add_all([
        Role(school_id=school.id, member_id=om.id, role="owner"),
        Role(school_id=school.id, member_id=sm.id, role="student"),
    ])

    c1 = Course(
        school_id=school.id,
        code=f"CAR-{uid}",
        name="Car Course",
        description="Car",
        vehicle_category="car",
        base_price_paise=750000,
        practical_lesson_count=20,
        lesson_duration_minutes=45,
        active=True,
    )
    c2 = Course(
        school_id=school.id,
        code=f"TW-{uid}",
        name="Two Wheeler",
        description="Scooter",
        vehicle_category="two_wheeler",
        base_price_paise=350000,
        practical_lesson_count=10,
        lesson_duration_minutes=30,
        active=True,
    )
    lr = Learner(
        school_id=school.id,
        member_id=sm.id,
        display_name="Existing Learner",
        phone="9876500001",
        vehicle_interest="car",
    )
    form = InterestForm(
        school_id=school.id,
        slug="admissions",
        title="Admissions",
        status="published",
        published_version=1,
        campaign_name="Referral Campaign",
        fields_config=default_fields_config(),
        created_by_member_id=om.id,
    )
    db.add_all([c1, c2, lr, form])
    db.commit()
    return school, owner, student, om, sm, c1, c2


def test_referral_code_generation_and_lifecycle(client, db):
    school, owner, student, om, sm, c1, _ = _setup_school(db)

    # Student can create auto referral code with 8-char random key, but cannot create custom code
    _login(client, student.email)
    r_stud_custom = client.post(
        f"/api/v1/schools/{school.id}/referrals",
        json={"label": "Hack", "mode": "custom", "word": "vip"},
    )
    assert r_stud_custom.status_code == 403

    r_stud_auto = client.post(
        f"/api/v1/schools/{school.id}/referrals",
        json={"label": "Student Link", "mode": "auto"},
    )
    assert r_stud_auto.status_code == 201, r_stud_auto.text
    stud_code = r_stud_auto.json()["code"]
    assert len(stud_code) == 8 and all(ch in ALPHABET for ch in stud_code)

    # Owner creates custom campaign referral code
    _login(client, owner.email)
    r_cust = client.post(
        f"/api/v1/schools/{school.id}/referrals",
        json={"label": "College Drive", "mode": "custom", "word": "College Camp!", "number": "26"},
    )
    assert r_cust.status_code == 201, r_cust.text
    cust_code = r_cust.json()["code"]
    parts = cust_code.split("-")
    assert parts[0] == "college" and parts[1] == "camp"
    assert len(parts[2]) == 6 and all(ch in ALPHABET for ch in parts[2])
    assert parts[3] == "26"

    # Public resolver resolves referral -> published interest form
    client.cookies.clear()
    r_res = client.get(f"/api/v1/public/referrals/{cust_code}")
    assert r_res.status_code == 200, r_res.text
    res_data = r_res.json()
    assert res_data["school_slug"] == school.slug
    assert res_data["form_slug"] == "admissions"

    # Submit public interest form with referral attribution
    r_sub = client.post(
        f"/api/v1/public/interest/{school.slug}/admissions/submit",
        json={
            "answers": {
                "full_name": "Referred Prospect",
                "phone": "+91 98765 11223",
                "email": "ref.prospect@example.com",
                "interested_course": str(c1.id),
            },
            "consent_accepted": True,
            "referral_code": cust_code,
            "idempotency_key": uuid4().hex,
        },
    )
    assert r_sub.status_code == 201, r_sub.text

    enq = db.scalar(select(Enquiry).filter_by(school_id=school.id, enquiry_code=r_sub.json()["reference_code"]))
    assert enq is not None and enq.referral_code_id is not None

    # Convert enquiry to enrollment -> referral_code_id preserved
    _login(client, owner.email)
    r_enr = client.post(
        f"/api/v1/schools/{school.id}/enrollments",
        json={"learner_id": str(sm.id), "course_id": str(c1.id), "enquiry_id": str(enq.id)},
    )
    assert r_enr.status_code == 201, r_enr.text
    enr = db.scalar(select(Enrollment).filter_by(school_id=school.id, id=r_enr.json()["id"]))
    assert enr.referral_code_id == enq.referral_code_id

    # Duplicate conversion of same enquiry rejected (409)
    r_enr_dup = client.post(
        f"/api/v1/schools/{school.id}/enrollments",
        json={"learner_id": str(sm.id), "course_id": str(c1.id), "enquiry_id": str(enq.id)},
    )
    assert r_enr_dup.status_code == 409

    # Referral paged directory reflects attributed_enquiries=1 and converted_enrollments=1
    r_list = client.get(f"/api/v1/schools/{school.id}/referrals/paged?q={cust_code}")
    assert r_list.status_code == 200
    row = r_list.json()["items"][0]
    assert row["attributed_enquiries"] == 1
    assert row["converted_enrollments"] == 1


def test_strict_duplicate_rejection_and_controlled_exceptions(client, db):
    school, owner, _, _, sm, c1, c2 = _setup_school(db)
    _login(client, owner.email)

    # Create first enquiry for Car Course
    r1 = client.post(
        f"/api/v1/schools/{school.id}/enquiries",
        json={"name": "Meera", "phone": "+91 98470 55667", "email": "Meera@Example.com", "course_id": str(c1.id)},
    )
    assert r1.status_code == 201, r1.text
    enq_id = r1.json()["id"]

    # Exact duplicate (same normalized phone/email + same course) is strictly rejected (409)
    r_exact = client.post(
        f"/api/v1/schools/{school.id}/enquiries",
        json={
            "name": "Meera",
            "phone": "9847055667",
            "email": "meera@example.com",
            "course_id": str(c1.id),
            "duplicate_resolution": "repeat_course",
            "duplicate_reason": "Trying to bypass",
        },
    )
    assert r_exact.status_code == 409
    assert r_exact.json()["detail"]["error_code"] == "EXACT_DUPLICATE"
    assert r_exact.json()["detail"]["existing_enquiry_id"] == enq_id

    # Different course with same contact triggers POTENTIAL_DUPLICATE unless resolved with reason
    r_pot = client.post(
        f"/api/v1/schools/{school.id}/enquiries",
        json={"name": "Meera", "phone": "9847055667", "course_id": str(c2.id)},
    )
    assert r_pot.status_code == 409
    assert r_pot.json()["detail"]["error_code"] == "POTENTIAL_DUPLICATE"

    r_repeat = client.post(
        f"/api/v1/schools/{school.id}/enquiries",
        json={
            "name": "Meera",
            "phone": "9847055667",
            "course_id": str(c2.id),
            "duplicate_resolution": "repeat_course",
            "duplicate_reason": "Existing car prospect also wants scooter training",
        },
    )
    assert r_repeat.status_code == 201, r_repeat.text

    # Closing and reopening an enquiry with a reason
    client.patch(f"/api/v1/schools/{school.id}/enquiries/{enq_id}", json={"status": "CLOSED", "status_note": "Out of town"})
    r_reopen = client.post(
        f"/api/v1/schools/{school.id}/enquiries/{enq_id}/reopen",
        json={"reason": "Prospect returned and requested a callback"},
    )
    assert r_reopen.status_code == 200
    assert r_reopen.json()["status"] == "CONTACTED"

    # Duplicate active enrollment for same learner + course is rejected (409)
    r_e1 = client.post(
        f"/api/v1/schools/{school.id}/enrollments",
        json={"learner_id": str(sm.id), "course_id": str(c1.id)},
    )
    assert r_e1.status_code == 201
    r_e2 = client.post(
        f"/api/v1/schools/{school.id}/enrollments",
        json={"learner_id": str(sm.id), "course_id": str(c1.id)},
    )
    assert r_e2.status_code == 409
