import hashlib
import hmac
from datetime import date, timedelta
from uuid import uuid4

from app.core.security import hasher
from app.db.models import (
    Guardian,
    Instructor,
    Invoice,
    InvoiceLineItem,
    Learner,
    Membership,
    Role,
    School,
    SchoolBillingConfig,
    User,
)
from app.integrations.payments import set_payment_gateway_for_test


class _StubRazorpay:
    provider_name = "razorpay"
    mode = "test"
    secret = "test_secret_123"

    def __init__(self):
        self.orders: dict[str, dict] = {}
        self.payments: dict[str, dict] = {}

    def public_checkout_config(self):
        return {"provider": "razorpay", "mode": "test", "configured": True, "key_id": "rzp_test_stub"}

    def create_order(self, amount_paise: int, currency: str, receipt: str, notes=None):
        oid = f"order_{uuid4().hex[:10]}"
        self.orders[oid] = {"id": oid, "amount": amount_paise, "currency": currency, "receipt": receipt}
        return self.orders[oid]

    def verify_checkout_signature(self, order_id: str, payment_id: str, sig: str) -> bool:
        expected = hmac.new(
            self.secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(expected, sig)

    def fetch_payment(self, payment_id: str):
        return self.payments[payment_id]

    def sign(self, order_id: str, payment_id: str, amount_paise: int, method: str = "upi") -> str:
        self.payments[payment_id] = {
            "id": payment_id,
            "order_id": order_id,
            "amount": amount_paise,
            "status": "captured",
            "method": method,
        }
        return hmac.new(
            self.secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256
        ).hexdigest()


def _make_user(db, email: str, name: str) -> User:
    u = User(
        email=email,
        name=name,
        password_hash=hasher.hash("Password!123"),
        active=True,
        verified=True,
    )
    db.add(u)
    db.flush()
    return u


def test_partial_mixed_payments_handover_and_receipts_demo(client, db):
    stub = _StubRazorpay()
    set_payment_gateway_for_test(stub)
    try:
        owner_u = _make_user(db, "fin-owner@example.com", "Fin Owner")
        inst_u = _make_user(db, "fin-inst@example.com", "Fin Inst")
        lr_u = _make_user(db, "fin-lr@example.com", "Fin Learner")
        parent_u = _make_user(db, "fin-parent@example.com", "Fin Parent")

        s = School(name="Fin Demo School", slug="fin-demo", timezone="Asia/Kolkata")
        db.add(s)
        db.flush()
        db.add(SchoolBillingConfig(school_id=s.id, trading_name=s.name, online_payments_enabled=True))

        m_owner = Membership(school_id=s.id, user_id=owner_u.id, active=True)
        m_inst = Membership(school_id=s.id, user_id=inst_u.id, active=True)
        m_lr = Membership(school_id=s.id, user_id=lr_u.id, active=True)
        m_parent = Membership(school_id=s.id, user_id=parent_u.id, active=True)
        db.add_all([m_owner, m_inst, m_lr, m_parent])
        db.flush()

        for mem, rname in [
            (m_owner, "owner"),
            (m_inst, "instructor"),
            (m_lr, "student"),
            (m_parent, "parent"),
        ]:
            db.add(Role(school_id=s.id, member_id=mem.id, role=rname))

        db.add(Instructor(school_id=s.id, member_id=m_inst.id, display_name="Fin Inst"))
        db.flush()
        db.add(
            Learner(
                school_id=s.id,
                member_id=m_lr.id,
                display_name="Fin Learner",
                instructor_id=m_inst.id,
            )
        )
        db.flush()
        db.add(Guardian(school_id=s.id, parent_id=m_parent.id, learner_id=m_lr.id, active=True))

        inv = Invoice(
            school_id=s.id,
            invoice_number="INV-DEMO-7500",
            learner_id=m_lr.id,
            issue_date=date.today(),
            due_date=date.today() + timedelta(days=7),
            subtotal_paise=750000,
            tax_paise=0,
            total_paise=750000,
            paid_paise=0,
            created_by_member_id=m_owner.id,
        )
        db.add(inv)
        db.flush()
        db.add(
            InvoiceLineItem(
                school_id=s.id,
                invoice_id=inv.id,
                category="course_fee",
                description="Car Learner Package",
                quantity=1,
                unit_amount_paise=750000,
                tax_paise=0,
                total_paise=750000,
            )
        )
        db.commit()

        sid = str(s.id)
        inv_id = str(inv.id)

        # 1. Learner pays ₹2,000 (200,000 paise) via Razorpay
        assert client.post("/api/v1/auth/login", json={"email": lr_u.email, "password": "Password!123"}).status_code == 200
        ord1 = client.post(
            f"/api/v1/schools/{sid}/invoices/{inv_id}/razorpay-order",
            json={"amount_paise": 200000},
        )
        assert ord1.status_code == 201
        sig1 = stub.sign(ord1.json()["order_id"], "pay_demo_1", 200000)
        ver1 = client.post(
            f"/api/v1/schools/{sid}/payments/razorpay/verify",
            json={
                "attempt_id": ord1.json()["attempt_id"],
                "razorpay_order_id": ord1.json()["order_id"],
                "razorpay_payment_id": "pay_demo_1",
                "razorpay_signature": sig1,
            },
        )
        assert ver1.status_code == 200
        pmt1_id = ver1.json()["payment_id"]

        d1 = client.get(f"/api/v1/schools/{sid}/invoices/{inv_id}").json()
        assert d1["invoice"]["outstanding_paise"] == 550000
        assert d1["invoice"]["payment_status"] == "partially_paid"

        # 2. Instructor records ₹1,500 (150,000 paise) received in cash
        assert client.post("/api/v1/auth/login", json={"email": inst_u.email, "password": "Password!123"}).status_code == 200
        # Overpayment rejected
        over = client.post(
            f"/api/v1/schools/{sid}/payments/manual",
            json={"invoice_id": inv_id, "amount_paise": 600000, "method": "cash"},
        )
        assert over.status_code == 422

        cash_res = client.post(
            f"/api/v1/schools/{sid}/payments/manual",
            json={"invoice_id": inv_id, "amount_paise": 150000, "method": "cash"},
        )
        assert cash_res.status_code == 201
        pmt2_id = cash_res.json()["payment_id"]

        d2 = client.get(f"/api/v1/schools/{sid}/invoices/{inv_id}").json()
        assert d2["invoice"]["outstanding_paise"] == 400000

        # 3. Instructor hands over ₹1,500 to school -> outstanding stays ₹4,000, not double-counted
        ho = client.post(
            f"/api/v1/schools/{sid}/cash-handovers",
            json={"payment_ids": [pmt2_id], "remarks": "Evening handover"},
        )
        assert ho.status_code == 201
        ho_id = ho.json()["id"]

        assert client.post("/api/v1/auth/login", json={"email": owner_u.email, "password": "Password!123"}).status_code == 200
        rec = client.post(
            f"/api/v1/schools/{sid}/cash-handovers/{ho_id}/reconcile",
            json={"actual_paise": 150000},
        )
        assert rec.status_code == 200

        d3 = client.get(f"/api/v1/schools/{sid}/invoices/{inv_id}").json()
        assert d3["invoice"]["outstanding_paise"] == 400000

        # 4. Parent pays remaining ₹4,000 (400,000 paise) via Razorpay
        assert client.post("/api/v1/auth/login", json={"email": parent_u.email, "password": "Password!123"}).status_code == 200
        ord2 = client.post(
            f"/api/v1/schools/{sid}/invoices/{inv_id}/razorpay-order",
            json={"amount_paise": 400000},
        )
        assert ord2.status_code == 201
        sig2 = stub.sign(ord2.json()["order_id"], "pay_demo_2", 400000)
        ver2 = client.post(
            f"/api/v1/schools/{sid}/payments/razorpay/verify",
            json={
                "attempt_id": ord2.json()["attempt_id"],
                "razorpay_order_id": ord2.json()["order_id"],
                "razorpay_payment_id": "pay_demo_2",
                "razorpay_signature": sig2,
            },
        )
        assert ver2.status_code == 200
        pmt3_id = ver2.json()["payment_id"]

        d4 = client.get(f"/api/v1/schools/{sid}/invoices/{inv_id}").json()
        assert d4["invoice"]["outstanding_paise"] == 0
        assert d4["invoice"]["payment_status"] == "paid"

        # 5. All 3 receipts retrievable (JSON + HTML) and statement accurate
        for pid, expected_amt in [(pmt1_id, 200000), (pmt2_id, 150000), (pmt3_id, 400000)]:
            r_json = client.get(f"/api/v1/schools/{sid}/payments/{pid}/receipt/data")
            assert r_json.status_code == 200
            assert r_json.json()["amount_paise"] == expected_amt
            r_html = client.get(f"/api/v1/schools/{sid}/payments/{pid}/receipt")
            assert r_html.status_code == 200
            assert "INV-DEMO-7500" in r_html.text

        stmt = client.get(f"/api/v1/schools/{sid}/invoices/{inv_id}/statement")
        assert stmt.status_code == 200
        assert len(stmt.json()["payments"]) == 3

        # 6. Finance reports reflect ₹7,500 collected (NOT ₹9,000)
        assert client.post("/api/v1/auth/login", json={"email": owner_u.email, "password": "Password!123"}).status_code == 200
        rep = client.get(f"/api/v1/schools/{sid}/finance/reports").json()
        assert rep["total_collected_paise"] == 750000
        assert rep["outstanding_receivables_paise"] == 0
    finally:
        set_payment_gateway_for_test(None)
