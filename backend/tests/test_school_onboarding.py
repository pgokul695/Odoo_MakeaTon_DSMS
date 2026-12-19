from __future__ import annotations

from urllib.parse import urlsplit

from sqlalchemy import func, select

from app.core.config import settings
from app.db.models import (
    Branch,
    Course,
    Instructor,
    Learner,
    Membership,
    School,
    SchoolBillingConfig,
    SchoolExtension,
    User,
    Vehicle,
)
from app.integrations.email import provider


def _extract_token(message: dict) -> str:
    html = message.get("html") or message.get("text") or ""
    for part in html.split():
        if "verify-email#" in part:
            frag = urlsplit(part.strip("\"'<>()")).fragment
            if frag:
                return frag
    raise AssertionError("Verification token not found in email")


def _school_payload(slug: str = "apex-driving", name: str = "Apex Driving School") -> dict:
    return {
        "full_name": "Asha Menon",
        "email": f"owner.{slug}@example.com",
        "country_code": "+91",
        "phone": "9847012345",
        "password": "StrongPassword#2026",
        "password_confirm": "StrongPassword#2026",
        "accept_terms": True,
        "school_name": name,
        "slug": slug,
        "contact_email": f"hello@{slug}.example.com",
        "contact_country_code": "+91",
        "contact_phone": "9847054321",
        "address": "42 MG Road, Ernakulam",
        "city": "Kochi",
        "state": "Kerala",
        "country": "India",
        "timezone": "Asia/Kolkata",
        "registration_reference": "KL-07-DS-2026",
    }


