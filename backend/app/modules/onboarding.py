from __future__ import annotations

import re
import time
from collections import defaultdict, deque
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy import func, select, update

from app.core.config import settings
from app.core.contact_validation import raise_field_error, validate_and_normalize_phone
from app.core.permissions import Actor, Manager, Member, assign, roles
from app.core.security import audit, hasher, lock, now, require, rotate
from app.db.models import (
    Branch,
    BranchMembership,
    Course,
    Instructor,
    InstructorShift,
    InterestForm,
    Membership,
    Preference,
    Role,
    School,
    SchoolBillingConfig,
    SchoolExtension,
    Token,
    User,
    Vehicle,
    WorkspacePreference,
)
from app.db.session import DB
from app.integrations.email import submit
from app.modules.notifications import notify

router = APIRouter()

_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_TIME_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
_RESERVED_SLUGS = {
    "api",
    "admin",
    "auth",
    "login",
    "logout",
    "register",
    "register-school",
    "onboarding",
    "dashboard",
    "health",
    "webhooks",
    "interest",
    "r",
    "settings",
    "public",
    "system",
}

_REG_RATE_WINDOW_SEC = 300
_REG_RATE_MAX_ATTEMPTS = 8
_reg_attempts: dict[str, deque[float]] = defaultdict(deque)


def _check_registration_rate_limit(request: Request) -> None:
    if settings.app_env == "test":
        return
    ip = request.client.host if request.client else "unknown"
    ts = time.monotonic()
    q = _reg_attempts[ip]
    while q and ts - q[0] > _REG_RATE_WINDOW_SEC:
        q.popleft()
    if len(q) >= _REG_RATE_MAX_ATTEMPTS:
        raise HTTPException(
            429,
            "Too many registration attempts from this network. Please wait a few minutes and try again.",
        )
    q.append(ts)


def _slugify(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    cleaned = re.sub(r"-{2,}", "-", cleaned)
    return cleaned[:48].strip("-")


def _suggest_unique_slug(db: DB, base: str) -> str:
    candidate = _slugify(base) or "driving-school"
    if len(candidate) < 3:
        candidate = f"{candidate}-school"[:48]
    if candidate in _RESERVED_SLUGS:
        candidate = f"{candidate}-ds"[:48]
    if not db.scalar(select(School.id).filter_by(slug=candidate)):
        return candidate
    for idx in range(2, 100):
        suffix = f"-{idx}"
        trimmed = candidate[: 48 - len(suffix)].rstrip("-")
        attempt = f"{trimmed}{suffix}"
        if attempt not in _RESERVED_SLUGS and not db.scalar(
            select(School.id).filter_by(slug=attempt)
        ):
            return attempt
    return f"{candidate[:38]}-{int(time.time()) % 100000}"


def _validate_slug_or_raise(db: DB, raw_slug: str) -> str:
    slug = raw_slug.strip().lower()
    if len(slug) < 3 or len(slug) > 48 or not _SLUG_RE.match(slug):
        raise_field_error(
            "slug",
            "INVALID_SLUG",
            "School slug must be 3-48 characters using lowercase letters, numbers, and hyphens.",
        )
    if slug in _RESERVED_SLUGS:
        raise_field_error(
            "slug",
            "RESERVED_SLUG",
            "This school URL slug is reserved. Please choose another.",
        )
    return slug


def _validate_timezone_or_raise(tz_name: str) -> str:
    tz = tz_name.strip()
    try:
        ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError):
        raise_field_error("timezone", "INVALID_TIMEZONE", "Select a valid IANA timezone.")
    return tz


def _combine_phone(country_code: str, phone: str) -> str:
    raw = phone.strip()
    if raw.startswith("+"):
        return raw
    cc = country_code.strip()
    if cc and not cc.startswith("+"):
        cc = f"+{cc}"
    return f"{cc}{raw}"


class SchoolInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    school_name: str = Field(..., min_length=2, max_length=120)
    slug: str = Field(..., min_length=3, max_length=48)
    contact_email: EmailStr
    contact_country_code: str = Field("+91", max_length=8)
    contact_phone: str = Field(..., min_length=6, max_length=24)
    address: str = Field(..., min_length=4, max_length=300)
    city: str = Field(..., min_length=2, max_length=80)
    state: str = Field(..., min_length=2, max_length=80)
    country: str = Field("India", min_length=2, max_length=80)
    timezone: str = Field("Asia/Kolkata", min_length=2, max_length=64)
    registration_reference: str | None = Field(None, max_length=80)

    @field_validator("contact_email")
    @classmethod
    def normalize_contact_email(cls, v: EmailStr) -> str:
        return str(v).lower()


class RegisterSchoolInput(SchoolInput):
    full_name: str = Field(..., min_length=2, max_length=100)
    email: EmailStr
    country_code: str = Field("+91", max_length=8)
    phone: str = Field(..., min_length=6, max_length=24)
    password: str = Field(..., min_length=12, max_length=256)
    password_confirm: str = Field(..., min_length=12, max_length=256)
    accept_terms: Literal[True]

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: EmailStr) -> str:
        return str(v).lower()


class OnboardingDismissInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dismissed: bool


class SchoolProfileUpdateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(None, min_length=2, max_length=120)
    contact_email: EmailStr | None = None
    contact_phone: str | None = Field(None, max_length=24)
    address: str | None = Field(None, min_length=4, max_length=300)
    city: str | None = Field(None, min_length=2, max_length=80)
    state: str | None = Field(None, min_length=2, max_length=80)
    country: str | None = Field(None, min_length=2, max_length=80)
    timezone: str | None = Field(None, min_length=2, max_length=64)
    registration_reference: str | None = Field(None, max_length=80)
    location_label: str | None = Field(None, max_length=160)
    operating_start_time: str | None = Field(None, min_length=5, max_length=5)
    operating_end_time: str | None = Field(None, min_length=5, max_length=5)
    slot_increment_minutes: int | None = Field(None, ge=5, le=60)
    default_turnaround_minutes: int | None = Field(None, ge=0, le=60)
    booking_freeze_hours: int | None = Field(None, ge=0, le=72)
    registration: bool | None = None

    @field_validator("contact_email")
    @classmethod
    def normalize_email(cls, v: EmailStr | None) -> str | None:
        return str(v).lower() if v is not None else None


def initialize_school(
    db: DB,
    owner: User,
    *,
    school_name: str,
    slug: str,
    contact_email: str,
    contact_phone: str,
    address: str,
    city: str,
    state: str,
    country: str,
    timezone: str,
    registration_reference: str | None,
    active: bool,
    terms_accepted_at=None,
) -> tuple[School, Branch, Membership]:
    """Transactionally initialize a clean driving school tenant with its first owner."""
    location_label = ", ".join(part for part in (city.strip(), state.strip()) if part)
    school = School(
        slug=slug,
        name=school_name.strip(),
        timezone=timezone,
        active=active,
        registration=False,
        contact_email=contact_email,
        contact_phone=contact_phone,
        address=address.strip(),
        city=city.strip(),
        state=state.strip(),
        country=country.strip(),
        registration_reference=registration_reference.strip()
        if registration_reference and registration_reference.strip()
        else None,
        terms_accepted_at=terms_accepted_at,
        location_label=location_label or None,
    )
    db.add(school)
    db.flush()

    branch = Branch(
        school_id=school.id,
        code="MAIN",
        name=f"{school.name} — Main Branch",
        is_primary=True,
        address=school.address,
        phone=contact_phone,
        email=contact_email,
        operating_hours={"start": school.operating_start_time, "end": school.operating_end_time},
        service_areas=[city.strip()] if city.strip() else [],
        available_categories=["car", "two_wheeler"],
        active=True,
    )
    db.add(branch)
    db.flush()

    billing_cfg = SchoolBillingConfig(
        school_id=school.id,
        legal_name=school.name,
        trading_name=school.name,
        registered_address=school.address,
        contact_email=contact_email,
        contact_phone=contact_phone,
        financial_timezone=timezone,
        online_payments_enabled=False,
    )
    db.add(billing_cfg)

    membership = Membership(
        school_id=school.id,
        user_id=owner.id,
        active=True,
        status="active",
    )
    db.add(membership)
    db.flush()

    assign(db, membership, "owner", owner)

    branch.manager_member_id = membership.id
    db.add(
        BranchMembership(
            school_id=school.id,
            branch_id=branch.id,
            member_id=membership.id,
            is_primary=True,
            branch_role="owner",
            active=True,
        )
    )
    db.add(
        WorkspacePreference(
            school_id=school.id,
            member_id=membership.id,
            selected_branch_id=branch.id,
        )
    )

    pref = db.scalar(select(Preference).filter_by(user_id=owner.id))
    if not pref:
        db.add(Preference(user_id=owner.id, school_id=school.id))
    elif active:
        pref.school_id = school.id

    audit(
        db,
        "school.created",
        school,
        owner,
        school.id,
        slug=school.slug,
        active=active,
    )
    audit(db, "branch.created", branch, owner, school.id, code=branch.code)
    notify(
        db,
        owner.id,
        "school.onboarded",
        f"Welcome to {school.name}",
        "Your driving school workspace is ready. Complete the setup checklist to launch operations.",
        school_id=school.id,
        route="/onboarding",
        entity_type="schools",
        entity_id=school.id,
    )
    return school, branch, membership


