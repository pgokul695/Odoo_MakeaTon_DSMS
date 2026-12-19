from datetime import date, datetime, timedelta, timezone
from html import escape
import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.exc import IntegrityError

from app.core.capabilities import effective_permissions
from app.core.pagination import paginate_scalars, resolve_sort
from app.core.permissions import Actor, Member, member, roles
from app.core.security import audit, lock, require
from app.db.models import (
    CashHandover,
    CashHandoverItem,
    Enrollment,
    EnrollmentEntitlement,
    EnrollmentStatusHistory,
    EntitlementAdjustment,
    FinancialAdjustment,
    FinancialJournalEntry,
    FinancialJournalLine,
    GatewaySettlement,
    GatewaySettlementItem,
    Guardian,
    InstructorEarning,
    Invoice,
    InvoiceLineItem,
    Learner,
    Membership,
    Payment,
    PaymentAllocation,
    PaymentAttempt,
    PaymentWebhookEvent,
    Refund,
    School,
    SchoolBillingConfig,
    User,
    VehicleExpense,
)
from app.db.session import DB
from app.integrations.payments import PaymentGatewayError, get_payment_gateway
from app.modules.notifications import notify

router = APIRouter()


def _require_perm(db: DB, m: Member, perm: str) -> None:
    require(perm in effective_permissions(db, m), 403, "Insufficient finance permissions")


def _can_access_learner_finance(db: DB, m: Member, learner_id: UUID) -> bool:
    r = roles(db, m)
    if r & {"owner", "admin", "office", "instructor"}:
        return True
    if "student" in r and learner_id == m.id:
        return True
    if "parent" in r:
        g = db.scalar(
            select(Guardian.id).filter_by(
                school_id=m.school_id, parent_id=m.id, learner_id=learner_id, active=True
            )
        )
        return g is not None
    return False


def _get_or_create_billing_config(db: DB, school_id: UUID) -> SchoolBillingConfig:
    cfg = db.scalar(
        select(SchoolBillingConfig).filter_by(school_id=school_id)
    )
    if not cfg:
        school = db.scalar(select(School).filter_by(id=school_id))
        cfg = SchoolBillingConfig(
            school_id=school_id,
            trading_name=school.name if school else "Driving School",
            financial_timezone=school.timezone if school else "Asia/Kolkata",
            installment_policy=[
                {"label": "Enrollment (50%)", "percent": 50},
                {"label": "Before Driving Test (50%)", "percent": 50},
            ],
        )
        db.add(cfg)
        db.flush()
    return cfg


def _next_invoice_number(db: DB, school_id: UUID) -> str:
    _get_or_create_billing_config(db, school_id)
    cfg = db.scalar(
        select(SchoolBillingConfig)
        .filter_by(school_id=school_id)
        .with_for_update()
    )
    cfg.invoice_seq += 1
    db.flush()
    return f"{cfg.invoice_prefix}-{cfg.invoice_seq:05d}"


def _next_receipt_number(db: DB, school_id: UUID) -> str:
    _get_or_create_billing_config(db, school_id)
    cfg = db.scalar(
        select(SchoolBillingConfig)
        .filter_by(school_id=school_id)
        .with_for_update()
    )
    cfg.receipt_seq += 1
    db.flush()
    return f"{cfg.receipt_prefix}-{cfg.receipt_seq:05d}"


def _post_journal(
    db: DB,
    school_id: UUID,
    reference_type: str,
    reference_id: UUID,
    description: str,
    lines: list[tuple[str, int, int]],
) -> None:
    total_dr = sum(dr for _, dr, _ in lines)
    total_cr = sum(cr for _, _, cr in lines)
    require(total_dr == total_cr and total_dr > 0, 500, "Unbalanced journal entry")
    entry = FinancialJournalEntry(
        school_id=school_id,
        reference_type=reference_type,
        reference_id=reference_id,
        description=description,
    )
    db.add(entry)
    db.flush()
    for acct, dr, cr in lines:
        if dr == 0 and cr == 0:
            continue
        db.add(
            FinancialJournalLine(
                school_id=school_id,
                entry_id=entry.id,
                account_code=acct,
                debit_paise=dr,
                credit_paise=cr,
            )
        )


def _derive_payment_status(inv: Invoice) -> str:
    if inv.document_status == "VOID":
        return "void"
    if inv.refunded_paise > 0 and inv.refunded_paise >= inv.paid_paise:
        return "refunded"
    if inv.paid_paise >= inv.total_paise and inv.total_paise > 0:
        return "paid"
    if inv.paid_paise > 0:
        return "partially_paid"
    if inv.due_date < date.today():
        return "overdue"
    return "unpaid"


def _serialize_invoice(inv: Invoice, learner_name: str | None = None) -> dict:
    outstanding = max(0, inv.total_paise - inv.paid_paise)
    return {
        "id": str(inv.id),
        "invoice_number": inv.invoice_number,
        "learner_id": str(inv.learner_id),
        "learner_name": learner_name,
        "enrollment_id": str(inv.enrollment_id) if inv.enrollment_id else None,
        "billing_category": inv.billing_category,
        "document_status": inv.document_status,
        "payment_status": _derive_payment_status(inv),
        "currency": inv.currency,
        "issue_date": inv.issue_date,
        "due_date": inv.due_date,
        "subtotal_paise": inv.subtotal_paise,
        "discount_paise": inv.discount_paise,
        "tax_paise": inv.tax_paise,
        "govt_fee_paise": inv.govt_fee_paise,
        "total_paise": inv.total_paise,
        "paid_paise": inv.paid_paise,
        "outstanding_paise": outstanding,
        "refunded_paise": inv.refunded_paise,
        "installment_plan": inv.installment_plan or [],
        "notes": inv.notes,
        "created": inv.created,
    }


def _grant_purchased_entitlements_if_paid(
    db: DB, inv: Invoice, actor_member_id: UUID | None
) -> None:
    if inv.paid_paise < inv.total_paise or inv.enrollment_id is None:
        return
    items = db.scalars(
        select(InvoiceLineItem).filter(
            InvoiceLineItem.school_id == inv.school_id,
            InvoiceLineItem.invoice_id == inv.id,
            InvoiceLineItem.entitlement_delta > 0,
            InvoiceLineItem.activity_type.is_not(None),
        )
    ).all()
    if not items:
        return
    reason_key = f"Purchased via invoice {inv.invoice_number}"
    for it in items:
        ent = db.scalar(
            select(EnrollmentEntitlement)
            .filter_by(
                school_id=inv.school_id,
                enrollment_id=inv.enrollment_id,
                activity_type=it.activity_type,
            )
            .with_for_update()
        )
        if not ent:
            ent = EnrollmentEntitlement(
                school_id=inv.school_id,
                enrollment_id=inv.enrollment_id,
                activity_type=it.activity_type,
                purchased_count=0,
                reserved_count=0,
                consumed_count=0,
                adjusted_count=0,
            )
            db.add(ent)
            db.flush()
        already_granted = db.scalar(
            select(EntitlementAdjustment.id).filter_by(
                school_id=inv.school_id,
                entitlement_id=ent.id,
                reason=reason_key,
            )
        )
        if already_granted:
            continue
        ent.purchased_count += it.entitlement_delta
        db.add(
            EntitlementAdjustment(
                school_id=inv.school_id,
                entitlement_id=ent.id,
                delta=it.entitlement_delta,
                reason=reason_key,
                actor_member_id=actor_member_id or inv.created_by_member_id,
            )
        )


