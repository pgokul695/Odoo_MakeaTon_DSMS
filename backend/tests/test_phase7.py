import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import select

from app.db.models import (
    Enrollment,
    EnrollmentEntitlement,
    FinancialJournalEntry,
    FinancialJournalLine,
    MaintenanceRecord,
    ScheduledLesson,
    School,
    Vehicle,
    VehicleExpense,
)
from app.integrations.payments import RazorpayGateway, set_payment_gateway_for_test
from tests.test_foundation import login


def _rzp_sig(secret: str, payload: str) -> str:
    return hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def test_phase7_invoices_razorpay_webhooks_and_overpayment(client, db):
    c = client
    s1 = login(c, "owner", "firstgear")
    enr = db.scalar(select(Enrollment).filter_by(school_id=s1["id"], status="ACTIVE"))
    assert enr is not None
    arya_id = str(enr.learner_id)

    # 1. Generate idempotent enrollment invoice with separate govt fee & discount
    inv_res = c.post(
        f"/api/v1/schools/{s1['id']}/invoices/from-enrollment/{enr.id}",
        json={"govt_fee_paise": 50000, "referral_discount_paise": 50000},
    )
    assert inv_res.status_code == 201
    inv = inv_res.json()
    assert inv["govt_fee_paise"] == 50000
    assert inv["total_paise"] == enr.agreed_price_paise  # -50k discount + 50k govt fee

    # Idempotent repeat call returns same invoice without duplicate
    inv_res2 = c.post(
        f"/api/v1/schools/{s1['id']}/invoices/from-enrollment/{enr.id}",
        json={"govt_fee_paise": 50000, "referral_discount_paise": 50000},
    )
    assert inv_res2.json()["id"] == inv["id"]

    # Protected HTML invoice document
    doc = c.get(f"/api/v1/schools/{s1['id']}/invoices/{inv['id']}/document")
    assert doc.status_code == 200
    assert inv["invoice_number"] in doc.text

    # 2. Extra lessons invoice + Razorpay MockTransport checkout & webhook
    extra = c.post(
        f"/api/v1/schools/{s1['id']}/invoices/extra-lessons",
        json={
            "learner_id": arya_id,
            "enrollment_id": str(enr.id),
            "activity_type": "practical_driving",
            "quantity": 2,
        },
    )
    assert extra.status_code == 201
    ex_inv = extra.json()
    assert ex_inv["total_paise"] == 90000  # 2 * 45000 paise

    def rzp_handler(req: httpx.Request) -> httpx.Response:
        if req.method == "POST" and req.url.path == "/v1/orders":
            return httpx.Response(200, json={"id": "order_test_123", "amount": 90000, "currency": "INR"})
        if req.method == "GET" and req.url.path == "/v1/payments/pay_test_123":
            return httpx.Response(
                200,
                json={
                    "id": "pay_test_123",
                    "order_id": "order_test_123",
                    "amount": 90000,
                    "status": "captured",
                    "method": "upi",
                },
            )
        if req.method == "POST" and req.url.path.endswith("/refund"):
            return httpx.Response(200, json={"id": "rfnd_test_123", "status": "processed"})
        return httpx.Response(404)

    gw = RazorpayGateway(
        key_id="rzp_test_pub",
        key_secret="rzp_test_secret_12345",
        webhook_secret="whsec_test_12345",
        mode="test",
        client=httpx.Client(transport=httpx.MockTransport(rzp_handler)),
    )
    set_payment_gateway_for_test(gw)
    try:
        ord_res = c.post(
            f"/api/v1/schools/{s1['id']}/invoices/{ex_inv['id']}/razorpay-order",
            json={},
        )
        assert ord_res.status_code == 201
        ord_data = ord_res.json()
        assert ord_data["key_id"] == "rzp_test_pub"
        assert "rzp_test_secret" not in json.dumps(ord_data)

        sig = _rzp_sig("rzp_test_secret_12345", "order_test_123|pay_test_123")
        ver = c.post(
            f"/api/v1/schools/{s1['id']}/payments/razorpay/verify",
            json={
                "attempt_id": ord_data["attempt_id"],
                "razorpay_order_id": "order_test_123",
                "razorpay_payment_id": "pay_test_123",
                "razorpay_signature": sig,
            },
        )
        assert ver.status_code == 200
        assert ver.json()["allocated_paise"] == 90000

        # Webhook delivery with invalid signature rejected (400)
        wh_body = json.dumps(
            {
                "id": "evt_1",
                "event": "payment.captured",
                "payload": {
                    "payment": {
                        "entity": {
                            "id": "pay_test_123",
                            "order_id": "order_test_123",
                            "amount": 90000,
                            "method": "upi",
                        }
                    }
                },
            }
        ).encode("utf-8")
        bad_wh = c.post(
            "/api/v1/webhooks/razorpay",
            content=wh_body,
            headers={"X-Razorpay-Signature": "invalid"},
        )
        assert bad_wh.status_code == 400

        # Valid webhook deduplicated & does NOT double-grant entitlement
        wh_sig = _rzp_sig("whsec_test_12345", wh_body.decode("utf-8"))
        ok_wh = c.post(
            "/api/v1/webhooks/razorpay",
            content=wh_body,
            headers={"X-Razorpay-Signature": wh_sig, "X-Razorpay-Event-Id": "evt_1"},
        )
        assert ok_wh.status_code == 200
        ent = db.scalar(
            select(EnrollmentEntitlement).filter_by(
                school_id=s1["id"], enrollment_id=enr.id, activity_type="practical_driving"
            )
        )
        assert ent.purchased_count == 22  # 20 initial + 2 granted once

        # Concurrent overpayment on already-paid invoice records unapplied credit cleanly
        over = c.post(
            f"/api/v1/schools/{s1['id']}/payments/manual",
            json={"invoice_id": ex_inv["id"], "amount_paise": 50000, "method": "external_upi"},
        )
        assert over.status_code == 201
        assert over.json()["allocated_paise"] == 0
        assert over.json()["unapplied_paise"] == 50000

        # Partial refund + over-refund guard
        pmt_id = ver.json()["payment_id"]
        rf_ok = c.post(
            f"/api/v1/schools/{s1['id']}/payments/{pmt_id}/refunds",
            json={"amount_paise": 20000, "reason": "Partial adjustment"},
        )
        assert rf_ok.status_code == 201
        rf_over = c.post(
            f"/api/v1/schools/{s1['id']}/payments/{pmt_id}/refunds",
            json={"amount_paise": 80000, "reason": "Too much"},
        )
        assert rf_over.status_code == 409
    finally:
        set_payment_gateway_for_test(None)

    # Verify all posted journal entries balance (debit == credit)
    entries = db.scalars(select(FinancialJournalEntry).filter_by(school_id=s1["id"])).all()
    assert len(entries) >= 3
    for e in entries:
        lines = db.scalars(select(FinancialJournalLine).filter_by(entry_id=e.id)).all()
        assert sum(l.debit_paise for l in lines) == sum(l.credit_paise for l in lines)