@router.get("/auth/school-registration/config")
def school_registration_config():
    return {
        "allow_public_school_registration": settings.allow_public_school_registration,
    }


@router.get("/auth/school-registration/slug-check")
def check_school_slug(
    db: DB,
    name: str = "",
    slug: str = "",
):
    if slug.strip():
        candidate = _slugify(slug)
        available = (
            len(candidate) >= 3
            and candidate not in _RESERVED_SLUGS
            and _SLUG_RE.match(candidate) is not None
            and db.scalar(select(School.id).filter_by(slug=candidate)) is None
        )
        suggested = candidate if available else _suggest_unique_slug(db, candidate or name)
        return {"slug": candidate, "available": available, "suggested_slug": suggested}
    suggested = _suggest_unique_slug(db, name)
    return {"slug": suggested, "available": True, "suggested_slug": suggested}


@router.post("/auth/register-school", status_code=202)
def register_school(
    request: Request,
    tasks: BackgroundTasks,
    data: RegisterSchoolInput,
    db: DB,
):
    require(
        settings.allow_public_school_registration,
        403,
        "New public driving school registrations are currently disabled.",
    )
    _check_registration_rate_limit(request)

    if data.password != data.password_confirm:
        raise_field_error(
            "password_confirm",
            "PASSWORD_MISMATCH",
            "Password and confirmation password must match.",
        )

    owner_phone = validate_and_normalize_phone(
        _combine_phone(data.country_code, data.phone),
        field="phone",
    )
    school_phone = validate_and_normalize_phone(
        _combine_phone(data.contact_country_code, data.contact_phone),
        field="contact_phone",
    )
    tz = _validate_timezone_or_raise(data.timezone)
    slug = _validate_slug_or_raise(db, data.slug)

    lock(db, f"school-reg:{data.email}")
    lock(db, f"school-slug:{slug}")

    existing_school = db.scalar(select(School).filter_by(slug=slug))
    if existing_school is not None:
        raise_field_error(
            "slug",
            "SLUG_TAKEN",
            "This school URL slug is already in use. Choose another slug.",
            status_code=409,
        )

    existing_user = db.scalar(select(User).filter_by(email=data.email))
    if existing_user is not None:
        # Keep password hashing timing comparable and never create duplicate identities
        # or leak/take over an existing account from an unauthenticated endpoint.
        hasher.hash(data.password)
        return {
            "ok": True,
            "requires_verification": True,
            "message": "If this email is eligible, check your inbox to verify your account. Existing FirstGear users should sign in first to create an additional school.",
        }

    owner = User(
        name=data.full_name.strip(),
        email=data.email,
        password_hash=hasher.hash(data.password),
        phone=owner_phone,
        verified=False,
    )
    db.add(owner)
    db.flush()
    audit(db, "account.created", owner, owner)

    school, _, _ = initialize_school(
        db,
        owner,
        school_name=data.school_name,
        slug=slug,
        contact_email=data.contact_email,
        contact_phone=school_phone or "",
        address=data.address,
        city=data.city,
        state=data.state,
        country=data.country,
        timezone=tz,
        registration_reference=data.registration_reference,
        active=False,
        terms_accepted_at=now(),
    )

    db.execute(
        update(Token)
        .filter_by(user_id=owner.id, kind="verify", revoked=False, consumed=None)
        .values(revoked=True)
    )
    t = Token(user_id=owner.id, kind="verify", email=owner.email)
    raw = rotate(t)
    db.add(t)
    db.flush()
    submit(db, t, "verify", owner.email, raw, tasks=tasks)

    return {
        "ok": True,
        "requires_verification": True,
        "slug": school.slug,
        "message": "Check your inbox to verify your email and activate your driving school.",
    }


