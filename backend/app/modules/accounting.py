from datetime import date, datetime, time, timezone
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.core.pagination import paginate_scalars
from app.core.permissions import Actor, Member, roles
from app.core.security import audit, require
from app.db.models import (
    FinancialAdjustment,
    FinancialJournalEntry,
    FinancialJournalLine,
    Invoice,
    SchoolExtension,
)
from app.db.session import DB
from app.modules.finance import _post_journal

router = APIRouter(prefix="/schools/{school_id}/accounting")


def _require_accounting_access(db: DB, m: Member) -> None:
    ext = db.scalar(
        select(SchoolExtension).filter_by(
            school_id=m.school_id, extension_id="accounting_advanced", enabled=True
        )
    )
    require(ext is not None, 403, "Advanced Accounting extension is not enabled")
    r = roles(db, m)
    require(
        bool(r & {"owner", "admin"}),
        403,
        "Advanced accounting restricted to owner or admin",
    )


class CreditNoteInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    invoice_id: UUID
    amount_paise: int = Field(gt=0)
    reason: str = Field(min_length=3, max_length=300)


@router.get("/trial-balance")
def get_trial_balance(
    db: DB,
    m: Member,
    date_from: date | None = Query(None),
    date_to: date | None = Query(None),
):
    _require_accounting_access(db, m)
    stmt = (
        select(
            FinancialJournalLine.account_code,
            func.coalesce(func.sum(FinancialJournalLine.debit_paise), 0),
            func.coalesce(func.sum(FinancialJournalLine.credit_paise), 0),
        )
        .join(
            FinancialJournalEntry,
            (FinancialJournalEntry.school_id == FinancialJournalLine.school_id)
            & (FinancialJournalEntry.id == FinancialJournalLine.entry_id),
        )
        .filter(FinancialJournalLine.school_id == m.school_id)
    )
    if date_from:
        stmt = stmt.filter(
            FinancialJournalEntry.posted_at
            >= datetime.combine(date_from, time.min, tzinfo=timezone.utc)
        )
    if date_to:
        stmt = stmt.filter(
            FinancialJournalEntry.posted_at
            <= datetime.combine(date_to, time.max, tzinfo=timezone.utc)
        )
    rows = db.execute(
        stmt.group_by(FinancialJournalLine.account_code).order_by(
            FinancialJournalLine.account_code.asc()
        )
    ).all()
    items = [
        {
            "account_code": acct,
            "debit_paise": int(dr),
            "credit_paise": int(cr),
            "net_paise": int(dr) - int(cr),
        }
        for acct, dr, cr in rows
    ]
    return {
        "items": items,
        "total_debit_paise": sum(i["debit_paise"] for i in items),
        "total_credit_paise": sum(i["credit_paise"] for i in items),
    }


@router.get("/gst-summary")
def get_gst_summary(db: DB, m: Member):
    _require_accounting_access(db, m)
    invs = db.scalars(
        select(Invoice).filter(
            Invoice.school_id == m.school_id,
            Invoice.document_status != "VOID",
        )
    ).all()
    return {
        "invoice_count": len(invs),
        "taxable_paise": sum(i.subtotal_paise - i.discount_paise for i in invs),
        "tax_paise": sum(i.tax_paise for i in invs),
        "govt_fee_paise": sum(i.govt_fee_paise for i in invs),
        "total_invoiced_paise": sum(i.total_paise for i in invs),
    }


@router.get("/journal-entries")
def list_journal_entries(
    db: DB,
    m: Member,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
):
    _require_accounting_access(db, m)
    rows, meta = paginate_scalars(
        db,
        select(FinancialJournalEntry)
        .filter_by(school_id=m.school_id)
        .order_by(FinancialJournalEntry.posted_at.desc()),
        page=page,
        page_size=page_size,
    )
    entry_ids = [r.id for r in rows]
    lines_by_entry: dict[UUID, list[dict]] = {}
    if entry_ids:
        for ln in db.scalars(
            select(FinancialJournalLine).filter(
                FinancialJournalLine.school_id == m.school_id,
                FinancialJournalLine.entry_id.in_(entry_ids),
            )
        ).all():
            lines_by_entry.setdefault(ln.entry_id, []).append(
                {
                    "account_code": ln.account_code,
                    "debit_paise": ln.debit_paise,
                    "credit_paise": ln.credit_paise,
                }
            )
    return {
        "items": [
            {
                "id": str(e.id),
                "source_type": e.source_type,
                "source_id": str(e.source_id),
                "description": e.description,
                "posted_at": e.posted_at,
                "lines": lines_by_entry.get(e.id, []),
            }
            for e in rows
        ],
        **meta,
    }


@router.post("/credit-notes", status_code=201)
def create_credit_note(data: CreditNoteInput, db: DB, m: Member, actor: Actor):
    _require_accounting_access(db, m)
    inv = db.scalar(
        select(Invoice).filter_by(school_id=m.school_id, id=data.invoice_id)
    )
    require(inv is not None, 404, "Invoice not found")
    require(inv.document_status != "VOID", 409, "Cannot issue credit note on void invoice")
    outstanding = max(0, inv.total_paise - inv.paid_paise)
    require(
        data.amount_paise <= outstanding,
        422,
        "Credit note cannot exceed outstanding invoice balance",
    )
    adj = FinancialAdjustment(
        school_id=m.school_id,
        learner_id=inv.learner_id,
        invoice_id=inv.id,
        adjustment_type="CREDIT_NOTE",
        amount_paise=data.amount_paise,
        reason=data.reason.strip(),
        created_by_member_id=m.id,
    )
    db.add(adj)
    db.flush()
    inv.discount_paise += data.amount_paise
    inv.total_paise = max(0, inv.total_paise - data.amount_paise)
    _post_journal(
        db,
        m.school_id,
        "credit_note",
        adj.id,
        f"Credit note on {inv.invoice_number}: {data.reason.strip()}",
        [
            ("4000_TRAINING_REVENUE", data.amount_paise, 0),
            ("1100_ACCOUNTS_RECEIVABLE", 0, data.amount_paise),
        ],
    )
    audit(
        db,
        "accounting.credit_note_issued",
        adj,
        actor,
        m.school_id,
        invoice_number=inv.invoice_number,
        amount_paise=data.amount_paise,
    )
    return {"id": str(adj.id), "invoice_total_paise": inv.total_paise}
