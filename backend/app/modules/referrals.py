from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, func, select

from app.core.pagination import paginate_rows, resolve_sort
from app.core.permissions import Actor, Member, roles
from app.core.referral_codes import create_unique_referral_code, generate_random_key
from app.core.security import audit, require
from app.db.models import Enquiry, Enrollment, InterestForm, Membership, ReferralCode, School, User
from app.db.session import DB

router = APIRouter()


class ReferralCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(min_length=1, max_length=100)
    mode: Literal["auto", "custom"] = "auto"
    word: str | None = Field(default=None, max_length=40)
    number: str | None = Field(default=None, max_length=12)
    random_key: str | None = Field(default=None, max_length=12)
    source_type: Literal["instructor", "student", "parent", "office", "campaign"] | None = None


class ReferralUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str | None = Field(None, min_length=1, max_length=100)
    active: bool | None = None


@router.get("/schools/{school_id}/referrals/preview-key")
def preview_referral_key(school_id: UUID, db: DB, m: Member, mode: Literal["auto", "custom"] = Query("custom")):
    require(m.school_id == school_id, 403, "Access denied")
    return {"random_key": generate_random_key(6 if mode == "custom" else 8)}


@router.get("/schools/{school_id}/referrals/paged")
def list_referrals_paged(
    school_id: UUID,
    db: DB,
    m: Member,
    q: str = Query("", max_length=120),
    active_only: bool = Query(False),
    sort_by: Literal["created", "code", "label"] = Query("created"),
    sort_dir: Literal["asc", "desc"] = Query("desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
):
    require(m.school_id == school_id, 403, "Access denied")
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
        stmt = stmt.filter(
            (ReferralCode.code.ilike(pat)) | (ReferralCode.label.ilike(pat)) | (User.name.ilike(pat))
        )
    p_col, s_col = resolve_sort(
        sort_by,
        sort_dir,
        {"created": ReferralCode.created, "code": ReferralCode.code, "label": ReferralCode.label},
        "created",
        ReferralCode.id,
    )
    rows, meta = paginate_rows(db, stmt.order_by(p_col, s_col), page=page, page_size=page_size)
    ref_ids = [ref.id for ref, _, _ in rows]

    enq_counts: dict[UUID, int] = {}
    conv_counts: dict[UUID, int] = {}
    if ref_ids:
        enq_counts = dict(
            db.execute(
                select(Enquiry.referral_code_id, func.count(Enquiry.id))
                .filter(Enquiry.school_id == m.school_id, Enquiry.referral_code_id.in_(ref_ids))
                .group_by(Enquiry.referral_code_id)
            ).all()
        )
        conv_counts = dict(
            db.execute(
                select(
                    Enrollment.referral_code_id,
                    func.sum(case((Enrollment.status != "CANCELLED", 1), else_=0)),
                )
                .filter(Enrollment.school_id == m.school_id, Enrollment.referral_code_id.in_(ref_ids))
                .group_by(Enrollment.referral_code_id)
            ).all()
        )

    return {
        "items": [
            {
                "id": str(ref.id),
                "code": ref.code,
                "label": ref.label,
                "source_type": ref.source_type,
                "owner_name": owner_user.name,
                "active": ref.active,
                "created": ref.created.isoformat(),
                "attributed_enquiries": int(enq_counts.get(ref.id, 0) or 0),
                "converted_enrollments": int(conv_counts.get(ref.id, 0) or 0),
                "conversion_rate": round(
                    int(conv_counts.get(ref.id, 0) or 0) / int(enq_counts.get(ref.id, 0)),
                    4,
                )
                if enq_counts.get(ref.id, 0)
                else 0.0,
            }
            for ref, _, owner_user in rows
        ],
        **meta,
    }


@router.get("/schools/{school_id}/referrals")
def list_referrals(school_id: UUID, db: DB, m: Member):
    require(m.school_id == school_id, 403, "Access denied")
    return list_referrals_paged(school_id, db, m, page=1, page_size=100)


@router.post("/schools/{school_id}/referrals", status_code=201)
def create_referral(school_id: UUID, data: ReferralCreate, db: DB, m: Member, actor: Actor):
    require(m.school_id == school_id, 403, "Access denied")
    r = roles(db, m)
    default_source = (
        "office"
        if r & {"owner", "admin", "office"}
        else ("instructor" if "instructor" in r else ("parent" if "parent" in r else "student"))
    )
    source_type = data.source_type or default_source
    if source_type == "campaign" or data.mode == "custom":
        require(r & {"owner", "admin", "office"}, 403, "Only office staff or admins can create custom/campaign referral codes")

    code = create_unique_referral_code(
        db,
        m.school_id,
        mode=data.mode,
        word=data.word,
        number=data.number,
        random_key=data.random_key,
    )
    ref = ReferralCode(
        school_id=m.school_id,
        owner_member_id=m.id,
        code=code,
        source_type=source_type,
        label=data.label.strip(),
    )
    db.add(ref)
    audit(db, "referral.created", ref, actor, m.school_id, code=code, mode=data.mode)
    return {"id": str(ref.id), "code": ref.code}


@router.patch("/schools/{school_id}/referrals/{referral_id}")
def update_referral(
    school_id: UUID,
    referral_id: UUID,
    data: ReferralUpdate,
    db: DB,
    m: Member,
    actor: Actor,
):
    require(m.school_id == school_id, 403, "Access denied")
    ref = db.scalar(select(ReferralCode).filter_by(school_id=m.school_id, id=referral_id))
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


@router.get("/schools/{school_id}/referrals/stats")
def referral_stats(school_id: UUID, db: DB, m: Member):
    require(m.school_id == school_id, 403, "Access denied")
    r = roles(db, m)
    privileged = bool(r & {"owner", "admin", "office"})
    code_filter = [ReferralCode.school_id == m.school_id]
    if not privileged:
        code_filter.append(ReferralCode.owner_member_id == m.id)

    code_ids = db.scalars(select(ReferralCode.id).filter(*code_filter)).all()
    active_links = int(
        db.scalar(select(func.count(ReferralCode.id)).filter(*code_filter, ReferralCode.active.is_(True)))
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
                Enquiry.school_id == m.school_id, Enquiry.referral_code_id.in_(code_ids)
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
        "conversion_rate": round(converted / total_attributed, 4) if total_attributed > 0 else 0.0,
    }


@router.get("/public/referrals/{code}")
def resolve_public_referral(code: str, db: DB):
    ref = db.scalar(
        select(ReferralCode).filter(
            func.lower(ReferralCode.code) == code.strip().lower(),
            ReferralCode.active.is_(True),
        )
    )
    require(ref is not None, 404, "Referral link is invalid or inactive")
    school = db.scalar(select(School).filter_by(id=ref.school_id))
    require(school is not None, 404, "School not found")
    form = db.scalar(
        select(InterestForm)
        .filter_by(school_id=school.id, status="published")
        .order_by(InterestForm.created.asc())
    )
    require(form is not None, 404, "No published expression of interest form available for this school")
    return {
        "school_slug": school.slug,
        "school_name": school.name,
        "form_slug": form.slug,
        "referral_code": ref.code,
        "label": ref.label,
    }
