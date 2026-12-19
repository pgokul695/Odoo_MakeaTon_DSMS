from sqlalchemy import func, select

from app.db.models import Audit, Course, EmailDelivery, Enquiry, Notification, School
from tests.test_foundation import login


def test_public_interest_strict_duplicate_prevention_and_isolation(client, db):
    school = db.scalar(select(School).filter_by(slug="firstgear"))
    assert school is not None
    car = db.scalar(select(Course).filter_by(school_id=school.id, code="CAR-LEARNER"))
    two_wh = db.scalar(
        select(Course).filter_by(school_id=school.id, vehicle_category="two_wheeler")
    )
    assert car is not None and two_wh is not None

    # 1. Initial public submission succeeds -> 201
    r1 = client.post(
        "/api/v1/public/interest/firstgear/general-admissions/submit",
        headers={"origin": "http://localhost:3000"},
        json={
            "answers": {
                "full_name": "Duplicate Guard",
                "phone": "+91 98951 77889",
                "email": "dup.guard@example.com",
                "interested_course": str(car.id),
            },
            "consent_accepted": True,
            "idempotency_key": "dup-guard-1",
        },
    )
    assert r1.status_code == 201, r1.text
    ref1 = r1.json()["reference_code"]

    def _active_count():
        return db.scalar(
            select(func.count(Enquiry.id)).filter_by(
                school_id=school.id, phone_normalized="+919895177889"
            )
        )

    assert _active_count() == 1
    notif_before = db.scalar(
        select(func.count(Notification.id)).filter_by(school_id=school.id)
    )
    email_before = db.scalar(
        select(func.count(EmailDelivery.id)).filter_by(school_id=school.id)
    )

    # 2. Same idempotency_key returns prior outcome without creating duplicate
    r_idem = client.post(
        "/api/v1/public/interest/firstgear/general-admissions/submit",
        headers={"origin": "http://localhost:3000"},
        json={
            "answers": {
                "full_name": "Duplicate Guard",
                "phone": "+91 98951 77889",
                "email": "dup.guard@example.com",
                "interested_course": str(car.id),
            },
            "consent_accepted": True,
            "idempotency_key": "dup-guard-1",
        },
    )
    assert r_idem.status_code == 201
    assert r_idem.json()["reference_code"] == ref1
    assert _active_count() == 1

    # 3. New idempotency_key + different phone format + uppercase email -> 409 generic
    r_dup = client.post(
        "/api/v1/public/interest/firstgear/general-admissions/submit",
        headers={"origin": "http://127.0.0.1:3000"},
        json={
            "answers": {
                "full_name": "  Duplicate Guard  ",
                "phone": "098951 77889",
                "email": "  DUP.GUARD@EXAMPLE.COM ",
                "interested_course": str(car.id),
            },
            "consent_accepted": True,
            "referral_code": "NONEXISTENT-REF",
            "idempotency_key": "dup-guard-2",
        },
    )
    assert r_dup.status_code == 409
    detail = r_dup.json()["detail"]
    assert detail["error_code"] == "DUPLICATE_SUBMISSION"
    assert "existing_enquiry_id" not in detail
    assert ref1 not in str(detail)
    assert _active_count() == 1
    assert (
        db.scalar(select(func.count(Notification.id)).filter_by(school_id=school.id))
        == notif_before
    )
    assert (
        db.scalar(select(func.count(EmailDelivery.id)).filter_by(school_id=school.id))
        == email_before
    )

    # 4. Different course interest for same prospect is allowed
    r_diff_course = client.post(
        "/api/v1/public/interest/firstgear/general-admissions/submit",
        headers={"origin": "http://localhost:3000"},
        json={
            "answers": {
                "full_name": "Duplicate Guard",
                "phone": "+91 98951 77889",
                "email": "dup.guard@example.com",
                "interested_course": str(two_wh.id),
            },
            "consent_accepted": True,
            "idempotency_key": "dup-guard-diff-course",
        },
    )
    assert r_diff_course.status_code == 201, r_diff_course.text
    assert _active_count() == 2

    # 5. Staff CRM endpoint also blocks duplicate of public enquiry
    s1 = login(client, "owner", "firstgear")
    r_crm_dup = client.post(
        f"/api/v1/schools/{s1['id']}/enquiries",
        json={
            "name": "Duplicate Guard",
            "phone": "+91 98951 77889",
            "email": "dup.guard@example.com",
            "course_id": str(car.id),
        },
    )
    assert r_crm_dup.status_code == 409
    assert r_crm_dup.json()["detail"]["error_code"] == "EXACT_DUPLICATE"

    # 6. Staff can confirm a distinct family member sharing the same phone
    r_fam = client.post(
        f"/api/v1/schools/{s1['id']}/enquiries",
        json={
            "name": "Sister Guard",
            "phone": "+91 98951 77889",
            "course_id": str(car.id),
            "duplicate_resolution": "confirm_distinct",
            "duplicate_reason": "Sibling sharing family phone number",
        },
    )
    assert r_fam.status_code == 201, r_fam.text
    assert _active_count() == 3

    # 7. Staff can reconcile redundant enquiry into canonical enquiry
    canonical = db.scalar(
        select(Enquiry).filter_by(school_id=school.id, enquiry_code=ref1)
    )
    second = db.scalar(
        select(Enquiry).filter_by(
            school_id=school.id, enquiry_code=r_diff_course.json()["reference_code"]
        )
    )
    assert canonical is not None and second is not None
    r_rec = client.post(
        f"/api/v1/schools/{s1['id']}/enquiries/{canonical.id}/reconcile",
        json={
            "duplicate_enquiry_ids": [str(second.id)],
            "reason": "Merged duplicate test submission",
        },
    )
    assert r_rec.status_code == 200
    assert str(second.id) in r_rec.json()["reconciled_ids"]
    db.refresh(second)
    assert second.status == "CLOSED"
    assert second.duplicate_of_enquiry_id == canonical.id
    assert (
        db.scalar(
            select(Audit).filter_by(event="enquiry.reconciled", target_id=canonical.id)
        )
        is not None
    )


def test_manual_enquiry_blocks_public_duplicate_and_cross_school_isolated(client, db):
    s1 = login(client, "owner", "firstgear")
    car = db.scalar(select(Course).filter_by(school_id=s1["id"], code="CAR-LEARNER"))
    r_man = client.post(
        f"/api/v1/schools/{s1['id']}/enquiries",
        json={
            "name": "Manual Prospect",
            "phone": "+91 98951 88990",
            "email": "manual.prospect@example.com",
            "course_id": str(car.id),
        },
    )
    assert r_man.status_code == 201
    client.post("/api/v1/auth/logout")

    # Public form rejects duplicate of manually created enquiry
    r_pub_dup = client.post(
        "/api/v1/public/interest/firstgear/general-admissions/submit",
        headers={"origin": "http://localhost:3000"},
        json={
            "answers": {
                "full_name": "Manual Prospect",
                "phone": "9895188990",
                "email": "MANUAL.PROSPECT@example.com",
                "interested_course": str(car.id),
            },
            "consent_accepted": True,
            "idempotency_key": "pub-vs-manual-1",
        },
    )
    assert r_pub_dup.status_code == 409

    # Independent school (hilltop) can create enquiry with same phone/email
    s2 = login(client, "owner", "hilltop")
    r_other = client.post(
        f"/api/v1/schools/{s2['id']}/enquiries",
        json={
            "name": "Manual Prospect",
            "phone": "+91 98951 88990",
            "email": "manual.prospect@example.com",
        },
    )
    assert r_other.status_code == 201