def test_public_school_registration_verification_and_clean_workspace(client, db):
    slug_res = client.get(
        "/api/v1/auth/school-registration/slug-check",
        params={"name": "Apex Driving School"},
    )
    assert slug_res.status_code == 200
    assert slug_res.json()["slug"] == "apex-driving-school"
    assert slug_res.json()["available"] is True

    payload = _school_payload("apex-driving", "Apex Driving School")
    reg_res = client.post("/api/v1/auth/register-school", json=payload)
    assert reg_res.status_code == 202
    assert reg_res.json()["requires_verification"] is True
    assert len(provider.messages) == 1

    # Before verification, login is blocked and school is inactive.
    school = db.scalar(select(School).filter_by(slug="apex-driving"))
    assert school is not None
    assert school.active is False
    login_blocked = client.post(
        "/api/v1/auth/login",
        json={"email": payload["email"], "password": payload["password"]},
    )
    assert login_blocked.status_code == 403

    # Verify email -> activates user and school.
    token = _extract_token(provider.messages[0])
    verify_res = client.post("/api/v1/auth/verify-email", json={"token": token})
    assert verify_res.status_code == 200

    db.refresh(school)
    assert school.active is True

    # Login now succeeds and exposes the new school with owner role.
    login_ok = client.post(
        "/api/v1/auth/login",
        json={"email": payload["email"], "password": payload["password"]},
    )
    assert login_ok.status_code == 200

    me = client.get("/api/v1/auth/me").json()
    assert len(me["schools"]) == 1
    s_info = me["schools"][0]
    assert s_info["id"] == str(school.id)
    assert "owner" in s_info["roles"]

    # Clean workspace: primary branch exists, zero seeded entities, extensions disabled.
    sid = school.id
    assert db.scalar(select(func.count(Branch.id)).filter_by(school_id=sid)) == 1
    assert db.scalar(select(func.count(Learner.id)).filter_by(school_id=sid)) == 0
    assert db.scalar(select(func.count(Instructor.id)).filter_by(school_id=sid)) == 0
    assert db.scalar(select(func.count(Vehicle.id)).filter_by(school_id=sid)) == 0
    assert db.scalar(select(func.count(Course.id)).filter_by(school_id=sid)) == 0
    assert (
        db.scalar(
            select(func.count(SchoolExtension.id)).filter_by(
                school_id=sid, enabled=True
            )
        )
        == 0
    )

    # Online payments disabled by default for new schools.
    billing_cfg = db.scalar(select(SchoolBillingConfig).filter_by(school_id=sid))
    assert billing_cfg is not None
    assert billing_cfg.online_payments_enabled is False

    # Setup checklist reflects profile complete and updates as records are added.
    checklist = client.get(f"/api/v1/schools/{sid}/onboarding")
    assert checklist.status_code == 200
    c_data = checklist.json()
    steps = {s["key"]: s for s in c_data["steps"]}
    assert steps["school_profile"]["completed"] is True
    assert steps["first_course"]["completed"] is False
    assert c_data["dismissed"] is False

    # Dismiss and reopen checklist.
    assert (
        client.patch(
            f"/api/v1/schools/{sid}/onboarding", json={"dismissed": True}
        ).json()["dismissed"]
        is True
    )
    assert (
        client.patch(
            f"/api/v1/schools/{sid}/onboarding", json={"dismissed": False}
        ).json()["dismissed"]
        is False
    )

    # Update operating hours via school profile endpoint.
    prof_res = client.patch(
        f"/api/v1/schools/{sid}/profile",
        json={"operating_start_time": "07:00", "operating_end_time": "19:30"},
    )
    assert prof_res.status_code == 200
    assert prof_res.json()["operating_hours_configured"] is True

    # Create course -> checklist step updates.
    course_res = client.post(
        f"/api/v1/schools/{sid}/courses",
        json={
            "code": "LMV-STD",
            "name": "Standard LMV Car Course",
            "description": "15-lesson practical driving course",
            "vehicle_category": "car",
            "practical_lesson_count": 15,
            "lesson_duration_minutes": 45,
            "base_price_paise": 650000,
        },
    )
    assert course_res.status_code == 201
    steps_after = {
        s["key"]: s
        for s in client.get(f"/api/v1/schools/{sid}/onboarding").json()["steps"]
    }
    assert steps_after["operating_hours"]["completed"] is True
    assert steps_after["first_course"]["completed"] is True

    # Cross-tenant isolation: cannot access firstgear school.
    firstgear = db.scalar(select(School).filter_by(slug="firstgear"))
    assert client.get(f"/api/v1/schools/{firstgear.id}/onboarding").status_code == 403


def test_duplicate_prevention_authenticated_multi_school_and_flag(client, db):
    # Register first school & verify
    p1 = _school_payload("coastal-drive", "Coastal Drive")
    assert client.post("/api/v1/auth/register-school", json=p1).status_code == 202
    token = _extract_token(provider.messages[0])
    assert client.post("/api/v1/auth/verify-email", json={"token": token}).status_code == 200

    # Duplicate slug rejected (409)
    p_dup_slug = _school_payload("coastal-drive", "Another Name")
    p_dup_slug["email"] = "other.owner@example.com"
    assert client.post("/api/v1/auth/register-school", json=p_dup_slug).status_code == 409

    # Duplicate email on public register-school does not create duplicate User
    user_count_before = db.scalar(select(func.count(User.id)).filter_by(email=p1["email"]))
    p_dup_email = _school_payload("coastal-drive-2", "Coastal Drive 2")
    p_dup_email["email"] = p1["email"]
    assert client.post("/api/v1/auth/register-school", json=p_dup_email).status_code == 202
    assert db.scalar(select(func.count(User.id)).filter_by(email=p1["email"])) == user_count_before
    assert db.scalar(select(School).filter_by(slug="coastal-drive-2")) is None

    # Existing authenticated user can create a second school via POST /api/v1/schools
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": p1["email"], "password": p1["password"]},
        ).status_code
        == 200
    )
    auth_create = client.post(
        "/api/v1/schools",
        json={
            "school_name": "Metro Driving Academy",
            "slug": "metro-driving",
            "contact_email": "hello@metro.example.com",
            "contact_country_code": "+91",
            "contact_phone": "9847011111",
            "address": "100 Main St",
            "city": "Thrissur",
            "state": "Kerala",
            "country": "India",
            "timezone": "Asia/Kolkata",
        },
    )
    assert auth_create.status_code == 201
    me = client.get("/api/v1/auth/me").json()
    assert len(me["schools"]) == 2
    assert db.scalar(select(func.count(User.id)).filter_by(email=p1["email"])) == 1

    # Disabling public registration blocks new schools while preserving existing login.
    orig = settings.allow_public_school_registration
    settings.allow_public_school_registration = False
    try:
        blocked = client.post(
            "/api/v1/auth/register-school",
            json=_school_payload("blocked-school", "Blocked School"),
        )
        assert blocked.status_code == 403
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"email": p1["email"], "password": p1["password"]},
            ).status_code
            == 200
        )
    finally:
        settings.allow_public_school_registration = orig


