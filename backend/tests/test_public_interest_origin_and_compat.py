from sqlalchemy import select

from app.db.models import Course, Enquiry, InterestForm, School
from tests.test_foundation import login


def test_public_interest_origin_and_csrf_separation(client, db):
    school = db.scalar(select(School).filter_by(slug="firstgear"))
    assert school is not None
    form = db.scalar(
        select(InterestForm).filter_by(
            school_id=school.id, slug="general-admissions"
        )
    )
    if form is None:
        s1 = login(client, "owner", "firstgear")
        r_form = client.post(
            f"/api/v1/schools/{s1['id']}/interest-forms",
            json={
                "slug": "general-admissions",
                "title": "General Admissions",
                "status": "published",
            },
        )
        assert r_form.status_code == 201, r_form.text
        client.post("/api/v1/auth/logout")

    # 1. Anonymous browser-style POST without x-csrf from localhost:3000 -> 201
    r_ok = client.post(
        "/api/v1/public/interest/firstgear/general-admissions/submit",
        headers={"origin": "http://localhost:3000"},
        json={
            "answers": {
                "full_name": "Public Origin Tester",
                "phone": "+91 98951 22334",
                "email": "public.origin@example.com",
            },
            "consent_accepted": True,
            "idempotency_key": "pub-origin-1",
        },
    )
    assert r_ok.status_code == 201, r_ok.text
    enq = db.scalar(
        select(Enquiry).filter_by(
            school_id=school.id, enquiry_code=r_ok.json()["reference_code"]
        )
    )
    assert enq is not None
    assert enq.name == "Public Origin Tester"

    # 2. Untrusted origin on public endpoint -> 403
    r_evil = client.post(
        "/api/v1/public/interest/firstgear/general-admissions/submit",
        headers={"origin": "https://evil.example"},
        json={
            "answers": {"full_name": "Evil", "phone": "+91 98951 22335"},
            "consent_accepted": True,
            "idempotency_key": "pub-origin-evil",
        },
    )
    assert r_evil.status_code == 403
    assert r_evil.json()["detail"] == "Invalid request origin"

    # 3. Protected endpoint still requires x-csrf even from localhost:3000 -> 403
    r_protected = client.post(
        f"/api/v1/schools/{school.id}/enquiries",
        headers={"origin": "http://localhost:3000", "x-csrf": ""},
        json={"name": "No CSRF", "phone": "+91 98951 22336"},
    )
    assert r_protected.status_code == 403
    assert r_protected.json()["detail"] == "Invalid request origin"


def test_public_interest_course_vehicle_compatibility_and_validation(client, db):
    s1 = login(client, "owner", "firstgear")
    form = db.scalar(
        select(InterestForm).filter_by(
            school_id=s1["id"], slug="general-admissions"
        )
    )
    if form is None:
        r_form = client.post(
            f"/api/v1/schools/{s1['id']}/interest-forms",
            json={
                "slug": "general-admissions",
                "title": "General Admissions",
                "status": "published",
            },
        )
        assert r_form.status_code == 201, r_form.text

    car_course = db.scalar(
        select(Course).filter_by(school_id=s1["id"], code="CAR-LEARNER")
    )
    assert car_course is not None

    # Authenticated CRM enquiry rejects incompatible course + vehicle_interest
    r_crm_bad = client.post(
        f"/api/v1/schools/{s1['id']}/enquiries",
        json={
            "name": "Mismatch CRM",
            "phone": "+91 98951 33445",
            "course_id": str(car_course.id),
            "vehicle_interest": "two_wheeler",
        },
    )
    assert r_crm_bad.status_code == 422

    client.post("/api/v1/auth/logout")

    # Public GET returns eligible_vehicle_categories
    r_get = client.get("/api/v1/public/interest/firstgear/general-admissions")
    assert r_get.status_code == 200
    car_entry = next(
        c for c in r_get.json()["courses"] if c["id"] == str(car_course.id)
    )
    assert car_entry["eligible_vehicle_categories"] == ["car"]

    # Public submit rejects incompatible course + vehicle category
    r_bad = client.post(
        "/api/v1/public/interest/firstgear/general-admissions/submit",
        headers={"origin": "http://127.0.0.1:3000"},
        json={
            "answers": {
                "full_name": "Mismatch Public",
                "phone": "+91 98951 33446",
                "interested_course": str(car_course.id),
                "preferred_vehicle_category": "two_wheeler",
            },
            "consent_accepted": True,
            "idempotency_key": "pub-compat-bad",
        },
    )
    assert r_bad.status_code == 422

    # Public submit auto-populates compatible vehicle_interest when omitted
    r_ok = client.post(
        "/api/v1/public/interest/firstgear/general-admissions/submit",
        headers={"origin": "http://127.0.0.1:3000"},
        json={
            "answers": {
                "full_name": "Compat Public",
                "phone": "+91 98951 33447",
                "interested_course": str(car_course.id),
            },
            "consent_accepted": True,
            "idempotency_key": "pub-compat-ok",
        },
    )
    assert r_ok.status_code == 201, r_ok.text
    enq = db.scalar(
        select(Enquiry).filter_by(
            school_id=s1["id"], enquiry_code=r_ok.json()["reference_code"]
        )
    )
    assert enq is not None
    assert enq.vehicle_interest == "car"
