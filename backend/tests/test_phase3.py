import base64
from datetime import timedelta
from sqlalchemy import select

from app.core.security import now
from app.db.models import School
from tests.test_foundation import login

MINIMAL_PDF_B64 = base64.b64encode(b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF").decode()


def test_user_management_paged_and_profiles(client, db):
    c = client
    s1 = login(c, "owner", "firstgear")

    paged = c.get(f"/api/v1/schools/{s1['id']}/members/paged?role=student&page=1&page_size=10")
    assert paged.status_code == 200
    body = paged.json()
    assert body["total"] >= 2
    arya_member = next(m for m in body["items"] if "arya" in m["email"])

    detail = c.get(f"/api/v1/schools/{s1['id']}/members/{arya_member['id']}")
    assert detail.status_code == 200
    assert "password_hash" not in detail.text

    # Update learner profile and instructor profile
    insts = c.get(f"/api/v1/schools/{s1['id']}/instructors").json()
    isha = next(i for i in insts if "isha" in i["email"])
    assert (
        c.patch(
            f"/api/v1/schools/{s1['id']}/instructors/{isha['id']}",
            json={
                "vehicle_categories": ["two_wheeler", "lmv"],
                "working_days": ["mon", "tue", "wed"],
                "preferred_shifts": ["morning"],
            },
        ).status_code
        == 200
    )

    assert (
        c.patch(
            f"/api/v1/schools/{s1['id']}/learners/{arya_member['id']}",
            json={"vehicle_interest": "car", "pickup_required": True, "instructor_id": isha["id"]},
        ).status_code
        == 200
    )
    prof = c.get(f"/api/v1/schools/{s1['id']}/learners/{arya_member['id']}").json()
    assert prof["pickup_required"] is True
    assert prof["instructor_id"] == isha["id"]


def test_crm_duplicates_followups_trials_referrals_and_conversion(client, db):
    c = client
    s1 = login(c, "owner", "firstgear")
    hilltop = db.scalar(select(School).filter_by(slug="hilltop"))

    # Create referral code
    ref_res = c.post(
        f"/api/v1/schools/{s1['id']}/referrals",
        json={"label": "Spring Referral", "mode": "custom", "word": "spring", "number": "26", "source_type": "office"},
    )
    assert ref_res.status_code == 201
    spring_code = ref_res.json()["code"]

    # Create enquiry with referral code
    enq_res = c.post(
        f"/api/v1/schools/{s1['id']}/enquiries",
        json={
            "name": "Meera Nair",
            "phone": "+91 98950 11223",
            "source": "phone",
            "referral_code": spring_code,
        },
    )
    assert enq_res.status_code == 201
    enq_id = enq_res.json()["id"]

    # Duplicate detection finds Meera by normalized phone in same school, not in Hilltop
    dupes = c.get(
        f"/api/v1/schools/{s1['id']}/enquiries/duplicates?phone=9895011223"
    ).json()
    assert any(e["id"] == enq_id for e in dupes["enquiries"])
    assert c.get(f"/api/v1/schools/{hilltop.id}/enquiries/duplicates?phone=9895011223").status_code == 403

    # Invalid status transition rejected
    bad_trans = c.patch(
        f"/api/v1/schools/{s1['id']}/enquiries/{enq_id}",
        json={"status": "CONVERTED"},
    )
    assert bad_trans.status_code == 409

    # Overdue follow-up produces an Action Centre item
    past_due = (now() - timedelta(hours=3)).isoformat()
    fu_res = c.post(
        f"/api/v1/schools/{s1['id']}/enquiries/{enq_id}/follow-ups",
        json={"due_at": past_due, "contact_method": "phone", "notes": "Call back"},
    )
    assert fu_res.status_code == 201
    fu_id = fu_res.json()["id"]

    actions = c.get(f"/api/v1/action-items?school_id={s1['id']}").json()["items"]
    assert any(a["id"] == f"followup:{fu_id}" for a in actions)

    # Complete follow-up removes it from overdue Action Centre
    assert (
        c.patch(
            f"/api/v1/schools/{s1['id']}/follow-ups/{fu_id}",
            json={"completed": True, "outcome": "Spoke with prospect"},
        ).status_code
        == 200
    )
    actions_after = c.get(f"/api/v1/action-items?school_id={s1['id']}").json()["items"]
    assert not any(a["id"] == f"followup:{fu_id}" for a in actions_after)

    # Trial request
    tr_res = c.post(
        f"/api/v1/schools/{s1['id']}/enquiries/{enq_id}/trial-requests",
        json={"lesson_type": "Car trial"},
    )
    assert tr_res.status_code == 201
    assert tr_res.json()["status"] == "AWAITING_SCHEDULING"

    # Course snapshot & transactional enquiry conversion
    courses = c.get(f"/api/v1/schools/{s1['id']}/courses").json()["items"]
    car = next(x for x in courses if x["code"] == "CAR-LEARNER")
    learners = c.get(f"/api/v1/schools/{s1['id']}/learners").json()
    dev = next(l for l in learners if "Dev" in l["name"])

    conv = c.post(
        f"/api/v1/schools/{s1['id']}/enrollments",
        json={"learner_id": dev["id"], "course_id": car["id"], "enquiry_id": enq_id},
    )
    assert conv.status_code == 201
    enr_id = conv.json()["id"]

    # Duplicate conversion of same enquiry is blocked
    dup_conv = c.post(
        f"/api/v1/schools/{s1['id']}/enrollments",
        json={"learner_id": dev["id"], "course_id": car["id"], "enquiry_id": enq_id},
    )
    assert dup_conv.status_code == 409

    # Updating course price does NOT alter existing enrollment's agreed_price_paise
    orig_price = car["base_price_paise"]
    assert (
        c.patch(
            f"/api/v1/schools/{s1['id']}/courses/{car['id']}",
            json={"base_price_paise": orig_price + 100000},
        ).status_code
        == 200
    )
    enr_detail = c.get(f"/api/v1/schools/{s1['id']}/enrollments/{enr_id}").json()
    assert enr_detail["agreed_price_paise"] == orig_price

    # Cannot activate enrollment without agreement acknowledgement
    assert (
        c.patch(
            f"/api/v1/schools/{s1['id']}/enrollments/{enr_id}",
            json={"status": "ACTIVE"},
        ).status_code
        == 409
    )

    # Acknowledge agreement then activate
    assert (
        c.post(
            f"/api/v1/schools/{s1['id']}/enrollments/{enr_id}/agreement",
            json={"signature_name": "Dev Firstgear", "accepted_terms": True},
        ).status_code
        == 201
    )
    assert (
        c.patch(
            f"/api/v1/schools/{s1['id']}/enrollments/{enr_id}",
            json={"status": "ACTIVE"},
        ).status_code
        == 200
    )

    # Referral stats reflect conversion
    stats = c.get(f"/api/v1/schools/{s1['id']}/referrals/stats").json()
    assert stats["converted_enquiries"] >= 1
    assert stats["conversion_rate"] > 0

    # Global search finds the enquiry & enrollment
    sr = c.get(f"/api/v1/search?school_id={s1['id']}&q=Meera").json()["results"]
    assert any(r["entity_type"] == "enquiry" for r in sr)


def test_documents_upload_review_and_guardian_permissions(client, db):
    c = client
    s1 = login(c, "owner", "firstgear")
    learners = c.get(f"/api/v1/schools/{s1['id']}/learners").json()
    arya = next(l for l in learners if "Arya" in l["name"])

    # Reject mismatched magic bytes
    bad_magic = c.post(
        f"/api/v1/schools/{s1['id']}/documents",
        json={
            "learner_id": arya["id"],
            "category": "identity_proof",
            "filename": "fake.pdf",
            "mime_type": "application/pdf",
            "content_base64": base64.b64encode(b"NOT_A_PDF").decode(),
        },
    )
    assert bad_magic.status_code == 400

    # Valid PDF upload
    up = c.post(
        f"/api/v1/schools/{s1['id']}/documents",
        json={
            "learner_id": arya["id"],
            "category": "identity_proof",
            "filename": "id.pdf",
            "mime_type": "application/pdf",
            "content_base64": MINIMAL_PDF_B64,
        },
    )
    assert up.status_code == 201
    doc_id = up.json()["id"]

    # Parent Maya cannot view documents when can_view_documents=False (default)
    c.post("/api/v1/auth/logout")
    login(c, "maya", "firstgear")
    assert (
        c.get(
            f"/api/v1/schools/{s1['id']}/documents?learner_id={arya['id']}"
        ).status_code
        == 403
    )

    # Owner reviews document and grants Maya document access
    c.post("/api/v1/auth/logout")
    login(c, "owner", "firstgear")
    assert (
        c.post(
            f"/api/v1/schools/{s1['id']}/documents/{doc_id}/review",
            json={"status": "ACCEPTED", "remarks": "Verified internally"},
        ).status_code
        == 200
    )
    members = c.get(f"/api/v1/schools/{s1['id']}/members").json()
    maya = next(m for m in members if "maya" in m["email"])
    assert (
        c.put(
            f"/api/v1/schools/{s1['id']}/learners/{arya['id']}/guardians/{maya['id']}",
            json={"active": True, "relationship_type": "parent", "can_view_documents": True},
        ).status_code
        == 200
    )

    # Now Maya can list and download the document
    c.post("/api/v1/auth/logout")
    login(c, "maya", "firstgear")
    listed = c.get(f"/api/v1/schools/{s1['id']}/documents?learner_id={arya['id']}")
    assert listed.status_code == 200
    assert len(listed.json()["items"]) == 1
    assert (
        c.get(f"/api/v1/schools/{s1['id']}/documents/{doc_id}/download").status_code
        == 200
    )
