import re
from datetime import date, datetime
from secrets import token_hex
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.contact_validation import (
    normalize_phone_lookup,
    validate_and_normalize_email,
    validate_and_normalize_phone,
)
from app.core.pagination import paginate_scalars, resolve_sort
from app.core.permissions import Actor, Member, member, roles
from app.core.preferences import (
    InstructorPreference,
    is_learner_eligible_for_woman_preference,
    normalize_gender,
    validate_preference_eligibility,
)
from app.core.security import audit, lock, now, require
from app.core.vehicle_compatibility import resolve_course_compatible_vehicle_interest
from app.db.models import (
    Course,
    Enquiry,
    EnquiryStatusHistory,
    FollowUp,
    Instructor,
    Learner,
    Membership,
    ReferralCode,
    TrialRequest,
    User,
)
from app.db.session import DB
from app.modules.notifications import notify

router = APIRouter(prefix="/schools/{school_id}")

ENQUIRY_STATUSES = (
    "NEW",
    "CONTACTED",
    "INTERESTED",
    "TRIAL_REQUESTED",
    "TRIAL_COMPLETED",
    "ENROLLMENT_IN_PROGRESS",
    "CONVERTED",
    "NOT_INTERESTED",
    "CLOSED",
)

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "NEW": {"CONTACTED", "INTERESTED", "TRIAL_REQUESTED", "ENROLLMENT_IN_PROGRESS", "NOT_INTERESTED", "CLOSED"},
    "CONTACTED": {"INTERESTED", "TRIAL_REQUESTED", "ENROLLMENT_IN_PROGRESS", "NOT_INTERESTED", "CLOSED"},
    "INTERESTED": {"CONTACTED", "TRIAL_REQUESTED", "ENROLLMENT_IN_PROGRESS", "NOT_INTERESTED", "CLOSED"},
    "TRIAL_REQUESTED": {"TRIAL_COMPLETED", "ENROLLMENT_IN_PROGRESS", "NOT_INTERESTED", "CLOSED"},
    "TRIAL_COMPLETED": {"INTERESTED", "ENROLLMENT_IN_PROGRESS", "NOT_INTERESTED", "CLOSED"},
    "ENROLLMENT_IN_PROGRESS": {"CONVERTED", "INTERESTED", "CLOSED"},
    "CONVERTED": set(),
    "NOT_INTERESTED": {"CONTACTED", "INTERESTED"},
    "CLOSED": {"CONTACTED", "INTERESTED"},
}


def normalize_phone(phone: str | None) -> str | None:
    return normalize_phone_lookup(phone)


def find_duplicates(
    db: Session,
    school_id: UUID,
    *,
    phone: str | None = None,
    email: str | None = None,
    name: str | None = None,
    exclude_enquiry_id: UUID | None = None,
) -> dict:
    norm_phone = normalize_phone(phone)
    norm_email = email.strip().lower() if email else None
    norm_name = name.strip() if name else None

    enq_conds = []
    if norm_phone:
        enq_conds.append(Enquiry.phone_normalized == norm_phone)
    if norm_email:
        enq_conds.append(func.lower(Enquiry.email) == norm_email)
    if norm_name and len(norm_name) >= 3:
        enq_conds.append(Enquiry.name.ilike(norm_name))

    matching_enquiries = []
    if enq_conds:
        q = select(Enquiry).filter(Enquiry.school_id == school_id, or_(*enq_conds))
        if exclude_enquiry_id:
            q = q.filter(Enquiry.id != exclude_enquiry_id)
        for e in db.scalars(q.limit(5)).all():
            matching_enquiries.append(
                {
                    "id": str(e.id),
                    "enquiry_code": e.enquiry_code,
                    "name": e.name,
                    "phone": e.phone,
                    "email": e.email,
                    "status": e.status,
                }
            )

    learner_conds = []
    if norm_phone:
        learner_conds.append(Learner.phone == phone)
        learner_conds.append(User.phone == phone)
    if norm_email:
        learner_conds.append(func.lower(Learner.email) == norm_email)
        learner_conds.append(User.email == norm_email)
    if norm_name and len(norm_name) >= 3:
        learner_conds.append(Learner.display_name.ilike(norm_name))
        learner_conds.append(User.name.ilike(norm_name))

    matching_learners = []
    if learner_conds:
        rows = db.execute(
            select(Learner, Membership, User)
            .join(
                Membership,
                (Membership.school_id == Learner.school_id)
                & (Membership.id == Learner.member_id),
            )
            .join(User, User.id == Membership.user_id)
            .filter(Learner.school_id == school_id, or_(*learner_conds))
            .limit(5)
        ).all()
        for l_row, _, u_row in rows:
            matching_learners.append(
                {
                    "id": str(l_row.member_id),
                    "learner_code": l_row.learner_code,
                    "name": l_row.display_name or u_row.name,
                    "phone": l_row.phone or u_row.phone,
                    "email": l_row.email or u_row.email,
                }
            )

    return {"enquiries": matching_enquiries, "learners": matching_learners}


