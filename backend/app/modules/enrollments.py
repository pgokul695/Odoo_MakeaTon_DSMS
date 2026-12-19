from secrets import token_hex
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.core.capabilities import effective_permissions
from app.core.config import settings as cfg
from app.core.preferences import (
    InstructorPreference,
    resolve_effective_preference,
    validate_preference_eligibility,
)
from app.core.pagination import paginate_rows, resolve_sort
from app.core.permissions import Actor, Member, learner, member, roles
from app.core.security import audit, lock, now, require
from app.db.models import (
    Course,
    CourseActivityRequirement,
    LearnerDocument,
    EmailDelivery,
    Enquiry,
    EnquiryStatusHistory,
    Enrollment,
    EnrollmentAgreement,
    EnrollmentEntitlement,
    EnrollmentStatusHistory,
    EntitlementAdjustment,
    Guardian,
    Instructor,
    Invoice,
    Learner,
    Membership,
    School,
    User,
)
from app.db.session import DB
from app.integrations.email import send_transactional_email, sync_resend_delivery_status
from app.modules.finance import (
    _get_or_create_billing_config,
    ensure_enrollment_invoice,
    payment_satisfies_activation,
)
from app.modules.notifications import notify

router = APIRouter(prefix="/schools/{school_id}/enrollments")

ALLOWED_ENROLLMENT_TRANSITIONS: dict[str, set[str]] = {
    "DRAFT": {
        "PENDING_DOCUMENTS",
        "PENDING_AGREEMENT",
        "PENDING_APPROVAL",
        "CANCELLED",
    },
    "PENDING_DOCUMENTS": {"PENDING_AGREEMENT", "PENDING_APPROVAL", "CANCELLED"},
    "PENDING_AGREEMENT": {"PENDING_APPROVAL", "CANCELLED"},
    "PENDING_APPROVAL": {
        "APPROVED",
        "ACTIVE",
        "PENDING_DOCUMENTS",
        "REJECTED",
        "CANCELLED",
    },
    "APPROVED": {"ACTIVE", "PENDING_DOCUMENTS", "CANCELLED"},
    "ACTIVE": {"SUSPENDED", "COMPLETED", "CANCELLED"},
    "SUSPENDED": {"ACTIVE", "CANCELLED"},
    "COMPLETED": set(),
    "REJECTED": set(),
    "CANCELLED": set(),
}


def _course_snapshot(c: Course) -> dict:
    return {
        "course_id": str(c.id),
        "code": c.code,
        "name": c.name,
        "version": c.version,
        "vehicle_category": c.vehicle_category,
        "pricing_model": c.pricing_model,
        "base_price_paise": c.base_price_paise,
        "extra_lesson_price_paise": c.extra_lesson_price_paise,
        "cancellation_hours": c.cancellation_hours,
        "practical_lesson_count": c.practical_lesson_count,
        "lesson_duration_minutes": c.lesson_duration_minutes,
        "additional_sessions": c.additional_sessions or {},
        "included_services": c.included_services or [],
    }


def initialize_entitlements(db: DB, e: Enrollment) -> None:
    existing = db.scalars(
        select(EnrollmentEntitlement).filter_by(
            school_id=e.school_id, enrollment_id=e.id
        )
    ).all()
    if existing:
        return
    reqs = db.scalars(
        select(CourseActivityRequirement).filter_by(
            school_id=e.school_id, course_id=e.course_id
        )
    ).all()
    if reqs:
        for req in reqs:
            if req.consumes_entitlement:
                db.add(
                    EnrollmentEntitlement(
                        school_id=e.school_id,
                        enrollment_id=e.id,
                        activity_type=req.activity_type,
                        purchased_count=req.session_count,
                    )
                )
    else:
        snap = e.course_snapshot or {}
        count = int(snap.get("practical_lesson_count") or 1)
        act = (
            "practical_riding"
            if snap.get("vehicle_category") == "two_wheeler"
            else "practical_driving"
        )
        db.add(
            EnrollmentEntitlement(
                school_id=e.school_id,
                enrollment_id=e.id,
                activity_type=act,
                purchased_count=count,
            )
        )


def _get_scoped_enrollment(db: DB, m: Member, enrollment_id: UUID) -> Enrollment:
    e = db.scalar(
        select(Enrollment).filter_by(school_id=m.school_id, id=enrollment_id)
    )
    require(e is not None, 404, "Enrollment unavailable")
    # Reuse authoritative learner access policy
    learner(db, m, e.learner_id)
    return e


class EnrollmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    learner_id: UUID | None = None
    new_learner: dict | None = None
    course_id: UUID
    enquiry_id: UUID | None = None
    pickup_required: bool | None = None
    pickup_address: str | None = Field(None, max_length=300)
    preferred_instructor_id: UUID | None = None
    instructor_preference: InstructorPreference | None = None
    notes: str | None = Field(None, max_length=1000)


class EnrollmentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    course_id: UUID | None = None
    pickup_required: bool | None = None
    pickup_address: str | None = Field(None, max_length=300)
    preferred_instructor_id: UUID | None = None
    instructor_preference: InstructorPreference | None = None
    notes: str | None = Field(None, max_length=1000)
    status: Literal[
        "DRAFT",
        "PENDING_DOCUMENTS",
        "PENDING_AGREEMENT",
        "PENDING_APPROVAL",
        "APPROVED",
        "ACTIVE",
        "SUSPENDED",
        "COMPLETED",
        "REJECTED",
        "CANCELLED",
    ] | None = None
    status_note: str | None = Field(None, max_length=300)


CURRENT_AGREEMENT_VERSION = "v1.0-internal"
AGREEMENT_TERMS_TEXT = (
    "1. Training Schedule & Attendance: Practical and theory sessions are scheduled based on instructor "
    "and vehicle availability and must follow school cancellation notice windows.\n"
    "2. Fee & Refund Policy: Agreed course fees cover the included sessions in the course package. "
    "Government licence/test fees are accounted separately where applicable.\n"
    "3. Safety & Conduct: Learners must carry valid identification/learner licence where required and "
    "follow instructor safety directions during all vehicle sessions."
)