@router.post("/schools", status_code=201)
def create_school_authenticated(
    request: Request,
    data: SchoolInput,
    db: DB,
    actor: Actor,
):
    require(
        settings.allow_public_school_registration,
        403,
        "New driving school registrations are currently disabled.",
    )
    _check_registration_rate_limit(request)

    school_phone = validate_and_normalize_phone(
        _combine_phone(data.contact_country_code, data.contact_phone),
        field="contact_phone",
    )
    tz = _validate_timezone_or_raise(data.timezone)
    slug = _validate_slug_or_raise(db, data.slug)
    lock(db, f"school-slug:{slug}")

    existing_school = db.scalar(select(School).filter_by(slug=slug))
    if existing_school is not None:
        raise_field_error(
            "slug",
            "SLUG_TAKEN",
            "This school URL slug is already in use. Choose another slug.",
            status_code=409,
        )

    school, branch, _ = initialize_school(
        db,
        actor,
        school_name=data.school_name,
        slug=slug,
        contact_email=data.contact_email,
        contact_phone=school_phone or "",
        address=data.address,
        city=data.city,
        state=data.state,
        country=data.country,
        timezone=tz,
        registration_reference=data.registration_reference,
        active=True,
        terms_accepted_at=now(),
    )
    return {
        "id": str(school.id),
        "slug": school.slug,
        "name": school.name,
        "branch_id": str(branch.id),
    }


