from datetime import date

from app.core.security import hasher
from app.db.models import (
    DocumentExtraction,
    DocumentProcessingJob,
    Learner,
    LearnerDocument,
    LicenceJourney,
    Membership,
    Role,
    School,
    User,
)
from tests.test_foundation import login


def _csrf_headers() -> dict[str, str]:
    return {"Origin": "http://localhost:3000", "X-CSRF": "1"}


def _login(client, email: str, password: str = "TestPass123!") -> None:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
        headers=_csrf_headers(),
    )
    assert resp.status_code == 200, resp.text


def _setup_school_user(db, *, email: str, role: str, school: School):
    u = User(
        name=email.split("@")[0],
        email=email,
        password_hash=hasher.hash("TestPass123!"),
        verified=True,
        active=True,
    )
    db.add(u)
    db.flush()
    m = Membership(school_id=school.id, user_id=u.id, active=True)
    db.add(m)
    db.flush()
    db.add(Role(school_id=school.id, member_id=m.id, role=role))
    return u, m


def test_phase9_analytics_capacity_export_and_health(client, db):
    school = School(name="Phase9 School", slug="phase9-school", timezone="Asia/Kolkata")
    other_school = School(name="Other School", slug="phase9-other", timezone="Asia/Kolkata")
    db.add_all([school, other_school])
    db.flush()

    _setup_school_user(db, email="p9.owner@example.com", role="owner", school=school)
    _setup_school_user(db, email="p9.student@example.com", role="student", school=school)
    _setup_school_user(db, email="p9.other@example.com", role="owner", school=other_school)
    db.commit()

    # Health check returns db status without secrets
    hr = client.get("/health")
    assert hr.status_code == 200
    assert hr.json()["status"] == "ok"
    assert hr.json()["database"] == "ok"
    assert "database_url" not in hr.text.lower()

    # Owner login
    _login(client, "p9.owner@example.com")

    # System status allowed for owner
    sr = client.get(f"/api/v1/schools/{school.id}/system/status")
    assert sr.status_code == 200
    assert sr.json()["database"] == "ok"
    assert "razorpay_mode" in sr.json()

    # Create an enquiry in Phase9 School
    enq = client.post(
        f"/api/v1/schools/{school.id}/enquiries",
        json={"name": "P9 Prospect", "phone": "+919900001122", "source": "walk_in"},
        headers=_csrf_headers(),
    )
    assert enq.status_code == 201

    # Analytics overview
    ov = client.get(f"/api/v1/schools/{school.id}/analytics/overview?period=month")
    assert ov.status_code == 200
    data = ov.json()
    assert data["customer_acquisition"]["total_enquiries"] >= 1
    assert data["finance"]["accounting_basis"] == "accrual_invoiced_vs_cash_collected"

    # Capacity planning
    cap = client.get(f"/api/v1/schools/{school.id}/analytics/capacity-planning")
    assert cap.status_code == 200
    assert "likely_bottleneck" in cap.json()

    # Optimization comparison
    opt = client.get(f"/api/v1/schools/{school.id}/analytics/optimization-comparison")
    assert opt.status_code == 200
    assert opt.json()["distance_basis"] == "estimated_routing_matrix"
    assert len(opt.json()["solvers"]) >= 2

    # CSV export scoped to Phase9 School
    csv_resp = client.get(
        f"/api/v1/schools/{school.id}/analytics/export.csv?scope=enquiries&period=month"
    )
    assert csv_resp.status_code == 200
    assert "P9 Prospect" in csv_resp.text

    # Student denied analytics & system status
    _login(client, "p9.student@example.com")
    assert client.get(f"/api/v1/schools/{school.id}/analytics/overview").status_code == 403
    assert client.get(f"/api/v1/schools/{school.id}/system/status").status_code == 403

    # Cross-school isolation on CSV export & analytics
    _login(client, "p9.other@example.com")
    assert client.get(f"/api/v1/schools/{school.id}/analytics/overview").status_code == 403
    other_csv = client.get(
        f"/api/v1/schools/{other_school.id}/analytics/export.csv?scope=enquiries&period=month"
    )
    assert other_csv.status_code == 200
    assert "P9 Prospect" not in other_csv.text


def test_phase9_document_review_syncs_licence_journey(client, db):
    school = School(name="DocSync School", slug="phase9-docsync", timezone="Asia/Kolkata")
    db.add(school)
    db.flush()

    owner_u, _ = _setup_school_user(
        db, email="p9.docowner@example.com", role="owner", school=school
    )
    _, stud_m = _setup_school_user(
        db, email="p9.docstud@example.com", role="student", school=school
    )
    db.add(Learner(school_id=school.id, member_id=stud_m.id, display_name="Doc Student"))
    lj = LicenceJourney(school_id=school.id, learner_id=stud_m.id, stage="LL_APPLIED")
    db.add(lj)
    doc = LearnerDocument(
        school_id=school.id,
        learner_id=stud_m.id,
        uploaded_by_user_id=owner_u.id,
        category="learner_licence",
        original_filename="ll.pdf",
        mime_type="application/pdf",
        size_bytes=100,
        storage_key="test/ll.pdf",
    )
    db.add(doc)
    db.flush()
    job = DocumentProcessingJob(
        school_id=school.id,
        document_id=doc.id,
        status="COMPLETED",
    )
    db.add(job)
    db.flush()
    ext = DocumentExtraction(
        school_id=school.id,
        document_id=doc.id,
        job_id=job.id,
        document_type="learner_licence",
        source_type="pdf_text",
        extracted_fields=[
            {"field_name": "licence_number", "value": "KA01-LL-2026-0099", "confidence": 0.95},
            {"field_name": "issue_date", "value": "2026-11-01", "confidence": 0.95},
        ],
    )
    db.add(ext)
    db.commit()

    _login(client, "p9.docowner@example.com")

    rev = client.post(
        f"/api/v1/schools/{school.id}/documents/{doc.id}/extraction/review",
        json={
            "overall_status": "APPROVED",
            "approved_fields": {
                "licence_number": "KA01-LL-2026-0099",
                "issue_date": "2026-11-01",
            },
            "rejected_fields": [],
            "apply_to_learner": True,
        },
        headers=_csrf_headers(),
    )
    assert rev.status_code == 200

    db.refresh(lj)
    assert lj.ll_number == "KA01-LL-2026-0099"
    assert lj.ll_issue_date == date(2026, 11, 1)
    assert lj.dl_earliest_eligible_date == date(2026, 12, 1)
    assert lj.stage == "LL_ISSUED"
