from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.core.security import hasher
from app.db.models import (
    Course,
    Enquiry,
    Enrollment,
    Invoice,
    Learner,
    Membership,
    Notification,
    Payment,
    Role,
    School,
    ScheduledLesson,
    User,
)


def _login(client, email: str, password: str = "TestPass123!"):
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text


def _setup_school_and_owner(db, slug_prefix: str = "scale-test"):
    uid = uuid4().hex[:8]
    school = School(
        name=f"Scale School {uid}",
        slug=f"{slug_prefix}-{uid}",
        timezone="Asia/Kolkata",
    )
    db.add(school)
    db.flush()

    pw = hasher.hash("TestPass123!")
    owner = User(
        email=f"owner-{uid}@example.com",
        password_hash=pw,
        name="Scale Owner",
        verified=True,
        active=True,
    )
    student = User(
        email=f"student-{uid}@example.com",
        password_hash=pw,
        name="Scale Student",
        verified=True,
        active=True,
    )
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

    course = Course(
        school_id=school.id,
        code=f"CAR-{uid}",
        name="Car Course",
        description="Car driving course",
        vehicle_category="car",
        base_price_paise=750000,
        practical_lesson_count=20,
        lesson_duration_minutes=45,
        active=True,
    )
    db.add(course)
    db.flush()

    return school, owner, student, course, om, sm


def test_learners_pagination_search_sort_and_stability(client, db):
    school, owner, _, course, om, _ = _setup_school_and_owner(db)
    now = datetime.now(UTC)
    pw = hasher.hash("TestPass123!")

    # Create 35 learners with identical created timestamps on 10 of them to verify stable tiebreaker
    for i in range(1, 36):
        u = User(
            email=f"alpha-{i:02d}-{uuid4().hex[:4]}@example.com",
            password_hash=pw,
            name=f"Alpha Learner {i:02d}",
            verified=True,
            active=True,
        )
        db.add(u)
        db.flush()
        m = Membership(school_id=school.id, user_id=u.id, active=True)
        db.add(m)
        db.flush()
        db.add(Role(school_id=school.id, member_id=m.id, role="student"))
        lr = Learner(
            school_id=school.id,
            member_id=m.id,
            display_name=f"Alpha Learner {i:02d}",
            phone=f"98000{i:05d}",
            vehicle_interest="car",
            created=now if i <= 10 else now - timedelta(minutes=i),
        )
        db.add(lr)
    db.commit()

    _login(client, owner.email)

    # Page 1 (default page_size=25)
    p1 = client.get(f"/api/v1/schools/{school.id}/learners/paged?sort_by=name&sort_dir=asc")
    assert p1.status_code == 200, p1.text
    d1 = p1.json()
    assert d1["total"] == 35
    assert d1["page"] == 1
    assert d1["page_size"] == 25
    assert d1["total_pages"] == 2
    assert d1["has_next"] is True
    assert d1["has_previous"] is False
    assert len(d1["items"]) == 25
    assert d1["items"][0]["name"] == "Alpha Learner 01"

    # Page 2 (last page)
    p2 = client.get(f"/api/v1/schools/{school.id}/learners/paged?page=2&sort_by=name&sort_dir=asc")
    assert p2.status_code == 200
    d2 = p2.json()
    assert len(d2["items"]) == 10
    assert d2["has_next"] is False
    assert d2["has_previous"] is True
    ids1 = {x["id"] for x in d1["items"]}
    ids2 = {x["id"] for x in d2["items"]}
    assert len(ids1 & ids2) == 0
    assert len(ids1 | ids2) == 35

    # Max page_size > 100 rejected by validation (422)
    p_max = client.get(f"/api/v1/schools/{school.id}/learners/paged?page_size=500")
    assert p_max.status_code == 422

    # Out-of-first-page search finds Learner 33
    s = client.get(f"/api/v1/schools/{school.id}/learners/paged?q=Learner%2033")
    assert s.status_code == 200
    assert s.json()["total"] == 1
    assert s.json()["items"][0]["name"] == "Alpha Learner 33"

    # Empty result
    empty = client.get(f"/api/v1/schools/{school.id}/learners/paged?q=NONEXISTENT_XYZ")
    assert empty.status_code == 200
    assert empty.json()["total"] == 0
    assert empty.json()["items"] == []

    # Descending sort across full dataset puts 35 first
    desc = client.get(f"/api/v1/schools/{school.id}/learners/paged?sort_by=name&sort_dir=desc&page_size=10")
    assert desc.status_code == 200
    assert desc.json()["items"][0]["name"] == "Alpha Learner 35"