def test_new_school_razorpay_gated_and_manual_payment_allowed(client, db):
    p = _school_payload("razor-gated", "Razor Gated School")
    assert client.post("/api/v1/auth/register-school", json=p).status_code == 202
    assert (
        client.post(
            "/api/v1/auth/verify-email",
            json={"token": _extract_token(provider.messages[0])},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": p["email"], "password": p["password"]},
        ).status_code
        == 200
    )
    sid = client.get("/api/v1/auth/me").json()["schools"][0]["id"]
    bcfg = client.get(f"/api/v1/schools/{sid}/billing-config").json()
    assert bcfg["online_payments_enabled"] is False

    # Create course, learner, enrollment -> invoice -> Razorpay order is blocked (409)
    course = client.post(
        f"/api/v1/schools/{sid}/courses",
        json={
            "code": "CAR1",
            "name": "Car Basic",
            "description": "10-lesson basic car course",
            "vehicle_category": "car",
            "practical_lesson_count": 10,
            "lesson_duration_minutes": 45,
            "base_price_paise": 500000,
        },
    ).json()
    learner = client.post(
        f"/api/v1/schools/{sid}/learners",
        json={"name": "Test Learner", "phone": "+919847099887"},
    ).json()
    enr_res = client.post(
        f"/api/v1/schools/{sid}/enrollments",
        json={
            "learner_id": learner["id"],
            "course_id": course["id"],
        },
    )
    assert enr_res.status_code == 201
    enr = enr_res.json()
    inv_res = client.post(
        f"/api/v1/schools/{sid}/invoices/from-enrollment/{enr['id']}",
        json={},
    )
    assert inv_res.status_code == 201
    inv_id = inv_res.json()["id"]
    rzp = client.post(
        f"/api/v1/schools/{sid}/invoices/{inv_id}/razorpay-order",
        json={},
    )
    assert rzp.status_code == 409

    # Manual payment recording remains available.
    manual = client.post(
        f"/api/v1/schools/{sid}/payments/manual",
        json={"invoice_id": inv_id, "amount_paise": 500000, "method": "cash"},
    )
    assert manual.status_code == 201


def test_last_owner_protection(client, db):
    firstgear = db.scalar(select(School).filter_by(slug="firstgear"))
    owner_user = db.scalar(select(User).filter_by(email="firstgear.owner@example.com"))
    owner_member = db.scalar(
        select(Membership).filter_by(school_id=firstgear.id, user_id=owner_user.id)
    )
    admin_login = client.post(
        "/api/v1/auth/login",
        json={"email": "firstgear.admin@example.com", "password": "Gear-demo-2026!"},
    )
    assert admin_login.status_code == 200

    # Admin cannot remove or deactivate the last active owner.
    res = client.patch(
        f"/api/v1/schools/{firstgear.id}/members/{owner_member.id}",
        json={"active": False},
    )
    assert res.status_code in (403, 409)