def _record_confirmed_payment(
    db: DB,
    *,
    school_id: UUID,
    learner_id: UUID,
    invoice_id: UUID | None,
    attempt_id: UUID | None,
    amount_paise: int,
    method: str,
    source: str,
    gateway_payment_id: str | None = None,
    gateway_order_id: str | None = None,
    external_reference: str | None = None,
    recorded_by_member_id: UUID | None = None,
    collector_member_id: UUID | None = None,
    notes: str | None = None,
    received_at: datetime | None = None,
    idempotency_key: str | None = None,
    actor: Actor | None = None,
) -> Payment:
    if gateway_payment_id:
        existing_gw = db.scalar(
            select(Payment).filter_by(
                school_id=school_id, gateway_payment_id=gateway_payment_id
            )
        )
        if existing_gw:
            return existing_gw
    if idempotency_key:
        existing_idem = db.scalar(
            select(Payment).filter_by(
                school_id=school_id, idempotency_key=idempotency_key
            )
        )
        if existing_idem:
            return existing_idem

    allocated = 0
    unapplied = amount_paise
    inv: Invoice | None = None

    if invoice_id is not None:
        lock(db, f"inv:{invoice_id}")
        inv = db.scalar(
            select(Invoice)
            .filter_by(school_id=school_id, id=invoice_id)
            .with_for_update()
        )
        require(inv is not None, 404, "Invoice not found")
        require(inv.document_status != "VOID", 409, "Cannot apply payment to a void invoice")
        remaining = max(0, inv.total_paise - inv.paid_paise)
        allocated = min(amount_paise, remaining)
        unapplied = amount_paise - allocated

    rcpt_no = _next_receipt_number(db, school_id)
    pmt = Payment(
        school_id=school_id,
        receipt_number=rcpt_no,
        learner_id=learner_id,
        invoice_id=invoice_id,
        attempt_id=attempt_id,
        amount_paise=amount_paise,
        allocated_paise=allocated,
        unapplied_paise=unapplied,
        currency="INR",
        method=method,
        source=source,
        gateway_payment_id=gateway_payment_id,
        gateway_order_id=gateway_order_id,
        external_reference=external_reference,
        confirmation_status="CONFIRMED",
        recorded_by_member_id=recorded_by_member_id,
        collector_member_id=collector_member_id,
        notes=notes,
        received_at=received_at or datetime.now(timezone.utc),
        idempotency_key=idempotency_key,
    )
    db.add(pmt)
    db.flush()

    if inv is not None and allocated > 0:
        db.add(
            PaymentAllocation(
                school_id=school_id,
                payment_id=pmt.id,
                invoice_id=inv.id,
                amount_paise=allocated,
            )
        )
        inv.paid_paise += allocated
        _grant_purchased_entitlements_if_paid(db, inv, recorded_by_member_id)
        if inv.enrollment_id is not None:
            enr = db.scalar(
                select(Enrollment).filter_by(school_id=school_id, id=inv.enrollment_id)
            )
            if enr is not None and enr.status == "APPROVED":
                b_cfg = _get_or_create_billing_config(db, school_id)
                if payment_satisfies_activation(b_cfg, inv.paid_paise, inv.total_paise):
                    from app.modules.enrollments import initialize_entitlements

                    enr.status = "ACTIVE"
                    initialize_entitlements(db, enr)
                    db.add(
                        EnrollmentStatusHistory(
                            school_id=school_id,
                            enrollment_id=enr.id,
                            from_status="APPROVED",
                            to_status="ACTIVE",
                            changed_by_member_id=recorded_by_member_id,
                            note=f"Activated automatically upon payment {rcpt_no}",
                        )
                    )

    clearing_acct = "1010_CASH_ON_HAND" if method == "cash" else "1020_GATEWAY_BANK"
    j_lines: list[tuple[str, int, int]] = [(clearing_acct, amount_paise, 0)]
    if allocated > 0:
        j_lines.append(("1100_ACCOUNTS_RECEIVABLE", 0, allocated))
    if unapplied > 0:
        j_lines.append(("2300_UNAPPLIED_CREDIT", 0, unapplied))
    _post_journal(
        db,
        school_id,
        "payment",
        pmt.id,
        f"Payment {rcpt_no} via {method}",
        j_lines,
    )

    if actor is not None:
        audit(
            db,
            "finance.payment_recorded",
            pmt,
            actor,
            school_id,
            amount_paise=amount_paise,
            allocated_paise=allocated,
            unapplied_paise=unapplied,
            method=method,
        )

    lr_m = member(db, school_id, learner_id)
    notify(
        db,
        lr_m.user_id,
        "finance.payment_received",
        f"Payment received: {rcpt_no}",
        f"Received ₹{amount_paise / 100:.2f} via {method.replace('_', ' ')}.",
        school_id=school_id,
        route="/finance",
        entity_type="payments",
        entity_id=pmt.id,
    )
    return pmt


class BillingConfigUpdateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    legal_name: str | None = Field(None, max_length=200)
    trading_name: str | None = Field(None, max_length=200)
    registered_address: str | None = Field(None, max_length=400)
    contact_email: str | None = Field(None, max_length=120)
    contact_phone: str | None = Field(None, max_length=32)
    gstin: str | None = Field(None, max_length=20)
    gst_enabled: bool | None = None
    default_tax_rate_bps: int | None = Field(None, ge=0, le=2800)
    invoice_prefix: str | None = Field(None, min_length=1, max_length=12)
    receipt_prefix: str | None = Field(None, min_length=1, max_length=12)
    payment_terms_days: int | None = Field(None, ge=0, le=180)
    allow_partial_payments: bool | None = None
    min_installment_paise: int | None = Field(None, ge=100)
    require_full_payment_before_training: bool | None = None
    enrollment_approval_policy: Literal["manual", "auto"] | None = None
    min_activation_payment_paise: int | None = Field(None, ge=0)
    installment_policy: list[dict] | None = None
    supported_offline_methods: list[str] | None = None


class EnrollmentInvoiceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    govt_fee_paise: int = Field(0, ge=0)
    licence_assistance_paise: int = Field(0, ge=0)
    referral_discount_paise: int = Field(0, ge=0)
    notes: str | None = Field(None, max_length=500)


class ExtraLessonsInvoiceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    learner_id: UUID
    enrollment_id: UUID
    activity_type: str = Field("extra_lesson", max_length=40)
    quantity: int = Field(..., ge=1, le=50)
    unit_price_paise: int | None = Field(None, ge=1)
    notes: str | None = Field(None, max_length=500)


class InvoiceAdjustmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    adjustment_type: Literal["credit_note", "debit_note", "fee_waiver", "correction"]
    amount_paise: int = Field(..., ge=1)
    reason: str = Field(..., min_length=2, max_length=300)


class RazorpayOrderInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount_paise: int | None = Field(None, ge=100)


class RazorpayVerifyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    attempt_id: UUID
    razorpay_order_id: str = Field(..., min_length=3, max_length=100)
    razorpay_payment_id: str = Field(..., min_length=3, max_length=100)
    razorpay_signature: str = Field(..., min_length=10, max_length=200)


class ManualPaymentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    invoice_id: UUID
    amount_paise: int = Field(..., ge=100)
    method: Literal["cash", "external_upi", "bank_transfer"] = "cash"
    external_reference: str | None = Field(None, max_length=120)
    received_at: datetime | None = None
    notes: str | None = Field(None, max_length=500)
    idempotency_key: str | None = Field(None, max_length=100)


class CashHandoverCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    payment_ids: list[UUID] = Field(..., min_length=1, max_length=100)
    remarks: str | None = Field(None, max_length=300)


class CashHandoverReconcileInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    actual_paise: int = Field(..., ge=0)
    remarks: str | None = Field(None, max_length=300)


class RefundCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount_paise: int = Field(..., ge=100)
    reason: str = Field(..., min_length=2, max_length=300)


@router.get("/schools/{school_id}/billing-config")
def get_billing_config(school_id: UUID, db: DB, m: Member):
    require(m.school_id == school_id, 403, "Access denied")
    cfg = _get_or_create_billing_config(db, school_id)
    gw = get_payment_gateway().public_checkout_config()
    return {
        "legal_name": cfg.legal_name,
        "trading_name": cfg.trading_name,
        "registered_address": cfg.registered_address,
        "contact_email": cfg.contact_email,
        "contact_phone": cfg.contact_phone,
        "gstin": cfg.gstin,
        "gst_enabled": cfg.gst_enabled,
        "default_tax_rate_bps": cfg.default_tax_rate_bps,
        "invoice_prefix": cfg.invoice_prefix,
        "receipt_prefix": cfg.receipt_prefix,
        "payment_terms_days": cfg.payment_terms_days,
        "allow_partial_payments": cfg.allow_partial_payments,
        "min_installment_paise": cfg.min_installment_paise,
        "require_full_payment_before_training": cfg.require_full_payment_before_training,
        "enrollment_approval_policy": cfg.enrollment_approval_policy,
        "min_activation_payment_paise": cfg.min_activation_payment_paise,
        "installment_policy": cfg.installment_policy or [],
        "supported_offline_methods": cfg.supported_offline_methods or [],
        "financial_timezone": cfg.financial_timezone,
        "online_payments_enabled": bool(cfg.online_payments_enabled),
        "online_payments_note": (
            "Online Razorpay checkout is enabled for this school."
            if cfg.online_payments_enabled
            else "Online Razorpay checkout is disabled because FirstGear currently uses a platform-wide Razorpay configuration and this school has no dedicated merchant account configured. Manual/offline payment recording remains available."
        ),
        "gateway": gw,
    }


