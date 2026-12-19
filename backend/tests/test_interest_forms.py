from uuid import uuid4

from sqlalchemy import select

from app.core.security import hasher
from app.db.models import (
    Course,
    Enquiry,
    InterestForm,
    InterestFormSubmission,
    Membership,
    Notification,
    ReferralCode,
    Role,
    School,
    User,
)
from app.integrations.email import provider as email_provider


def _login(client, email: str, password: str = "TestPass123!"):
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text


def _setup_school(db):
    uid = uuid4().hex[:8]
    school = School(
        name=f"EOI School {uid}",
        slug=f"eoi-{uid}",
        timezone="Asia/Kolkata",
    )
    db.add(school)
    db.flush()

    pw = hasher.hash("TestPass123!")
    owner = User(email=f"owner-{uid}@example.com", password_hash=pw, name="EOI Owner", verified=True, active=True)
    student = User(email=f"student-{uid}@example.com", password_hash=pw, name="EOI Student", verified=True, active=True)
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

    active_course = Course(
        school_id=school.id,
        code=f"CAR-{uid}",
        name="Car Standard",
        description="Car course",
        vehicle_category="car",
        base_price_paise=750000,
        practical_lesson_count=20,
        lesson_duration_minutes=45,
        active=True,
    )
    hidden_course = Course(
        school_id=school.id,
        code=f"HID-{uid}",
        name="Hidden Course",
        description="Inactive course",
        vehicle_category="car",
        base_price_paise=500000,
        practical_lesson_count=10,
        lesson_duration_minutes=45,
        active=False,
    )
    ref = ReferralCode(
        school_id=school.id,
        owner_member_id=om.id,
        code=f"REF-{uid}",
        source_type="instructor",
        label="Owner Referral",
        active=True,
    )
    db.add_all([active_course, hidden_course, ref])
    db.commit()
    return school, owner, student, active_course, hidden_course, ref


def test_interest_form_lifecycle_and_public_submission(client, db):
    school, owner, student, active_course, hidden_course, ref = _setup_school(db)

    # Student cannot manage interest forms
    _login(client, student.email)
    r_forbid = client.post(
        f"/api/v1/schools/{school.id}/interest-forms",
        json={"slug": "test-form", "title": "Test Form"},
    )
    assert r_forbid.status_code == 403

    # Owner creates draft form
    _login(client, owner.email)
    r_unsafe = client.post(
        f"/api/v1/schools/{school.id}/interest-forms",
        json={"slug": "bad-form", "title": "<script>alert(1)</script>"},
    )
    assert r_unsafe.status_code == 400

    r_create = client.post(
        f"/api/v1/schools/{school.id}/interest-forms",
        json={
            "slug": "admissions-2026",
            "title": "Admissions 2026",
            "campaign_name": "Summer Camp",
            "eligible_course_ids": [str(active_course.id), str(hidden_course.id)],
        },
    )
    assert r_create.status_code == 201, r_create.text
    form_id = r_create.json()["id"]

    # Draft form is not publicly accessible
    client.cookies.clear()
    r_draft_pub = client.get(f"/api/v1/public/interest/{school.slug}/admissions-2026")
    assert r_draft_pub.status_code == 404

    # Owner publishes form
    _login(client, owner.email)
    r_pub = client.post(f"/api/v1/schools/{school.id}/interest-forms/{form_id}/publish", json={})
    assert r_pub.status_code == 200
    assert r_pub.json()["status"] == "published"
    assert r_pub.json()["published_version"] == 1

    # Public GET works without authentication & hides inactive course
    client.cookies.clear()
    r_get = client.get(f"/api/v1/public/interest/{school.slug}/admissions-2026?ref={ref.code}")
    assert r_get.status_code == 200, r_get.text
    pub_data = r_get.json()
    assert pub_data["school"]["name"] == school.name
    assert [c["id"] for c in pub_data["courses"]] == [str(active_course.id)]
    assert pub_data["referral_code"] == ref.code

    # Public POST without auth creates enquiry, notification, and acknowledgement email
    email_provider.messages.clear()
    idem = uuid4().hex
    r_sub = client.post(
        f"/api/v1/public/interest/{school.slug}/admissions-2026/submit",
        json={
            "answers": {
                "full_name": "Asha K",
                "phone": "+91 98765 43210",
                "email": "asha.k@example.com",
                "interested_course": str(active_course.id),
                "preferred_vehicle_category": "car",
            },
            "consent_accepted": True,
            "referral_code": ref.code,
            "idempotency_key": idem,
        },
    )
    assert r_sub.status_code == 201, r_sub.text
    sub_body = r_sub.json()
    assert sub_body["reference_code"].startswith("ENQ-")
    assert sub_body["acknowledgement_sent"] is True
    assert len(email_provider.messages) == 1

    # Idempotency retry does not create a second enquiry
    r_retry = client.post(
        f"/api/v1/public/interest/{school.slug}/admissions-2026/submit",
        json={
            "answers": {
                "full_name": "Asha K",
                "phone": "+91 98765 43210",
                "email": "asha.k@example.com",
            },
            "consent_accepted": True,
            "idempotency_key": idem,
        },
    )
    assert r_retry.status_code == 201
    assert r_retry.json()["reference_code"] == sub_body["reference_code"]

    enqs = db.scalars(select(Enquiry).filter_by(school_id=school.id)).all()
    assert len(enqs) == 1
    assert enqs[0].interest_form_id is not None
    assert enqs[0].campaign_name == "Summer Camp"
    assert enqs[0].referral_code_id == ref.id

    notifs = db.scalars(select(Notification).filter_by(school_id=school.id, kind="enquiry.public_submission")).all()
    assert len(notifs) == 1

    # Duplicate phone with new idempotency key flags duplicate internally without leaking in public response
    r_dup = client.post(
        f"/api/v1/public/interest/{school.slug}/admissions-2026/submit",
        json={
            "answers": {
                "full_name": "Asha K Repeat",
                "phone": "9876543210",
            },
            "consent_accepted": True,
            "idempotency_key": uuid4().hex,
        },
    )
    assert r_dup.status_code == 201
    assert "duplicate" not in r_dup.json()["message"].lower()

    subs = db.scalars(select(InterestFormSubmission).filter_by(school_id=school.id, form_id=enqs[0].interest_form_id)).all()
    assert any(s.duplicate_of_enquiry_id == enqs[0].id for s in subs)

    # Honeypot spam submission does not create an enquiry
    r_spam = client.post(
        f"/api/v1/public/interest/{school.slug}/admissions-2026/submit",
        json={
            "answers": {"full_name": "Bot", "phone": "9999999999"},
            "consent_accepted": True,
            "website": "https://spam.example.com",
        },
    )
    assert r_spam.status_code == 201
    assert len(db.scalars(select(Enquiry).filter_by(school_id=school.id)).all()) == 2

    # Unpublishing blocks new submissions immediately
    _login(client, owner.email)
    r_unpub = client.post(f"/api/v1/schools/{school.id}/interest-forms/{form_id}/unpublish", json={})
    assert r_unpub.status_code == 200
    client.cookies.clear()
    r_closed = client.post(
        f"/api/v1/public/interest/{school.slug}/admissions-2026/submit",
        json={"answers": {"full_name": "Late", "phone": "9111111111"}, "consent_accepted": True},
    )
    assert r_closed.status_code == 404
