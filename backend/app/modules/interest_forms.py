from datetime import date, datetime, timedelta
from hashlib import sha256
import re
from secrets import token_hex
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select

from app.core.contact_validation import (
    validate_and_normalize_email,
    validate_and_normalize_phone,
)
from app.core.pagination import paginate_scalars, resolve_sort
from app.core.permissions import Actor, Member, roles
from app.core.preferences import normalize_gender, validate_preference_eligibility
from app.core.security import audit, now, require
from app.core.vehicle_compatibility import (
    eligible_vehicle_categories_for_course,
    resolve_course_compatible_vehicle_interest,
)
from app.db.models import (
    Course,
    Enquiry,
    EnquiryStatusHistory,
    InterestForm,
    InterestFormSubmission,
    Membership,
    Notification,
    ReferralCode,
    Role,
    School,
    User,
)
from app.db.session import DB
from app.integrations.email import send_transactional_email
from app.modules.notifications import notify

router = APIRouter()

ALLOWED_FIELD_KEYS = (
    "full_name",
    "phone",
    "email",
    "interested_course",
    "preferred_vehicle_category",
    "preferred_lesson_time",
    "preferred_start_date",
    "locality_pickup_area",
    "preferred_contact_method",
    "previous_driving_experience",
    "gender",
    "instructor_preference",
    "additional_notes",
    "guardian_contact",
)

UNSAFE_PATTERN = re.compile(r"(<\s*script|javascript:|onerror\s*=|onload\s*=|<\s*iframe)", re.I)
SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def default_fields_config() -> list[dict]:
    return [
        {"key": "full_name", "label": "Full name", "enabled": True, "required": True, "order": 1, "hint": ""},
        {"key": "phone", "label": "Phone number", "enabled": True, "required": True, "order": 2, "hint": "10-digit mobile number"},
        {"key": "email", "label": "Email address", "enabled": True, "required": False, "order": 3, "hint": "For booking confirmation"},
        {"key": "interested_course", "label": "Interested course", "enabled": True, "required": False, "order": 4, "hint": ""},
        {"key": "preferred_vehicle_category", "label": "Preferred vehicle category", "enabled": True, "required": False, "order": 5, "hint": ""},
        {"key": "preferred_lesson_time", "label": "Preferred lesson time", "enabled": True, "required": False, "order": 6, "hint": "e.g. Morning 7–9 AM"},
        {"key": "preferred_start_date", "label": "Preferred start date", "enabled": False, "required": False, "order": 7, "hint": ""},
        {"key": "locality_pickup_area", "label": "Locality / pickup area", "enabled": True, "required": False, "order": 8, "hint": ""},
        {"key": "preferred_contact_method", "label": "Preferred contact method", "enabled": False, "required": False, "order": 9, "hint": ""},
        {"key": "previous_driving_experience", "label": "Previous driving experience", "enabled": False, "required": False, "order": 10, "hint": ""},
        {"key": "guardian_contact", "label": "Parent / guardian contact", "enabled": False, "required": False, "order": 11, "hint": ""},
        {"key": "gender", "label": "Learner gender", "enabled": False, "required": False, "order": 12, "hint": "Optional"},
        {"key": "instructor_preference", "label": "Instructor preference", "enabled": False, "required": False, "order": 13, "hint": "Available when learner identifies as a woman"},
        {"key": "additional_notes", "label": "Additional notes", "enabled": True, "required": False, "order": 14, "hint": ""},
    ]


def _assert_safe_text(val: str | None, field_name: str):
    if val and UNSAFE_PATTERN.search(val):
        require(False, 400, f"Disallowed script or HTML content in {field_name}")