def test_paged_endpoints_across_modules(client, db):
    school, owner, _, course, om, sm = _setup_school_and_owner(db)
    lr = Learner(
        school_id=school.id,
        member_id=sm.id,
        display_name="Module Learner",
        phone="9999900000",
        vehicle_interest="car",
    )
    db.add(lr)
    db.flush()

    enq = Enquiry(school_id=school.id, enquiry_code=f"ENQ-{uuid4().hex[:6]}", name="Enq Person", phone="9999900001", status="NEW")
    enr = Enrollment(
        school_id=school.id,
        enrollment_code=f"ENR-{uuid4().hex[:6]}",
        learner_id=sm.id,
        course_id=course.id,
        course_snapshot={"name": course.name},
        status="ACTIVE",
        agreed_price_paise=750000,
        created_by_member_id=om.id,
    )
    inv = Invoice(
        school_id=school.id,
        learner_id=sm.id,
        invoice_number=f"INV-SCALE-{uuid4().hex[:6]}",
        billing_category="course_enrollment",
        document_status="ISSUED",
        issue_date=datetime.now(UTC).date(),
        due_date=datetime.now(UTC).date() + timedelta(days=7),
        subtotal_paise=750000,
        total_paise=750000,
        paid_paise=0,
        created_by_member_id=om.id,
    )
    db.add_all([enq, enr, inv])
    db.flush()

    pmt = Payment(
        school_id=school.id,
        learner_id=sm.id,
        invoice_id=inv.id,
        receipt_number=f"RCPT-SCALE-{uuid4().hex[:6]}",
        amount_paise=250000,
        allocated_paise=250000,
        method="cash",
        source="manual_office",
        received_at=datetime.now(UTC),
        recorded_by_member_id=om.id,
    )
    notif = Notification(
        school_id=school.id,
        user_id=owner.id,
        kind="operational",
        title="Scale Notification",
        body="Test body",
    )
    lesson = ScheduledLesson(
        school_id=school.id,
        lesson_code=f"LSN-{uuid4().hex[:6]}",
        learner_id=sm.id,
        enrollment_id=enr.id,
        activity_type="practical_driving",
        planned_start_at=datetime.now(UTC) + timedelta(days=1),
        planned_end_at=datetime.now(UTC) + timedelta(days=1, minutes=45),
        status="CONFIRMED",
        booking_source="staff",
        created_by_member_id=om.id,
    )
    db.add_all([pmt, notif, lesson])
    db.commit()

    _login(client, owner.email)

    for path in [
        f"/api/v1/schools/{school.id}/enquiries",
        f"/api/v1/schools/{school.id}/enrollments/paged",
        f"/api/v1/schools/{school.id}/courses/paged",
        f"/api/v1/schools/{school.id}/invoices/paged",
        f"/api/v1/schools/{school.id}/payments/paged",
        f"/api/v1/notifications/paged",
        f"/api/v1/schools/{school.id}/lessons/paged",
    ]:
        r = client.get(path)
        assert r.status_code == 200, f"{path} failed: {r.text}"
        body = r.json()
        assert body["total"] >= 1
        assert len(body["items"]) >= 1
        assert "total_pages" in body and "has_next" in body and "has_previous" in body


def test_cross_school_isolation_and_role_restrictions(client, db):
    school_a, owner_a, student_a, _, _, _ = _setup_school_and_owner(db, "iso-a")
    school_b, _, _, _, _, _ = _setup_school_and_owner(db, "iso-b")
    db.commit()

    # Owner A cannot read School B's paged endpoints
    _login(client, owner_a.email)
    for path in [
        f"/api/v1/schools/{school_b.id}/learners/paged",
        f"/api/v1/schools/{school_b.id}/enquiries",
        f"/api/v1/schools/{school_b.id}/invoices/paged",
        f"/api/v1/schools/{school_b.id}/payments/paged",
    ]:
        r = client.get(path)
        assert r.status_code == 403, f"Expected 403 for {path}, got {r.status_code}"

    # Student A cannot read staff-only enquiries
    _login(client, student_a.email)
    r_stud = client.get(f"/api/v1/schools/{school_a.id}/enquiries")
    assert r_stud.status_code == 403, r_stud.text
