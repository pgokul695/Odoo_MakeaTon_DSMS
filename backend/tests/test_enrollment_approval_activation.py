from sqlalchemy import func, select

from app.db.models import Audit, EmailDelivery, Enrollment, EnrollmentEntitlement, Invoice
from tests.test_agreement_acknowledgement import _create_enrollment
from tests.test_foundation import login


def test_manual_approval_rejection_and_request_info(client, db):
    s1 = login(client, "owner", "firstgear")
    enr = _create_enrollment(client, s1["id"], "Dev")
    assert enr["status"] == "DRAFT"

    version = client.get(
        f"/api/v1/schools/{s1['id']}/enrollments/agreement-template"
    ).json()["agreement_version"]

    # Acknowledge -> PENDING_APPROVAL under default manual policy
    r_ack = client.post(
        f"/api/v1/schools/{s1['id']}/enrollments/{enr['id']}/agreement",
        json={
            "signature_name": "Dev Firstgear",
            "agreement_version": version,
            "accepted_terms": True,
            "acknowledgement_method": "in_person_recorded",
            "signer_relationship": "self",
        },
    )
    assert r_ack.status_code == 201
    assert r_ack.json()["status"] == "PENDING_APPROVAL"

    # Non-approver (learner) cannot approve
    login(client, "arya", "firstgear")
    r_unauth = client.post(
        f"/api/v1/schools/{s1['id']}/enrollments/{enr['id']}/approve",
        json={},
    )
    assert r_unauth.status_code in (403, 404)

    # Admin can approve -> ACTIVE (when no upfront payment required), generates invoice + entitlements once
    s1 = login(client, "admin", "firstgear")
    r_app = client.post(
        f"/api/v1/schools/{s1['id']}/enrollments/{enr['id']}/approve",
        json={"note": "Verified by admin"},
    )
    assert r_app.status_code == 200, r_app.text
    assert r_app.json()["status"] == "ACTIVE"
    assert r_app.json()["activated"] is True

    ent_count = db.scalar(
        select(func.count(EnrollmentEntitlement.id)).filter_by(enrollment_id=enr["id"])
    )
    assert ent_count >= 1
    inv_count = db.scalar(
        select(func.count(Invoice.id)).filter_by(enrollment_id=enr["id"])
    )
    assert inv_count == 1

    # Re-approving is blocked (409) and never duplicates entitlements or invoices
    r_reapp = client.post(
        f"/api/v1/schools/{s1['id']}/enrollments/{enr['id']}/approve",
        json={},
    )
    assert r_reapp.status_code == 409
    assert (
        db.scalar(select(func.count(Invoice.id)).filter_by(enrollment_id=enr["id"]))
        == 1
    )

    # Request info & reject flows on another enrollment
    s1 = login(client, "owner", "firstgear")
    enr2 = _create_enrollment(client, s1["id"], "Dev", course_index=1)
    client.post(
        f"/api/v1/schools/{s1['id']}/enrollments/{enr2['id']}/agreement",
        json={
            "signature_name": "Dev Firstgear",
            "agreement_version": version,
            "accepted_terms": True,
            "acknowledgement_method": "in_person_recorded",
            "signer_relationship": "self",
        },
    )
    r_info = client.post(
        f"/api/v1/schools/{s1['id']}/enrollments/{enr2['id']}/request-info",
        json={"reason": "Upload clearer learner licence copy"},
    )
    assert r_info.status_code == 200
    assert r_info.json()["status"] == "PENDING_DOCUMENTS"

    # Reject requires reason and transitions to REJECTED
    enr3 = _create_enrollment(client, s1["id"], "Dev", course_index=2)
    client.post(
        f"/api/v1/schools/{s1['id']}/enrollments/{enr3['id']}/agreement",
        json={
            "signature_name": "Dev Firstgear",
            "agreement_version": version,
            "accepted_terms": True,
            "acknowledgement_method": "in_person_recorded",
            "signer_relationship": "self",
        },
    )
    r_rej = client.post(
        f"/api/v1/schools/{s1['id']}/enrollments/{enr3['id']}/reject",
        json={"reason": "Age eligibility not met"},
    )
    assert r_rej.status_code == 200
    assert r_rej.json()["status"] == "REJECTED"