def _validate_fields_config(fields: list[dict]) -> list[dict]:
    seen: set[str] = set()
    cleaned: list[dict] = []
    for idx, f in enumerate(fields):
        key = str(f.get("key", "")).strip()
        require(key in ALLOWED_FIELD_KEYS, 400, f"Unsupported form field: {key}")
        require(key not in seen, 400, f"Duplicate form field: {key}")
        seen.add(key)
        label = str(f.get("label") or key.replace("_", " ").title()).strip()[:80]
        hint = str(f.get("hint") or "").strip()[:160]
        _assert_safe_text(label, f"field label ({key})")
        _assert_safe_text(hint, f"field hint ({key})")
        cleaned.append(
            {
                "key": key,
                "label": label,
                "enabled": bool(f.get("enabled", True)),
                "required": bool(f.get("required", False)) and bool(f.get("enabled", True)),
                "order": int(f.get("order", idx + 1)),
                "hint": hint,
            }
        )
    cleaned.sort(key=lambda x: x["order"])
    return cleaned


def _assert_publishable(form: InterestForm):
    by_key = {f["key"]: f for f in (form.fields_config or [])}
    fn = by_key.get("full_name")
    require(fn and fn.get("enabled") and fn.get("required"), 400, "Full name must be enabled and required before publishing")
    ph = by_key.get("phone")
    em = by_key.get("email")
    has_contact = (ph and ph.get("enabled") and ph.get("required")) or (em and em.get("enabled") and em.get("required"))
    require(bool(has_contact), 400, "At least one contact field (phone or email) must be enabled and required before publishing")


def _normalize_phone(phone: str | None) -> str | None:
    if not phone:
        return None
    digits = re.sub(r"\D", "", phone)
    return digits[-10:] if len(digits) >= 7 else None


class FormFieldIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str
    label: str = Field(min_length=1, max_length=80)
    enabled: bool = True
    required: bool = False
    order: int = 1
    hint: str = Field(default="", max_length=160)


class InterestFormIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slug: str = Field(min_length=2, max_length=80)
    title: str = Field(min_length=2, max_length=140)
    introduction: str | None = Field(default=None, max_length=600)
    success_message: str = Field(
        default="Thank you! Our admissions team will contact you shortly.",
        min_length=4,
        max_length=400,
    )
    campaign_name: str | None = Field(default=None, max_length=100)
    source_tag: str = Field(default="public_interest_form", max_length=60)
    default_assignee_member_id: UUID | None = None
    default_referral_code_id: UUID | None = None
    eligible_course_ids: list[UUID] = Field(default_factory=list)
    fields_config: list[FormFieldIn] | None = None
    closing_at: datetime | None = None
    require_consent: bool = True
    consent_text: str = Field(
        default="I consent to the driving school contacting me regarding driving courses and admissions.",
        min_length=5,
        max_length=400,
    )


class InterestFormPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slug: str | None = Field(default=None, min_length=2, max_length=80)
    title: str | None = Field(default=None, min_length=2, max_length=140)
    introduction: str | None = Field(default=None, max_length=600)
    success_message: str | None = Field(default=None, min_length=4, max_length=400)
    campaign_name: str | None = Field(default=None, max_length=100)
    source_tag: str | None = Field(default=None, max_length=60)
    default_assignee_member_id: UUID | None = None
    default_referral_code_id: UUID | None = None
    eligible_course_ids: list[UUID] | None = None
    fields_config: list[FormFieldIn] | None = None
    closing_at: datetime | None = None
    require_consent: bool | None = None
    consent_text: str | None = Field(default=None, min_length=5, max_length=400)


class PublicInterestSubmit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answers: dict[str, str | None] = Field(default_factory=dict)
    consent_accepted: bool = False
    referral_code: str | None = Field(default=None, max_length=60)
    idempotency_key: str | None = Field(default=None, max_length=80)
    website: str | None = Field(default=None, max_length=120)  # honeypot


def _require_form_staff(db: DB, m: Member):
    r = roles(db, m)
    require(r & {"owner", "admin", "office"}, 403, "Admissions or admin access required")


