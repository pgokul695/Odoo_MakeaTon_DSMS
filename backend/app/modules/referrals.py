from secrets import token_hex
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.core.pagination import paginate_rows, resolve_sort

from app.core.permissions import Actor, Member, roles
from app.core.security import audit, require
from app.db.models import Enquiry, Enrollment, Membership, ReferralCode, User
from app.db.session import DB

router = APIRouter(prefix="/schools/{school_id}/referrals")


class ReferralCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(min_length=1, max_length=100)
    code: str | None = Field(None, min_length=3, max_length=32)
    source_type: Literal["instructor", "student", "parent", "office", "campaign"] | None = None


class ReferralUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str | None = Field(None, min_length=1, max_length=100)
    active: bool | None = None


@router.get("/paged")
def list_referrals_paged(
    db: DB,
    m: Member,
    q: str = Query("", max_length=120),
    active_only: bool = Query(False),
    sort_by: Literal["created", "code", "label"] = Query("created"),
    sort_dir: Literal["asc", "desc"] = Query("desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
):
    r = roles(db, m)
    privileged = bool(r & {"owner", "admin", "office"})
    stmt = (
        select(ReferralCode, Membership, User)
        .join(
            Membership,
            (Membership.school_id == ReferralCode.school_id)
            & (Membership.id == ReferralCode.owner_member_id),
        )
        .join(User, User.id == Membership.user_id)
        .filter(ReferralCode.school_id == m.school_id)
    )
    if not privileged:
        stmt = stmt.filter(ReferralCode.owner_member_id == m.id)
    if active_only:
        stmt = stmt.filter(ReferralCode.active.is_(True))
    if q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.filter((ReferralCode.code.ilike(pat)) | (ReferralCode.label.ilike(pat)) | (User.name.ilike(pat)))
    p_col, s_col = resolve_sort(
        sort_by,
        sort_dir,
        {"created": ReferralCode.created, "code": ReferralCode.code, "label": ReferralCode.label},
        "created",
        ReferralCode.id,
    )
    rows, meta = paginate_rows(db, stmt.order_by(p_col, s_col), page=page, page_size=page_size)
    return {
        "items": [
            {
                "id": str(ref.id),
                "code": ref.code,
                "label": ref.label,
                "source_type": ref.source_type,
                "owner_name": owner_user.name,
                "active": ref.active,
                "created": ref.created,
            }
            for ref, _, owner_user in rows
        ],
        **meta,
    }


@router.get("")
def list_referrals(db: DB, m: Member):
    r = roles(db, m)
    privileged = bool(r & {"owner", "admin", "office"})
    stmt = (
        select(ReferralCode, Membership, User)
        .join(
            Membership,
            (Membership.school_id == ReferralCode.school_id)
            & (Membership.id == ReferralCode.owner_member_id),
        )
        .join(User, User.id == Membership.user_id)
        .filter(ReferralCode.school_id == m.school_id)
    )
    if not privileged:
        stmt = stmt.filter(ReferralCode.owner_member_id == m.id)
    rows = db.execute(stmt.order_by(ReferralCode.created.desc())).all()

    items = []
    for ref, _, owner_user in rows:
        attributed = int(
            db.scalar(
                select(func.count(Enquiry.id)).filter_by(
                    school_id=m.school_id, referral_code_id=ref.id
                )
            )
            or 0
        )
        converted = int(
            db.scalar(
                select(func.count(Enrollment.id)).filter(
                    Enrollment.school_id == m.school_id,
                    Enrollment.referral_code_id == ref.id,
                    Enrollment.status != "CANCELLED",
                )
            )
            or 0
        )
        items.append(
            {
                "id": str(ref.id),
                "code": ref.code,
                "label": ref.label,
                "source_type": ref.source_type,
                "active": ref.active,
                "owner_member_id": str(ref.owner_member_id),
                "owner_name": owner_user.name,
                "attributed_enquiries": attributed,
                "converted_enrollments": converted,
                "conversion_rate": round(converted / attributed, 4)
                if attributed > 0
                else 0.0,
                "created": ref.created,
            }
        )
    return {"items": items}


@router.post("", status_code=201)
def create_referral(data: ReferralCreate, db: DB, m: Member, actor: Actor):
    r = roles(db, m)
    default_source = (
        "office"
        if r & {"owner", "admin", "office"}
        else ("instructor" if "instructor" in r else ("parent" if "parent" in r else "student"))
    )
    source_type = data.source_type or default_source
    if source_type == "campaign":
        require(r & {"owner", "admin", "office"}, 403, "Only staff can create campaign referrals")
    code = (data.code or f"REF-{token_hex(3)}").strip().upper()
    existing = db.scalar(
        select(ReferralCode).filter_by(school_id=m.school_id, code=code)
    )
    require(existing is None, 409, "Referral code already exists in this school")
    ref = ReferralCode(
        school_id=m.school_id,
        owner_member_id=m.id,
        code=code,
        source_type=source_type,
        label=data.label.strip(),
    )
    db.add(ref)
    audit(db, "referral.created", ref, actor, m.school_id, code=code)
    return {"id": str(ref.id), "code": ref.code}


@router.patch("/{referral_id}")
def update_referral(
    referral_id: UUID,
    data: ReferralUpdate,
    db: DB,
    m: Member,
    actor: Actor,
):
    ref = db.scalar(
        select(ReferralCode).filter_by(school_id=m.school_id, id=referral_id)
    )
    require(ref is not None, 404, "Referral code unavailable")
    r = roles(db, m)
    require(
        ref.owner_member_id == m.id or bool(r & {"owner", "admin", "office"}),
        403,
        "Cannot modify this referral code",
    )
    if data.label is not None:
        ref.label = data.label.strip()
    if data.active is not None:
        ref.active = data.active
    audit(db, "referral.updated", ref, actor, m.school_id)
    return {"ok": True}


@router.get("/stats")
def referral_stats(db: DB, m: Member):
    r = roles(db, m)
    privileged = bool(r & {"owner", "admin", "office"})
    code_filter = [ReferralCode.school_id == m.school_id]
    if not privileged:
        code_filter.append(ReferralCode.owner_member_id == m.id)

    code_ids = db.scalars(select(ReferralCode.id).filter(*code_filter)).all()
    active_links = int(
        db.scalar(
            select(func.count(ReferralCode.id)).filter(
                *code_filter, ReferralCode.active.is_(True)
            )
        )
        or 0
    )
    if not code_ids:
        return {
            "active_links": 0,
            "total_attributed_enquiries": 0,
            "converted_enquiries": 0,
            "conversion_rate": 0.0,
        }

    total_attributed = int(
        db.scalar(
            select(func.count(Enquiry.id)).filter(
                Enquiry.school_id == m.school_id,
                Enquiry.referral_code_id.in_(code_ids),
            )
        )
        or 0
    )
    converted = int(
        db.scalar(
            select(func.count(Enquiry.id)).filter(
                Enquiry.school_id == m.school_id,
                Enquiry.referral_code_id.in_(code_ids),
                Enquiry.status == "CONVERTED",
            )
        )
        or 0
    )
    return {
        "active_links": active_links,
        "total_attributed_enquiries": total_attributed,
        "converted_enquiries": converted,
        "conversion_rate": round(converted / total_attributed, 4)
        if total_attributed > 0
        else 0.0,
    }
