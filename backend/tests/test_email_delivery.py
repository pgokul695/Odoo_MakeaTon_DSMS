import pytest
from pydantic import SecretStr
from sqlalchemy import func, select

from app.core.config import Settings
from app.db.models import Audit, EmailDelivery, EnrollmentAgreement
from app.integrations import email as email_mod
from tests.test_agreement_acknowledgement import _create_enrollment
from tests.test_foundation import login


def test_missing_resend_config_rejected():
    with pytest.raises(ValueError, match="Missing Resend configuration"):
        Settings(
            database_url="postgresql+psycopg://gear@localhost:5432/gear",
            jwt_secret_key=SecretStr("a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6"),
            email_provider="resend",
            resend_api_key=SecretStr(""),
            email_from="",
        )


def test_email_failure_sanitized_and_preserves_business_operation(client, db, monkeypatch):
    s1 = login(client, "owner", "firstgear")
    enr = _create_enrollment(client, s1["id"], "Dev")
    version = client.get(
        f"/api/v1/schools/{s1['id']}/enrollments/agreement-template"
    ).json()["agreement_version"]

    calls = 0

    def failing_send(_msg):
        nonlocal calls
        calls += 1
        raise TimeoutError("Timed out using key re_test_secret_987654321")

    monkeypatch.setattr(email_mod.provider, "send", failing_send)

    res = client.post(
        f"/api/v1/schools/{s1['id']}/enrollments/{enr['id']}/agreement",
        json={
            "signature_name": "Dev Firstgear",
            "agreement_version": version,
            "accepted_terms": True,
            "acknowledgement_method": "in_person_recorded",
            "signer_relationship": "self",
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["email_delivery_status"] == "FAILED"
    assert calls == 3  # 1 initial + 2 retries

    # Agreement itself was committed despite email failure
    agr = db.scalar(select(EnrollmentAgreement).filter_by(enrollment_id=enr["id"]))
    assert agr is not None

    # Delivery record sanitized secret and logged failure
    delivery = db.get(EmailDelivery, body["email_delivery_id"])
    assert delivery is not None
    assert delivery.status == "FAILED"
    assert delivery.retry_count == 2
    assert "re_test_secret" not in (delivery.error_message or "")
    assert "[REDACTED]" in (delivery.error_message or "")

    failed_audit = db.scalar(
        select(Audit)
        .filter_by(event="email.failed", target_id=enr["id"])
        .order_by(Audit.created.desc())
    )
    assert failed_audit is not None


def test_enrollment_acknowledgement_confirmation_and_resend(client, db):
    s1 = login(client, "owner", "firstgear")
    enr = _create_enrollment(client, s1["id"], "Dev")
    version = client.get(
        f"/api/v1/schools/{s1['id']}/enrollments/agreement-template"
    ).json()["agreement_version"]

    # Unacknowledged enrollment cannot resend agreement email
    r_unack = client.post(
        f"/api/v1/schools/{s1['id']}/enrollments/{enr['id']}/agreement/resend"
    )
    assert r_unack.status_code == 409

    # Acknowledge -> sends email with workspace link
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
    assert r_ack.json()["email_delivery_status"] == "SUBMITTED"

    # Cooldown prevents immediate duplicate resend -> 429
    r_cd = client.post(
        f"/api/v1/schools/{s1['id']}/enrollments/{enr['id']}/agreement/resend"
    )
    assert r_cd.status_code == 429

    # Clear cooldown timestamp and verify resend works without duplicating agreement
    delivery = db.scalar(
        select(EmailDelivery).filter_by(
            target_id=enr["id"], event_type="enrollment.agreement_acknowledged"
        )
    )
    assert delivery is not None
    delivery.created = delivery.created.replace(year=2020)
    db.commit()

    r_resend = client.post(
        f"/api/v1/schools/{s1['id']}/enrollments/{enr['id']}/agreement/resend"
    )
    assert r_resend.status_code == 200
    assert r_resend.json()["status"] == "SUBMITTED"

    agr_count = db.scalar(
        select(func.count(EnrollmentAgreement.id)).filter_by(enrollment_id=enr["id"])
    )
    assert agr_count == 1

    # Activate enrollment -> sends confirmation email
    r_act = client.patch(
        f"/api/v1/schools/{s1['id']}/enrollments/{enr['id']}",
        json={"status": "ACTIVE"},
    )
    assert r_act.status_code == 200

    deliveries = client.get(
        f"/api/v1/schools/{s1['id']}/enrollments/{enr['id']}/email-deliveries"
    )
    assert deliveries.status_code == 200
    events = {item["event_type"] for item in deliveries.json()["items"]}
    assert "enrollment.agreement_acknowledged" in events
    assert "enrollment.confirmed" in events