def payment_satisfies_activation(
    cfg: SchoolBillingConfig, paid_paise: int, total_paise: int
) -> bool:
    if total_paise <= 0:
        return True
    if cfg.require_full_payment_before_training:
        return paid_paise >= total_paise
    min_req = int(cfg.min_activation_payment_paise or 0)
    if min_req > 0:
        return paid_paise >= min(min_req, total_paise)
    return True


def ensure_enrollment_invoice(
    db, school_id: UUID, enr: Enrollment, created_by_member_id: UUID
) -> Invoice | None:
    idem = f"enr:{enr.id}"
    existing = db.scalar(
        select(Invoice).filter(
            Invoice.school_id == school_id,
            or_(Invoice.idempotency_key == idem, Invoice.enrollment_id == enr.id),
            Invoice.document_status != "VOID",
        )
    )
    if existing:
        return existing
    if enr.agreed_price_paise <= 0:
        return None
    cfg = _get_or_create_billing_config(db, school_id)
    base_paise = enr.agreed_price_paise
    tax_bps = cfg.default_tax_rate_bps if cfg.gst_enabled else 0
    tax_paise = int(round(base_paise * tax_bps / 10000))
    total = base_paise + tax_paise
    inv_no = _next_invoice_number(db, school_id)
    today = date.today()
    due = today + timedelta(days=cfg.payment_terms_days)
    inst_plan = [
        {
            "label": rule.get("label", f"{int(rule.get('percent', 100))}%"),
            "amount_paise": int(round(total * int(rule.get("percent", 100)) / 100)),
        }
        for rule in (cfg.installment_policy or [])
    ]
    inv = Invoice(
        school_id=school_id,
        invoice_number=inv_no,
        learner_id=enr.learner_id,
        enrollment_id=enr.id,
        billing_category="course_enrollment",
        document_status="ISSUED",
        currency="INR",
        issue_date=today,
        due_date=due,
        subtotal_paise=base_paise,
        discount_paise=0,
        tax_paise=tax_paise,
        govt_fee_paise=0,
        total_paise=total,
        installment_plan=inst_plan,
        idempotency_key=idem,
        created_by_member_id=created_by_member_id,
    )
    db.add(inv)
    db.flush()
    course_name = (enr.course_snapshot or {}).get("name", "Driving Course")
    db.add(
        InvoiceLineItem(
            school_id=school_id,
            invoice_id=inv.id,
            category="school_training_fee",
            description=f"{course_name} ({enr.enrollment_code})",
            quantity=1,
            unit_amount_paise=base_paise,
            tax_rate_bps=tax_bps,
            tax_paise=tax_paise,
            total_paise=base_paise,
            is_government_fee=False,
        )
    )
    _post_journal(
        db,
        school_id,
        "invoice",
        inv.id,
        f"Invoice {inv_no} issued for enrollment {enr.enrollment_code}",
        [("1100_ACCOUNTS_RECEIVABLE", total, 0), ("4000_TRAINING_REVENUE", 0, total)],
    )
    return inv


@router.put("/schools/{school_id}/billing-config")
def update_billing_config(
    school_id: UUID, data: BillingConfigUpdateInput, db: DB, m: Member, actor: Actor
):
    require(m.school_id == school_id, 403, "Access denied")
    _require_perm(db, m, "finance.manage")
    cfg = _get_or_create_billing_config(db, school_id)
    for field in data.model_fields_set:
        setattr(cfg, field, getattr(data, field))
    audit(db, "finance.billing_config_updated", cfg, actor, school_id)
    return {"ok": True}