@router.get("/schools/{school_id}/onboarding")
def get_onboarding_checklist(school_id: UUID, db: DB, m: Member):
    require(m.school_id == school_id, 403, "Access denied")
    require(
        roles(db, m) & {"owner", "admin"},
        403,
        "Only school owners and administrators can view onboarding progress",
    )
    school = db.get(School, school_id)
    require(school is not None, 404, "School not found")

    course_count = db.scalar(
        select(func.count(Course.id)).filter_by(school_id=school_id, active=True)
    ) or 0
    instructor_count = db.scalar(
        select(func.count(Instructor.id)).filter_by(school_id=school_id)
    ) or 0
    instructor_invite_count = db.scalar(
        select(func.count(Token.id)).filter_by(
            school_id=school_id, kind="invite", role="instructor", revoked=False
        )
    ) or 0
    vehicle_count = db.scalar(
        select(func.count(Vehicle.id)).filter_by(school_id=school_id)
    ) or 0
    shift_count = db.scalar(
        select(func.count(InstructorShift.id)).filter_by(school_id=school_id)
    ) or 0
    office_member_count = db.scalar(
        select(func.count(Role.id))
        .join(Membership, (Membership.school_id == Role.school_id) & (Membership.id == Role.member_id))
        .filter(
            Role.school_id == school_id,
            Role.role == "office",
            Membership.active.is_(True),
        )
    ) or 0
    office_invite_count = db.scalar(
        select(func.count(Token.id)).filter_by(
            school_id=school_id, kind="invite", role="office", revoked=False
        )
    ) or 0
    billing_cfg = db.scalar(
        select(SchoolBillingConfig).filter_by(school_id=school_id)
    )
    form_count = db.scalar(
        select(func.count(InterestForm.id)).filter_by(school_id=school_id, status="published")
    ) or 0
    ext_count = db.scalar(
        select(func.count(SchoolExtension.id)).filter_by(school_id=school_id, enabled=True)
    ) or 0

    profile_complete = bool(
        school.address
        and school.city
        and school.state
        and school.contact_email
        and school.contact_phone
    )
    payment_complete = bool(
        billing_cfg
        and (
            billing_cfg.online_payments_enabled
            or len(billing_cfg.supported_offline_methods or []) > 0
        )
    )

    steps = [
        {
            "key": "school_profile",
            "title": "Complete school profile",
            "description": "Confirm school address, contact details, and optional registration reference.",
            "completed": profile_complete,
            "route": "/settings",
            "action_label": "Review profile",
            "optional": False,
        },
        {
            "key": "operating_hours",
            "title": "Configure school operating hours",
            "description": "Set daily operating start/end times and scheduling slot increments.",
            "completed": bool(school.operating_hours_configured),
            "route": "/settings",
            "action_label": "Set operating hours",
            "optional": False,
        },
        {
            "key": "first_course",
            "title": "Create the first course",
            "description": "Define vehicle category, lesson count, and fee structure.",
            "completed": course_count > 0,
            "route": "/courses",
            "action_label": "Create course",
            "optional": False,
        },
        {
            "key": "instructors",
            "title": "Add or invite instructors",
            "description": "Invite driving instructors to join your school.",
            "completed": (instructor_count + instructor_invite_count) > 0,
            "route": "/instructors",
            "action_label": "Add instructor",
            "optional": False,
        },
        {
            "key": "fleet_vehicles",
            "title": "Register fleet vehicles",
            "description": "Add training cars or two-wheelers with transmission and compliance details.",
            "completed": vehicle_count > 0,
            "route": "/fleet",
            "action_label": "Register vehicle",
            "optional": False,
        },
        {
            "key": "instructor_availability",
            "title": "Configure instructor availability",
            "description": "Set recurring weekly teaching shifts for your instructors.",
            "completed": shift_count > 0,
            "route": "/availability",
            "action_label": "Set availability",
            "optional": False,
        },
        {
            "key": "office_staff",
            "title": "Invite office staff",
            "description": "Add front-desk or administrative staff to manage enquiries and billing.",
            "completed": (office_member_count + office_invite_count) > 0,
            "route": "/users",
            "action_label": "Invite staff",
            "optional": True,
        },
        {
            "key": "payment_options",
            "title": "Configure payment options",
            "description": "Review offline payment methods, tax settings, and merchant status.",
            "completed": payment_complete,
            "route": "/settings",
            "action_label": "Configure payments",
            "optional": False,
        },
        {
            "key": "interest_form",
            "title": "Publish an expression-of-interest form",
            "description": "Share a public enquiry form link or QR code to capture prospective learners.",
            "completed": form_count > 0,
            "route": "/enquiries",
            "action_label": "Publish form",
            "optional": True,
        },
        {
            "key": "optional_extensions",
            "title": "Enable optional extensions",
            "description": "Activate Garage, Simulators, Payroll, Advanced Accounting, or Multi-Branch as needed.",
            "completed": ext_count > 0,
            "route": "/settings/extensions",
            "action_label": "Manage extensions",
            "optional": True,
        },
    ]

    completed_count = sum(1 for step in steps if step["completed"])
    return {
        "school_id": str(school.id),
        "school_name": school.name,
        "slug": school.slug,
        "dismissed": bool(school.onboarding_dismissed),
        "completed_count": completed_count,
        "total_count": len(steps),
        "steps": steps,
    }


