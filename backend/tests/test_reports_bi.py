from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.core.security import hasher
from app.db.models import (
    Course,
    DrivingTestAttempt,
    Enquiry,
    Enrollment,
    Invoice,
    Learner,
    LicenceJourney,
    Membership,
    Payment,
    Role,
    School,
    ScheduledLesson,
    User,
    Vehicle,
    VehicleExpense,
)


def _login(client, email: str, password: str = "TestPass123!"):
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text


def _setup_bi_school(db):
    uid = uuid4().hex[:8]
    school = School(name=f"BI School {uid}", slug=f"bi-{uid}", timezone="Asia/Kolkata")
    db.add(school)
    db.flush()

    pw = hasher.hash("TestPass123!")
    owner = User(email=f"owner-{uid}@example.com", password_hash=pw, name="BI Owner", verified=True, active=True)
    student = User(email=f"student-{uid}@example.com", password_hash=pw, name="BI Student", verified=True, active=True)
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
        description="Car course",
        vehicle_category="car",
        base_price_paise=750000,
        practical_lesson_count=20,
        lesson_duration_minutes=45,
        active=True,
    )
    db.add(course)
    db.flush()

    lr = Learner(school_id=school.id, member_id=sm.id, display_name="BI Learner", phone="9876500000", vehicle_interest="car")
    veh = Vehicle(
        school_id=school.id,
        fleet_code=f"BI-V-{uid}",
        registration_number=f"KL07BI{uid[:4].upper()}",
        manufacturer="Maruti",
        model="Swift",
        vehicle_category="car",
        transmission="manual",
        dual_control=True,
    )
    db.add_all([lr, veh])
    db.flush()

    now_dt = datetime.now(UTC)
    enq1 = Enquiry(school_id=school.id, enquiry_code=f"E1-{uid}", name="P1", phone="9800000001", source="referral", status="CONVERTED", created=now_dt - timedelta(days=5))
    enq2 = Enquiry(school_id=school.id, enquiry_code=f"E2-{uid}", name="P2", phone="9800000002", source="walk_in", status="NEW", created=now_dt - timedelta(days=4))
    enr = Enrollment(
        school_id=school.id,
        enrollment_code=f"ENR-{uid}",
        learner_id=sm.id,
        course_id=course.id,
        course_snapshot={"name": course.name},
        status="ACTIVE",
        agreed_price_paise=750000,
        created_by_member_id=om.id,
        created=now_dt - timedelta(days=3),
    )
    inv = Invoice(
        school_id=school.id,
        learner_id=sm.id,
        invoice_number=f"INV-{uid}",
        billing_category="course_enrollment",
        document_status="ISSUED",
        issue_date=now_dt.date() - timedelta(days=3),
        due_date=now_dt.date() - timedelta(days=1),
        subtotal_paise=750000,
        total_paise=750000,
        paid_paise=250000,
        created_by_member_id=om.id,
    )
    db.add_all([enq1, enq2, enr, inv])
    db.flush()

    pmt = Payment(
        school_id=school.id,
        learner_id=sm.id,
        invoice_id=inv.id,
        receipt_number=f"RCP-{uid}",
        amount_paise=250000,
        allocated_paise=250000,
        method="upi",
        source="manual_office",
        received_at=now_dt - timedelta(days=2),
        recorded_by_member_id=om.id,
    )
    exp = VehicleExpense(
        school_id=school.id,
        vehicle_id=veh.id,
        category="fuel",
        amount_paise=50000,
        occurred_at=now_dt.date() - timedelta(days=2),
        recorded_by_member_id=om.id,
    )
    lsn = ScheduledLesson(
        school_id=school.id,
        lesson_code=f"LSN-{uid}",
        learner_id=sm.id,
        enrollment_id=enr.id,
        vehicle_id=veh.id,
        activity_type="practical_driving",
        planned_start_at=now_dt - timedelta(days=1),
        planned_end_at=now_dt - timedelta(days=1) + timedelta(minutes=45),
        status="COMPLETED",
        booking_source="staff",
        created_by_member_id=om.id,
    )
    lj = LicenceJourney(
        school_id=school.id,
        learner_id=sm.id,
        journey_type="new_ll_to_dl",
        stage="DL_TEST_SCHEDULED",
    )
    db.add(lj)
    db.flush()
    # Synthetic test attempt must NOT count toward official pass rate
    synth_test = DrivingTestAttempt(
        school_id=school.id,
        journey_id=lj.id,
        learner_id=sm.id,
        attempt_number=1,
        test_date=now_dt.date(),
        outcome="PASSED",
        source_type="SYNTHETIC",
        synthetic=True,
        recorded_by_member_id=om.id,
    )
    db.add_all([pmt, exp, lsn, synth_test])
    db.commit()
    return school, owner, student


def test_reports_bi_endpoints_and_metric_correctness(client, db):
    school, owner, student = _setup_bi_school(db)

    # Student is denied access to school BI reports
    _login(client, student.email)
    assert client.get(f"/api/v1/schools/{school.id}/reports/overview").status_code == 403

    _login(client, owner.email)
    ov = client.get(f"/api/v1/schools/{school.id}/reports/overview?preset=last_30d")
    assert ov.status_code == 200, ov.text
    ov_data = ov.json()
    kpis = {k["key"]: k for k in ov_data["kpis"]}
    assert kpis["collections"]["value"] == 250000
    assert kpis["enrollments"]["value"] == 1
    assert kpis["completed_lessons"]["value"] == 1
    assert kpis["outstanding_fees"]["value"] == 500000
    assert kpis["conversion_rate"]["value"] == 50.0  # 1 of 2 cohort enquiries

    # Finance report
    fin = client.get(f"/api/v1/schools/{school.id}/reports/finance?preset=last_30d")
    assert fin.status_code == 200
    assert fin.json()["summary"]["collected_paise"] == 250000
    assert fin.json()["summary"]["recorded_expenses_paise"] == 50000
    assert fin.json()["summary"]["revenue_per_completed_lesson_paise"] == 250000

    # Learning report excludes SYNTHETIC test attempts from official pass rate
    lrn = client.get(f"/api/v1/schools/{school.id}/reports/learning?preset=last_30d")
    assert lrn.status_code == 200
    assert lrn.json()["summary"]["official_tests_recorded"] == 0
    assert lrn.json()["summary"]["official_pass_rate_pct"] is None

    # Remaining analytical endpoints succeed
    for ep in ["admissions", "scheduling", "instructors", "fleet", "routing"]:
        r = client.get(f"/api/v1/schools/{school.id}/reports/{ep}?preset=last_30d")
        assert r.status_code == 200, f"{ep} failed: {r.text}"

    # CSV export includes metadata headers
    exp_res = client.get(f"/api/v1/schools/{school.id}/reports/export?report=overview&preset=last_30d")
    assert exp_res.status_code == 200
    assert "# School" in exp_res.text
    assert "# Timezone" in exp_res.text