@router.post("/schools/{school_id}/invoices/from-enrollment/{enrollment_id}", status_code=201)
def generate_enrollment_invoice(
    school_id: UUID,
    enrollment_id: UUID,
    data: EnrollmentInvoiceInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    require(m.school_id == school_id, 403, "Access denied")
    _require_perm(db, m, "finance.manage")
    idem = f"enr:{enrollment_id}"
    existing = db.scalar(
        select(Invoice).filter_by(school_id=school_id, idempotency_key=idem)
    )
    if existing:
        return _serialize_invoice(existing)

    enr = db.scalar(
        select(Enrollment).filter_by(school_id=school_id, id=enrollment_id)
    )
    require(enr is not None, 404, "Enrollment not found")
    cfg = _get_or_create_billing_config(db, school_id)

    base_paise = enr.agreed_price_paise
    discount = min(data.referral_discount_paise, base_paise)
    taxable = base_paise - discount + data.licence_assistance_paise
    tax_bps = cfg.default_tax_rate_bps if cfg.gst_enabled else 0
    tax_paise = int(round(taxable * tax_bps / 10000))
    total = taxable + tax_paise + data.govt_fee_paise

    inv_no = _next_invoice_number(db, school_id)
    today = date.today()
    due = today + timedelta(days=cfg.payment_terms_days)

    inst_plan = []
    for inst_rule in cfg.installment_policy or []:
        pct = int(inst_rule.get("percent", 100))
        inst_plan.append(
            {
                "label": inst_rule.get("label", f"{pct}%"),
                "amount_paise": int(round(total * pct / 100)),
            }
        )

    inv = Invoice(
        school_id=school_id,
        invoice_number=inv_no,
        learner_id=enr.learner_id,
        enrollment_id=enr.id,
        billing_category="course_enrollment",
        document_status="ISSUED",
        currency="INR",
        issue_date=today,
        due_date=due,
        subtotal_paise=base_paise + data.licence_assistance_paise,
        discount_paise=discount,
        tax_paise=tax_paise,
        govt_fee_paise=data.govt_fee_paise,
        total_paise=total,
        installment_plan=inst_plan,
        notes=data.notes,
        idempotency_key=idem,
        created_by_member_id=m.id,
    )
    db.add(inv)
    db.flush()

    course_name = (enr.course_snapshot or {}).get("name", "Driving Course")
    db.add(
        InvoiceLineItem(
            school_id=school_id,
            invoice_id=inv.id,
            category="school_training_fee",
            description=f"{course_name} ({enr.enrollment_code})",
            quantity=1,
            unit_amount_paise=base_paise,
            tax_rate_bps=tax_bps,
            tax_paise=int(round((base_paise - discount) * tax_bps / 10000)),
            total_paise=base_paise,
            is_government_fee=False,
        )
    )
    if data.licence_assistance_paise > 0:
        db.add(
            InvoiceLineItem(
                school_id=school_id,
                invoice_id=inv.id,
                category="licence_assistance_fee",
                description="School licence & RTO assistance service",
                quantity=1,
                unit_amount_paise=data.licence_assistance_paise,
                tax_rate_bps=tax_bps,
                tax_paise=int(round(data.licence_assistance_paise * tax_bps / 10000)),
                total_paise=data.licence_assistance_paise,
                is_government_fee=False,
            )
        )
    if data.govt_fee_paise > 0:
        db.add(
            InvoiceLineItem(
                school_id=school_id,
                invoice_id=inv.id,
                category="government_fee",
                description="Government RTO licence/test fee (collected on behalf)",
                quantity=1,
                unit_amount_paise=data.govt_fee_paise,
                tax_rate_bps=0,
                tax_paise=0,
                total_paise=data.govt_fee_paise,
                is_government_fee=True,
            )
        )
    if discount > 0:
        db.add(
            InvoiceLineItem(
                school_id=school_id,
                invoice_id=inv.id,
                category="discount",
                description="Referral / promotional discount",
                quantity=1,
                unit_amount_paise=-discount,
                total_paise=-discount,
                is_government_fee=False,
            )
        )

    j_lines: list[tuple[str, int, int]] = [("1100_ACCOUNTS_RECEIVABLE", total, 0)]
    rev = taxable
    if rev > 0:
        j_lines.append(("4000_TRAINING_REVENUE", 0, rev))
    if tax_paise > 0:
        j_lines.append(("2200_TAX_PAYABLE", 0, tax_paise))
    if data.govt_fee_paise > 0:
        j_lines.append(("2100_GOVT_FEE_PAYABLE", 0, data.govt_fee_paise))
    if total > 0:
        _post_journal(db, school_id, "invoice", inv.id, f"Invoice {inv_no}", j_lines)

    audit(db, "finance.invoice_created", inv, actor, school_id, invoice_number=inv_no)
    return _serialize_invoice(inv)


@router.post("/schools/{school_id}/invoices/extra-lessons", status_code=201)
def create_extra_lessons_invoice(
    school_id: UUID,
    data: ExtraLessonsInvoiceInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    require(m.school_id == school_id, 403, "Access denied")
    require(_can_access_learner_finance(db, m, data.learner_id), 403, "Access denied")
    enr = db.scalar(
        select(Enrollment).filter_by(
            school_id=school_id, id=data.enrollment_id, learner_id=data.learner_id
        )
    )
    require(enr is not None and enr.status == "ACTIVE", 409, "Active enrollment required")
    cfg = _get_or_create_billing_config(db, school_id)

    snap_extra = int((enr.course_snapshot or {}).get("extra_lesson_price_paise", 45000))
    unit_p = data.unit_price_paise or snap_extra
    sub = unit_p * data.quantity
    tax_bps = cfg.default_tax_rate_bps if cfg.gst_enabled else 0
    tax_p = int(round(sub * tax_bps / 10000))
    total = sub + tax_p

    inv_no = _next_invoice_number(db, school_id)
    today = date.today()
    inv = Invoice(
        school_id=school_id,
        invoice_number=inv_no,
        learner_id=data.learner_id,
        enrollment_id=enr.id,
        billing_category="extra_lessons",
        document_status="ISSUED",
        currency="INR",
        issue_date=today,
        due_date=today + timedelta(days=cfg.payment_terms_days),
        subtotal_paise=sub,
        tax_paise=tax_p,
        total_paise=total,
        notes=data.notes,
        created_by_member_id=m.id,
    )
    db.add(inv)
    db.flush()
    db.add(
        InvoiceLineItem(
            school_id=school_id,
            invoice_id=inv.id,
            category="additional_training",
            description=f"Additional {data.activity_type.replace('_', ' ')} × {data.quantity}",
            quantity=data.quantity,
            unit_amount_paise=unit_p,
            tax_rate_bps=tax_bps,
            tax_paise=tax_p,
            total_paise=total,
            is_government_fee=False,
            activity_type=data.activity_type,
            entitlement_delta=data.quantity,
        )
    )
    j_lines = [("1100_ACCOUNTS_RECEIVABLE", total, 0), ("4000_TRAINING_REVENUE", 0, sub)]
    if tax_p > 0:
        j_lines.append(("2200_TAX_PAYABLE", 0, tax_p))
    _post_journal(db, school_id, "invoice", inv.id, f"Extra lessons {inv_no}", j_lines)
    audit(db, "finance.extra_lesson_invoice_created", inv, actor, school_id, quantity=data.quantity)
    return _serialize_invoice(inv)


@router.get("/schools/{school_id}/invoices/paged")
def list_invoices_paged(
    school_id: UUID,
    db: DB,
    m: Member,
    q: str = Query("", max_length=120),
    payment_status: str = Query(""),
    learner_id: UUID | None = None,
    sort_by: Literal["created", "issue_date", "due_date", "total", "invoice_number"] = Query("created"),
    sort_dir: Literal["asc", "desc"] = Query("desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    branch_id: UUID | None = Query(None),
):
    from app.modules.branches import resolve_branch_filter

    require(m.school_id == school_id, 403, "Access denied")
    r = roles(db, m)
    stmt = select(Invoice).filter_by(school_id=school_id)
    if r & {"owner", "admin", "office", "instructor"}:
        branch_ids = resolve_branch_filter(db, m, branch_id)
        if branch_ids is not None:
            stmt = stmt.filter(Invoice.branch_id.in_(branch_ids))
    elif "student" in r:
        stmt = stmt.filter(Invoice.learner_id == m.id)
    elif "parent" in r:
        linked = list(
            db.scalars(
                select(Guardian.learner_id).filter_by(
                    school_id=school_id, parent_id=m.id, active=True
                )
            ).all()
        )
        if not linked:
            return {"items": [], "total": 0, "page": page, "page_size": page_size, "total_pages": 1, "has_next": False, "has_previous": False}
        stmt = stmt.filter(Invoice.learner_id.in_(linked))
    else:
        require(False, 403, "Access denied")

    if learner_id:
        require(_can_access_learner_finance(db, m, learner_id), 403, "Access denied")
        stmt = stmt.filter(Invoice.learner_id == learner_id)
    if q.strip():
        stmt = stmt.filter(Invoice.invoice_number.ilike(f"%{q.strip()}%"))

    today = date.today()
    ps_filter = payment_status.strip().lower()
    if ps_filter and ps_filter != "all":
        if ps_filter == "void":
            stmt = stmt.filter(Invoice.document_status == "VOID")
        elif ps_filter == "paid":
            stmt = stmt.filter(Invoice.document_status != "VOID", Invoice.paid_paise >= Invoice.total_paise)
        elif ps_filter == "overdue":
            stmt = stmt.filter(
                Invoice.document_status != "VOID",
                Invoice.paid_paise < Invoice.total_paise,
                Invoice.due_date.is_not(None),
                Invoice.due_date < today,
            )
        elif ps_filter == "partially_paid":
            stmt = stmt.filter(
                Invoice.document_status != "VOID",
                Invoice.paid_paise > 0,
                Invoice.paid_paise < Invoice.total_paise,
                or_(Invoice.due_date.is_(None), Invoice.due_date >= today),
            )
        elif ps_filter == "unpaid":
            stmt = stmt.filter(
                Invoice.document_status != "VOID",
                Invoice.paid_paise == 0,
                or_(Invoice.due_date.is_(None), Invoice.due_date >= today),
            )

    p_col, s_col = resolve_sort(
        sort_by,
        sort_dir,
        {
            "created": Invoice.created,
            "issue_date": Invoice.issue_date,
            "due_date": Invoice.due_date,
            "total": Invoice.total_paise,
            "invoice_number": Invoice.invoice_number,
        },
        "created",
        Invoice.id,
    )
    page_rows, meta = paginate_scalars(db, stmt.order_by(p_col, s_col), page=page, page_size=page_size)
    l_ids = list({inv.learner_id for inv in page_rows})
    l_names = (
        {
            mem.id: u.name
            for mem, u in db.execute(
                select(Membership, User)
                .join(User, User.id == Membership.user_id)
                .filter(Membership.school_id == school_id, Membership.id.in_(l_ids))
            ).all()
        }
        if l_ids
        else {}
    )
    return {
        "items": [_serialize_invoice(inv, l_names.get(inv.learner_id)) for inv in page_rows],
        **meta,
    }


@router.get("/schools/{school_id}/payments/paged")
def list_payments_paged(
    school_id: UUID,
    db: DB,
    m: Member,
    q: str = Query("", max_length=120),
    method: str = Query("all"),
    sort_by: Literal["received_at", "amount", "method"] = Query("received_at"),
    sort_dir: Literal["asc", "desc"] = Query("desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
):
    require(m.school_id == school_id, 403, "Access denied")
    r = roles(db, m)
    stmt = select(Payment).filter_by(school_id=school_id)
    if r & {"owner", "admin", "office", "instructor"}:
        pass
    elif "student" in r:
        stmt = stmt.filter(Payment.learner_id == m.id)
    elif "parent" in r:
        linked = list(
            db.scalars(
                select(Guardian.learner_id).filter_by(
                    school_id=school_id, parent_id=m.id, active=True
                )
            ).all()
        )
        if not linked:
            return {"items": [], "total": 0, "page": page, "page_size": page_size, "total_pages": 1, "has_next": False, "has_previous": False}
        stmt = stmt.filter(Payment.learner_id.in_(linked))
    else:
        require(False, 403, "Access denied")

    if method != "all":
        stmt = stmt.filter(Payment.method == method)
    if q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.filter(or_(Payment.receipt_number.ilike(pat), Payment.external_reference.ilike(pat)))

    p_col, s_col = resolve_sort(
        sort_by,
        sort_dir,
        {"received_at": Payment.received_at, "amount": Payment.amount_paise, "method": Payment.method},
        "received_at",
        Payment.id,
    )
    rows, meta = paginate_scalars(db, stmt.order_by(p_col, s_col), page=page, page_size=page_size)
    return {
        "items": [
            {
                "id": str(p.id),
                "receipt_number": p.receipt_number,
                "learner_id": str(p.learner_id),
                "invoice_id": str(p.invoice_id) if p.invoice_id else None,
                "amount_paise": p.amount_paise,
                "method": p.method,
                "source": p.source,
                "received_at": p.received_at.isoformat(),
            }
            for p in rows
        ],
        **meta,
    }


@router.get("/schools/{school_id}/invoices/{invoice_id}")
def get_invoice_detail(school_id: UUID, invoice_id: UUID, db: DB, m: Member):
    require(m.school_id == school_id, 403, "Access denied")
    inv = db.scalar(select(Invoice).filter_by(school_id=school_id, id=invoice_id))
    require(inv is not None, 404, "Invoice not found")
    require(_can_access_learner_finance(db, m, inv.learner_id), 403, "Access denied")

    items = db.scalars(
        select(InvoiceLineItem).filter_by(school_id=school_id, invoice_id=inv.id)
    ).all()
    pmts = db.scalars(
        select(Payment)
        .filter_by(school_id=school_id, invoice_id=inv.id)
        .order_by(Payment.received_at.desc())
    ).all()
    adjs = db.scalars(
        select(FinancialAdjustment).filter_by(school_id=school_id, invoice_id=inv.id)
    ).all()
    cfg = _get_or_create_billing_config(db, school_id)
    lr_row = db.scalar(
        select(Learner).filter_by(school_id=school_id, member_id=inv.learner_id)
    )
    lr_user = db.scalar(
        select(User)
        .join(Membership, Membership.user_id == User.id)
        .filter(Membership.school_id == school_id, Membership.id == inv.learner_id)
    )
    collector_ids = {p.collector_member_id for p in pmts if p.collector_member_id}
    collector_names: dict[UUID, str] = {}
    if collector_ids:
        for mid, uname in db.execute(
            select(Membership.id, User.name)
            .join(User, User.id == Membership.user_id)
            .filter(Membership.school_id == school_id, Membership.id.in_(collector_ids))
        ).all():
            collector_names[mid] = uname
    inv_dict = _serialize_invoice(inv)
    inv_dict["learner_name"] = (
        lr_row.display_name if lr_row and lr_row.display_name else (lr_user.name if lr_user else None)
    )
    return {
        "invoice": inv_dict,
        "payment_policy": {
            "allow_partial_payments": cfg.allow_partial_payments,
            "min_installment_paise": cfg.min_installment_paise,
            "require_full_payment_before_training": cfg.require_full_payment_before_training,
        },
        "line_items": [
            {
                "id": str(i.id),
                "category": i.category,
                "description": i.description,
                "quantity": i.quantity,
                "unit_amount_paise": i.unit_amount_paise,
                "tax_paise": i.tax_paise,
                "total_paise": i.total_paise,
                "is_government_fee": i.is_government_fee,
            }
            for i in items
        ],
        "payments": [
            {
                "id": str(p.id),
                "receipt_number": p.receipt_number,
                "amount_paise": p.amount_paise,
                "allocated_paise": p.allocated_paise,
                "unapplied_paise": p.unapplied_paise,
                "currency": p.currency,
                "method": p.method,
                "source": p.source,
                "external_reference": p.external_reference,
                "gateway_payment_id": p.gateway_payment_id,
                "collector_member_id": str(p.collector_member_id) if p.collector_member_id else None,
                "collector_name": collector_names.get(p.collector_member_id) if p.collector_member_id else None,
                "notes": p.notes,
                "confirmation_status": p.confirmation_status,
                "received_at": p.received_at,
            }
            for p in pmts
        ],
        "adjustments": [
            {
                "id": str(a.id),
                "adjustment_type": a.adjustment_type,
                "amount_paise": a.amount_paise,
                "reason": a.reason,
                "created": a.created,
            }
            for a in adjs
        ],
    }


@router.get("/schools/{school_id}/invoices/{invoice_id}/document", response_class=HTMLResponse)
def get_invoice_html_document(school_id: UUID, invoice_id: UUID, db: DB, m: Member):
    require(m.school_id == school_id, 403, "Access denied")
    inv = db.scalar(select(Invoice).filter_by(school_id=school_id, id=invoice_id))
    require(inv is not None, 404, "Invoice not found")
    require(_can_access_learner_finance(db, m, inv.learner_id), 403, "Access denied")
    cfg = _get_or_create_billing_config(db, school_id)
    items = db.scalars(select(InvoiceLineItem).filter_by(school_id=school_id, invoice_id=inv.id)).all()
    rows_html = "".join(
        f"<tr><td>{escape(i.description)}</td><td>{i.quantity}</td><td>₹{i.total_paise / 100:.2f}</td></tr>"
        for i in items
    )
    title = "Tax Invoice" if cfg.gst_enabled and cfg.gstin else "Invoice"
    return HTMLResponse(
        f"<html><body><h1>{escape(cfg.trading_name or 'Driving School')} — {title} {escape(inv.invoice_number)}</h1>"
        f"<p>Date: {inv.issue_date} · Due: {inv.due_date} · Status: {_derive_payment_status(inv)}</p>"
        f"<table border='1' cellpadding='6'><tr><th>Item</th><th>Qty</th><th>Total</th></tr>{rows_html}</table>"
        f"<p><strong>Total: ₹{inv.total_paise / 100:.2f}</strong> · Paid: ₹{inv.paid_paise / 100:.2f} · "
        f"Govt Fee Included: ₹{inv.govt_fee_paise / 100:.2f}</p></body></html>"
    )


@router.post("/schools/{school_id}/invoices/{invoice_id}/adjustments", status_code=201)
def create_invoice_adjustment(
    school_id: UUID,
    invoice_id: UUID,
    data: InvoiceAdjustmentInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    require(m.school_id == school_id, 403, "Access denied")
    _require_perm(db, m, "finance.manage")
    inv = db.scalar(
        select(Invoice).filter_by(school_id=school_id, id=invoice_id).with_for_update()
    )
    require(inv is not None, 404, "Invoice not found")
    if data.adjustment_type in {"credit_note", "fee_waiver"}:
        require(inv.total_paise - data.amount_paise >= inv.paid_paise, 409, "Adjustment cannot reduce total below paid amount")
        inv.total_paise -= data.amount_paise
    else:
        inv.total_paise += data.amount_paise

    adj = FinancialAdjustment(
        school_id=school_id,
        invoice_id=inv.id,
        adjustment_type=data.adjustment_type,
        amount_paise=data.amount_paise,
        reason=data.reason,
        created_by_member_id=m.id,
    )
    db.add(adj)
    db.flush()
    audit(db, "finance.invoice_adjusted", adj, actor, school_id, amount_paise=data.amount_paise)
    return {"id": str(adj.id), "total_paise": inv.total_paise}


@router.post("/schools/{school_id}/invoices/{invoice_id}/razorpay-order", status_code=201)
def create_razorpay_order(
    school_id: UUID,
    invoice_id: UUID,
    data: RazorpayOrderInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    require(m.school_id == school_id, 403, "Access denied")
    inv = db.scalar(select(Invoice).filter_by(school_id=school_id, id=invoice_id))
    require(inv is not None, 404, "Invoice not found")
    require(_can_access_learner_finance(db, m, inv.learner_id), 403, "Access denied")
    lock(db, f"inv:{invoice_id}")
    require(inv.document_status != "VOID", 409, "Cannot pay a cancelled/void invoice")
    outstanding = max(0, inv.total_paise - inv.paid_paise)
    require(outstanding > 0, 409, "Invoice has no remaining balance")

    cfg = _get_or_create_billing_config(db, school_id)
    require(
        cfg.online_payments_enabled,
        409,
        "Online Razorpay payments are not enabled for this school because no dedicated merchant account is configured. Record manual/offline payments instead.",
    )
    req_amt = data.amount_paise or outstanding
    require(100 <= req_amt <= outstanding, 422, "Payment amount must be between ₹1 and outstanding balance")
    if not cfg.allow_partial_payments:
        require(req_amt == outstanding, 422, "School policy requires full payment of the outstanding balance")
    elif req_amt < outstanding and outstanding >= max(100, cfg.min_installment_paise):
        require(
            req_amt >= max(100, cfg.min_installment_paise),
            422,
            f"Minimum partial payment is ₹{max(100, cfg.min_installment_paise) / 100:.2f}",
        )

    gw = get_payment_gateway()
    try:
        order = gw.create_order(
            req_amt,
            inv.currency,
            inv.invoice_number,
            {"school_id": str(school_id), "invoice_id": str(inv.id)},
        )
    except PaymentGatewayError as exc:
        require(False, exc.status_code, str(exc))

    att = PaymentAttempt(
        school_id=school_id,
        invoice_id=inv.id,
        learner_id=inv.learner_id,
        amount_paise=req_amt,
        currency=inv.currency,
        provider=gw.provider_name,
        gateway_order_id=order["id"],
        status="CREATED",
        created_by_user_id=actor.id,
    )
    db.add(att)
    db.flush()
    pub = gw.public_checkout_config()
    return {
        "attempt_id": str(att.id),
        "order_id": order["id"],
        "amount_paise": req_amt,
        "currency": inv.currency,
        "key_id": pub["key_id"],
        "mode": pub["mode"],
    }


@router.post("/schools/{school_id}/payments/razorpay/verify")
def verify_razorpay_checkout(
    school_id: UUID,
    data: RazorpayVerifyInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    require(m.school_id == school_id, 403, "Access denied")
    att = db.scalar(
        select(PaymentAttempt).filter_by(school_id=school_id, id=data.attempt_id)
    )
    require(att is not None, 404, "Payment attempt not found")
    require(_can_access_learner_finance(db, m, att.learner_id), 403, "Access denied")
    require(att.gateway_order_id == data.razorpay_order_id, 400, "Order ID mismatch")

    gw = get_payment_gateway()
    require(
        gw.verify_checkout_signature(
            data.razorpay_order_id, data.razorpay_payment_id, data.razorpay_signature
        ),
        400,
        "Invalid Razorpay payment signature",
    )

    try:
        gw_pmt = gw.fetch_payment(data.razorpay_payment_id)
    except PaymentGatewayError as exc:
        require(False, exc.status_code, str(exc))

    require(gw_pmt.get("status") == "captured", 409, "Payment is not captured by gateway")
    require(gw_pmt.get("order_id") == data.razorpay_order_id, 400, "Gateway order mismatch")
    require(int(gw_pmt.get("amount", 0)) == att.amount_paise, 400, "Gateway amount mismatch")

    att.status = "CAPTURED"
    raw_method = gw_pmt.get("method", "upi")
    method = f"razorpay_{raw_method}" if raw_method in {"upi", "card", "netbanking"} else "razorpay_upi"
    pmt = _record_confirmed_payment(
        db,
        school_id=school_id,
        learner_id=att.learner_id,
        invoice_id=att.invoice_id,
        attempt_id=att.id,
        amount_paise=att.amount_paise,
        method=method,
        source="razorpay",
        gateway_payment_id=data.razorpay_payment_id,
        gateway_order_id=data.razorpay_order_id,
        recorded_by_member_id=m.id,
        actor=actor,
    )
    return {
        "payment_id": str(pmt.id),
        "receipt_number": pmt.receipt_number,
        "allocated_paise": pmt.allocated_paise,
        "unapplied_paise": pmt.unapplied_paise,
    }


@router.post("/webhooks/razorpay")
async def razorpay_webhook(request: Request, db: DB):
    raw_body = await request.body()
    sig = request.headers.get("X-Razorpay-Signature", "")
    gw = get_payment_gateway()
    require(gw.verify_webhook_signature(raw_body, sig), 400, "Invalid webhook signature")

    payload = json.loads(raw_body.decode("utf-8"))
    event_id = request.headers.get("X-Razorpay-Event-Id") or payload.get("id") or f"rzp:{hash(raw_body)}"
    if db.scalar(select(PaymentWebhookEvent.id).filter_by(event_id=event_id)):
        return {"ok": True, "deduplicated": True}

    event_type = payload.get("event", "")
    pmt_entity = ((payload.get("payload") or {}).get("payment") or {}).get("entity") or {}
    gw_pid = pmt_entity.get("id")
    gw_oid = pmt_entity.get("order_id")

    ev = PaymentWebhookEvent(
        provider="razorpay",
        event_id=event_id,
        event_type=event_type,
        gateway_payment_id=gw_pid,
        gateway_order_id=gw_oid,
        status="PROCESSED",
        payload=payload,
    )
    db.add(ev)

    if event_type in {"payment.captured", "order.paid"} and gw_oid and gw_pid:
        att = db.scalar(select(PaymentAttempt).filter_by(gateway_order_id=gw_oid))
        if att:
            att.status = "CAPTURED"
            raw_method = pmt_entity.get("method", "upi")
            method = f"razorpay_{raw_method}" if raw_method in {"upi", "card", "netbanking"} else "razorpay_upi"
            _record_confirmed_payment(
                db,
                school_id=att.school_id,
                learner_id=att.learner_id,
                invoice_id=att.invoice_id,
                attempt_id=att.id,
                amount_paise=int(pmt_entity.get("amount", att.amount_paise)),
                method=method,
                source="razorpay",
                gateway_payment_id=gw_pid,
                gateway_order_id=gw_oid,
            )
    elif event_type == "payment.failed" and gw_oid:
        att = db.scalar(select(PaymentAttempt).filter_by(gateway_order_id=gw_oid))
        if att and att.status != "CAPTURED":
            att.status = "FAILED"

    db.flush()
    return {"ok": True}


@router.post("/schools/{school_id}/payments/manual", status_code=201)
def record_manual_payment(
    school_id: UUID,
    data: ManualPaymentInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    require(m.school_id == school_id, 403, "Access denied")
    _require_perm(db, m, "finance.collect")
    inv = db.scalar(select(Invoice).filter_by(school_id=school_id, id=data.invoice_id))
    require(inv is not None, 404, "Invoice not found")
    lock(db, f"inv:{inv.id}")
    require(inv.document_status != "VOID", 409, "Cannot record payment on a cancelled/void invoice")
    outstanding = max(0, inv.total_paise - inv.paid_paise)
    if outstanding > 0:
        require(
            100 <= data.amount_paise <= outstanding,
            422,
            "Payment amount must be between ₹1 and outstanding balance",
        )
        cfg = _get_or_create_billing_config(db, school_id)
        if not cfg.allow_partial_payments:
            require(
                data.amount_paise == outstanding,
                422,
                "School policy requires full payment of the outstanding balance",
            )
    r = roles(db, m)
    if "instructor" in r and not (r & {"owner", "admin", "office"}):
        lr = db.scalar(
            select(Learner).filter_by(school_id=school_id, member_id=inv.learner_id)
        )
        require(lr is not None and lr.instructor_id == m.id, 403, "Instructors may only collect from assigned learners")

    pmt = _record_confirmed_payment(
        db,
        school_id=school_id,
        learner_id=inv.learner_id,
        invoice_id=inv.id,
        attempt_id=None,
        amount_paise=data.amount_paise,
        method=data.method,
        source="instructor_cash" if data.method == "cash" and "instructor" in r else "manual_office",
        external_reference=data.external_reference,
        recorded_by_member_id=m.id,
        collector_member_id=m.id if data.method == "cash" else None,
        notes=data.notes,
        received_at=data.received_at,
        idempotency_key=data.idempotency_key,
        actor=actor,
    )
    return {
        "payment_id": str(pmt.id),
        "receipt_number": pmt.receipt_number,
        "allocated_paise": pmt.allocated_paise,
        "unapplied_paise": pmt.unapplied_paise,
    }


@router.get("/schools/{school_id}/payments")
def list_payments(school_id: UUID, db: DB, m: Member):
    require(m.school_id == school_id, 403, "Access denied")
    r = roles(db, m)
    stmt = select(Payment).filter_by(school_id=school_id)
    if r & {"owner", "admin", "office"}:
        pass
    elif "instructor" in r:
        stmt = stmt.filter(Payment.collector_member_id == m.id)
    elif "student" in r:
        stmt = stmt.filter(Payment.learner_id == m.id)
    elif "parent" in r:
        linked = list(
            db.scalars(
                select(Guardian.learner_id).filter_by(
                    school_id=school_id, parent_id=m.id, active=True
                )
            ).all()
        )
        stmt = stmt.filter(Payment.learner_id.in_(linked)) if linked else stmt.filter(False)
    else:
        require(False, 403, "Access denied")

    rows = db.scalars(stmt.order_by(Payment.received_at.desc()).limit(100)).all()
    return {
        "items": [
            {
                "id": str(p.id),
                "receipt_number": p.receipt_number,
                "learner_id": str(p.learner_id),
                "invoice_id": str(p.invoice_id) if p.invoice_id else None,
                "amount_paise": p.amount_paise,
                "allocated_paise": p.allocated_paise,
                "unapplied_paise": p.unapplied_paise,
                "method": p.method,
                "source": p.source,
                "confirmation_status": p.confirmation_status,
                "received_at": p.received_at,
                "collector_member_id": str(p.collector_member_id) if p.collector_member_id else None,
            }
            for p in rows
        ]
    }


@router.get("/schools/{school_id}/payments/{payment_id}/receipt/data")
def get_payment_receipt_data(school_id: UUID, payment_id: UUID, db: DB, m: Member):
    require(m.school_id == school_id, 403, "Access denied")
    pmt = db.scalar(select(Payment).filter_by(school_id=school_id, id=payment_id))
    require(pmt is not None, 404, "Payment not found")
    require(_can_access_learner_finance(db, m, pmt.learner_id), 403, "Access denied")
    cfg = _get_or_create_billing_config(db, school_id)
    inv = (
        db.scalar(select(Invoice).filter_by(school_id=school_id, id=pmt.invoice_id))
        if pmt.invoice_id
        else None
    )
    lr = db.scalar(select(Learner).filter_by(school_id=school_id, member_id=pmt.learner_id))
    lr_user = db.scalar(
        select(User)
        .join(Membership, Membership.user_id == User.id)
        .filter(Membership.school_id == school_id, Membership.id == pmt.learner_id)
    )
    collector_name = None
    if pmt.collector_member_id:
        collector_name = db.scalar(
            select(User.name)
            .join(Membership, Membership.user_id == User.id)
            .filter(Membership.school_id == school_id, Membership.id == pmt.collector_member_id)
        )
    return {
        "payment_id": str(pmt.id),
        "receipt_number": pmt.receipt_number,
        "invoice_id": str(inv.id) if inv else None,
        "invoice_number": inv.invoice_number if inv else None,
        "learner_id": str(pmt.learner_id),
        "learner_name": (lr.display_name if lr and lr.display_name else (lr_user.name if lr_user else None)),
        "amount_paise": pmt.amount_paise,
        "allocated_paise": pmt.allocated_paise,
        "unapplied_paise": pmt.unapplied_paise,
        "currency": pmt.currency,
        "method": pmt.method,
        "source": pmt.source,
        "confirmation_status": pmt.confirmation_status,
        "received_at": pmt.received_at,
        "external_reference": pmt.external_reference,
        "gateway_payment_id": pmt.gateway_payment_id,
        "collector_name": collector_name,
        "notes": pmt.notes,
        "school_name": cfg.trading_name or cfg.legal_name or "Driving School",
        "invoice_total_paise": inv.total_paise if inv else None,
        "invoice_paid_paise": inv.paid_paise if inv else None,
        "invoice_outstanding_paise": max(0, inv.total_paise - inv.paid_paise) if inv else None,
    }


@router.get("/schools/{school_id}/payments/{payment_id}/receipt", response_class=HTMLResponse)
def get_payment_receipt_html(school_id: UUID, payment_id: UUID, db: DB, m: Member):
    data = get_payment_receipt_data(school_id, payment_id, db, m)
    ref = data["gateway_payment_id"] or data["external_reference"] or "—"
    return HTMLResponse(
        f"<html><body><h1>{escape(data['school_name'])} — Receipt {escape(data['receipt_number'])}</h1>"
        f"<p>Invoice: {escape(data['invoice_number'] or '—')} · Learner: {escape(data['learner_name'] or '—')}</p>"
        f"<p>Amount: ₹{data['amount_paise'] / 100:.2f} · Method: {escape(data['method'])} ({escape(data['source'])})</p>"
        f"<p>Date: {data['received_at'].isoformat()} · Reference: {escape(ref)}</p>"
        f"<p>Collected by: {escape(data['collector_name'] or 'Online / Office')} · Status: {escape(data['confirmation_status'])}</p>"
        f"</body></html>"
    )


@router.get("/schools/{school_id}/invoices/{invoice_id}/statement")
def get_invoice_statement(school_id: UUID, invoice_id: UUID, db: DB, m: Member):
    detail = get_invoice_detail(school_id, invoice_id, db, m)
    return {
        "invoice": detail["invoice"],
        "payments": detail["payments"],
        "adjustments": detail["adjustments"],
        "generated_at": datetime.now(timezone.utc),
    }


@router.get("/schools/{school_id}/cash-custody")
def get_cash_custody(school_id: UUID, db: DB, m: Member):
    require(m.school_id == school_id, 403, "Access denied")
    _require_perm(db, m, "finance.collect")
    r = roles(db, m)
    is_office = bool(r & {"owner", "admin", "office"})

    cash_stmt = select(Payment).filter_by(school_id=school_id, method="cash")
    if not is_office:
        cash_stmt = cash_stmt.filter(Payment.collector_member_id == m.id)
    cash_pmts = db.scalars(cash_stmt.order_by(Payment.received_at.desc())).all()

    handed_items = db.scalars(
        select(CashHandoverItem).filter_by(school_id=school_id)
    ).all()
    handed_map = {it.payment_id: it.handover_id for it in handed_items}

    handover_stmt = select(CashHandover).filter_by(school_id=school_id)
    if not is_office:
        handover_stmt = handover_stmt.filter(CashHandover.collector_member_id == m.id)
    handovers = db.scalars(handover_stmt.order_by(CashHandover.submitted_at.desc())).all()

    unhanded = [p for p in cash_pmts if p.id not in handed_map]
    held_paise = sum(p.amount_paise for p in unhanded)
    awaiting_paise = sum(h.expected_paise for h in handovers if h.status == "SUBMITTED")
    reconciled_paise = sum(h.actual_paise or 0 for h in handovers if h.status == "RECONCILED")

    return {
        "cash_held_paise": held_paise,
        "awaiting_confirmation_paise": awaiting_paise,
        "reconciled_paise": reconciled_paise,
        "unhanded_payments": [
            {
                "id": str(p.id),
                "receipt_number": p.receipt_number,
                "amount_paise": p.amount_paise,
                "received_at": p.received_at,
            }
            for p in unhanded
        ],
        "handovers": [
            {
                "id": str(h.id),
                "collector_member_id": str(h.collector_member_id),
                "expected_paise": h.expected_paise,
                "actual_paise": h.actual_paise,
                "difference_paise": h.difference_paise,
                "status": h.status,
                "remarks": h.remarks,
                "submitted_at": h.submitted_at,
            }
            for h in handovers
        ],
    }


@router.post("/schools/{school_id}/cash-handovers", status_code=201)
def submit_cash_handover(
    school_id: UUID,
    data: CashHandoverCreateInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    require(m.school_id == school_id, 403, "Access denied")
    _require_perm(db, m, "finance.collect")
    pmts = db.scalars(
        select(Payment).filter(
            Payment.school_id == school_id,
            Payment.id.in_(data.payment_ids),
            Payment.method == "cash",
        )
    ).all()
    require(len(pmts) == len(set(data.payment_ids)), 404, "Some cash payments were not found")
    for p in pmts:
        require(p.collector_member_id == m.id, 403, "Can only hand over your own collected cash")
        already = db.scalar(
            select(CashHandoverItem.id).filter_by(school_id=school_id, payment_id=p.id)
        )
        require(already is None, 409, f"Payment {p.receipt_number} is already in a handover")

    expected = sum(p.amount_paise for p in pmts)
    ho = CashHandover(
        school_id=school_id,
        collector_member_id=m.id,
        expected_paise=expected,
        status="SUBMITTED",
        remarks=data.remarks,
    )
    db.add(ho)
    db.flush()
    for p in pmts:
        db.add(
            CashHandoverItem(
                school_id=school_id,
                handover_id=ho.id,
                payment_id=p.id,
                amount_paise=p.amount_paise,
            )
        )
    audit(db, "finance.cash_handover_submitted", ho, actor, school_id, expected_paise=expected)
    return {"id": str(ho.id), "expected_paise": expected, "status": ho.status}


@router.post("/schools/{school_id}/cash-handovers/{handover_id}/reconcile")
def reconcile_cash_handover(
    school_id: UUID,
    handover_id: UUID,
    data: CashHandoverReconcileInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    require(m.school_id == school_id, 403, "Access denied")
    _require_perm(db, m, "finance.manage")
    ho = db.scalar(
        select(CashHandover)
        .filter_by(school_id=school_id, id=handover_id)
        .with_for_update()
    )
    require(ho is not None, 404, "Cash handover not found")
    require(ho.status == "SUBMITTED", 409, f"Handover is already {ho.status}")
    r = roles(db, m)
    if not (r & {"owner", "admin"}):
        require(ho.collector_member_id != m.id, 403, "Cannot reconcile your own cash handover")

    ho.receiver_member_id = m.id
    ho.actual_paise = data.actual_paise
    ho.difference_paise = data.actual_paise - ho.expected_paise
    ho.status = "RECONCILED" if ho.difference_paise == 0 else "DISCREPANCY"
    ho.reconciled_at = datetime.now(timezone.utc)
    if data.remarks:
        ho.remarks = data.remarks
    audit(
        db,
        "finance.cash_handover_reconciled",
        ho,
        actor,
        school_id,
        status=ho.status,
        difference_paise=ho.difference_paise,
    )
    return {
        "id": str(ho.id),
        "status": ho.status,
        "difference_paise": ho.difference_paise,
    }


@router.post("/schools/{school_id}/payments/{payment_id}/refunds", status_code=201)
def create_refund(
    school_id: UUID,
    payment_id: UUID,
    data: RefundCreateInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    require(m.school_id == school_id, 403, "Access denied")
    _require_perm(db, m, "finance.manage")
    pmt = db.scalar(
        select(Payment).filter_by(school_id=school_id, id=payment_id).with_for_update()
    )
    require(pmt is not None, 404, "Payment not found")
    already_ref = (
        db.scalar(
            select(func.coalesce(func.sum(Refund.amount_paise), 0)).filter(
                Refund.school_id == school_id,
                Refund.payment_id == pmt.id,
                Refund.status == "PROCESSED",
            )
        )
        or 0
    )
    refundable = pmt.amount_paise - int(already_ref)
    require(data.amount_paise <= refundable, 409, "Refund exceeds remaining refundable amount")

    gw_refund_id = None
    if pmt.source == "razorpay" and pmt.gateway_payment_id:
        gw = get_payment_gateway()
        try:
            res = gw.create_refund(pmt.gateway_payment_id, data.amount_paise, {"reason": data.reason})
            gw_refund_id = res.get("id")
        except PaymentGatewayError as exc:
            require(False, exc.status_code, str(exc))

    ref = Refund(
        school_id=school_id,
        payment_id=pmt.id,
        invoice_id=pmt.invoice_id,
        amount_paise=data.amount_paise,
        reason=data.reason,
        method=pmt.method,
        status="PROCESSED",
        gateway_refund_id=gw_refund_id,
        requested_by_member_id=m.id,
        approved_by_member_id=m.id,
        processed_at=datetime.now(timezone.utc),
    )
    db.add(ref)
    db.flush()

    if pmt.invoice_id:
        inv = db.scalar(
            select(Invoice).filter_by(school_id=school_id, id=pmt.invoice_id).with_for_update()
        )
        if inv:
            inv.refunded_paise += data.amount_paise
            inv.paid_paise = max(0, inv.paid_paise - min(data.amount_paise, inv.paid_paise))

    total_ref = int(already_ref) + data.amount_paise
    pmt.confirmation_status = (
        "REFUNDED" if total_ref >= pmt.amount_paise else "PARTIALLY_REFUNDED"
    )
    clearing = "1010_CASH_ON_HAND" if pmt.method == "cash" else "1020_GATEWAY_BANK"
    _post_journal(
        db,
        school_id,
        "refund",
        ref.id,
        f"Refund for {pmt.receipt_number}",
        [("4900_REFUNDS", data.amount_paise, 0), (clearing, 0, data.amount_paise)],
    )
    audit(db, "finance.refund_processed", ref, actor, school_id, amount_paise=data.amount_paise)
    return {"id": str(ref.id), "status": ref.status, "gateway_refund_id": gw_refund_id}


@router.get("/schools/{school_id}/finance/reports")
def finance_reports(
    school_id: UUID,
    db: DB,
    m: Member,
    period: Literal["today", "week", "month", "all"] = "month",
):
    require(m.school_id == school_id, 403, "Access denied")
    _require_perm(db, m, "finance.read")
    today = date.today()
    start_d = None
    if period == "today":
        start_d = today
    elif period == "week":
        start_d = today - timedelta(days=7)
    elif period == "month":
        start_d = today.replace(day=1)

    inv_stmt = select(Invoice).filter_by(school_id=school_id)
    pmt_stmt = select(Payment).filter_by(school_id=school_id)
    exp_stmt = select(VehicleExpense).filter_by(school_id=school_id)
    if start_d is not None:
        start_dt = datetime.combine(start_d, datetime.min.time(), tzinfo=timezone.utc)
        inv_stmt = inv_stmt.filter(Invoice.issue_date >= start_d)
        pmt_stmt = pmt_stmt.filter(Payment.received_at >= start_dt)
        exp_stmt = exp_stmt.filter(VehicleExpense.occurred_at >= start_dt)

    invs = db.scalars(inv_stmt).all()
    pmts = db.scalars(pmt_stmt).all()
    exps = db.scalars(exp_stmt).all()
    earnings = db.scalars(
        select(InstructorEarning).filter(
            InstructorEarning.school_id == school_id,
            InstructorEarning.status.in_(["CALCULATED", "APPROVED"]),
        )
    ).all()
    handovers_pending = db.scalars(
        select(CashHandover).filter_by(school_id=school_id, status="SUBMITTED")
    ).all()

    by_method: dict[str, int] = {}
    for p in pmts:
        by_method[p.method] = by_method.get(p.method, 0) + p.amount_paise

    return {
        "period": period,
        "accounting_basis": "cash_and_accrual_separated",
        "total_invoiced_paise": sum(i.total_paise for i in invs if i.document_status != "VOID"),
        "total_collected_paise": sum(p.amount_paise for p in pmts),
        "outstanding_receivables_paise": sum(
            max(0, i.total_paise - i.paid_paise) for i in invs if i.document_status != "VOID"
        ),
        "overdue_paise": sum(
            max(0, i.total_paise - i.paid_paise)
            for i in invs
            if _derive_payment_status(i) == "overdue"
        ),
        "govt_fee_invoiced_paise": sum(i.govt_fee_paise for i in invs if i.document_status != "VOID"),
        "refunded_paise": sum(i.refunded_paise for i in invs),
        "cash_awaiting_handover_paise": sum(h.expected_paise for h in handovers_pending),
        "vehicle_expenses_paise": sum(e.amount_paise for e in exps),
        "compensation_payable_paise": sum(er.amount_paise for er in earnings),
        "by_method": by_method,
    }


@router.post("/schools/{school_id}/finance/backfill-invoices")
def backfill_enrollment_invoices(
    school_id: UUID,
    db: DB,
    m: Member,
    actor: Actor,
):
    require(m.school_id == school_id, 403, "Access denied")
    require(roles(db, m) & {"owner", "admin"}, 403, "Only owner or admin can backfill invoices")
    enrs = db.scalars(
        select(Enrollment).filter(
            Enrollment.school_id == school_id,
            Enrollment.status.in_(["ACTIVE", "COMPLETED"]),
        )
    ).all()
    created = 0
    skipped = 0
    for enr in enrs:
        idem = f"enr:{enr.id}"
        existing = db.scalar(
            select(Invoice).filter_by(school_id=school_id, idempotency_key=idem)
        )
        if existing:
            skipped += 1
            continue
        generate_enrollment_invoice(
            school_id,
            enr.id,
            EnrollmentInvoiceInput(),
            db,
            m,
            actor,
        )
        created += 1
    return {"created_count": created, "skipped_count": skipped}