def _serialize_form(f: InterestForm, stats: dict | None = None) -> dict:
    s = stats or {}
    sub_count = int(s.get("submission_count", 0))
    conv_count = int(s.get("converted_count", 0))
    return {
        "id": str(f.id),
        "slug": f.slug,
        "title": f.title,
        "introduction": f.introduction,
        "success_message": f.success_message,
        "status": f.status,
        "campaign_name": f.campaign_name,
        "source_tag": f.source_tag,
        "default_assignee_member_id": str(f.default_assignee_member_id) if f.default_assignee_member_id else None,
        "default_referral_code_id": str(f.default_referral_code_id) if f.default_referral_code_id else None,
        "eligible_course_ids": f.eligible_course_ids or [],
        "fields_config": f.fields_config or [],
        "closing_at": f.closing_at.isoformat() if f.closing_at else None,
        "require_consent": f.require_consent,
        "consent_text": f.consent_text,
        "published_version": f.published_version,
        "created": f.created.isoformat(),
        "updated": f.updated.isoformat(),
        "submission_count": sub_count,
        "converted_count": conv_count,
        "conversion_rate": round((conv_count / sub_count) * 100, 1) if sub_count else 0.0,
        "last_submission_at": s.get("last_submission_at"),
    }


@router.get("/schools/{school_id}/interest-forms/paged")
def list_interest_forms_paged(
    db: DB,
    m: Member,
    q: str = Query("", max_length=120),
    status: str = Query("all"),
    sort_by: Literal["updated", "title", "status", "created"] = Query("updated"),
    sort_dir: Literal["asc", "desc"] = Query("desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
):
    _require_form_staff(db, m)
    stmt = select(InterestForm).filter(InterestForm.school_id == m.school_id)
    if status != "all":
        stmt = stmt.filter(InterestForm.status == status)
    if q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.filter(
            or_(
                InterestForm.title.ilike(pat),
                InterestForm.slug.ilike(pat),
                InterestForm.campaign_name.ilike(pat),
            )
        )
    p_col, s_col = resolve_sort(
        sort_by,
        sort_dir,
        {
            "updated": InterestForm.updated,
            "title": InterestForm.title,
            "status": InterestForm.status,
            "created": InterestForm.created,
        },
        "updated",
        InterestForm.id,
    )
    forms, meta = paginate_scalars(db, stmt.order_by(p_col, s_col), page=page, page_size=page_size)
    form_ids = [f.id for f in forms]
    stats_map: dict[UUID, dict] = {}
    if form_ids:
        sub_rows = db.execute(
            select(
                InterestFormSubmission.form_id,
                func.count(InterestFormSubmission.id),
                func.max(InterestFormSubmission.created),
            )
            .filter(
                InterestFormSubmission.school_id == m.school_id,
                InterestFormSubmission.form_id.in_(form_ids),
            )
            .group_by(InterestFormSubmission.form_id)
        ).all()
        for fid, cnt, last_at in sub_rows:
            stats_map[fid] = {
                "submission_count": int(cnt or 0),
                "last_submission_at": last_at.isoformat() if last_at else None,
                "converted_count": 0,
            }
        conv_rows = db.execute(
            select(Enquiry.interest_form_id, func.count(Enquiry.id))
            .filter(
                Enquiry.school_id == m.school_id,
                Enquiry.interest_form_id.in_(form_ids),
                Enquiry.status == "CONVERTED",
            )
            .group_by(Enquiry.interest_form_id)
        ).all()
        for fid, ccnt in conv_rows:
            stats_map.setdefault(fid, {})["converted_count"] = int(ccnt or 0)

    return {
        "items": [_serialize_form(f, stats_map.get(f.id)) for f in forms],
        **meta,
    }


@router.post("/schools/{school_id}/interest-forms", status_code=201)
def create_interest_form(body: InterestFormIn, db: DB, m: Member, actor: Actor):
    _require_form_staff(db, m)
    slug = body.slug.strip().lower()
    require(bool(SLUG_PATTERN.match(slug)), 400, "Slug must use lowercase letters, numbers, and hyphens")
    _assert_safe_text(body.title, "title")
    _assert_safe_text(body.introduction, "introduction")
    _assert_safe_text(body.success_message, "success_message")
    _assert_safe_text(body.consent_text, "consent_text")
    existing = db.scalar(select(InterestForm).filter_by(school_id=m.school_id, slug=slug))
    require(existing is None, 409, "A form with this slug already exists")

    fields = (
        _validate_fields_config([x.model_dump() for x in body.fields_config])
        if body.fields_config
        else default_fields_config()
    )
    form = InterestForm(
        school_id=m.school_id,
        slug=slug,
        title=body.title.strip(),
        introduction=body.introduction.strip() if body.introduction else None,
        success_message=body.success_message.strip(),
        status="draft",
        campaign_name=body.campaign_name.strip() if body.campaign_name else None,
        source_tag=body.source_tag.strip() or "public_interest_form",
        default_assignee_member_id=body.default_assignee_member_id,
        default_referral_code_id=body.default_referral_code_id,
        eligible_course_ids=[str(cid) for cid in body.eligible_course_ids],
        fields_config=fields,
        closing_at=body.closing_at,
        require_consent=body.require_consent,
        consent_text=body.consent_text.strip(),
        created_by_member_id=m.id,
    )
    db.add(form)
    audit(db, "interest_form.created", form, actor, m.school_id, slug=form.slug)
    return _serialize_form(form)


@router.get("/schools/{school_id}/interest-forms/{form_id}")
def get_interest_form(form_id: UUID, db: DB, m: Member):
    _require_form_staff(db, m)
    form = db.scalar(select(InterestForm).filter_by(school_id=m.school_id, id=form_id))
    require(form is not None, 404, "Interest form not found")
    school = db.scalar(select(School).filter_by(id=m.school_id))
    return {
        "form": _serialize_form(form),
        "school_slug": school.slug if school else "",
    }


@router.patch("/schools/{school_id}/interest-forms/{form_id}")
def update_interest_form(form_id: UUID, body: InterestFormPatch, db: DB, m: Member, actor: Actor):
    _require_form_staff(db, m)
    form = db.scalar(select(InterestForm).filter_by(school_id=m.school_id, id=form_id))
    require(form is not None, 404, "Interest form not found")
    if body.slug is not None:
        slug = body.slug.strip().lower()
        require(bool(SLUG_PATTERN.match(slug)), 400, "Slug must use lowercase letters, numbers, and hyphens")
        other = db.scalar(select(InterestForm).filter_by(school_id=m.school_id, slug=slug))
        require(other is None or other.id == form.id, 409, "Slug already in use")
        form.slug = slug
    if body.title is not None:
        _assert_safe_text(body.title, "title")
        form.title = body.title.strip()
    if body.introduction is not None:
        _assert_safe_text(body.introduction, "introduction")
        form.introduction = body.introduction.strip() or None
    if body.success_message is not None:
        _assert_safe_text(body.success_message, "success_message")
        form.success_message = body.success_message.strip()
    if body.campaign_name is not None:
        form.campaign_name = body.campaign_name.strip() or None
    if body.source_tag is not None:
        form.source_tag = body.source_tag.strip() or "public_interest_form"
    if body.default_assignee_member_id is not None:
        form.default_assignee_member_id = body.default_assignee_member_id
    if body.default_referral_code_id is not None:
        form.default_referral_code_id = body.default_referral_code_id
    if body.eligible_course_ids is not None:
        form.eligible_course_ids = [str(cid) for cid in body.eligible_course_ids]
    if body.fields_config is not None:
        form.fields_config = _validate_fields_config([x.model_dump() for x in body.fields_config])
        if form.status == "published":
            _assert_publishable(form)
    if body.closing_at is not None:
        form.closing_at = body.closing_at
    if body.require_consent is not None:
        form.require_consent = body.require_consent
    if body.consent_text is not None:
        _assert_safe_text(body.consent_text, "consent_text")
        form.consent_text = body.consent_text.strip()
    audit(db, "interest_form.updated", form, actor, m.school_id)
    return _serialize_form(form)


@router.post("/schools/{school_id}/interest-forms/{form_id}/publish")
def publish_interest_form(form_id: UUID, db: DB, m: Member, actor: Actor):
    _require_form_staff(db, m)
    form = db.scalar(select(InterestForm).filter_by(school_id=m.school_id, id=form_id))
    require(form is not None, 404, "Interest form not found")
    _assert_publishable(form)
    form.status = "published"
    form.published_version = int(form.published_version or 0) + 1
    audit(db, "interest_form.published", form, actor, m.school_id, version=form.published_version)
    return _serialize_form(form)


@router.post("/schools/{school_id}/interest-forms/{form_id}/unpublish")
def unpublish_interest_form(form_id: UUID, db: DB, m: Member, actor: Actor):
    _require_form_staff(db, m)
    form = db.scalar(select(InterestForm).filter_by(school_id=m.school_id, id=form_id))
    require(form is not None, 404, "Interest form not found")
    form.status = "draft"
    audit(db, "interest_form.unpublished", form, actor, m.school_id)
    return _serialize_form(form)


@router.post("/schools/{school_id}/interest-forms/{form_id}/archive")
def archive_interest_form(form_id: UUID, db: DB, m: Member, actor: Actor):
    _require_form_staff(db, m)
    form = db.scalar(select(InterestForm).filter_by(school_id=m.school_id, id=form_id))
    require(form is not None, 404, "Interest form not found")
    form.status = "archived"
    audit(db, "interest_form.archived", form, actor, m.school_id)
    return _serialize_form(form)


@router.post("/schools/{school_id}/interest-forms/{form_id}/duplicate", status_code=201)
def duplicate_interest_form(form_id: UUID, db: DB, m: Member, actor: Actor):
    _require_form_staff(db, m)
    src = db.scalar(select(InterestForm).filter_by(school_id=m.school_id, id=form_id))
    require(src is not None, 404, "Interest form not found")
    base_slug = f"{src.slug}-copy"
    slug = base_slug
    counter = 2
    while db.scalar(select(InterestForm).filter_by(school_id=m.school_id, slug=slug)) is not None:
        slug = f"{base_slug}-{counter}"
        counter += 1
    dup = InterestForm(
        school_id=m.school_id,
        slug=slug,
        title=f"{src.title} (Copy)",
        introduction=src.introduction,
        success_message=src.success_message,
        status="draft",
        campaign_name=src.campaign_name,
        source_tag=src.source_tag,
        default_assignee_member_id=src.default_assignee_member_id,
        default_referral_code_id=src.default_referral_code_id,
        eligible_course_ids=list(src.eligible_course_ids or []),
        fields_config=list(src.fields_config or []),
        closing_at=src.closing_at,
        require_consent=src.require_consent,
        consent_text=src.consent_text,
        created_by_member_id=m.id,
    )
    db.add(dup)
    audit(db, "interest_form.duplicated", dup, actor, m.school_id, source_form_id=str(src.id))
    return _serialize_form(dup)


@router.get("/schools/{school_id}/interest-forms/{form_id}/submissions/paged")
def list_interest_form_submissions_paged(
    form_id: UUID,
    db: DB,
    m: Member,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
):
    _require_form_staff(db, m)
    form = db.scalar(select(InterestForm).filter_by(school_id=m.school_id, id=form_id))
    require(form is not None, 404, "Interest form not found")
    stmt = select(InterestFormSubmission).filter_by(school_id=m.school_id, form_id=form_id)
    rows, meta = paginate_scalars(
        db,
        stmt.order_by(InterestFormSubmission.created.desc(), InterestFormSubmission.id.desc()),
        page=page,
        page_size=page_size,
    )
    return {
        "items": [
            {
                "id": str(s.id),
                "form_version": s.form_version,
                "enquiry_id": str(s.enquiry_id) if s.enquiry_id else None,
                "duplicate_of_enquiry_id": str(s.duplicate_of_enquiry_id) if s.duplicate_of_enquiry_id else None,
                "referral_code_id": str(s.referral_code_id) if s.referral_code_id else None,
                "submitted_payload": s.submitted_payload,
                "acknowledgement_sent": s.acknowledgement_sent,
                "acknowledgement_error": s.acknowledgement_error,
                "created": s.created.isoformat(),
            }
            for s in rows
        ],
        **meta,
    }


def _load_public_form(db: DB, school_slug: str, form_slug: str) -> tuple[School, InterestForm, list[Course]]:
    school = db.scalar(select(School).filter_by(slug=school_slug))
    require(school is not None, 404, "Form not found")
    form = db.scalar(select(InterestForm).filter_by(school_id=school.id, slug=form_slug))
    require(form is not None and form.status == "published", 404, "This interest form is not currently accepting responses")
    if form.closing_at and form.closing_at < now():
        require(False, 410, "This interest form has closed")

    course_stmt = select(Course).filter(Course.school_id == school.id, Course.active.is_(True))
    if form.eligible_course_ids:
        eligible_uuids = [UUID(c) for c in form.eligible_course_ids]
        course_stmt = course_stmt.filter(Course.id.in_(eligible_uuids))
    courses = db.scalars(course_stmt.order_by(Course.name.asc())).all()
    return school, form, courses


@router.get("/public/interest/{school_slug}/{form_slug}")
def get_public_interest_form(school_slug: str, form_slug: str, db: DB, ref: str | None = Query(None)):
    school, form, courses = _load_public_form(db, school_slug, form_slug)
    valid_ref = None
    if ref:
        rc = db.scalar(select(ReferralCode).filter_by(school_id=school.id, code=ref.strip(), active=True))
        if rc:
            valid_ref = rc.code
    return {
        "school": {"name": school.name, "slug": school.slug, "timezone": school.timezone},
        "form": {
            "slug": form.slug,
            "title": form.title,
            "introduction": form.introduction,
            "require_consent": form.require_consent,
            "consent_text": form.consent_text,
            "fields": [f for f in (form.fields_config or []) if f.get("enabled")],
        },
        "courses": [
            {
                "id": str(c.id),
                "name": c.name,
                "vehicle_category": c.vehicle_category,
                "eligible_vehicle_categories": eligible_vehicle_categories_for_course(
                    c.vehicle_category
                ),
                "pricing_model": c.pricing_model,
                "base_price_paise": c.base_price_paise,
            }
            for c in courses
        ],
        "referral_code": valid_ref,
    }


@router.post("/public/interest/{school_slug}/{form_slug}/submit", status_code=201)
def submit_public_interest_form(
    school_slug: str,
    form_slug: str,
    body: PublicInterestSubmit,
    request: Request,
    db: DB,
):
    school, form, courses = _load_public_form(db, school_slug, form_slug)

    # Honeypot spam check
    if body.website and body.website.strip():
        return {
            "reference_code": "RECEIVED",
            "message": form.success_message,
            "acknowledgement_sent": False,
        }

    # Idempotency check
    idem = body.idempotency_key.strip() if body.idempotency_key else None
    if idem:
        prior = db.scalar(
            select(InterestFormSubmission).filter_by(
                school_id=school.id, form_id=form.id, idempotency_key=idem
            )
        )
        if prior and prior.enquiry_id:
            prior_enq = db.scalar(select(Enquiry).filter_by(school_id=school.id, id=prior.enquiry_id))
            return {
                "reference_code": prior_enq.enquiry_code if prior_enq else "RECEIVED",
                "message": form.success_message,
                "acknowledgement_sent": prior.acknowledgement_sent,
            }

    # Per-client rate limiting (max 10 submissions per 10 minutes per form)
    client_host = request.client.host if request.client else "unknown"
    ip_hash = sha256(f"{school.id}:{client_host}".encode()).hexdigest()
    recent_count = int(
        db.scalar(
            select(func.count(InterestFormSubmission.id)).filter(
                InterestFormSubmission.school_id == school.id,
                InterestFormSubmission.form_id == form.id,
                InterestFormSubmission.client_ip_hash == ip_hash,
                InterestFormSubmission.created >= now() - timedelta(minutes=10),
            )
        )
        or 0
    )
    require(recent_count < 10, 429, "Too many submissions from this connection. Please wait a few minutes.")

    if form.require_consent:
        require(body.consent_accepted, 400, "Contact consent is required before submitting")

    # Validate answers against enabled/required fields
    enabled_fields = {f["key"]: f for f in (form.fields_config or []) if f.get("enabled")}
    sanitized_answers: dict[str, str | None] = {}
    for key, cfg in enabled_fields.items():
        raw_val = body.answers.get(key)
        val = raw_val.strip() if isinstance(raw_val, str) else None
        if val == "":
            val = None
        if cfg.get("required"):
            require(val is not None, 400, f"{cfg.get('label', key)} is required")
        if val is not None:
            _assert_safe_text(val, key)
            require(len(val) <= 500, 400, f"{cfg.get('label', key)} is too long")
        sanitized_answers[key] = val

    full_name = sanitized_answers.get("full_name") or ""
    phone = validate_and_normalize_phone(sanitized_answers.get("phone"), field="phone")
    email = validate_and_normalize_email(sanitized_answers.get("email"), field="email")
    phone_norm = phone

    course_id: UUID | None = None
    selected_course: Course | None = None
    course_raw = sanitized_answers.get("interested_course")
    if course_raw:
        try:
            cid = UUID(course_raw)
        except ValueError:
            require(False, 400, "Invalid course selection")
        selected_course = next((c for c in courses if c.id == cid), None)
        require(selected_course is not None, 400, "Selected course is not available on this form")
        course_id = cid

    try:
        vehicle_interest = resolve_course_compatible_vehicle_interest(
            selected_course.vehicle_category if selected_course else None,
            sanitized_answers.get("preferred_vehicle_category"),
        )
    except ValueError as exc:
        require(False, 422, str(exc))

    start_date: date | None = None
    sd_raw = sanitized_answers.get("preferred_start_date")
    if sd_raw:
        try:
            start_date = date.fromisoformat(sd_raw)
        except ValueError:
            require(False, 400, "Preferred start date must be YYYY-MM-DD")

    # Resolve validated referral code (URL/body ref overrides form default if valid)
    ref_code_obj: ReferralCode | None = None
    if body.referral_code and body.referral_code.strip():
        ref_code_obj = db.scalar(
            select(ReferralCode).filter_by(
                school_id=school.id, code=body.referral_code.strip(), active=True
            )
        )
    if ref_code_obj is None and form.default_referral_code_id:
        ref_code_obj = db.scalar(
            select(ReferralCode).filter_by(
                school_id=school.id, id=form.default_referral_code_id, active=True
            )
        )

    # Duplicate enquiry detection (school-scoped, never leaked to public response)
    dup_conditions = []
    if phone_norm:
        dup_conditions.append(Enquiry.phone_normalized == phone_norm)
    if email:
        dup_conditions.append(func.lower(Enquiry.email) == email)
    existing_dup = (
        db.scalar(
            select(Enquiry)
            .filter(Enquiry.school_id == school.id, or_(*dup_conditions))
            .order_by(Enquiry.created.asc())
        )
        if dup_conditions
        else None
    )

    notes_parts = []
    if sanitized_answers.get("additional_notes"):
        notes_parts.append(sanitized_answers["additional_notes"])
    if existing_dup:
        notes_parts.append(f"Potential repeat enquiry (matches {existing_dup.enquiry_code}).")

    try:
        pub_gender = normalize_gender(sanitized_answers.get("gender"))
    except ValueError as exc:
        require(False, 422, str(exc))
    pub_pref = validate_preference_eligibility(
        pub_gender, sanitized_answers.get("instructor_preference")
    )

    enq = Enquiry(
        school_id=school.id,
        enquiry_code=f"ENQ-{token_hex(3).upper()}",
        name=full_name,
        phone=phone,
        phone_normalized=phone_norm,
        email=email,
        preferred_contact=sanitized_answers.get("preferred_contact_method") or ("phone" if phone else "email"),
        source=form.source_tag or "public_interest_form",
        vehicle_interest=vehicle_interest,
        course_id=course_id,
        preferred_timings=sanitized_answers.get("preferred_lesson_time"),
        pickup_address=sanitized_answers.get("locality_pickup_area"),
        pickup_required=bool(sanitized_answers.get("locality_pickup_area")),
        assigned_member_id=form.default_assignee_member_id,
        referral_code_id=ref_code_obj.id if ref_code_obj else None,
        interest_form_id=form.id,
        campaign_name=form.campaign_name,
        preferred_start_date=start_date,
        previous_experience=sanitized_answers.get("previous_driving_experience"),
        guardian_contact=sanitized_answers.get("guardian_contact"),
        gender=pub_gender,
        instructor_preference=pub_pref,
        notes="\n".join(notes_parts) if notes_parts else None,
        status="NEW",
    )
    db.add(enq)
    db.flush()

    actor_mid = form.default_assignee_member_id or form.created_by_member_id
    if actor_mid:
        db.add(
            EnquiryStatusHistory(
                school_id=school.id,
                enquiry_id=enq.id,
                from_status=None,
                to_status="NEW",
                changed_by_member_id=actor_mid,
                note=f"Submitted via public interest form '{form.title}'",
            )
        )

    sub = InterestFormSubmission(
        school_id=school.id,
        form_id=form.id,
        form_version=int(form.published_version or 1),
        enquiry_id=enq.id,
        referral_code_id=ref_code_obj.id if ref_code_obj else None,
        idempotency_key=idem,
        client_ip_hash=ip_hash,
        submitted_payload=sanitized_answers,
        duplicate_of_enquiry_id=existing_dup.id if existing_dup else None,
    )
    db.add(sub)

    # Notify admissions staff
    staff_users = db.scalars(
        select(User)
        .join(Membership, Membership.user_id == User.id)
        .join(Role, Role.member_id == Membership.id)
        .filter(
            Membership.school_id == school.id,
            Membership.active.is_(True),
            Role.role.in_(["owner", "admin", "office"]),
        )
        .distinct()
    ).all()
    for u in staff_users:
        notify(
            db,
            user_id=u.id,
            school_id=school.id,
            kind="enquiry.public_submission",
            title=f"New interest submission: {enq.name}",
            body=f"Submitted via {form.title}" + (f" ({form.campaign_name})" if form.campaign_name else ""),
            route=f"/enquiries/{enq.id}",
            entity_type="enquiries",
            entity_id=enq.id,
        )

    # Independent acknowledgement email (never fails enquiry creation)
    ack_sent = False
    if email:
        try:
            delivery = send_transactional_email(
                db,
                event_type="interest.acknowledged",
                recipient_email=email,
                subject=f"{school.name} · Enquiry Received ({enq.enquiry_code})",
                title="Enquiry received",
                body=f"Hello {full_name}, {form.success_message}",
                school_id=school.id,
                school_name=school.name,
                target_type="enquiries",
                target_id=enq.id,
                details=[
                    ("Driving school", school.name),
                    ("Enquiry reference", enq.enquiry_code),
                ],
                next_steps="Our admissions team will follow up with you shortly.",
            )
            ack_sent = delivery.status in ("SUBMITTED", "SENT", "DELIVERED")
            sub.acknowledgement_sent = ack_sent
            if not ack_sent and delivery.error_message:
                sub.acknowledgement_error = delivery.error_message[:200]
        except Exception as exc:
            sub.acknowledgement_error = str(exc)[:200]

    audit(
        db,
        "interest_form.submitted",
        enq,
        None,
        school.id,
        form_id=str(form.id),
        form_version=sub.form_version,
        duplicate=bool(existing_dup),
    )
    return {
        "reference_code": enq.enquiry_code,
        "message": form.success_message,
        "acknowledgement_sent": ack_sent,
    }