class AgreementAccept(BaseModel):
    model_config = ConfigDict(extra="forbid")
    signature_name: str = Field(min_length=1, max_length=120)
    accepted_terms: bool
    agreement_version: str = Field(
        default=CURRENT_AGREEMENT_VERSION, min_length=1, max_length=40
    )
    signer_relationship: Literal["self", "parent", "guardian", "sponsor"] = "self"
    acknowledgement_method: Literal[
        "learner_electronic", "parent_electronic", "in_person_recorded"
    ] | None = None
    notes: str | None = Field(None, max_length=500)
    approve_enrollment: bool = False


class ApprovalActionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str | None = Field(None, max_length=500)


class RejectionActionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=3, max_length=500)


@router.get("")
def list_enrollments(
    db: DB,
    m: Member,
    learner_id: UUID | None = Query(None),
    status: str | None = Query(None),
):
    sid = m.school_id
    r = roles(db, m)
    privileged = bool(r & {"owner", "admin", "office"})
    stmt = (
        select(Enrollment, Learner, Membership, User)
        .join(
            Learner,
            (Learner.school_id == Enrollment.school_id)
            & (Learner.member_id == Enrollment.learner_id),
        )
        .join(
            Membership,
            (Membership.school_id == Learner.school_id)
            & (Membership.id == Learner.member_id),
        )
        .join(User, User.id == Membership.user_id)
        .filter(Enrollment.school_id == sid)
    )
    if not privileged:
        allowed_ids: set[UUID] = set()
        if "student" in r:
            allowed_ids.add(m.id)
        if "instructor" in r:
            assigned = db.scalars(
                select(Learner.member_id).filter_by(
                    school_id=sid, instructor_id=m.id
                )
            ).all()
            allowed_ids.update(assigned)
        if "parent" in r:
            linked = db.scalars(
                select(Guardian.learner_id).filter_by(
                    school_id=sid, parent_id=m.id, active=True
                )
            ).all()
            allowed_ids.update(linked)
        if not allowed_ids:
            return {"items": []}
        stmt = stmt.filter(Enrollment.learner_id.in_(allowed_ids))

    if learner_id is not None:
        stmt = stmt.filter(Enrollment.learner_id == learner_id)
    if status:
        stmt = stmt.filter(Enrollment.status == status)

    rows = db.execute(stmt.order_by(Enrollment.updated.desc()).limit(100)).all()
    return {
        "items": [
            {
                "id": str(e.id),
                "enrollment_code": e.enrollment_code,
                "learner_id": str(e.learner_id),
                "learner_name": l_row.display_name or u_row.name,
                "course_name": e.course_snapshot.get("name"),
                "agreed_price_paise": e.agreed_price_paise,
                "status": e.status,
                "enquiry_id": str(e.enquiry_id) if e.enquiry_id else None,
                "created": e.created,
                "updated": e.updated,
            }
            for e, l_row, _, u_row in rows
        ]
    }