@router.patch("/schools/{school_id}/onboarding")
def update_onboarding_checklist(
    school_id: UUID,
    data: OnboardingDismissInput,
    db: DB,
    m: Manager,
    actor: Actor,
):
    require(m.school_id == school_id, 403, "Access denied")
    school = db.get(School, school_id)
    require(school is not None, 404, "School not found")
    school.onboarding_dismissed = data.dismissed
    audit(
        db,
        "school.onboarding_updated",
        school,
        actor,
        school_id,
        dismissed=data.dismissed,
    )
    return {"ok": True, "dismissed": school.onboarding_dismissed}


@router.get("/schools/{school_id}/profile")
def get_school_profile(school_id: UUID, db: DB, m: Member):
    require(m.school_id == school_id, 403, "Access denied")
    require(
        roles(db, m) & {"owner", "admin"},
        403,
        "Only school owners and administrators can view school profile",
    )
    school = db.get(School, school_id)
    require(school is not None, 404, "School not found")
    return {
        "id": str(school.id),
        "slug": school.slug,
        "name": school.name,
        "contact_email": school.contact_email,
        "contact_phone": school.contact_phone,
        "address": school.address,
        "city": school.city,
        "state": school.state,
        "country": school.country,
        "timezone": school.timezone,
        "registration_reference": school.registration_reference,
        "location_label": school.location_label,
        "operating_start_time": school.operating_start_time,
        "operating_end_time": school.operating_end_time,
        "slot_increment_minutes": school.slot_increment_minutes,
        "default_turnaround_minutes": school.default_turnaround_minutes,
        "booking_freeze_hours": school.booking_freeze_hours,
        "operating_hours_configured": school.operating_hours_configured,
        "registration": school.registration,
    }


@router.patch("/schools/{school_id}/profile")
def update_school_profile(
    school_id: UUID,
    data: SchoolProfileUpdateInput,
    db: DB,
    m: Manager,
    actor: Actor,
):
    require(m.school_id == school_id, 403, "Access denied")
    school = db.get(School, school_id)
    require(school is not None, 404, "School not found")

    if data.timezone is not None:
        school.timezone = _validate_timezone_or_raise(data.timezone)
    if data.contact_phone is not None:
        school.contact_phone = validate_and_normalize_phone(
            data.contact_phone, field="contact_phone"
        )
    if data.name is not None:
        school.name = data.name.strip()
    if data.contact_email is not None:
        school.contact_email = data.contact_email
    if data.address is not None:
        school.address = data.address.strip()
    if data.city is not None:
        school.city = data.city.strip()
    if data.state is not None:
        school.state = data.state.strip()
    if data.country is not None:
        school.country = data.country.strip()
    if data.registration_reference is not None:
        school.registration_reference = data.registration_reference.strip() or None
    if data.location_label is not None:
        school.location_label = data.location_label.strip() or None

    hours_touched = False
    if data.operating_start_time is not None:
        require(
            _TIME_RE.match(data.operating_start_time) is not None,
            422,
            "Operating start time must be in HH:MM format.",
        )
        school.operating_start_time = data.operating_start_time
        hours_touched = True
    if data.operating_end_time is not None:
        require(
            _TIME_RE.match(data.operating_end_time) is not None,
            422,
            "Operating end time must be in HH:MM format.",
        )
        school.operating_end_time = data.operating_end_time
        hours_touched = True
    if school.operating_start_time >= school.operating_end_time:
        raise_field_error(
            "operating_end_time",
            "INVALID_OPERATING_HOURS",
            "Operating end time must be after operating start time.",
        )
    if data.slot_increment_minutes is not None:
        school.slot_increment_minutes = data.slot_increment_minutes
        hours_touched = True
    if data.default_turnaround_minutes is not None:
        school.default_turnaround_minutes = data.default_turnaround_minutes
        hours_touched = True
    if data.booking_freeze_hours is not None:
        school.booking_freeze_hours = data.booking_freeze_hours
        hours_touched = True
    if hours_touched:
        school.operating_hours_configured = True
    if data.registration is not None:
        school.registration = data.registration

    audit(db, "school.profile_updated", school, actor, school_id)
    return get_school_profile(school_id, db, m)