def test_phase7_cash_custody_compensation_vehicle_costs_and_isolation(client, db):
    c = client
    s1 = login(c, "owner", "firstgear")
    enr = db.scalar(select(Enrollment).filter_by(school_id=s1["id"], status="ACTIVE"))
    inv = c.post(
        f"/api/v1/schools/{s1['id']}/invoices/from-enrollment/{enr.id}",
        json={},
    ).json()

    learners = c.get(f"/api/v1/schools/{s1['id']}/learners").json()
    dev = next(l for l in learners if "Dev" in l["name"])
    dev_inv = c.post(
        f"/api/v1/schools/{s1['id']}/invoices/extra-lessons",
        json={
            "learner_id": dev["id"],
            "enrollment_id": str(enr.id),
            "quantity": 1,
        },
    )
    # Dev does not own Arya's enrollment -> 409
    assert dev_inv.status_code == 409

    # 1. Instructor cash collection & custody handover
    c.post("/api/v1/auth/logout")
    login(c, "isha", "firstgear")
    cash_res = c.post(
        f"/api/v1/schools/{s1['id']}/payments/manual",
        json={"invoice_id": inv["id"], "amount_paise": 200000, "method": "cash"},
    )
    assert cash_res.status_code == 201
    cash_pid = cash_res.json()["payment_id"]

    cust = c.get(f"/api/v1/schools/{s1['id']}/cash-custody").json()
    assert cust["cash_held_paise"] == 200000

    ho = c.post(
        f"/api/v1/schools/{s1['id']}/cash-handovers",
        json={"payment_ids": [cash_pid], "remarks": "Evening deposit"},
    )
    assert ho.status_code == 201
    ho_id = ho.json()["id"]

    # Instructor cannot reconcile their own handover
    self_rec = c.post(
        f"/api/v1/schools/{s1['id']}/cash-handovers/{ho_id}/reconcile",
        json={"actual_paise": 200000},
    )
    assert self_rec.status_code == 403

    # Office staff reconciles with discrepancy detection
    c.post("/api/v1/auth/logout")
    login(c, "office", "firstgear")
    rec_disc = c.post(
        f"/api/v1/schools/{s1['id']}/cash-handovers/{ho_id}/reconcile",
        json={"actual_paise": 195000, "remarks": "Short by ₹50"},
    )
    assert rec_disc.status_code == 200
    assert rec_disc.json()["status"] == "DISCREPANCY"
    assert rec_disc.json()["difference_paise"] == -5000

    # 2. Instructor compensation & vehicle operating costs
    c.post("/api/v1/auth/logout")
    login(c, "owner", "firstgear")
    rate = c.post(
        f"/api/v1/schools/{s1['id']}/compensation/rates",
        json={"activity_type": "practical_driving", "rate_type": "per_lesson", "rate_paise": 25000},
    )
    assert rate.status_code == 201

    calc = c.post(f"/api/v1/schools/{s1['id']}/compensation/calculate")
    assert calc.status_code == 200

    vc = c.get(f"/api/v1/schools/{s1['id']}/finance/vehicle-costs")
    assert vc.status_code == 200
    assert len(vc.json()["items"]) >= 1

    rep = c.get(f"/api/v1/schools/{s1['id']}/finance/reports?period=month")
    assert rep.status_code == 200
    assert rep.json()["total_collected_paise"] >= 200000

    # 3. Cross-school & student privacy isolation
    c.post("/api/v1/auth/logout")
    s2 = login(c, "owner", "hilltop")
    assert s2["id"] != s1["id"]
    iso = c.get(f"/api/v1/schools/{s1['id']}/invoices/paged")
    assert iso.status_code == 403