def _require_crm_access(db: DB, m: Member) -> bool:
    r = roles(db, m)
    require(r & {"owner", "admin", "office", "instructor"}, 403, "CRM access denied")
    return bool(r & {"owner", "admin", "office"})


class EnquiryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    phone: str | None = Field(None, max_length=24)
    email: str | None = Field(None, max_length=120)
    preferred_contact: Literal["phone", "whatsapp", "email", "walk_in"] = "phone"
    source: Literal[
        "phone",
        "walk_in",
        "whatsapp",
        "website",
        "instructor_referral",
        "student_referral",
        "parent_referral",
        "office",
        "campaign",
        "other",
    ] = "office"
    vehicle_interest: str | None = Field(None, max_length=80)
    course_id: UUID | None = None
    learner_licence_status: Literal["none", "applied", "active", "expired"] = "none"
    preferred_timings: str | None = Field(None, max_length=120)
    pickup_required: bool = False
    pickup_address: str | None = Field(None, max_length=300)
    preferred_instructor_id: UUID | None = None
    gender: str | None = Field(None, max_length=32)
    instructor_preference: InstructorPreference | None = None
    assigned_member_id: UUID | None = None
    referral_code: str | None = Field(None, max_length=32)
    next_followup_at: datetime | None = None
    notes: str | None = Field(None, max_length=1000)
    duplicate_resolution: Literal["reject", "confirm_distinct", "repeat_course"] = "reject"
    duplicate_reason: str | None = Field(None, max_length=300)


class EnquiryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(None, min_length=1, max_length=120)
    phone: str | None = Field(None, max_length=24)
    email: str | None = Field(None, max_length=120)
    preferred_contact: Literal["phone", "whatsapp", "email", "walk_in"] | None = None
    vehicle_interest: str | None = Field(None, max_length=80)
    course_id: UUID | None = None
    learner_licence_status: Literal["none", "applied", "active", "expired"] | None = None
    preferred_timings: str | None = Field(None, max_length=120)
    pickup_required: bool | None = None
    pickup_address: str | None = Field(None, max_length=300)
    preferred_instructor_id: UUID | None = None
    gender: str | None = Field(None, max_length=32)
    instructor_preference: InstructorPreference | None = None
    assigned_member_id: UUID | None = None
    status: Literal[
        "NEW",
        "CONTACTED",
        "INTERESTED",
        "TRIAL_REQUESTED",
        "TRIAL_COMPLETED",
        "ENROLLMENT_IN_PROGRESS",
        "CONVERTED",
        "NOT_INTERESTED",
        "CLOSED",
    ] | None = None
    status_note: str | None = Field(None, max_length=300)
    next_followup_at: datetime | None = None
    notes: str | None = Field(None, max_length=1000)
    duplicate_resolution: Literal["reject", "confirm_distinct", "repeat_course"] = "reject"
    duplicate_reason: str | None = Field(None, max_length=300)


@router.get("/enquiries/duplicates")
def check_duplicates(
    db: DB,
    m: Member,
    phone: str | None = Query(None),
    email: str | None = Query(None),
    name: str | None = Query(None),
    exclude_enquiry_id: UUID | None = Query(None),
):
    _require_crm_access(db, m)
    return find_duplicates(
        db,
        m.school_id,
        phone=phone,
        email=email,
        name=name,
        exclude_enquiry_id=exclude_enquiry_id,
    )


