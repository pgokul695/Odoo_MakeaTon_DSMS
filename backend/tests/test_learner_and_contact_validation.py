from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.core.contact_validation import (
    validate_and_normalize_email,
    validate_and_normalize_phone,
)
from app.core.security import hasher
from app.db.models import (
    Course,
    Guardian,
    Learner,
    Membership,
    Role,
    School,
    User,
)
from app.integrations.email import provider as email_provider


def _make_owner_school(client, db):
    u = User(
        email=f"val-owner-{uuid4().hex[:6]}@example.com",
        name="Val Owner",
        password_hash=hasher.hash("Password!123"),
        active=True,
        verified=True,
    )
    db.add(u)
    db.flush()
    s = School(name="Val School", slug=f"val-school-{uuid4().hex[:6]}", timezone="Asia/Kolkata")
    db.add(s)
    db.flush()
    m = Membership(school_id=s.id, user_id=u.id, active=True)
    db.add(m)
    db.flush()
    db.add(Role(school_id=s.id, member_id=m.id, role="owner"))
    c = Course(
        school_id=s.id,
        code="CAR-VAL",
        name="Car Learner",
        description="Car course",
        vehicle_category="car",
        base_price_paise=750000,
        practical_lesson_count=20,
        lesson_duration_minutes=45,
    )
    db.add(c)
    db.commit()
    res = client.post(
        "/api/v1/auth/login",
        json={"email": u.email, "password": "Password!123"},
    )
    assert res.status_code == 200
    return str(s.id), str(c.id), s.id


def test_phone_validation_international_and_invalid():
    assert validate_and_normalize_phone("+91 98765 43210") == "+919876543210"
    assert validate_and_normalize_phone("09876543210") == "+919876543210"
    assert validate_and_normalize_phone("+1 415 555 2671") == "+14155552671"
    assert validate_and_normalize_phone("+44 20 7946 0958") == "+442079460958"
    assert validate_and_normalize_phone("+65 9123 4567") == "+6591234567"
    assert validate_and_normalize_phone("   ") is None
    assert validate_and_normalize_phone(None) is None

    for bad in (
        "98765",
        "9876543210123",
        "0000000000",
        "+91 +91 9876543210",
        "98765abcde",
    ):
        with pytest.raises(HTTPException) as exc:
            validate_and_normalize_phone(bad)
        assert exc.value.status_code == 422

    # Indian mobile prefix check when mobile_only=True
    for bad_mobile in ("1234567890", "5123456789"):
        with pytest.raises(HTTPException) as exc:
            validate_and_normalize_phone(bad_mobile, mobile_only=True)
        assert exc.value.status_code == 422


def test_email_validation_standards_and_normalization():
    for good, expected in [
        ("  student@gmail.com ", "student@gmail.com"),
        ("admissions@firstgear.in", "admissions@firstgear.in"),
        ("gokul@gokulp.in", "gokul@gokulp.in"),
        ("student@college.ac.in", "student@college.ac.in"),
        ("support@mail.example.org", "support@mail.example.org"),
        ("student+driving@OUTLOOK.COM", "student+driving@outlook.com"),
        ("office@firstgear.school", "office@firstgear.school"),
    ]:
        assert validate_and_normalize_email(good) == expected

    for bad in (
        "student@",
        "@example.com",
        "student@@example.com",
        "student example@example.com",
        "student@example..com",
    ):
        with pytest.raises(HTTPException) as exc:
            validate_and_normalize_email(bad)
        assert exc.value.status_code == 422


def test_learner_creation_atomic_enrollment_and_duplicates(client, db):
    sid, cid, school_uuid = _make_owner_school(client, db)

    # 1. Direct POST /learners with phone-only (no immediate login)
    lr1 = client.post(
        f"/api/v1/schools/{sid}/learners",
        json={"name": "Phone Only Learner", "phone": "98765 43210"},
    )
    assert lr1.status_code == 201
    assert lr1.json()["phone"] == "+919876543210"
    assert lr1.json()["invited"] is False

    # Duplicate normalized phone rejected (409)
    dup_phone = client.post(
        f"/api/v1/schools/{sid}/learners",
        json={"name": "Duplicate Phone", "phone": "+91-9876543210"},
    )
    assert dup_phone.status_code == 409
    assert dup_phone.json()["detail"]["error_code"] == "DUPLICATE_LEARNER"

    # 2. Direct POST /learners with invitation
    email_provider.messages.clear()
    lr2 = client.post(
        f"/api/v1/schools/{sid}/learners",
        json={
            "name": "Invited Learner",
            "email": "invited+car@firstgear.school",
            "phone": "+91 98470 11223",
            "send_invitation": True,
        },
    )
    assert lr2.status_code == 201
    assert lr2.json()["invited"] is True
    assert len(email_provider.messages) == 1

    # 3. Atomic new_learner inside POST /enrollments (success)
    enr_ok = client.post(
        f"/api/v1/schools/{sid}/enrollments",
        json={
            "course_id": cid,
            "new_learner": {
                "name": "Enrolled Learner",
                "phone": "+91 98470 22334",
                "email": "enrolled@college.ac.in",
                "gender": "woman",
                "instructor_preference": "prefer_woman",
            },
            "instructor_preference": "prefer_woman",
        },
    )
    assert enr_ok.status_code == 201

    # 4. Atomic new_learner inside POST /enrollments rolls back if course is invalid
    before_count = db.scalar(
        select(func.count(Learner.member_id)).filter_by(school_id=school_uuid)
    )
    enr_fail = client.post(
        f"/api/v1/schools/{sid}/enrollments",
        json={
            "course_id": str(uuid4()),
            "new_learner": {
                "name": "Orphan Check",
                "phone": "+91 98470 33445",
            },
        },
    )
    assert enr_fail.status_code == 404
    after_count = db.scalar(
        select(func.count(Learner.member_id)).filter_by(school_id=school_uuid)
    )
    assert after_count == before_count


def test_openapi_routes_include_learner_creation(client):
    schema = client.get("/openapi.json").json()
    paths = schema["paths"]
    assert "post" in paths["/api/v1/schools/{school_id}/learners"]
    assert "post" in paths["/api/v1/schools/{school_id}/enrollments"]
    assert "patch" in paths["/api/v1/schools/{school_id}/learners/{mid}"]
    assert "patch" in paths["/api/v1/schools/{school_id}/instructors/{mid}"]