def test_combined_ack_and_approve_and_payment_policy_activation(client, db):
    s1 = login(client, "owner", "firstgear")
    # Configure minimum initial payment of Rs 2000 (200000 paise)
    r_cfg = client.put(
        f"/api/v1/schools/{s1['id']}/billing-config",
        json={
            "enrollment_approval_policy": "manual",
            "require_full_payment_before_training": False,
            "min_activation_payment_paise": 200000,
        },
    )
    assert r_cfg.status_code == 200

    enr = _create_enrollment(client, s1["id"], "Dev")
    version = client.get(
        f"/api/v1/schools/{s1['id']}/enrollments/agreement-template"
    ).json()["agreement_version"]

    # Combined acknowledgement + approval -> APPROVED (waiting for ₹2,000 payment)
    r_comb = client.post(
        f"/api/v1/schools/{s1['id']}/enrollments/{enr['id']}/agreement",
        json={
            "signature_name": "Dev Firstgear",
            "agreement_version": version,
            "accepted_terms": True,
            "acknowledgement_method": "in_person_recorded",
            "signer_relationship": "self",
            "approve_enrollment": True,
        },
    )
    assert r_comb.status_code == 201, r_comb.text
    assert r_comb.json()["status"] == "APPROVED"
    assert r_comb.json()["activated"] is False

    # Distinct audit events recorded
    assert (
        db.scalar(
            select(Audit).filter_by(
                event="enrollment.agreement_accepted", target_id=enr["id"]
            )
        )
        is not None
    )
    assert (
        db.scalar(
            select(Audit).filter_by(event="enrollment.approved", target_id=enr["id"])
        )
        is not None
    )

    detail = client.get(f"/api/v1/schools/{s1['id']}/enrollments/{enr['id']}").json()
    inv_id = detail["activation_status"]["invoice"]["id"]
    pay_amount = min(200000, detail["activation_status"]["invoice"]["outstanding_paise"])
    assert detail["activation_status"]["ready_for_activation"] is False

    # Partial payment satisfies policy and activates enrollment + entitlements!
    r_pay = client.post(
        f"/api/v1/schools/{s1['id']}/payments/manual",
        json={
            "invoice_id": inv_id,
            "amount_paise": pay_amount,
            "method": "cash",
            "notes": "Initial deposit",
        },
    )
    assert r_pay.status_code == 201, r_pay.text

    after = client.get(f"/api/v1/schools/{s1['id']}/enrollments/{enr['id']}").json()
    assert after["status"] == "ACTIVE"
    ents = client.get(
        f"/api/v1/schools/{s1['id']}/enrollments/{enr['id']}/entitlements"
    ).json()["items"]
    assert len(ents) >= 1


def test_auto_approval_policy_and_public_interest_e2e(client, db):
    s1 = login(client, "owner", "firstgear")
    client.put(
        f"/api/v1/schools/{s1['id']}/billing-config",
        json={
            "enrollment_approval_policy": "auto",
            "require_full_payment_before_training": False,
            "min_activation_payment_paise": 0,
        },
    )
    # Public interest -> enquiry -> conversion -> auto-approved ACTIVE
    r_pub = client.post(
        "/api/v1/public/interest/firstgear/general-admissions/submit",
        headers={"origin": "http://localhost:3000"},
        json={
            "answers": {
                "full_name": "E2E Public Learner",
                "phone": "+91 98951 66778",
                "email": "e2e.pub@example.com",
            },
            "consent_accepted": True,
            "idempotency_key": "e2e-pub-auto-1",
        },
    )
    assert r_pub.status_code == 201, r_pub.text
    enqs = client.get(
        f"/api/v1/schools/{s1['id']}/enquiries?q=E2E+Public+Learner"
    ).json()["items"]
    assert len(enqs) >= 1
    enq_id = enqs[0]["id"]

    enr = _create_enrollment(client, s1["id"], "Dev")
    # Convert via enquiry_id on a fresh learner or use Dev + enquiry
    courses = client.get(f"/api/v1/schools/{s1['id']}/courses").json()["items"]
    two_wh = next((c for c in courses if c["vehicle_category"] == "two_wheeler"), courses[0])
    learners = client.get(f"/api/v1/schools/{s1['id']}/learners").json()
    arya = next(l for l in learners if "Arya" in l["name"])
    r_conv = client.post(
        f"/api/v1/schools/{s1['id']}/enrollments",
        json={"learner_id": arya["id"], "course_id": two_wh["id"], "enquiry_id": enq_id},
    )
    assert r_conv.status_code == 201, r_conv.text
    conv_id = r_conv.json()["id"]

    version = client.get(
        f"/api/v1/schools/{s1['id']}/enrollments/agreement-template"
    ).json()["agreement_version"]
    r_ack = client.post(
        f"/api/v1/schools/{s1['id']}/enrollments/{conv_id}/agreement",
        json={
            "signature_name": "Arya Firstgear",
            "agreement_version": version,
            "accepted_terms": True,
            "acknowledgement_method": "in_person_recorded",
            "signer_relationship": "self",
        },
    )
    assert r_ack.status_code == 201, r_ack.text
    assert r_ack.json()["status"] == "ACTIVE"
    assert r_ack.json()["activated"] is True

    # Confirmation email logged
    conf_email = db.scalar(
        select(EmailDelivery).filter_by(
            target_id=conv_id, event_type="enrollment.confirmed"
        )
    )
    assert conf_email is not None