@router.get("/enquiries")
def list_enquiries(
    db: DB,
    m: Member,
    q: str | None = Query(None, max_length=100),
    status: str | None = Query(None),
    source: str | None = Query(None),
    assigned_member_id: UUID | None = Query(None),
    interest_form_id: UUID | None = Query(None),
    campaign_name: str | None = Query(None),
    submitted_from: date | None = Query(None),
    submitted_to: date | None = Query(None),
    overdue_only: bool = Query(False),
    include_archived: bool = Query(False),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=500),
    sort_by: str = Query("updated"),
    sort_dir: str = Query("desc"),
    branch_id: UUID | None = Query(None),
):
    from app.modules.branches import resolve_branch_filter

    privileged = _require_crm_access(db, m)
    stmt = select(Enquiry).filter(Enquiry.school_id == m.school_id)
    branch_ids = resolve_branch_filter(db, m, branch_id)
    if branch_ids is not None:
        stmt = stmt.filter(Enquiry.branch_id.in_(branch_ids))
    if not include_archived:
        stmt = stmt.filter(Enquiry.duplicate_of_enquiry_id.is_(None))
    if not privileged:
        stmt = stmt.filter(
            or_(
                Enquiry.assigned_member_id == m.id,
                Enquiry.preferred_instructor_id == m.id,
            )
        )
    if q and q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.filter(
            or_(
                Enquiry.name.ilike(pat),
                Enquiry.phone.ilike(pat),
                Enquiry.email.ilike(pat),
                Enquiry.enquiry_code.ilike(pat),
            )
        )
    if status:
        stmt = stmt.filter(Enquiry.status == status)
    if source:
        stmt = stmt.filter(Enquiry.source == source)
    if assigned_member_id:
        stmt = stmt.filter(Enquiry.assigned_member_id == assigned_member_id)
    if interest_form_id:
        stmt = stmt.filter(Enquiry.interest_form_id == interest_form_id)
    if campaign_name and campaign_name.strip():
        stmt = stmt.filter(Enquiry.campaign_name.ilike(f"%{campaign_name.strip()}%"))
    if submitted_from:
        stmt = stmt.filter(func.date(Enquiry.created) >= submitted_from)
    if submitted_to:
        stmt = stmt.filter(func.date(Enquiry.created) <= submitted_to)
    if overdue_only:
        stmt = stmt.filter(
            Enquiry.next_followup_at.is_not(None),
            Enquiry.next_followup_at < now(),
            Enquiry.status.notin_(["CONVERTED", "NOT_INTERESTED", "CLOSED"]),
        )

    p_col, s_col = resolve_sort(
        sort_by,
        sort_dir,
        {
            "updated": Enquiry.updated,
            "created": Enquiry.created,
            "name": Enquiry.name,
            "status": Enquiry.status,
            "next_followup_at": Enquiry.next_followup_at,
        },
        "updated",
        Enquiry.id,
    )
    rows, meta = paginate_scalars(db, stmt.order_by(p_col, s_col), page=page, page_size=page_size)
    return {
        **meta,
        "items": [
            {
                "id": str(e.id),
                "enquiry_code": e.enquiry_code,
                "name": e.name,
                "phone": e.phone,
                "email": e.email,
                "source": e.source,
                "interest_form_id": str(e.interest_form_id) if e.interest_form_id else None,
                "campaign_name": e.campaign_name,
                "referral_code_id": str(e.referral_code_id) if e.referral_code_id else None,
                "vehicle_interest": e.vehicle_interest,
                "status": e.status,
                "assigned_member_id": str(e.assigned_member_id)
                if e.assigned_member_id
                else None,
                "next_followup_at": e.next_followup_at,
                "last_contact_at": e.last_contact_at,
                "updated": e.updated,
                "created": e.created,
            }
            for e in rows
        ],
    }


PUBLIC_DUPLICATE_MESSAGE = (
    "This enquiry could not be submitted again. If you have already contacted us or "
    "would like to update your details, please contact the driving school."
)