@router.get("/paged")
def list_enrollments_paged(
    db: DB,
    m: Member,
    q: str = Query("", max_length=120),
    status: str = Query("all"),
    instructor_preference: str = Query("all"),
    sort_by: Literal["created", "agreed_price", "status", "learner"] = Query("created"),
    sort_dir: Literal["asc", "desc"] = Query("desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    branch_id: UUID | None = Query(None),
):
    from app.modules.branches import resolve_branch_filter

    sid = m.school_id
    r = roles(db, m)
    privileged = bool(r & {"owner", "admin", "office"})
    stmt = (
        select(Enrollment, Learner, User)
        .join(
            Learner,
            (Learner.school_id == Enrollment.school_id)
            & (Learner.member_id == Enrollment.learner_id),
        )
        .join(
            Membership,
            (Membership.school_id == Learner.school_id)
            & (Membership.id == Learner.member_id),
        )
        .join(User, User.id == Membership.user_id)
        .filter(Enrollment.school_id == sid)
    )
    if privileged:
        branch_ids = resolve_branch_filter(db, m, branch_id)
        if branch_ids is not None:
            stmt = stmt.filter(Enrollment.branch_id.in_(branch_ids))
    if not privileged:
        allowed_ids: set[UUID] = set()
        if "student" in r:
            allowed_ids.add(m.id)
        if "instructor" in r:
            assigned = db.scalars(
                select(Learner.member_id).filter_by(school_id=sid, instructor_id=m.id)
            ).all()
            allowed_ids.update(assigned)
        if "parent" in r:
            linked = db.scalars(
                select(Guardian.learner_id).filter_by(
                    school_id=sid, parent_id=m.id, active=True
                )
            ).all()
            allowed_ids.update(linked)
        if not allowed_ids:
            return {"items": [], "page": page, "page_size": page_size, "total": 0, "total_pages": 1, "has_next": False, "has_previous": False}
        stmt = stmt.filter(Enrollment.learner_id.in_(allowed_ids))

    if status != "all":
        stmt = stmt.filter(Enrollment.status == status)
    if q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.filter(
            (Enrollment.enrollment_code.ilike(pat))
            | (Learner.display_name.ilike(pat))
            | (User.name.ilike(pat))
        )

    p_col, s_col = resolve_sort(
        sort_by,
        sort_dir,
        {
            "created": Enrollment.created,
            "agreed_price": Enrollment.agreed_price_paise,
            "status": Enrollment.status,
            "learner": User.name,
        },
        "created",
        Enrollment.id,
    )
    rows, meta = paginate_rows(db, stmt.order_by(p_col, s_col), page=page, page_size=page_size)
    return {
        "items": [
            {
                "id": str(e.id),
                "enrollment_code": e.enrollment_code,
                "learner_id": str(e.learner_id),
                "learner_name": l_row.display_name or u_row.name,
                "course_name": e.course_snapshot.get("name") if e.course_snapshot else None,
                "agreed_price_paise": e.agreed_price_paise,
                "status": e.status,
                "enquiry_id": str(e.enquiry_id) if e.enquiry_id else None,
                "created": e.created,
                "updated": e.updated,
            }
            for e, l_row, u_row in rows
        ],
        **meta,
    }


@router.post("", status_code=201)
def create_enrollment(data: EnrollmentCreate, db: DB, m: Member, actor: Actor):
    r = roles(db, m)
    privileged = bool(r & {"owner", "admin", "office"})
    target_learner_id = data.learner_id
    if target_learner_id is None:
        require(
            data.new_learner is not None and privileged,
            422,
            "Provide an existing learner or new learner details.",
        )
        from app.modules.schools import LearnerCreateInput, create_learner_profile

        created_lr = create_learner_profile(
            LearnerCreateInput.model_validate(data.new_learner), db, m, actor
        )
        target_learner_id = UUID(created_lr["id"])

    p = learner(db, m, target_learner_id)
    if not privileged:
        is_parent = "parent" in r and db.scalar(
            select(Guardian).filter_by(
                school_id=m.school_id,
                parent_id=m.id,
                learner_id=target_learner_id,
                active=True,
                can_manage_enrollment=True,
            )
        )
        require(target_learner_id == m.id or bool(is_parent), 403, "Cannot create enrollment")

    c = db.scalar(
        select(Course).filter_by(
            school_id=m.school_id, id=data.course_id, active=True
        )
    )
    require(c is not None, 404, "Course unavailable")

    dup_enr = db.scalar(
        select(Enrollment).filter(
            Enrollment.school_id == m.school_id,
            Enrollment.learner_id == target_learner_id,
            Enrollment.course_id == data.course_id,
            Enrollment.status.in_(["DRAFT", "PENDING_REVIEW", "ACTIVE"]),
        )
    )
    require(
        dup_enr is None,
        409,
        "Learner already has an active or pending enrollment for this course",
    )

    enq = None
    if data.enquiry_id is not None:
        lock(db, f"convert:{m.school_id}:{data.enquiry_id}")
        enq = db.scalar(
            select(Enquiry)
            .filter_by(school_id=m.school_id, id=data.enquiry_id)
            .with_for_update()
        )
        require(enq is not None, 404, "Enquiry unavailable")
        existing = db.scalar(
            select(Enrollment).filter_by(
                school_id=m.school_id, enquiry_id=data.enquiry_id
            )
        )
        require(existing is None, 409, "Enquiry has already been converted to an enrollment")

    if data.preferred_instructor_id is not None:
        inst = db.scalar(
            select(Instructor).filter_by(
                school_id=m.school_id, member_id=data.preferred_instructor_id
            )
        )
        require(inst is not None, 404, "Instructor unavailable")

    code = f"ENR-{token_hex(3).upper()}"
    pickup_req = (
        data.pickup_required
        if data.pickup_required is not None
        else (enq.pickup_required if enq else p.pickup_required)
    )
    pickup_addr = (
        data.pickup_address
        if data.pickup_address is not None
        else (enq.pickup_address if enq else p.pickup_address)
    )
    pref_inst = (
        data.preferred_instructor_id
        or (enq.preferred_instructor_id if enq else None)
        or p.instructor_id
    )
    if enq and enq.gender != "not_specified" and p.gender == "not_specified":
        p.gender = enq.gender
    enr_pref = (
        data.instructor_preference
        if data.instructor_preference is not None
        else (
            enq.instructor_preference
            if enq and enq.instructor_preference != "no_preference"
            else None
        )
    )
    if enr_pref is not None:
        validate_preference_eligibility(p.gender, enr_pref)
    if enq and enq.instructor_preference != "no_preference" and p.instructor_preference == "no_preference":
        p.instructor_preference = enq.instructor_preference
    notes = data.notes if data.notes is not None else (enq.notes if enq else None)

    e = Enrollment(
        school_id=m.school_id,
        enrollment_code=code,
        learner_id=target_learner_id,
        enquiry_id=enq.id if enq else None,
        course_id=c.id,
        referral_code_id=enq.referral_code_id if enq else None,
        course_snapshot=_course_snapshot(c),
        agreed_price_paise=c.base_price_paise,
        status="DRAFT",
        pickup_required=pickup_req,
        pickup_address=pickup_addr,
        preferred_instructor_id=pref_inst,
        instructor_preference=enr_pref,
        created_by_member_id=m.id,
        notes=notes,
    )
    db.add(e)
    db.flush()
    db.add(
        EnrollmentStatusHistory(
            school_id=m.school_id,
            enrollment_id=e.id,
            from_status=None,
            to_status="DRAFT",
            changed_by_member_id=m.id,
            note="Converted from enquiry" if enq else "Enrollment draft created",
        )
    )
    if enq:
        old_enq_status = enq.status
        enq.linked_learner_id = data.learner_id
        enq.status = "CONVERTED"
        db.add(
            EnquiryStatusHistory(
                school_id=m.school_id,
                enquiry_id=enq.id,
                from_status=old_enq_status,
                to_status="CONVERTED",
                changed_by_member_id=m.id,
                note=f"Converted to enrollment {code}",
            )
        )
        audit(db, "enquiry.converted", enq, actor, m.school_id, enrollment_id=str(e.id))

    audit(db, "enrollment.created", e, actor, m.school_id, code=code)
    return {"id": str(e.id), "enrollment_code": code, "status": e.status}


@router.get("/agreement-template")
def get_agreement_template(db: DB, m: Member):
    require(m.school_id is not None, 403, "Access denied")
    return {
        "agreement_version": CURRENT_AGREEMENT_VERSION,
        "terms_text": AGREEMENT_TERMS_TEXT,
    }


@router.get("/{enrollment_id}")
def get_enrollment(enrollment_id: UUID, db: DB, m: Member):
    e = _get_scoped_enrollment(db, m, enrollment_id)
    lr = db.scalar(
        select(Learner).filter_by(school_id=m.school_id, member_id=e.learner_id)
    )
    lr_user = db.scalar(
        select(User)
        .join(Membership, Membership.user_id == User.id)
        .filter(Membership.school_id == m.school_id, Membership.id == e.learner_id)
    )
    agreement = db.scalar(
        select(EnrollmentAgreement).filter_by(
            school_id=m.school_id, enrollment_id=e.id
        )
    )
    history = db.scalars(
        select(EnrollmentStatusHistory)
        .filter_by(school_id=m.school_id, enrollment_id=e.id)
        .order_by(EnrollmentStatusHistory.created.desc())
    ).all()
    activation_status = _evaluate_activation_readiness(db, e, agreement)
    return {
        "id": str(e.id),
        "enrollment_code": e.enrollment_code,
        "learner_id": str(e.learner_id),
        "learner_name": (
            lr.display_name if lr and lr.display_name else (lr_user.name if lr_user else None)
        ),
        "enquiry_id": str(e.enquiry_id) if e.enquiry_id else None,
        "course_id": str(e.course_id),
        "course_snapshot": e.course_snapshot,
        "agreed_price_paise": e.agreed_price_paise,
        "status": e.status,
        "pickup_required": e.pickup_required,
        "pickup_address": e.pickup_address,
        "preferred_instructor_id": str(e.preferred_instructor_id)
        if e.preferred_instructor_id
        else None,
        "instructor_preference": e.instructor_preference,
        "effective_instructor_preference": resolve_effective_preference(
            e.instructor_preference, lr.instructor_preference if lr else None
        ),
        "approved_at": e.approved_at,
        "activation_status": activation_status,
        "notes": e.notes,
        "created": e.created,
        "updated": e.updated,
        "applicable_agreement": {
            "agreement_version": CURRENT_AGREEMENT_VERSION,
            "terms_text": AGREEMENT_TERMS_TEXT,
        },
        "agreement": {
            "id": str(agreement.id),
            "agreement_version": agreement.agreement_version,
            "terms_snapshot": agreement.terms_snapshot,
            "signature_name": agreement.signature_name,
            "signer_relationship": (agreement.terms_snapshot or {}).get("signer_relationship", "self"),
            "acknowledgement_method": (agreement.terms_snapshot or {}).get(
                "acknowledgement_method", "learner_electronic"
            ),
            "recorded_by_name": (agreement.terms_snapshot or {}).get("recorded_by_name"),
            "notes": (agreement.terms_snapshot or {}).get("notes"),
            "accepted_at": agreement.accepted_at,
        }
        if agreement
        else None,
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
    }


@router.patch("/{enrollment_id}")
def update_enrollment(
    enrollment_id: UUID,
    data: EnrollmentUpdate,
    db: DB,
    m: Member,
    actor: Actor,
):
    e = _get_scoped_enrollment(db, m, enrollment_id)
    r = roles(db, m)
    privileged = bool(r & {"owner", "admin", "office"})

    if data.course_id is not None and data.course_id != e.course_id:
        require(e.status == "DRAFT", 409, "Course can only be changed while in DRAFT")
        c = db.scalar(
            select(Course).filter_by(
                school_id=m.school_id, id=data.course_id, active=True
            )
        )
        require(c is not None, 404, "Course unavailable")
        e.course_id = c.id
        e.course_snapshot = _course_snapshot(c)
        e.agreed_price_paise = c.base_price_paise

    for field in (
        "pickup_required",
        "pickup_address",
        "preferred_instructor_id",
        "instructor_preference",
        "notes",
    ):
        if field in data.model_fields_set:
            setattr(e, field, getattr(data, field))

    if data.status is not None and data.status != e.status:
        allowed = ALLOWED_ENROLLMENT_TRANSITIONS.get(e.status, set())
        require(
            data.status in allowed,
            409,
            f"Cannot transition enrollment from {e.status} to {data.status}",
        )
        if data.status in ("ACTIVE", "SUSPENDED", "COMPLETED"):
            require(privileged, 403, "Only authorized staff can activate or suspend enrollments")
        if data.status == "ACTIVE":
            agr = db.scalar(
                select(EnrollmentAgreement).filter_by(
                    school_id=m.school_id, enrollment_id=e.id
                )
            )
            require(
                agr is not None,
                409,
                "Enrollment agreement acknowledgement is required before activation",
            )
            inv = ensure_enrollment_invoice(db, m.school_id, e, m.id)
            b_cfg = _get_or_create_billing_config(db, m.school_id)
            paid_p = inv.paid_paise if inv else 0
            total_p = inv.total_paise if inv else e.agreed_price_paise
            if not payment_satisfies_activation(b_cfg, paid_p, total_p):
                if b_cfg.require_full_payment_before_training:
                    require(
                        False,
                        409,
                        "Full payment is required by school policy before activation",
                    )
                require(
                    False,
                    409,
                    f"Minimum initial payment of ₹{min(b_cfg.min_activation_payment_paise, total_p) / 100:.0f} is required before activation",
                )
            if e.approved_by_member_id is None:
                e.approved_by_member_id = m.id
                e.approved_at = now()
            initialize_entitlements(db, e)

        old_status = e.status
        e.status = data.status
        db.add(
            EnrollmentStatusHistory(
                school_id=m.school_id,
                enrollment_id=e.id,
                from_status=old_status,
                to_status=data.status,
                changed_by_member_id=m.id,
                note=data.status_note,
            )
        )
        audit(
            db,
            f"enrollment.{data.status.lower()}",
            e,
            actor,
            m.school_id,
            from_status=old_status,
            to_status=data.status,
        )
        target_member = member(db, m.school_id, e.learner_id)
        notify(
            db,
            target_member.user_id,
            f"enrollment.{data.status.lower()}",
            f"Enrollment {data.status.replace('_', ' ').title()}",
            f"Enrollment {e.enrollment_code} is now {data.status.replace('_', ' ').lower()}.",
            school_id=m.school_id,
            route=f"/learners?selected={e.learner_id}",
            entity_type="enrollments",
            entity_id=e.id,
        )
        if data.status == "ACTIVE":
            db.commit()
            _send_enrollment_confirmation_email(db, e)
    return {"ok": True}


def _enrollment_recipient(db: DB, e: Enrollment) -> tuple[School | None, User | None]:
    school = db.get(School, e.school_id)
    target_member = member(db, e.school_id, e.learner_id)
    user = db.get(User, target_member.user_id) if target_member else None
    return school, user


def _send_enrollment_agreement_email(
    db: DB, e: Enrollment, agr: EnrollmentAgreement
) -> EmailDelivery | None:
    school, user = _enrollment_recipient(db, e)
    if not school or not user or not user.email:
        return None
    course_name = (e.course_snapshot or {}).get("name") or "Driving Course"
    ack_date = agr.accepted_at.strftime("%d %b %Y, %H:%M UTC")
    workspace_url = f"{cfg.frontend_url}/enrollments/{e.id}"
    next_steps = (
        "Your enrollment is now pending final approval by the school. "
        "You can track your documents, lessons, and invoices in your enrollment workspace."
        if e.status == "PENDING_APPROVAL"
        else "You can view your enrollment details, schedule, and invoices in your enrollment workspace."
    )
    return send_transactional_email(
        db,
        event_type="enrollment.agreement_acknowledged",
        recipient_email=user.email,
        subject=f"{school.name} · Enrollment Agreement Acknowledged ({e.enrollment_code})",
        title="Enrollment agreement acknowledged",
        body=(
            f"Hello {user.name}, your enrollment agreement for {course_name} "
            f"at {school.name} has been acknowledged."
        ),
        school_id=school.id,
        school_name=school.name,
        user_id=user.id,
        target_type="enrollments",
        target_id=e.id,
        details=[
            ("Driving school", school.name),
            ("Learner", user.name),
            ("Enrollment reference", e.enrollment_code),
            ("Course", course_name),
            ("Agreement status", f"Acknowledged ({agr.agreement_version})"),
            ("Signed by", agr.signature_name),
            ("Acknowledged on", ack_date),
        ],
        action_label="Open enrollment workspace",
        action_url=workspace_url,
        next_steps=next_steps,
    )


def _send_enrollment_confirmation_email(
    db: DB, e: Enrollment
) -> EmailDelivery | None:
    school, user = _enrollment_recipient(db, e)
    if not school or not user or not user.email:
        return None
    course_name = (e.course_snapshot or {}).get("name") or "Driving Course"
    workspace_url = f"{cfg.frontend_url}/enrollments/{e.id}"
    return send_transactional_email(
        db,
        event_type="enrollment.confirmed",
        recipient_email=user.email,
        subject=f"{school.name} · Enrollment Confirmed ({e.enrollment_code})",
        title="Enrollment confirmed",
        body=(
            f"Hello {user.name}, your enrollment for {course_name} at {school.name} is now active."
        ),
        school_id=school.id,
        school_name=school.name,
        user_id=user.id,
        target_type="enrollments",
        target_id=e.id,
        details=[
            ("Driving school", school.name),
            ("Learner", user.name),
            ("Enrollment reference", e.enrollment_code),
            ("Course", course_name),
            ("Status", "Active"),
        ],
        action_label="Open enrollment workspace",
        action_url=workspace_url,
        next_steps="You can now schedule your driving lessons and view your course progress.",
    )


def _can_approve_enrollment(db: DB, m: Member) -> bool:
    return "enrollments.approve" in effective_permissions(db, m)


def _evaluate_activation_readiness(
    db: DB, e: Enrollment, agreement: EnrollmentAgreement | None
) -> dict:
    b_cfg = _get_or_create_billing_config(db, e.school_id)
    inv = db.scalar(
        select(Invoice)
        .filter(
            Invoice.school_id == e.school_id,
            Invoice.enrollment_id == e.id,
            Invoice.document_status != "VOID",
        )
        .order_by(Invoice.created.desc())
    )
    docs_count = int(
        db.scalar(
            select(func.count(LearnerDocument.id)).filter(
                LearnerDocument.school_id == e.school_id,
                LearnerDocument.learner_id == e.learner_id,
            )
        )
        or 0
    )
    blocking: list[str] = []
    next_action: dict | None = None

    if agreement is None:
        blocking.append("Awaiting agreement acknowledgement")
        next_action = {"key": "acknowledge_agreement", "label": "Acknowledge agreement"}

    is_approved = e.approved_at is not None or e.status in ("APPROVED", "ACTIVE")
    if not is_approved and e.status not in ("REJECTED", "CANCELLED", "COMPLETED"):
        blocking.append("Awaiting school approval")
        if next_action is None:
            next_action = {"key": "approve_enrollment", "label": "Approve enrollment"}

    paid_p = inv.paid_paise if inv else 0
    total_p = inv.total_paise if inv else e.agreed_price_paise
    if e.agreed_price_paise > 0 and not payment_satisfies_activation(b_cfg, paid_p, total_p):
        if b_cfg.require_full_payment_before_training:
            blocking.append("Full payment required by school policy")
        else:
            min_req = min(int(b_cfg.min_activation_payment_paise or 0), total_p)
            blocking.append(
                f"Minimum initial payment of ₹{min_req / 100:,.0f} required"
            )
        if next_action is None:
            next_action = {"key": "collect_payment", "label": "Record or collect payment"}

    if not blocking and e.status not in ("ACTIVE", "COMPLETED", "CANCELLED", "REJECTED"):
        next_action = {"key": "activate_enrollment", "label": "Activate enrollment"}

    return {
        "ready_for_activation": len(blocking) == 0,
        "blocking_reasons": blocking,
        "next_action": next_action,
        "documents_count": docs_count,
        "invoice": {
            "id": str(inv.id),
            "invoice_number": inv.invoice_number,
            "total_paise": inv.total_paise,
            "paid_paise": inv.paid_paise,
            "outstanding_paise": max(0, inv.total_paise - inv.paid_paise),
            "document_status": inv.document_status,
        }
        if inv
        else None,
        "payment_policy": {
            "enrollment_approval_policy": b_cfg.enrollment_approval_policy,
            "require_full_payment_before_training": b_cfg.require_full_payment_before_training,
            "min_activation_payment_paise": b_cfg.min_activation_payment_paise,
        },
    }


def _approve_enrollment_tx(
    db: DB,
    e: Enrollment,
    approver: Member,
    actor: Actor,
    note: str | None = None,
) -> tuple[bool, Invoice | None]:
    agr = db.scalar(
        select(EnrollmentAgreement).filter_by(
            school_id=approver.school_id, enrollment_id=e.id
        )
    )
    require(
        agr is not None,
        409,
        "Enrollment agreement acknowledgement is required before approval",
    )
    require(
        e.status in ("PENDING_APPROVAL", "PENDING_AGREEMENT", "PENDING_DOCUMENTS", "DRAFT"),
        409,
        f"Enrollment in status {e.status} cannot be approved",
    )
    old_status = e.status
    e.approved_by_member_id = approver.id
    e.approved_at = now()
    inv = ensure_enrollment_invoice(db, approver.school_id, e, approver.id)
    b_cfg = _get_or_create_billing_config(db, approver.school_id)
    paid_p = inv.paid_paise if inv else 0
    total_p = inv.total_paise if inv else e.agreed_price_paise
    activated = payment_satisfies_activation(b_cfg, paid_p, total_p)

    target_status = "ACTIVE" if activated else "APPROVED"
    e.status = target_status
    if activated:
        initialize_entitlements(db, e)

    db.add(
        EnrollmentStatusHistory(
            school_id=approver.school_id,
            enrollment_id=e.id,
            from_status=old_status,
            to_status=target_status,
            changed_by_member_id=approver.id,
            note=note
            or (
                "Enrollment approved and activated"
                if activated
                else "Enrollment approved; awaiting required payment before activation"
            ),
        )
    )
    audit(
        db,
        "enrollment.approved",
        e,
        actor,
        approver.school_id,
        from_status=old_status,
        to_status=target_status,
        activated=activated,
    )
    if activated:
        audit(
            db,
            "enrollment.active",
            e,
            actor,
            approver.school_id,
            from_status=old_status,
            to_status="ACTIVE",
        )
    target_member = member(db, approver.school_id, e.learner_id)
    notify(
        db,
        target_member.user_id,
        "enrollment.active" if activated else "enrollment.approved",
        "Enrollment Active" if activated else "Enrollment Approved",
        f"Enrollment {e.enrollment_code} is now {'active' if activated else 'approved'}.",
        school_id=approver.school_id,
        route=f"/enrollments/{e.id}",
        entity_type="enrollments",
        entity_id=e.id,
    )
    return activated, inv


@router.post("/{enrollment_id}/approve")
def approve_enrollment(
    enrollment_id: UUID,
    data: ApprovalActionInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    require(
        _can_approve_enrollment(db, m),
        403,
        "Only authorized owners or administrators can approve enrollments",
    )
    e = _get_scoped_enrollment(db, m, enrollment_id)
    activated, inv = _approve_enrollment_tx(db, e, m, actor, data.note)
    db.commit()
    if activated:
        _send_enrollment_confirmation_email(db, e)
    return {
        "ok": True,
        "status": e.status,
        "activated": activated,
        "invoice_id": str(inv.id) if inv else None,
    }


@router.post("/{enrollment_id}/reject")
def reject_enrollment(
    enrollment_id: UUID,
    data: RejectionActionInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    require(
        _can_approve_enrollment(db, m),
        403,
        "Only authorized owners or administrators can reject enrollments",
    )
    e = _get_scoped_enrollment(db, m, enrollment_id)
    require(
        e.status in ("PENDING_APPROVAL", "APPROVED", "PENDING_DOCUMENTS", "PENDING_AGREEMENT", "DRAFT"),
        409,
        f"Enrollment in status {e.status} cannot be rejected",
    )
    old_status = e.status
    e.status = "REJECTED"
    reason = data.reason.strip()
    db.add(
        EnrollmentStatusHistory(
            school_id=m.school_id,
            enrollment_id=e.id,
            from_status=old_status,
            to_status="REJECTED",
            changed_by_member_id=m.id,
            note=f"Rejected: {reason}",
        )
    )
    audit(db, "enrollment.rejected", e, actor, m.school_id, reason=reason)
    target_member = member(db, m.school_id, e.learner_id)
    notify(
        db,
        target_member.user_id,
        "enrollment.rejected",
        "Enrollment Not Approved",
        f"Enrollment {e.enrollment_code} was not approved: {reason}",
        school_id=m.school_id,
        route=f"/enrollments/{e.id}",
        entity_type="enrollments",
        entity_id=e.id,
    )
    db.commit()
    return {"ok": True, "status": e.status}


@router.post("/{enrollment_id}/request-info")
def request_enrollment_info(
    enrollment_id: UUID,
    data: RejectionActionInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    require(
        _can_approve_enrollment(db, m),
        403,
        "Only authorized owners or administrators can request additional information",
    )
    e = _get_scoped_enrollment(db, m, enrollment_id)
    require(
        e.status in ("PENDING_APPROVAL", "APPROVED"),
        409,
        f"Cannot request additional information from status {e.status}",
    )
    old_status = e.status
    e.status = "PENDING_DOCUMENTS"
    reason = data.reason.strip()
    db.add(
        EnrollmentStatusHistory(
            school_id=m.school_id,
            enrollment_id=e.id,
            from_status=old_status,
            to_status="PENDING_DOCUMENTS",
            changed_by_member_id=m.id,
            note=f"Additional information requested: {reason}",
        )
    )
    audit(db, "enrollment.info_requested", e, actor, m.school_id, reason=reason)
    target_member = member(db, m.school_id, e.learner_id)
    notify(
        db,
        target_member.user_id,
        "enrollment.info_requested",
        "Additional Information Requested",
        f"Action needed for enrollment {e.enrollment_code}: {reason}",
        school_id=m.school_id,
        route=f"/enrollments/{e.id}",
        entity_type="enrollments",
        entity_id=e.id,
    )
    db.commit()
    return {"ok": True, "status": e.status}


@router.post("/{enrollment_id}/agreement", status_code=201)
def accept_agreement(
    enrollment_id: UUID,
    data: AgreementAccept,
    db: DB,
    m: Member,
    actor: Actor,
):
    require(
        data.accepted_terms,
        422,
        "Please confirm that the enrollment terms have been accepted.",
    )
    require(
        data.agreement_version == CURRENT_AGREEMENT_VERSION,
        409,
        "The agreement has changed. Review the updated terms before continuing.",
    )
    signer_name = data.signature_name.strip()
    require(bool(signer_name), 422, "Enter the signer's name.")

    e = _get_scoped_enrollment(db, m, enrollment_id)
    if data.approve_enrollment:
        require(
            _can_approve_enrollment(db, m),
            403,
            "Only authorized owners or administrators can approve enrollments",
        )
    r = roles(db, m)
    is_staff = bool(r & {"owner", "admin", "office"})
    is_parent = "parent" in r and db.scalar(
        select(Guardian).filter_by(
            school_id=m.school_id,
            parent_id=m.id,
            learner_id=e.learner_id,
            active=True,
            can_manage_enrollment=True,
        )
    )
    require(
        e.learner_id == m.id or bool(is_parent) or is_staff,
        403,
        "You do not have permission to record this acknowledgement.",
    )
    method = data.acknowledgement_method
    if method is None:
        if e.learner_id == m.id:
            method = "learner_electronic"
        elif is_staff:
            method = "in_person_recorded"
        else:
            method = "parent_electronic"

    if method == "in_person_recorded":
        require(
            is_staff,
            403,
            "Only authorized school staff can record an in-person acknowledgement.",
        )
    elif method == "learner_electronic":
        require(
            e.learner_id == m.id,
            403,
            "Administrative recording must use the in-person acknowledgement method.",
        )
    elif method == "parent_electronic":
        require(
            bool(is_parent) or is_staff,
            403,
            "Only an authorized linked parent or guardian can record parent acknowledgement.",
        )

    existing = db.scalar(
        select(EnrollmentAgreement).filter_by(
            school_id=m.school_id, enrollment_id=e.id
        )
    )
    require(existing is None, 409, "This agreement has already been acknowledged.")

    actor_user = db.get(User, actor.id)
    actor_name = actor_user.name if actor_user else "Staff"

    agr = EnrollmentAgreement(
        school_id=m.school_id,
        enrollment_id=e.id,
        agreement_version=CURRENT_AGREEMENT_VERSION,
        terms_snapshot={
            "course": e.course_snapshot,
            "agreed_price_paise": e.agreed_price_paise,
            "acknowledgement_type": method,
            "acknowledgement_method": method,
            "signer_relationship": data.signer_relationship,
            "signer_name": signer_name,
            "recorded_by_user_id": str(actor.id),
            "recorded_by_name": actor_name,
            "notes": data.notes.strip() if data.notes else None,
            "terms_text": AGREEMENT_TERMS_TEXT,
        },
        accepted_by_user_id=actor.id,
        signature_name=signer_name,
    )
    db.add(agr)

    if method == "in_person_recorded":
        hist_note = (
            f"Enrollment agreement accepted in person by {signer_name} "
            f"({data.signer_relationship}) and recorded by {actor_name}."
        )
    elif method == "parent_electronic":
        hist_note = f"Enrollment agreement acknowledged electronically by parent/guardian {signer_name}."
    else:
        hist_note = f"Enrollment agreement acknowledged electronically by learner {signer_name}."

    if e.status in ("DRAFT", "PENDING_DOCUMENTS", "PENDING_AGREEMENT"):
        old_status = e.status
        e.status = "PENDING_APPROVAL"
        db.add(
            EnrollmentStatusHistory(
                school_id=m.school_id,
                enrollment_id=e.id,
                from_status=old_status,
                to_status="PENDING_APPROVAL",
                changed_by_member_id=m.id,
                note=hist_note,
            )
        )
    else:
        db.add(
            EnrollmentStatusHistory(
                school_id=m.school_id,
                enrollment_id=e.id,
                from_status=e.status,
                to_status=e.status,
                changed_by_member_id=m.id,
                note=hist_note,
            )
        )
    audit(
        db,
        "enrollment.agreement_accepted",
        e,
        actor,
        m.school_id,
        agreement_version=CURRENT_AGREEMENT_VERSION,
        signer_name=signer_name,
        signer_relationship=data.signer_relationship,
        acknowledgement_method=method,
        recorded_by_user_id=str(actor.id),
    )
    db.flush()
    b_cfg = _get_or_create_billing_config(db, m.school_id)
    auto_approve = b_cfg.enrollment_approval_policy == "auto"
    activated = False
    if data.approve_enrollment or auto_approve:
        activated, _ = _approve_enrollment_tx(
            db,
            e,
            m,
            actor,
            note=(
                "Approved with agreement acknowledgement"
                if data.approve_enrollment
                else "Automatically approved per school approval policy"
            ),
        )
    db.commit()
    delivery = _send_enrollment_agreement_email(db, e, agr)
    if activated:
        _send_enrollment_confirmation_email(db, e)
    return {
        "id": str(agr.id),
        "status": e.status,
        "activated": activated,
        "agreement_version": agr.agreement_version,
        "signature_name": agr.signature_name,
        "signer_relationship": data.signer_relationship,
        "acknowledgement_method": method,
        "recorded_by_name": actor_name,
        "email_delivery_status": delivery.status if delivery else None,
        "email_delivery_id": str(delivery.id) if delivery else None,
    }


def _check_resend_authorization_and_cooldown(
    db: DB, m: Member, e: Enrollment, event_type: str
) -> None:
    r = roles(db, m)
    is_staff = bool(r & {"owner", "admin", "office"})
    is_parent = "parent" in r and db.scalar(
        select(Guardian).filter_by(
            school_id=m.school_id,
            parent_id=m.id,
            learner_id=e.learner_id,
            active=True,
            can_manage_enrollment=True,
        )
    )
    require(
        e.learner_id == m.id or bool(is_parent) or is_staff,
        403,
        "You do not have permission to resend this email.",
    )
    recent = db.scalar(
        select(EmailDelivery)
        .filter_by(
            school_id=m.school_id,
            target_type="enrollments",
            target_id=e.id,
            event_type=event_type,
        )
        .order_by(EmailDelivery.created.desc())
    )
    if recent and (now() - recent.created).total_seconds() < 60:
        require(False, 429, "Wait one minute before resending this email.")


@router.post("/{enrollment_id}/agreement/resend")
def resend_agreement_email(
    enrollment_id: UUID,
    db: DB,
    m: Member,
    actor: Actor,
):
    e = _get_scoped_enrollment(db, m, enrollment_id)
    agr = db.scalar(
        select(EnrollmentAgreement).filter_by(
            school_id=m.school_id, enrollment_id=e.id
        )
    )
    require(
        agr is not None,
        409,
        "Enrollment agreement has not been acknowledged yet.",
    )
    _check_resend_authorization_and_cooldown(
        db, m, e, "enrollment.agreement_acknowledged"
    )
    delivery = _send_enrollment_agreement_email(db, e, agr)
    require(delivery is not None, 422, "Learner has no email address configured.")
    audit(
        db,
        "enrollment.agreement_email_resent",
        e,
        actor,
        m.school_id,
        delivery_id=str(delivery.id),
        status=delivery.status,
    )
    db.commit()
    return {
        "delivery_id": str(delivery.id),
        "status": delivery.status,
        "provider_message_id": delivery.provider_message_id,
        "error_message": delivery.error_message,
    }


@router.post("/{enrollment_id}/confirmation/resend")
def resend_confirmation_email(
    enrollment_id: UUID,
    db: DB,
    m: Member,
    actor: Actor,
):
    e = _get_scoped_enrollment(db, m, enrollment_id)
    require(
        e.status == "ACTIVE",
        409,
        "Enrollment must be active before sending confirmation.",
    )
    _check_resend_authorization_and_cooldown(db, m, e, "enrollment.confirmed")
    delivery = _send_enrollment_confirmation_email(db, e)
    require(delivery is not None, 422, "Learner has no email address configured.")
    audit(
        db,
        "enrollment.confirmation_email_resent",
        e,
        actor,
        m.school_id,
        delivery_id=str(delivery.id),
        status=delivery.status,
    )
    db.commit()
    return {
        "delivery_id": str(delivery.id),
        "status": delivery.status,
        "provider_message_id": delivery.provider_message_id,
        "error_message": delivery.error_message,
    }


@router.get("/{enrollment_id}/email-deliveries")
def list_enrollment_email_deliveries(
    enrollment_id: UUID,
    db: DB,
    m: Member,
    refresh: bool = Query(False),
):
    e = _get_scoped_enrollment(db, m, enrollment_id)
    rows = db.scalars(
        select(EmailDelivery)
        .filter_by(
            school_id=m.school_id,
            target_type="enrollments",
            target_id=e.id,
        )
        .order_by(EmailDelivery.created.desc())
        .limit(25)
    ).all()
    if refresh:
        for row in rows:
            sync_resend_delivery_status(db, row)
    return {
        "items": [
            {
                "id": str(row.id),
                "event_type": row.event_type,
                "template_id": row.template_id,
                "recipient_email": row.recipient_email,
                "subject": row.subject,
                "provider": row.provider,
                "provider_message_id": row.provider_message_id,
                "status": row.status,
                "error_message": row.error_message,
                "retry_count": row.retry_count,
                "attempted_at": row.attempted_at,
                "delivered_at": row.delivered_at,
                "created": row.created,
            }
            for row in rows
        ]
    }


@router.get("/{enrollment_id}/entitlements")
def get_entitlements(enrollment_id: UUID, db: DB, m: Member):
    e = _get_scoped_enrollment(db, m, enrollment_id)
    rows = db.scalars(
        select(EnrollmentEntitlement).filter_by(
            school_id=m.school_id, enrollment_id=e.id
        )
    ).all()
    items = []
    for row in rows:
        adjs = db.scalars(
            select(EntitlementAdjustment)
            .filter_by(school_id=m.school_id, entitlement_id=row.id)
            .order_by(EntitlementAdjustment.created.desc())
        ).all()
        remaining = (
            row.purchased_count
            + row.adjusted_count
            - row.reserved_count
            - row.consumed_count
        )
        items.append(
            {
                "id": str(row.id),
                "activity_type": row.activity_type,
                "purchased_count": row.purchased_count,
                "reserved_count": row.reserved_count,
                "consumed_count": row.consumed_count,
                "adjusted_count": row.adjusted_count,
                "remaining_balance": remaining,
                "adjustments": [
                    {
                        "id": str(a.id),
                        "delta": a.delta,
                        "reason": a.reason,
                        "created": a.created,
                    }
                    for a in adjs
                ],
            }
        )
    return {"items": items}


class EntitlementAdjustInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    activity_type: str = Field(min_length=2, max_length=40)
    delta: int = Field(ge=-100, le=100)
    reason: str = Field(min_length=2, max_length=200)


@router.post("/{enrollment_id}/entitlements/adjust")
def adjust_entitlement(
    enrollment_id: UUID,
    data: EntitlementAdjustInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    require(
        roles(db, m) & {"owner", "admin", "office"},
        403,
        "Only staff can adjust entitlements",
    )
    e = _get_scoped_enrollment(db, m, enrollment_id)
    ent = db.scalar(
        select(EnrollmentEntitlement)
        .filter_by(
            school_id=m.school_id,
            enrollment_id=e.id,
            activity_type=data.activity_type,
        )
        .with_for_update()
    )
    require(ent is not None, 404, "Entitlement not found for this activity type")
    new_balance = (
        ent.purchased_count
        + ent.adjusted_count
        + data.delta
        - ent.reserved_count
        - ent.consumed_count
    )
    require(new_balance >= 0, 422, "Resulting lesson balance cannot be negative")
    ent.adjusted_count += data.delta
    db.add(
        EntitlementAdjustment(
            school_id=m.school_id,
            entitlement_id=ent.id,
            delta=data.delta,
            reason=data.reason.strip(),
            actor_member_id=m.id,
        )
    )
    audit(
        db,
        "enrollment.entitlement_adjusted",
        e,
        actor,
        m.school_id,
        activity_type=data.activity_type,
        delta=data.delta,
    )
    return {"ok": True, "remaining_balance": new_balance}