def create_enquiry_checked(
    db: Session,
    *,
    school_id: UUID,
    name: str,
    phone_norm: str | None,
    email_norm: str | None,
    preferred_contact: str,
    source: str,
    vehicle_interest: str | None,
    course_id: UUID | None,
    learner_licence_status: str = "none",
    preferred_timings: str | None = None,
    pickup_required: bool = False,
    pickup_address: str | None = None,
    preferred_instructor_id: UUID | None = None,
    gender: str = "not_specified",
    instructor_preference: str = "no_preference",
    assigned_member_id: UUID | None = None,
    referral_code_id: UUID | None = None,
    interest_form_id: UUID | None = None,
    campaign_name: str | None = None,
    preferred_start_date: date | None = None,
    previous_experience: str | None = None,
    guardian_contact: str | None = None,
    next_followup_at: datetime | None = None,
    notes: str | None = None,
    is_public: bool = False,
    duplicate_resolution: str = "reject",
    duplicate_reason: str | None = None,
) -> Enquiry:
    if phone_norm:
        lock(db, f"enq:{school_id}:phone:{phone_norm}")
    if email_norm:
        lock(db, f"enq:{school_id}:email:{email_norm}")

    contact_conds = []
    if phone_norm:
        contact_conds.append(Enquiry.phone_normalized == phone_norm)
    if email_norm:
        contact_conds.append(func.lower(Enquiry.email) == email_norm)

    note_lines = [notes.strip()] if notes and notes.strip() else []
    distinct_confirmed = False

    if contact_conds:
        active_matches = db.scalars(
            select(Enquiry)
            .filter(
                Enquiry.school_id == school_id,
                Enquiry.duplicate_of_enquiry_id.is_(None),
                Enquiry.distinct_person_confirmed.is_(False),
                Enquiry.status.notin_(["CLOSED", "NOT_INTERESTED", "CONVERTED"]),
                or_(*contact_conds),
            )
            .order_by(Enquiry.created.asc())
        ).all()

        if is_public:
            if active_matches:
                exact = next(
                    (e for e in active_matches if e.course_id == course_id), None
                )
                if exact is not None or course_id is None:
                    raise HTTPException(
                        409,
                        detail={
                            "message": PUBLIC_DUPLICATE_MESSAGE,
                            "error_code": "DUPLICATE_SUBMISSION",
                        },
                    )
                note_lines.append(
                    "Additional course interest submitted for existing prospect."
                )
        else:
            exact = next(
                (e for e in active_matches if e.course_id == course_id), None
            )
            if exact is not None and duplicate_resolution != "confirm_distinct":
                raise HTTPException(
                    409,
                    detail={
                        "message": f"This person already has an active enquiry ({exact.enquiry_code}) for this course. Open the existing enquiry to continue.",
                        "error_code": "EXACT_DUPLICATE",
                        "existing_enquiry_id": str(exact.id),
                        "existing_enquiry_code": exact.enquiry_code,
                    },
                )
            if active_matches and duplicate_resolution == "reject":
                first = active_matches[0]
                raise HTTPException(
                    409,
                    detail={
                        "message": f"Matching contact found on enquiry {first.enquiry_code} ({first.name}). Confirm a distinct person or repeat course interest with a reason.",
                        "error_code": "POTENTIAL_DUPLICATE",
                        "existing_enquiry_id": str(first.id),
                        "existing_enquiry_code": first.enquiry_code,
                    },
                )
            if active_matches and duplicate_resolution in ("confirm_distinct", "repeat_course"):
                require(
                    bool(duplicate_reason and len(duplicate_reason.strip()) >= 5),
                    400,
                    "A meaningful reason (at least 5 characters) is required for a duplicate exception",
                )
                distinct_confirmed = duplicate_resolution == "confirm_distinct"

    code = f"ENQ-{token_hex(3).upper()}"
    enq = Enquiry(
        school_id=school_id,
        enquiry_code=code,
        name=name.strip(),
        phone=phone_norm,
        phone_normalized=phone_norm,
        email=email_norm,
        preferred_contact=preferred_contact,
        source=source,
        vehicle_interest=vehicle_interest,
        course_id=course_id,
        learner_licence_status=learner_licence_status,
        preferred_timings=preferred_timings,
        pickup_required=pickup_required,
        pickup_address=pickup_address,
        preferred_instructor_id=preferred_instructor_id,
        gender=gender,
        instructor_preference=instructor_preference,
        assigned_member_id=assigned_member_id,
        referral_code_id=referral_code_id,
        interest_form_id=interest_form_id,
        campaign_name=campaign_name,
        preferred_start_date=preferred_start_date,
        previous_experience=previous_experience,
        guardian_contact=guardian_contact,
        next_followup_at=next_followup_at,
        notes="\n".join(note_lines) if note_lines else None,
        distinct_person_confirmed=distinct_confirmed,
        status="NEW",
    )
    db.add(enq)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        if is_public:
            raise HTTPException(
                409,
                detail={
                    "message": PUBLIC_DUPLICATE_MESSAGE,
                    "error_code": "DUPLICATE_SUBMISSION",
                },
            )
        raise HTTPException(
            409,
            detail={
                "message": "An active enquiry with these contact details already exists for this course.",
                "error_code": "EXACT_DUPLICATE",
            },
        )
    return enq


class ReconcileEnquiriesInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    duplicate_enquiry_ids: list[UUID] = Field(min_length=1, max_length=25)
    reason: str = Field(min_length=5, max_length=300)


@router.post("/enquiries/{canonical_id}/reconcile")
def reconcile_duplicate_enquiries(
    canonical_id: UUID,
    data: ReconcileEnquiriesInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    privileged = _require_crm_access(db, m)
    require(privileged, 403, "Only authorized staff can reconcile duplicate enquiries")
    canonical = db.scalar(
        select(Enquiry).filter_by(school_id=m.school_id, id=canonical_id)
    )
    require(canonical is not None, 404, "Canonical enquiry not found")
    reason = data.reason.strip()
    reconciled_ids: list[str] = []
    for dup_id in data.duplicate_enquiry_ids:
        if dup_id == canonical.id:
            continue
        dup = db.scalar(
            select(Enquiry).filter_by(school_id=m.school_id, id=dup_id)
        )
        if dup is None or dup.duplicate_of_enquiry_id == canonical.id:
            continue
        for fu in db.scalars(
            select(FollowUp).filter_by(school_id=m.school_id, enquiry_id=dup.id)
        ).all():
            fu.enquiry_id = canonical.id
        for tr in db.scalars(
            select(TrialRequest).filter_by(school_id=m.school_id, enquiry_id=dup.id)
        ).all():
            tr.enquiry_id = canonical.id
        if canonical.referral_code_id is None and dup.referral_code_id is not None:
            canonical.referral_code_id = dup.referral_code_id
        if dup.notes:
            canonical.notes = (
                f"{canonical.notes}\n[Merged from {dup.enquiry_code}]: {dup.notes}"
                if canonical.notes
                else f"[Merged from {dup.enquiry_code}]: {dup.notes}"
            )
        old_status = dup.status
        dup.status = "CLOSED"
        dup.duplicate_of_enquiry_id = canonical.id
        db.add(
            EnquiryStatusHistory(
                school_id=m.school_id,
                enquiry_id=dup.id,
                from_status=old_status,
                to_status="CLOSED",
                changed_by_member_id=m.id,
                note=f"Reconciled into {canonical.enquiry_code}: {reason}",
            )
        )
        reconciled_ids.append(str(dup.id))
    audit(
        db,
        "enquiry.reconciled",
        canonical,
        actor,
        m.school_id,
        reconciled_ids=reconciled_ids,
        reason=reason,
    )
    return {"ok": True, "canonical_id": str(canonical.id), "reconciled_ids": reconciled_ids}


@router.post("/enquiries", status_code=201)
def create_enquiry(data: EnquiryCreate, db: DB, m: Member, actor: Actor):
    _require_crm_access(db, m)
    if data.course_id is not None:
        c = db.scalar(
            select(Course).filter_by(school_id=m.school_id, id=data.course_id)
        )
        require(c is not None, 404, "Course unavailable")
    if data.preferred_instructor_id is not None:
        inst = db.scalar(
            select(Instructor).filter_by(
                school_id=m.school_id, member_id=data.preferred_instructor_id
            )
        )
        require(inst is not None, 404, "Instructor unavailable")
    assignee = data.assigned_member_id or m.id
    assignee_member = member(db, m.school_id, assignee)
    require(assignee_member.active, 400, "Assignee membership inactive")

    ref_id = None
    if data.referral_code:
        ref = db.scalar(
            select(ReferralCode).filter(
                ReferralCode.school_id == m.school_id,
                func.lower(ReferralCode.code) == data.referral_code.strip().lower(),
                ReferralCode.active.is_(True),
            )
        )
        require(ref is not None, 404, "Invalid or inactive referral code")
        ref_id = ref.id

    phone_norm = validate_and_normalize_phone(data.phone, field="phone")
    email_norm = validate_and_normalize_email(data.email, field="email")

    try:
        enq_gender = normalize_gender(data.gender)
    except ValueError as exc:
        require(False, 422, str(exc))
    enq_pref = validate_preference_eligibility(enq_gender, data.instructor_preference)

    selected_course = (
        db.scalar(select(Course).filter_by(school_id=m.school_id, id=data.course_id))
        if data.course_id
        else None
    )
    if data.course_id:
        require(selected_course is not None, 404, "Course unavailable")
    try:
        vehicle_interest = resolve_course_compatible_vehicle_interest(
            selected_course.vehicle_category if selected_course else None,
            data.vehicle_interest,
        )
    except ValueError as exc:
        require(False, 422, str(exc))

    enq = create_enquiry_checked(
        db,
        school_id=m.school_id,
        name=data.name,
        phone_norm=phone_norm,
        email_norm=email_norm,
        preferred_contact=data.preferred_contact,
        source=data.source,
        vehicle_interest=vehicle_interest,
        course_id=data.course_id,
        learner_licence_status=data.learner_licence_status,
        preferred_timings=data.preferred_timings,
        pickup_required=data.pickup_required,
        pickup_address=data.pickup_address,
        preferred_instructor_id=data.preferred_instructor_id,
        gender=enq_gender,
        instructor_preference=enq_pref,
        assigned_member_id=assignee,
        referral_code_id=ref_id,
        next_followup_at=data.next_followup_at,
        notes=data.notes,
        is_public=False,
        duplicate_resolution=data.duplicate_resolution,
        duplicate_reason=data.duplicate_reason,
    )
    code = enq.enquiry_code
    db.add(
        EnquiryStatusHistory(
            school_id=m.school_id,
            enquiry_id=enq.id,
            from_status=None,
            to_status="NEW",
            changed_by_member_id=m.id,
            note="Enquiry created",
        )
    )
    audit(
        db,
        "enquiry.created",
        enq,
        actor,
        m.school_id,
        code=code,
        duplicate_resolution=data.duplicate_resolution,
        duplicate_reason=data.duplicate_reason,
    )
    if assignee != m.id:
        notify(
            db,
            assignee_member.user_id,
            "enquiry.assigned",
            f"New enquiry assigned: {enq.name}",
            f"Enquiry {code} was assigned to you.",
            school_id=m.school_id,
            route=f"/enquiries?selected={enq.id}",
            entity_type="enquiries",
            entity_id=enq.id,
        )
    dupes = find_duplicates(
        db,
        m.school_id,
        phone=enq.phone,
        email=enq.email,
        name=enq.name,
        exclude_enquiry_id=enq.id,
    )
    return {
        "id": str(enq.id),
        "enquiry_code": code,
        "instructor_preference": enq.instructor_preference,
        "potential_duplicates": dupes,
    }


@router.get("/enquiries/{enquiry_id}")
def get_enquiry(enquiry_id: UUID, db: DB, m: Member):
    privileged = _require_crm_access(db, m)
    enq = db.scalar(
        select(Enquiry).filter_by(school_id=m.school_id, id=enquiry_id)
    )
    require(enq is not None, 404, "Enquiry unavailable")
    if not privileged:
        require(
            enq.assigned_member_id == m.id or enq.preferred_instructor_id == m.id,
            404,
            "Enquiry unavailable",
        )
    history = db.scalars(
        select(EnquiryStatusHistory)
        .filter_by(school_id=m.school_id, enquiry_id=enq.id)
        .order_by(EnquiryStatusHistory.created.desc())
    ).all()
    followups = db.scalars(
        select(FollowUp)
        .filter_by(school_id=m.school_id, enquiry_id=enq.id)
        .order_by(FollowUp.due_at.asc())
    ).all()
    trials = db.scalars(
        select(TrialRequest)
        .filter_by(school_id=m.school_id, enquiry_id=enq.id)
        .order_by(TrialRequest.created.desc())
    ).all()
    return {
        "id": str(enq.id),
        "enquiry_code": enq.enquiry_code,
        "name": enq.name,
        "phone": enq.phone,
        "email": enq.email,
        "preferred_contact": enq.preferred_contact,
        "source": enq.source,
        "vehicle_interest": enq.vehicle_interest,
        "course_id": str(enq.course_id) if enq.course_id else None,
        "learner_licence_status": enq.learner_licence_status,
        "preferred_timings": enq.preferred_timings,
        "gender": enq.gender,
        "preference_eligible": is_learner_eligible_for_woman_preference(enq.gender),
        "instructor_preference": enq.instructor_preference,
        "pickup_required": enq.pickup_required,
        "pickup_address": enq.pickup_address,
        "preferred_instructor_id": str(enq.preferred_instructor_id)
        if enq.preferred_instructor_id
        else None,
        "assigned_member_id": str(enq.assigned_member_id)
        if enq.assigned_member_id
        else None,
        "referral_code_id": str(enq.referral_code_id) if enq.referral_code_id else None,
        "linked_learner_id": str(enq.linked_learner_id)
        if enq.linked_learner_id
        else None,
        "status": enq.status,
        "last_contact_at": enq.last_contact_at,
        "next_followup_at": enq.next_followup_at,
        "notes": enq.notes,
        "created": enq.created,
        "updated": enq.updated,
        "status_history": [
            {
                "id": str(h.id),
                "from_status": h.from_status,
                "to_status": h.to_status,
                "note": h.note,
                "created": h.created,
            }
            for h in history
        ],
        "follow_ups": [
            {
                "id": str(f.id),
                "due_at": f.due_at,
                "contact_method": f.contact_method,
                "outcome": f.outcome,
                "notes": f.notes,
                "completed": f.completed,
                "completed_at": f.completed_at,
            }
            for f in followups
        ],
        "trial_requests": [
            {
                "id": str(t.id),
                "lesson_type": t.lesson_type,
                "preferred_date": t.preferred_date,
                "preferred_time_range": t.preferred_time_range,
                "pickup_location": t.pickup_location,
                "status": t.status,
                "outcome": t.outcome,
                "notes": t.notes,
                "created": t.created,
            }
            for t in trials
        ],
        "potential_duplicates": find_duplicates(
            db,
            m.school_id,
            phone=enq.phone,
            email=enq.email,
            name=enq.name,
            exclude_enquiry_id=enq.id,
        ),
    }


@router.patch("/enquiries/{enquiry_id}")
def update_enquiry(
    enquiry_id: UUID,
    data: EnquiryUpdate,
    db: DB,
    m: Member,
    actor: Actor,
):
    privileged = _require_crm_access(db, m)
    enq = db.scalar(
        select(Enquiry).filter_by(school_id=m.school_id, id=enquiry_id)
    )
    require(enq is not None, 404, "Enquiry unavailable")
    if not privileged:
        require(enq.assigned_member_id == m.id, 403, "Cannot edit unassigned enquiry")

    if data.assigned_member_id is not None and data.assigned_member_id != enq.assigned_member_id:
        assignee = member(db, m.school_id, data.assigned_member_id)
        require(assignee.active, 400, "Assignee membership inactive")
        enq.assigned_member_id = data.assigned_member_id
        audit(db, "enquiry.assigned", enq, actor, m.school_id, assignee=str(assignee.id))
        notify(
            db,
            assignee.user_id,
            "enquiry.assigned",
            f"Enquiry assigned: {enq.name}",
            f"Enquiry {enq.enquiry_code} was assigned to you.",
            school_id=m.school_id,
            route=f"/enquiries?selected={enq.id}",
            entity_type="enquiries",
            entity_id=enq.id,
        )

    if data.status is not None and data.status != enq.status:
        allowed = ALLOWED_TRANSITIONS.get(enq.status, set())
        require(
            data.status in allowed,
            409,
            f"Cannot transition enquiry from {enq.status} to {data.status}",
        )
        old_status = enq.status
        enq.status = data.status
        db.add(
            EnquiryStatusHistory(
                school_id=m.school_id,
                enquiry_id=enq.id,
                from_status=old_status,
                to_status=data.status,
                changed_by_member_id=m.id,
                note=data.status_note,
            )
        )
        audit(
            db,
            "enquiry.status_changed",
            enq,
            actor,
            m.school_id,
            from_status=old_status,
            to_status=data.status,
        )

    for field in (
        "name",
        "email",
        "preferred_contact",
        "vehicle_interest",
        "course_id",
        "learner_licence_status",
        "preferred_timings",
        "instructor_preference",
        "pickup_required",
        "pickup_address",
        "preferred_instructor_id",
        "next_followup_at",
        "notes",
    ):
        if field in data.model_fields_set:
            setattr(enq, field, getattr(data, field))
    if "phone" in data.model_fields_set:
        enq.phone = data.phone
        enq.phone_normalized = normalize_phone(data.phone)
    return {"ok": True}


class FollowUpCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    due_at: datetime
    contact_method: Literal["phone", "whatsapp", "email", "in_person"] = "phone"
    assigned_member_id: UUID | None = None
    notes: str | None = Field(None, max_length=500)


class FollowUpUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    completed: bool | None = None
    outcome: str | None = Field(None, max_length=200)
    notes: str | None = Field(None, max_length=500)
    due_at: datetime | None = None


@router.get("/follow-ups")
def list_follow_ups(
    db: DB,
    m: Member,
    overdue_only: bool = Query(False),
    completed: bool | None = Query(None),
):
    privileged = _require_crm_access(db, m)
    stmt = (
        select(FollowUp, Enquiry)
        .join(
            Enquiry,
            (Enquiry.school_id == FollowUp.school_id)
            & (Enquiry.id == FollowUp.enquiry_id),
        )
        .filter(FollowUp.school_id == m.school_id)
    )
    if not privileged:
        stmt = stmt.filter(FollowUp.assigned_member_id == m.id)
    if completed is not None:
        stmt = stmt.filter(FollowUp.completed.is_(completed))
    if overdue_only:
        stmt = stmt.filter(FollowUp.completed.is_(False), FollowUp.due_at < now())

    rows = db.execute(stmt.order_by(FollowUp.due_at.asc()).limit(100)).all()
    return {
        "items": [
            {
                "id": str(f.id),
                "enquiry_id": str(f.enquiry_id),
                "enquiry_code": e.enquiry_code,
                "enquiry_name": e.name,
                "assigned_member_id": str(f.assigned_member_id),
                "due_at": f.due_at,
                "contact_method": f.contact_method,
                "outcome": f.outcome,
                "notes": f.notes,
                "completed": f.completed,
                "completed_at": f.completed_at,
            }
            for f, e in rows
        ]
    }


@router.post("/enquiries/{enquiry_id}/follow-ups", status_code=201)
def create_follow_up(
    enquiry_id: UUID,
    data: FollowUpCreate,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_crm_access(db, m)
    enq = db.scalar(
        select(Enquiry).filter_by(school_id=m.school_id, id=enquiry_id)
    )
    require(enq is not None, 404, "Enquiry unavailable")
    assignee_id = data.assigned_member_id or enq.assigned_member_id or m.id
    member(db, m.school_id, assignee_id)
    f = FollowUp(
        school_id=m.school_id,
        enquiry_id=enq.id,
        assigned_member_id=assignee_id,
        due_at=data.due_at,
        contact_method=data.contact_method,
        notes=data.notes,
    )
    db.add(f)
    enq.next_followup_at = data.due_at
    audit(db, "followup.created", f, actor, m.school_id, enquiry_id=str(enq.id))
    return {"id": str(f.id)}


@router.patch("/follow-ups/{followup_id}")
def update_follow_up(
    followup_id: UUID,
    data: FollowUpUpdate,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_crm_access(db, m)
    f = db.scalar(
        select(FollowUp).filter_by(school_id=m.school_id, id=followup_id)
    )
    require(f is not None, 404, "Follow-up unavailable")
    enq = db.scalar(
        select(Enquiry).filter_by(school_id=m.school_id, id=f.enquiry_id)
    )
    if data.outcome is not None:
        f.outcome = data.outcome
    if data.notes is not None:
        f.notes = data.notes
    if data.due_at is not None:
        f.due_at = data.due_at
        if enq:
            enq.next_followup_at = data.due_at
    if data.completed is not None:
        f.completed = data.completed
        f.completed_at = now() if data.completed else None
        if data.completed and enq:
            enq.last_contact_at = now()
            if enq.status == "NEW":
                enq.status = "CONTACTED"
                db.add(
                    EnquiryStatusHistory(
                        school_id=m.school_id,
                        enquiry_id=enq.id,
                        from_status="NEW",
                        to_status="CONTACTED",
                        changed_by_member_id=m.id,
                        note="Follow-up completed",
                    )
                )
    audit(db, "followup.updated", f, actor, m.school_id, completed=f.completed)
    return {"ok": True}


class TrialRequestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lesson_type: str = Field(min_length=1, max_length=80)
    preferred_date: date | None = None
    preferred_time_range: str | None = Field(None, max_length=80)
    pickup_location: str | None = Field(None, max_length=240)
    notes: str | None = Field(None, max_length=500)


class TrialRequestUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal[
        "REQUESTED", "AWAITING_SCHEDULING", "COMPLETED", "CANCELLED"
    ] | None = None
    outcome: str | None = Field(None, max_length=300)
    notes: str | None = Field(None, max_length=500)


@router.get("/trial-requests")
def list_trial_requests(db: DB, m: Member):
    _require_crm_access(db, m)
    rows = db.execute(
        select(TrialRequest, Enquiry)
        .join(
            Enquiry,
            (Enquiry.school_id == TrialRequest.school_id)
            & (Enquiry.id == TrialRequest.enquiry_id),
        )
        .filter(TrialRequest.school_id == m.school_id)
        .order_by(TrialRequest.created.desc())
        .limit(100)
    ).all()
    return {
        "items": [
            {
                "id": str(t.id),
                "enquiry_id": str(t.enquiry_id),
                "enquiry_code": e.enquiry_code,
                "enquiry_name": e.name,
                "lesson_type": t.lesson_type,
                "preferred_date": t.preferred_date,
                "preferred_time_range": t.preferred_time_range,
                "pickup_location": t.pickup_location,
                "status": t.status,
                "outcome": t.outcome,
                "notes": t.notes,
                "created": t.created,
            }
            for t, e in rows
        ]
    }


@router.post("/enquiries/{enquiry_id}/trial-requests", status_code=201)
def create_trial_request(
    enquiry_id: UUID,
    data: TrialRequestCreate,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_crm_access(db, m)
    enq = db.scalar(
        select(Enquiry).filter_by(school_id=m.school_id, id=enquiry_id)
    )
    require(enq is not None, 404, "Enquiry unavailable")
    tr = TrialRequest(
        school_id=m.school_id,
        enquiry_id=enq.id,
        lesson_type=data.lesson_type.strip(),
        preferred_date=data.preferred_date,
        preferred_time_range=data.preferred_time_range,
        pickup_location=data.pickup_location,
        coordinator_member_id=m.id,
        status="AWAITING_SCHEDULING",
        notes=data.notes,
    )
    db.add(tr)
    if enq.status in ("NEW", "CONTACTED", "INTERESTED"):
        old = enq.status
        enq.status = "TRIAL_REQUESTED"
        db.add(
            EnquiryStatusHistory(
                school_id=m.school_id,
                enquiry_id=enq.id,
                from_status=old,
                to_status="TRIAL_REQUESTED",
                changed_by_member_id=m.id,
                note="Trial lesson requested",
            )
        )
    audit(db, "trial.requested", tr, actor, m.school_id, enquiry_id=str(enq.id))
    return {"id": str(tr.id), "status": tr.status}


@router.patch("/trial-requests/{trial_id}")
def update_trial_request(
    trial_id: UUID,
    data: TrialRequestUpdate,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_crm_access(db, m)
    tr = db.scalar(
        select(TrialRequest).filter_by(school_id=m.school_id, id=trial_id)
    )
    require(tr is not None, 404, "Trial request unavailable")
    if data.status is not None:
        tr.status = data.status
        if data.status == "COMPLETED":
            enq = db.scalar(
                select(Enquiry).filter_by(school_id=m.school_id, id=tr.enquiry_id)
            )
            if enq and enq.status == "TRIAL_REQUESTED":
                enq.status = "TRIAL_COMPLETED"
                db.add(
                    EnquiryStatusHistory(
                        school_id=m.school_id,
                        enquiry_id=enq.id,
                        from_status="TRIAL_REQUESTED",
                        to_status="TRIAL_COMPLETED",
                        changed_by_member_id=m.id,
                        note="Trial outcome recorded",
                    )
                )
    if data.outcome is not None:
        tr.outcome = data.outcome
    if data.notes is not None:
        tr.notes = data.notes
    audit(db, "trial.updated", tr, actor, m.school_id, status=tr.status)
    return {"ok": True}


class ReopenEnquiryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=5, max_length=300)


@router.post("/enquiries/{enquiry_id}/reopen")
def reopen_enquiry(enquiry_id: UUID, data: ReopenEnquiryIn, db: DB, m: Member, actor: Actor):
    _require_crm_access(db, m)
    enq = db.scalar(select(Enquiry).filter_by(school_id=m.school_id, id=enquiry_id))
    require(enq is not None, 404, "Enquiry unavailable")
    require(enq.status in {"CLOSED", "NOT_INTERESTED"}, 409, "Only closed or not-interested enquiries can be reopened")
    old_status = enq.status
    enq.status = "CONTACTED"
    db.add(
        EnquiryStatusHistory(
            school_id=m.school_id,
            enquiry_id=enq.id,
            from_status=old_status,
            to_status="CONTACTED",
            changed_by_member_id=m.id,
            note=f"Reopened: {data.reason.strip()}",
        )
    )
    audit(db, "enquiry.reopened", enq, actor, m.school_id, from_status=old_status, reason=data.reason.strip())
    return {"ok": True, "status": enq.status}
