from datetime import date
from secrets import token_urlsafe
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import String, case, cast, func, or_, select

from app.core.contact_validation import (
    raise_field_error,
    validate_and_normalize_email,
    validate_and_normalize_phone,
)
from app.core.pagination import paginate_rows, resolve_sort
from app.core.permissions import (
    Actor,
    Manager,
    Member,
    assign,
    can_grant,
    learner,
    member,
    roles,
)
from app.core.security import audit, hasher, lock, now, require
from app.core.preferences import (
    InstructorPreference,
    instructor_matches_preference,
    is_learner_eligible_for_woman_preference,
    normalize_gender,
    normalize_instructor_preference,
    validate_preference_eligibility,
)
from app.db.models import (
    Audit,
    Course,
    Enrollment,
    Guardian,
    Instructor,
    InstructorQualification,
    InstructorShift,
    Invoice,
    Learner,
    Membership,
    Role,
    ScheduledLesson,
    Token,
    User,
)
from app.db.session import DB
from app.modules.auth import authority, outstanding, send_invite
from app.modules.notifications import notify

router = APIRouter(prefix="/schools/{school_id}")


@router.get("/members")
def directory(db: DB, m: Manager):
    rows = db.execute(
        select(Membership, User)
        .join(User)
        .filter(Membership.school_id == m.school_id)
        .order_by(User.name)
    )
    return [
        dict(
            id=t.id,
            name=u.name,
            email=u.email,
            active=t.active,
            verified=u.verified,
            roles=roles(db, t),
        )
        for t, u in rows
    ]


class Change(BaseModel):
    active: bool | None = None
    add: str | None = None
    remove: str | None = None


def _active_owner_ids(db: DB, sid: UUID) -> set[UUID]:
    return set(
        db.scalars(
            select(Membership.id)
            .join(
                Role,
                (Role.school_id == Membership.school_id)
                & (Role.member_id == Membership.id),
            )
            .filter(
                Membership.school_id == sid,
                Membership.active.is_(True),
                Role.role == "owner",
            )
        ).all()
    )


@router.patch("/members/{mid}")
def change(mid: UUID, data: Change, db: DB, m: Manager, actor: Actor):
    sid = m.school_id
    lock(db, str(sid))
    t = member(db, sid, mid)
    allowed = can_grant(db, m)
    old = roles(db, t)
    require(t.id != m.id and old <= allowed and "office" in allowed)
    if data.remove == "owner" and "owner" in old:
        require(
            len(_active_owner_ids(db, sid) - {t.id}) > 0,
            409,
            "Cannot remove the last active owner of this school.",
        )
    if data.active is False and "owner" in old:
        require(
            len(_active_owner_ids(db, sid) - {t.id}) > 0,
            409,
            "Cannot deactivate the last active owner of this school.",
        )
    if data.add is not None:
        require(data.add in allowed)
        assign(db, t, data.add, actor)
        notify(
            db,
            t.user_id,
            "membership.role_added",
            f"Role added: {data.add}",
            f"You were granted the {data.add} role.",
            school_id=sid,
            route="/dashboard",
            entity_type="memberships",
            entity_id=t.id,
        )
    if data.remove is not None:
        require(data.remove in old and len(roles(db, t)) > 1)
        db.delete(
            db.scalar(
                select(Role).filter_by(school_id=sid, member_id=mid, role=data.remove)
            )
        )
        audit(db, "role.removed", t, actor, sid, role=data.remove)
        notify(
            db,
            t.user_id,
            "membership.role_removed",
            f"Role removed: {data.remove}",
            f"Your {data.remove} role was removed.",
            school_id=sid,
            route="/dashboard",
            entity_type="memberships",
            entity_id=t.id,
        )
    if data.active is not None:
        t.active = data.active
        audit(
            db,
            "membership.activated" if t.active else "membership.deactivated",
            t,
            actor,
            sid,
        )
        notify(
            db,
            t.user_id,
            "membership.activated" if t.active else "membership.deactivated",
            "Membership activated" if t.active else "Membership deactivated",
            "Your school membership status was updated.",
            school_id=sid,
            route="/dashboard",
            entity_type="memberships",
            entity_id=t.id,
        )
    return {"ok": True}


class LearnerCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(..., min_length=1, max_length=120)
    email: str | None = Field(None, max_length=160)
    phone: str | None = Field(None, max_length=32)
    preferred_contact: Literal["phone", "whatsapp", "email", "walk_in"] = "phone"
    vehicle_interest: str | None = Field(None, max_length=80)
    pickup_required: bool = False
    pickup_address: str | None = Field(None, max_length=300)
    gender: str = Field("not_specified", max_length=32)
    instructor_preference: InstructorPreference = "no_preference"
    default_region: str = Field("IN", min_length=2, max_length=4)
    send_invitation: bool = False
    parent_id: UUID | None = None
    notes: str | None = Field(None, max_length=1000)


@router.post("/learners", status_code=201)
def create_learner_profile(
    data: LearnerCreateInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    sid = m.school_id
    r = roles(db, m)
    require(bool(r & {"owner", "admin", "office"}), 403, "Only school staff can create learners")
    lock(db, f"learner-create:{sid}")

    email_norm = validate_and_normalize_email(data.email, field="email")
    phone_e164 = validate_and_normalize_phone(
        data.phone, default_region=data.default_region, field="phone"
    )
    try:
        gender_norm = normalize_gender(data.gender)
    except ValueError as exc:
        raise_field_error("gender", "INVALID_GENDER", str(exc))
    pref_norm = validate_preference_eligibility(gender_norm, data.instructor_preference)
    if not email_norm and not phone_e164:
        raise_field_error(
            "phone",
            "CONTACT_REQUIRED",
            "Provide either a valid phone number or email address for the learner.",
        )

    if phone_e164:
        dup_phone = db.scalar(
            select(Learner.member_id)
            .join(
                Membership,
                (Membership.school_id == Learner.school_id)
                & (Membership.id == Learner.member_id),
            )
            .join(User, User.id == Membership.user_id)
            .filter(
                Learner.school_id == sid,
                or_(Learner.phone == phone_e164, User.phone == phone_e164),
            )
        )
        if dup_phone is not None:
            raise_field_error(
                "phone",
                "DUPLICATE_LEARNER",
                "A learner with this phone number already exists in this school.",
                status_code=409,
                extra={"existing_learner_id": str(dup_phone)},
            )

    u: User | None = None
    if email_norm:
        u = db.scalar(select(User).filter(User.email == email_norm))
        if u is not None:
            existing_mem = db.scalar(
                select(Membership).filter_by(school_id=sid, user_id=u.id)
            )
            if existing_mem is not None:
                existing_lr = db.scalar(
                    select(Learner).filter_by(school_id=sid, member_id=existing_mem.id)
                )
                if existing_lr is not None:
                    raise_field_error(
                        "email",
                        "DUPLICATE_LEARNER",
                        "A learner with this email address already exists in this school.",
                        status_code=409,
                        extra={"existing_learner_id": str(existing_lr.member_id)},
                    )
    if u is None:
        synthetic_email = email_norm or f"learner-{uuid4().hex[:12]}@no-login.firstgear.invalid"
        u = User(
            email=synthetic_email,
            name=data.name.strip(),
            phone=phone_e164,
            password_hash=hasher.hash(token_urlsafe(24)),
            verified=False,
            active=True,
        )
        db.add(u)
        db.flush()

    mem = db.scalar(select(Membership).filter_by(school_id=sid, user_id=u.id))
    if mem is None:
        mem = Membership(school_id=sid, user_id=u.id, active=True)
        db.add(mem)
        db.flush()
    else:
        mem.active = True

    has_student_role = db.scalar(
        select(Role.id).filter_by(school_id=sid, member_id=mem.id, role="student")
    )
    if has_student_role is None:
        db.add(Role(school_id=sid, member_id=mem.id, role="student"))

    lr_code = f"LRN-{str(mem.id)[:8].upper()}"
    lr_obj = Learner(
        school_id=sid,
        member_id=mem.id,
        display_name=data.name.strip(),
        learner_code=lr_code,
        phone=phone_e164,
        email=email_norm,
        preferred_contact=data.preferred_contact,
        vehicle_interest=data.vehicle_interest,
        pickup_required=data.pickup_required,
        pickup_address=data.pickup_address.strip() if data.pickup_address else None,
        gender=gender_norm,
        instructor_preference=pref_norm,
        notes=data.notes.strip() if data.notes else None,
    )
    db.add(lr_obj)
    db.flush()

    if data.parent_id is not None:
        parent_mem = member(db, sid, data.parent_id)
        require(parent_mem.active, 409, "Parent membership is inactive")
        existing_link = db.scalar(
            select(Guardian.id).filter_by(
                school_id=sid, parent_id=data.parent_id, learner_id=mem.id
            )
        )
        if existing_link is None:
            db.add(
                Guardian(
                    school_id=sid,
                    parent_id=data.parent_id,
                    learner_id=mem.id,
                    active=True,
                )
            )

    invited = False
    if data.send_invitation and email_norm and not u.verified:
        send_invite(
            db,
            Token(
                school_id=sid,
                email=email_norm,
                kind="invite",
                role="student",
                inviter=m.id,
            ),
            actor,
        )
        invited = True

    audit(db, "learner.created", lr_obj, actor, sid, invited=invited)
    return {
        "id": str(mem.id),
        "name": lr_obj.display_name,
        "learner_code": lr_code,
        "email": email_norm,
        "phone": phone_e164,
        "gender": lr_obj.gender,
        "preference_eligible": is_learner_eligible_for_woman_preference(lr_obj.gender),
        "instructor_preference": lr_obj.instructor_preference,
        "invited": invited,
    }


@router.get("/learners")
def list_learners(db: DB, m: Member, lifecycle_status: str = Query("active")):
    sid = m.school_id
    r = roles(db, m)
    privileged = bool(r & {"owner", "admin", "office"})
    stmt = (
        select(Learner, Membership, User)
        .join(
            Membership,
            (Membership.school_id == Learner.school_id)
            & (Membership.id == Learner.member_id),
        )
        .join(User, User.id == Membership.user_id)
        .filter(Learner.school_id == sid)
    )
    if lifecycle_status == "active":
        stmt = stmt.filter(Learner.lifecycle_status == "active", Membership.active.is_(True))
    elif lifecycle_status != "all":
        stmt = stmt.filter(Learner.lifecycle_status == lifecycle_status)
    if not privileged:
        conditions = []
        if "student" in r:
            conditions.append(Learner.member_id == m.id)
        if "instructor" in r:
            conditions.append(Learner.instructor_id == m.id)
        if "parent" in r:
            linked_ids = select(Guardian.learner_id).filter_by(
                school_id=sid, parent_id=m.id, active=True
            )
            conditions.append(Learner.member_id.in_(linked_ids))
        if not conditions:
            return []
        stmt = stmt.filter(or_(*conditions))
    rows = db.execute(stmt.order_by(User.name)).all()
    return [
        {
            "id": str(learner_row.member_id),
            "name": learner_row.display_name or user_row.name,
            "account_name": user_row.name,
            "instructor_id": str(learner_row.instructor_id)
            if learner_row.instructor_id
            else None,
            "gender": learner_row.gender,
            "preference_eligible": is_learner_eligible_for_woman_preference(learner_row.gender),
            "instructor_preference": learner_row.instructor_preference,
            "preference_review_required": learner_row.preference_review_required,
            "can_edit": learner_row.member_id == m.id or bool(r & {"owner", "admin"}),
        }
        for learner_row, _, user_row in rows
    ]


@router.get("/learners/paged")
def list_learners_paged(
    db: DB,
    m: Member,
    q: str = Query("", max_length=120),
    status: str = Query("all"),
    lifecycle_status: str = Query("active"),
    instructor_id: str = Query("all"),
    instructor_preference: str = Query("all"),
    sort_by: Literal["name", "joined", "status"] = Query("name"),
    sort_dir: Literal["asc", "desc"] = Query("asc"),
    group_by: Literal["none", "instructor", "status"] = Query("none"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
):
    sid = m.school_id
    r = roles(db, m)
    privileged = bool(r & {"owner", "admin", "office"})
    stmt = (
        select(Learner, Membership, User)
        .join(
            Membership,
            (Membership.school_id == Learner.school_id)
            & (Membership.id == Learner.member_id),
        )
        .join(User, User.id == Membership.user_id)
        .filter(Learner.school_id == sid)
    )
    if lifecycle_status == "active":
        stmt = stmt.filter(Learner.lifecycle_status == "active", Membership.active.is_(True))
    elif lifecycle_status != "all":
        stmt = stmt.filter(Learner.lifecycle_status == lifecycle_status)
    if not privileged:
        conditions = []
        if "student" in r:
            conditions.append(Learner.member_id == m.id)
        if "instructor" in r:
            conditions.append(Learner.instructor_id == m.id)
        if "parent" in r:
            linked_ids = select(Guardian.learner_id).filter_by(
                school_id=sid, parent_id=m.id, active=True
            )
            conditions.append(Learner.member_id.in_(linked_ids))
        if not conditions:
            return {"items": [], "page": page, "page_size": page_size, "total": 0, "total_pages": 1, "has_next": False, "has_previous": False, "group_counts": {}}
        stmt = stmt.filter(or_(*conditions))

    if instructor_id != "all":
        try:
            stmt = stmt.filter(Learner.instructor_id == UUID(instructor_id))
        except ValueError:
            pass
    if instructor_preference != "all":
        stmt = stmt.filter(Learner.instructor_preference == instructor_preference)
    if status != "all":
        enr_sub = select(Enrollment.learner_id).filter_by(school_id=sid, status=status)
        if status == "NONE":
            all_enr_sub = select(Enrollment.learner_id).filter_by(school_id=sid)
            stmt = stmt.filter(~Learner.member_id.in_(all_enr_sub))
        else:
            stmt = stmt.filter(Learner.member_id.in_(enr_sub))
    if q.strip():
        pat = f"%{q.strip()}%"
        conds = [Learner.display_name.ilike(pat), User.name.ilike(pat)]
        if privileged:
            conds.extend([User.email.ilike(pat), Learner.phone.ilike(pat), User.phone.ilike(pat)])
        stmt = stmt.filter(or_(*conds))

    p_col, s_col = resolve_sort(
        sort_by,
        sort_dir,
        {"name": User.name, "joined": Membership.created, "status": Learner.learner_licence_status},
        "name",
        Learner.member_id,
    )
    rows, meta = paginate_rows(db, stmt.order_by(p_col, s_col), page=page, page_size=page_size)
    page_lids = [lr.member_id for lr, _, _ in rows]

    # Batch-load summaries ONLY for the current page's rows
    enr_map: dict[UUID, Enrollment] = {}
    inst_names: dict[UUID, str] = {}
    lesson_counts: dict[UUID, int] = {}
    due_map: dict[UUID, int] = {}

    if page_lids:
        for enr in db.scalars(
            select(Enrollment)
            .filter(Enrollment.school_id == sid, Enrollment.learner_id.in_(page_lids))
            .order_by(Enrollment.created.desc())
        ).all():
            if enr.learner_id not in enr_map:
                enr_map[enr.learner_id] = enr

        inst_ids = {lr.instructor_id for lr, _, _ in rows if lr.instructor_id}
        if inst_ids:
            for mid, uname in db.execute(
                select(Membership.id, User.name)
                .join(User, User.id == Membership.user_id)
                .filter(Membership.school_id == sid, Membership.id.in_(inst_ids))
            ).all():
                inst_names[mid] = uname

        for lid, cnt in db.execute(
            select(ScheduledLesson.learner_id, func.count(ScheduledLesson.id))
            .filter(
                ScheduledLesson.school_id == sid,
                ScheduledLesson.learner_id.in_(page_lids),
                ScheduledLesson.status == "COMPLETED",
            )
            .group_by(ScheduledLesson.learner_id)
        ).all():
            lesson_counts[lid] = int(cnt)

        if privileged or "parent" in r or "student" in r:
            for lid, tot, paid in db.execute(
                select(
                    Invoice.learner_id,
                    func.coalesce(func.sum(Invoice.total_paise), 0),
                    func.coalesce(func.sum(Invoice.paid_paise), 0),
                )
                .filter(
                    Invoice.school_id == sid,
                    Invoice.learner_id.in_(page_lids),
                    Invoice.document_status != "VOID",
                )
                .group_by(Invoice.learner_id)
            ).all():
                due_map[lid] = max(0, int(tot) - int(paid))

    items = []
    for lr, mem, u in rows:
        enr = enr_map.get(lr.member_id)
        snap = enr.course_snapshot if enr and enr.course_snapshot else {}
        due = due_map.get(lr.member_id, 0)
        items.append(
            {
                "id": str(lr.member_id),
                "name": lr.display_name or u.name,
                "email": u.email if privileged else None,
                "phone": (lr.phone or u.phone) if privileged else None,
                "course_name": snap.get("name"),
                "training_category": lr.vehicle_interest,
                "instructor_id": str(lr.instructor_id) if lr.instructor_id else None,
                "instructor_name": inst_names.get(lr.instructor_id) if lr.instructor_id else None,
                "gender": lr.gender,
                "preference_eligible": is_learner_eligible_for_woman_preference(lr.gender),
                "instructor_preference": lr.instructor_preference,
                "preference_review_required": lr.preference_review_required,
                "completed_lessons": lesson_counts.get(lr.member_id, 0),
                "enrollment_status": enr.status if enr else "NONE",
                "lifecycle_status": lr.lifecycle_status,
                "status_reason": lr.status_reason,
                "outstanding_paise": due,
                "payment_status": "PAID" if (enr and due == 0) else ("PENDING" if due > 0 else "NONE"),
                "joined_at": mem.created.isoformat(),
                "can_edit": lr.member_id == m.id or bool(r & {"owner", "admin"}),
            }
        )

    return {"items": items, "group_counts": {}, **meta}


@router.get("/members/paged")
def directory_paged(
    db: DB,
    m: Member,
    q: str | None = Query(None, max_length=100),
    role: list[str] | None = Query(None),
    status: Literal["all", "active", "inactive", "pending"] = Query("all"),
    verified: Literal["all", "verified", "unverified"] = Query("all"),
    sort_by: Literal["name", "email", "role", "status", "joined", "last_active"] = Query("name"),
    sort_dir: Literal["asc", "desc"] = Query("asc"),
    group_by: Literal["none", "role", "status"] = Query("none"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
):
    require(roles(db, m) & {"owner", "admin", "office"})
    sid = m.school_id
    stmt = select(Membership, User).join(User).filter(Membership.school_id == sid)
    if q and q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.filter(
            or_(
                User.name.ilike(pat),
                User.email.ilike(pat),
                User.phone.ilike(pat),
                cast(Membership.id, String).ilike(pat),
            )
        )
    if role:
        role_sub = select(Role.member_id).filter(
            Role.school_id == sid, Role.role.in_(role)
        )
        stmt = stmt.filter(Membership.id.in_(role_sub))
    if status == "active":
        stmt = stmt.filter(Membership.active.is_(True))
    elif status == "inactive":
        stmt = stmt.filter(Membership.active.is_(False))
    elif status == "pending":
        stmt = stmt.filter(Membership.active.is_(True), User.verified.is_(False))
    if verified == "verified":
        stmt = stmt.filter(User.verified.is_(True))
    elif verified == "unverified":
        stmt = stmt.filter(User.verified.is_(False))

    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)

    primary_role_sq = (
        select(func.min(Role.role))
        .where(Role.school_id == Membership.school_id, Role.member_id == Membership.id)
        .correlate(Membership)
        .scalar_subquery()
    )
    status_expr = case(
        (Membership.active.is_(False), "inactive"),
        (User.verified.is_(False), "pending"),
        else_="active",
    )

    group_counts: dict[str, int] = {}
    if group_by == "status":
        all_filtered = db.execute(
            stmt.with_only_columns(status_expr, func.count()).group_by(status_expr)
        ).all()
        group_counts = {str(k): int(v) for k, v in all_filtered}
    elif group_by == "role":
        all_filtered = db.execute(
            stmt.with_only_columns(primary_role_sq, func.count()).group_by(primary_role_sq)
        ).all()
        group_counts = {str(k or "unassigned"): int(v) for k, v in all_filtered}

    sort_col = {
        "name": User.name,
        "email": User.email,
        "role": primary_role_sq,
        "status": status_expr,
        "joined": Membership.created,
        "last_active": User.last_login,
    }[sort_by]
    primary_order = (
        sort_col.desc().nulls_last()
        if sort_dir == "desc"
        else sort_col.asc().nulls_last()
    )

    rows = db.execute(
        stmt.order_by(primary_order, User.name.asc(), Membership.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    member_ids = [t.id for t, _ in rows]
    learner_ids = (
        set(
            db.scalars(
                select(Learner.member_id).filter(
                    Learner.school_id == sid, Learner.member_id.in_(member_ids)
                )
            ).all()
        )
        if member_ids
        else set()
    )
    instructor_ids = (
        set(
            db.scalars(
                select(Instructor.member_id).filter(
                    Instructor.school_id == sid, Instructor.member_id.in_(member_ids)
                )
            ).all()
        )
        if member_ids
        else set()
    )
    school_roles = sorted(
        set(
            db.scalars(
                select(Role.role).filter(Role.school_id == sid).distinct()
            ).all()
        )
    )

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "sort_by": sort_by,
        "sort_dir": sort_dir,
        "group_by": group_by,
        "group_counts": group_counts,
        "available_roles": school_roles,
        "items": [
            {
                "id": str(t.id),
                "name": u.name,
                "email": u.email,
                "phone": u.phone,
                "active": t.active,
                "verified": u.verified,
                "roles": sorted(roles(db, t)),
                "created": t.created,
                "last_login": u.last_login,
                "has_learner_profile": t.id in learner_ids,
                "has_instructor_profile": t.id in instructor_ids,
            }
            for t, u in rows
        ],
    }


class BulkStatusInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    member_ids: list[UUID] = Field(min_length=1, max_length=100)
    active: bool


class BulkRolesInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    member_ids: list[UUID] = Field(min_length=1, max_length=100)
    operation: Literal["add", "remove"]
    role: str = Field(min_length=1, max_length=32)


@router.post("/members/bulk/status")
def bulk_member_status(data: BulkStatusInput, db: DB, m: Manager, actor: Actor):
    sid = m.school_id
    lock(db, str(sid))
    allowed = can_grant(db, m)
    updated: list[str] = []
    failed: list[dict[str, str]] = []

    active_admin_ids = set(
        db.scalars(
            select(Membership.id)
            .join(
                Role,
                (Role.school_id == Membership.school_id)
                & (Role.member_id == Membership.id),
            )
            .filter(
                Membership.school_id == sid,
                Membership.active.is_(True),
                Role.role.in_(["owner", "admin"]),
            )
        ).all()
    )

    for mid in dict.fromkeys(data.member_ids):
        t = db.scalar(select(Membership).filter_by(school_id=sid, id=mid))
        if not t:
            failed.append({"id": str(mid), "reason": "Membership not found in school"})
            continue
        if t.id == m.id:
            failed.append({"id": str(mid), "reason": "Cannot change your own membership status"})
            continue
        target_roles = roles(db, t)
        if not (target_roles <= allowed and "office" in allowed):
            failed.append({"id": str(mid), "reason": "Insufficient authority over target roles"})
            continue
        if not data.active and (target_roles & {"owner", "admin"}):
            if "owner" in target_roles and len(_active_owner_ids(db, sid) - {t.id}) == 0:
                failed.append({"id": str(mid), "reason": "Cannot deactivate the last active owner"})
                continue
            remaining = active_admin_ids - {t.id}
            if not remaining:
                failed.append({"id": str(mid), "reason": "Cannot deactivate the last active administrator"})
                continue
            active_admin_ids.discard(t.id)
        elif data.active and (target_roles & {"owner", "admin"}):
            active_admin_ids.add(t.id)

        if t.active != data.active:
            t.active = data.active
            audit(
                db,
                "membership.activated" if t.active else "membership.deactivated",
                t,
                actor,
                sid,
                bulk=True,
            )
            notify(
                db,
                t.user_id,
                "membership.activated" if t.active else "membership.deactivated",
                "Membership activated" if t.active else "Membership deactivated",
                "Your school membership status was updated.",
                school_id=sid,
                route="/dashboard",
                entity_type="memberships",
                entity_id=t.id,
            )
        updated.append(str(t.id))

    return {"updated": updated, "failed": failed}


@router.post("/members/bulk/roles")
def bulk_member_roles(data: BulkRolesInput, db: DB, m: Manager, actor: Actor):
    sid = m.school_id
    lock(db, str(sid))
    allowed = can_grant(db, m)
    require(data.role in allowed, 403, f"Not authorized to {data.operation} role '{data.role}'")
    updated: list[str] = []
    failed: list[dict[str, str]] = []

    for mid in dict.fromkeys(data.member_ids):
        t = db.scalar(select(Membership).filter_by(school_id=sid, id=mid))
        if not t:
            failed.append({"id": str(mid), "reason": "Membership not found in school"})
            continue
        if t.id == m.id:
            failed.append({"id": str(mid), "reason": "Cannot modify your own roles"})
            continue
        target_roles = roles(db, t)
        if not (target_roles <= allowed and "office" in allowed):
            failed.append({"id": str(mid), "reason": "Insufficient authority over target roles"})
            continue
        if data.operation == "add":
            if data.role not in target_roles:
                assign(db, t, data.role, actor)
                notify(
                    db,
                    t.user_id,
                    "membership.role_added",
                    f"Role added: {data.role}",
                    f"You were granted the {data.role} role.",
                    school_id=sid,
                    route="/dashboard",
                    entity_type="memberships",
                    entity_id=t.id,
                )
            updated.append(str(t.id))
        else:
            if data.role not in target_roles:
                failed.append({"id": str(mid), "reason": f"Member does not hold '{data.role}'"})
                continue
            if len(target_roles) <= 1:
                failed.append({"id": str(mid), "reason": "Member must retain at least one role"})
                continue
            if data.role == "owner" and len(_active_owner_ids(db, sid) - {t.id}) == 0:
                failed.append({"id": str(mid), "reason": "Cannot remove the last active owner"})
                continue
            role_row = db.scalar(
                select(Role).filter_by(school_id=sid, member_id=t.id, role=data.role)
            )
            if role_row:
                db.delete(role_row)
            audit(db, "role.removed", t, actor, sid, role=data.role, bulk=True)
            notify(
                db,
                t.user_id,
                "membership.role_removed",
                f"Role removed: {data.role}",
                f"Your {data.role} role was removed.",
                school_id=sid,
                route="/dashboard",
                entity_type="memberships",
                entity_id=t.id,
            )
            updated.append(str(t.id))

    return {"updated": updated, "failed": failed}


@router.get("/invitations/paged")
def list_invitations_paged(
    db: DB,
    m: Manager,
    q: str | None = Query(None, max_length=100),
    status: Literal["all", "pending", "accepted", "expired", "revoked"] = Query("all"),
    sort_by: Literal["email", "role", "created", "expires"] = Query("created"),
    sort_dir: Literal["asc", "desc"] = Query("desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
):
    sid = m.school_id
    current_time = now()
    base = (
        select(Token, Membership, User)
        .outerjoin(
            Membership,
            (Membership.school_id == Token.school_id)
            & (Membership.id == Token.inviter),
        )
        .outerjoin(User, User.id == Membership.user_id)
        .filter(Token.school_id == sid, Token.kind == "invite")
    )
    if q and q.strip():
        pat = f"%{q.strip()}%"
        base = base.filter(or_(Token.email.ilike(pat), Token.role.ilike(pat)))

    inv_status_expr = case(
        (Token.consumed.is_not(None), "accepted"),
        (Token.revoked.is_(True), "revoked"),
        (Token.expires <= current_time, "expired"),
        else_="pending",
    )
    counts_rows = db.execute(
        select(inv_status_expr, func.count())
        .select_from(Token)
        .filter(Token.school_id == sid, Token.kind == "invite")
        .group_by(inv_status_expr)
    ).all()
    counts = {"pending": 0, "accepted": 0, "expired": 0, "revoked": 0}
    for k, v in counts_rows:
        counts[str(k)] = int(v)

    if status == "pending":
        base = base.filter(
            Token.consumed.is_(None),
            Token.revoked.is_(False),
            Token.expires > current_time,
        )
    elif status == "accepted":
        base = base.filter(Token.consumed.is_not(None))
    elif status == "revoked":
        base = base.filter(Token.consumed.is_(None), Token.revoked.is_(True))
    elif status == "expired":
        base = base.filter(
            Token.consumed.is_(None),
            Token.revoked.is_(False),
            Token.expires <= current_time,
        )

    total = int(db.scalar(select(func.count()).select_from(base.subquery())) or 0)
    col_map = {
        "email": Token.email,
        "role": Token.role,
        "created": Token.created,
        "expires": Token.expires,
    }[sort_by]
    order_expr = col_map.desc() if sort_dir == "desc" else col_map.asc()
    rows = db.execute(
        base.order_by(order_expr, Token.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "counts": counts,
        "items": [
            {
                "id": str(t.id),
                "email": t.email,
                "role": t.role,
                "invited_by": inviter_user.name if inviter_user else "School",
                "created": t.created,
                "expires": t.expires,
                "consumed": t.consumed,
                "status": (
                    "accepted"
                    if t.consumed
                    else ("revoked" if t.revoked else ("expired" if t.expires <= current_time else "pending"))
                ),
            }
            for t, _, inviter_user in rows
        ],
    }


class BulkInvitationsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    invitation_ids: list[UUID] = Field(min_length=1, max_length=50)


@router.post("/invitations/bulk/revoke")
def bulk_revoke_invitations(
    data: BulkInvitationsInput, db: DB, m: Manager, actor: Actor
):
    sid = m.school_id
    updated: list[str] = []
    failed: list[dict[str, str]] = []
    for tid in dict.fromkeys(data.invitation_ids):
        try:
            t = outstanding(db, sid, tid)
            inv_m = authority(db, sid, actor, t.role)
            require(inv_m.id == t.inviter or roles(db, inv_m) & {"owner", "admin"})
            t.revoked = True
            audit(db, "invitation.revoked", t, actor, sid, bulk=True)
            updated.append(str(tid))
        except HTTPException as exc:
            failed.append({"id": str(tid), "reason": str(exc.detail)})
    return {"updated": updated, "failed": failed}


@router.post("/invitations/bulk/resend")
def bulk_resend_invitations(
    data: BulkInvitationsInput, db: DB, m: Manager, actor: Actor
):
    sid = m.school_id
    updated: list[str] = []
    failed: list[dict[str, str]] = []
    for tid in dict.fromkeys(data.invitation_ids):
        try:
            t = outstanding(db, sid, tid)
            inv_m = authority(db, sid, actor, t.role)
            require(inv_m.id == t.inviter or roles(db, inv_m) & {"owner", "admin"})
            res = send_invite(
                db,
                Token(
                    school_id=sid,
                    email=t.email,
                    kind="invite",
                    role=t.role,
                    inviter=inv_m.id,
                ),
                actor,
            )
            updated.append(str(res["id"]))
        except HTTPException as exc:
            failed.append({"id": str(tid), "reason": str(exc.detail)})
    return {"updated": updated, "failed": failed}


@router.get("/members/{mid}")
def member_detail(mid: UUID, db: DB, m: Manager):
    t = member(db, m.school_id, mid)
    u = db.get(User, t.user_id)
    has_learner = bool(
        db.scalar(
            select(Learner.id).filter_by(school_id=m.school_id, member_id=t.id)
        )
    )
    has_instructor = bool(
        db.scalar(
            select(Instructor.id).filter_by(school_id=m.school_id, member_id=t.id)
        )
    )
    events = db.scalars(
        select(Audit)
        .filter(Audit.school_id == m.school_id, Audit.target_id == t.id)
        .order_by(Audit.created.desc())
        .limit(20)
    ).all()
    return {
        "id": str(t.id),
        "name": u.name,
        "email": u.email,
        "phone": u.phone,
        "active": t.active,
        "verified": u.verified,
        "roles": sorted(roles(db, t)),
        "created": t.created,
        "last_login": u.last_login,
        "has_learner_profile": has_learner,
        "has_instructor_profile": has_instructor,
        "recent_activity": [
            {
                "id": str(a.id),
                "event": a.event,
                "created": a.created,
                "details": a.details,
            }
            for a in events
        ],
    }


@router.get("/learners/{mid}")
def read(mid: UUID, db: DB, m: Member):
    p = learner(db, m, mid)
    target = member(db, m.school_id, mid)
    u = db.get(User, target.user_id)
    r = roles(db, m)
    return {
        "id": str(mid),
        "name": p.display_name or u.name,
        "account_name": u.name,
        "learner_code": p.learner_code,
        "dob": p.dob,
        "phone": p.phone or u.phone,
        "email": p.email or u.email,
        "address": p.address,
        "preferred_contact": p.preferred_contact,
        "driving_experience": p.driving_experience,
        "vehicle_interest": p.vehicle_interest,
        "learner_licence_status": p.learner_licence_status,
        "driving_licence_status": p.driving_licence_status,
        "pickup_required": p.pickup_required,
        "pickup_address": p.pickup_address,
        "gender": p.gender,
        "preference_eligible": is_learner_eligible_for_woman_preference(p.gender),
        "instructor_preference": p.instructor_preference,
        "preference_review_required": p.preference_review_required,
        "instructor_id": str(p.instructor_id) if p.instructor_id else None,
        "notes": p.notes if (r & {"owner", "admin", "office", "instructor"}) else None,
        "can_edit": mid == m.id or bool(r & {"owner", "admin", "office"}),
        "can_edit_preference": mid == m.id
        or bool(r & {"owner", "admin", "office"})
        or bool(
            "parent" in r
            and db.scalar(
                select(Guardian.id).filter_by(
                    school_id=m.school_id, parent_id=m.id, learner_id=mid, active=True
                )
            )
        ),
        "can_assign_instructor": bool(r & {"owner", "admin", "office"}),
    }


class LearnerProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str | None = Field(None, min_length=1, max_length=100)
    dob: date | None = None
    phone: str | None = Field(None, max_length=24)
    email: str | None = Field(None, max_length=120)
    address: str | None = Field(None, max_length=300)
    preferred_contact: Literal["phone", "whatsapp", "email", "walk_in"] | None = None
    driving_experience: str | None = Field(None, max_length=200)
    vehicle_interest: str | None = Field(None, max_length=80)
    learner_licence_status: Literal["none", "applied", "active", "expired"] | None = None
    driving_licence_status: Literal["none", "applied", "active", "expired"] | None = None
    pickup_required: bool | None = None
    pickup_address: str | None = Field(None, max_length=300)
    gender: str | None = Field(None, max_length=32)
    instructor_preference: InstructorPreference | None = None
    resolve_preference_review: bool = False
    instructor_id: UUID | None = None
    notes: str | None = Field(None, max_length=1000)


@router.patch("/learners/{mid}")
def update_learner_profile(
    mid: UUID,
    data: LearnerProfileUpdate,
    db: DB,
    m: Member,
    actor: Actor,
):
    p = learner(db, m, mid)
    r = roles(db, m)
    privileged = bool(r & {"owner", "admin", "office"})
    is_linked_parent = bool(
        "parent" in r
        and db.scalar(
            select(Guardian.id).filter_by(
                school_id=m.school_id, parent_id=m.id, learner_id=mid, active=True
            )
        )
    )
    can_edit_full = mid == m.id or privileged
    if not can_edit_full:
        require(
            is_linked_parent
            and data.model_fields_set
            <= {"gender", "instructor_preference", "resolve_preference_review"},
            403,
            "Cannot modify this learner profile",
        )
    if "instructor_id" in data.model_fields_set:
        require(privileged, 403, "Only staff can assign an instructor")
        if data.instructor_id is not None:
            inst = db.scalar(
                select(Instructor).filter_by(
                    school_id=m.school_id, member_id=data.instructor_id
                )
            )
            require(inst is not None, 404, "Instructor unavailable")
        p.instructor_id = data.instructor_id
    if "notes" in data.model_fields_set:
        require(privileged, 403, "Only staff can edit internal learner notes")
        p.notes = data.notes

    if "gender" in data.model_fields_set:
        try:
            p.gender = normalize_gender(data.gender)
        except ValueError as exc:
            raise_field_error("gender", "INVALID_GENDER", str(exc))

    pref_changed = False
    if "instructor_preference" in data.model_fields_set:
        new_pref = validate_preference_eligibility(p.gender, data.instructor_preference)
        if new_pref != p.instructor_preference:
            p.instructor_preference = new_pref
            pref_changed = True
        p.preference_review_required = False
    elif (
        p.instructor_preference in ("prefer_woman", "woman_only")
        and not is_learner_eligible_for_woman_preference(p.gender)
    ):
        if data.resolve_preference_review:
            p.instructor_preference = "no_preference"
            p.preference_review_required = False
            pref_changed = True
            audit(db, "learner.preference_review_resolved", p, actor, m.school_id)
        else:
            p.preference_review_required = True
            audit(db, "learner.preference_review_flagged", p, actor, m.school_id)

    for field in (
        "display_name",
        "dob",
        "address",
        "preferred_contact",
        "driving_experience",
        "vehicle_interest",
        "learner_licence_status",
        "driving_licence_status",
        "pickup_required",
        "pickup_address",
    ):
        if field in data.model_fields_set:
            setattr(p, field, getattr(data, field))
    if "phone" in data.model_fields_set:
        p.phone = validate_and_normalize_phone(data.phone, field="phone")
    if "email" in data.model_fields_set:
        p.email = validate_and_normalize_email(data.email, field="email")

    if not p.learner_code:
        p.learner_code = f"LRN-{str(mid)[:8].upper()}"
    audit(db, "learner.profile_updated", p, actor, m.school_id)

    affected_future_lessons: list[dict] = []
    if pref_changed:
        cur_now = now()
        future_lessons = db.execute(
            select(ScheduledLesson, Instructor)
            .outerjoin(
                Instructor,
                (Instructor.school_id == ScheduledLesson.school_id)
                & (Instructor.member_id == ScheduledLesson.instructor_id),
            )
            .filter(
                ScheduledLesson.school_id == m.school_id,
                ScheduledLesson.learner_id == mid,
                ScheduledLesson.status == "CONFIRMED",
                ScheduledLesson.planned_start_at > cur_now,
            )
            .order_by(ScheduledLesson.planned_start_at.asc())
        ).all()
        for l_row, inst_row in future_lessons:
            if inst_row is not None and not instructor_matches_preference(
                inst_row.gender, p.instructor_preference
            ):
                affected_future_lessons.append(
                    {
                        "lesson_id": str(l_row.id),
                        "lesson_code": l_row.lesson_code,
                        "planned_start_at": l_row.planned_start_at.isoformat(),
                        "instructor_id": str(l_row.instructor_id),
                        "instructor_gender": inst_row.gender,
                    }
                )

    return {"ok": True, "affected_future_lessons": affected_future_lessons}


@router.get("/instructors")
def list_instructors(db: DB, m: Member):
    r = roles(db, m)
    require(r & {"owner", "admin", "office", "instructor"})
    rows = db.execute(
        select(Instructor, Membership, User)
        .join(
            Membership,
            (Membership.school_id == Instructor.school_id)
            & (Membership.id == Instructor.member_id),
        )
        .join(User, User.id == Membership.user_id)
        .filter(Instructor.school_id == m.school_id, Membership.active.is_(True))
        .order_by(User.name)
    ).all()
    return [
        {
            "id": str(inst.member_id),
            "name": inst.display_name or u.name,
            "phone": inst.phone or u.phone,
            "email": u.email,
            "engagement_status": inst.engagement_status,
            "vehicle_categories": inst.vehicle_categories or [],
            "working_days": inst.working_days or [],
            "preferred_shifts": inst.preferred_shifts or [],
            "service_areas": inst.service_areas or [],
            "licence_number": inst.licence_number,
            "licence_expiry": inst.licence_expiry,
            "licence_review_status": inst.licence_review_status,
            "licence_source_type": inst.licence_source_type,
            "gender": inst.gender,
            "notes": inst.notes,
        }
        for inst, _, u in rows
    ]


@router.get("/instructors/paged")
def list_instructors_paged(
    db: DB,
    m: Member,
    q: str = Query("", max_length=120),
    category: str = Query("all"),
    status: str = Query("all"),
    gender: str = Query("all"),
    sort_by: Literal["name", "status"] = Query("name"),
    sort_dir: Literal["asc", "desc"] = Query("asc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
):
    r = roles(db, m)
    require(r & {"owner", "admin", "office", "instructor"})
    stmt = (
        select(Instructor, Membership, User)
        .join(
            Membership,
            (Membership.school_id == Instructor.school_id)
            & (Membership.id == Instructor.member_id),
        )
        .join(User, User.id == Membership.user_id)
        .filter(Instructor.school_id == m.school_id)
    )
    if status == "all":
        stmt = stmt.filter(Membership.active.is_(True))
    elif status == "active":
        stmt = stmt.filter(Instructor.engagement_status == "active", Membership.active.is_(True))
    else:
        stmt = stmt.filter(Instructor.engagement_status == status)
    if gender != "all":
        try:
            stmt = stmt.filter(Instructor.gender == normalize_gender(gender))
        except ValueError:
            pass
    if q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.filter(
            or_(
                Instructor.display_name.ilike(pat),
                User.name.ilike(pat),
                User.email.ilike(pat),
            )
        )
    if category != "all":
        stmt = stmt.filter(cast(Instructor.vehicle_categories, String).ilike(f"%{category}%"))

    p_col, s_col = resolve_sort(
        sort_by,
        sort_dir,
        {"name": User.name, "status": Instructor.engagement_status},
        "name",
        Instructor.member_id,
    )
    rows, meta = paginate_rows(db, stmt.order_by(p_col, s_col), page=page, page_size=page_size)
    return {
        "items": [
            {
                "id": str(inst.member_id),
                "name": inst.display_name or u.name,
                "phone": inst.phone or u.phone,
                "email": u.email,
                "engagement_status": inst.engagement_status,
                "status_reason": inst.status_reason,
                "vehicle_categories": inst.vehicle_categories or [],
                "working_days": inst.working_days or [],
                "preferred_shifts": inst.preferred_shifts or [],
                "service_areas": inst.service_areas or [],
                "licence_number": inst.licence_number,
                "licence_expiry": inst.licence_expiry.isoformat() if inst.licence_expiry else None,
                "gender": inst.gender or "not_specified",
                "notes": inst.notes,
                "licence_review_status": inst.licence_review_status,
            }
            for inst, _, u in rows
        ],
        **meta,
    }


class InstructorProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str | None = Field(None, min_length=1, max_length=100)
    phone: str | None = Field(None, max_length=24)
    engagement_status: Literal["active", "on_leave", "inactive"] | None = None
    vehicle_categories: list[str] | None = Field(None, max_length=10)
    licence_number: str | None = Field(None, max_length=40)
    licence_expiry: date | None = None
    licence_review_status: Literal["unreviewed", "reviewed", "rejected"] | None = None
    licence_source_type: Literal[
        "MANUAL_ENTRY",
        "PDF_TEXT_EXTRACTION",
        "OCR_EXTRACTION",
        "USER_DOCUMENT",
        "MOCK_MORTH",
    ] | None = None
    gender: Literal[
        "woman",
        "man",
        "non_binary",
        "another_identity",
        "prefer_not_to_disclose",
        "not_specified",
        "female",
        "male",
        "prefer_not_to_say",
    ] | None = None
    accommodation_participating: bool | None = None
    working_days: list[str] | None = Field(None, max_length=7)
    preferred_shifts: list[str] | None = Field(None, max_length=5)
    service_areas: list[str] | None = Field(None, max_length=20)
    notes: str | None = Field(None, max_length=1000)


@router.get("/instructors/{mid}")
def get_instructor_detail(mid: UUID, db: DB, m: Member):
    r = roles(db, m)
    require(mid == m.id or (r & {"owner", "admin", "office", "instructor"}), 403, "Access denied")
    row = db.execute(
        select(Instructor, Membership, User)
        .join(
            Membership,
            (Membership.school_id == Instructor.school_id)
            & (Membership.id == Instructor.member_id),
        )
        .join(User, User.id == Membership.user_id)
        .filter(Instructor.school_id == m.school_id, Instructor.member_id == mid)
    ).first()
    require(row is not None, 404, "Instructor not found")
    inst, mem, u = row
    quals = db.scalars(
        select(InstructorQualification)
        .filter_by(school_id=m.school_id, instructor_id=mid)
        .order_by(InstructorQualification.qualification_code)
    ).all()
    shifts = db.scalars(
        select(InstructorShift)
        .filter_by(school_id=m.school_id, instructor_id=mid, active=True)
        .order_by(InstructorShift.day_of_week, InstructorShift.start_time)
    ).all()
    return {
        "id": str(inst.member_id),
        "name": inst.display_name or u.name,
        "account_name": u.name,
        "phone": inst.phone or u.phone,
        "email": u.email,
        "active": mem.active,
        "engagement_status": inst.engagement_status,
        "gender": inst.gender or "not_specified",
        "accommodation_participating": inst.accommodation_participating,
        "vehicle_categories": inst.vehicle_categories or [],
        "working_days": inst.working_days or [],
        "preferred_shifts": inst.preferred_shifts or [],
        "service_areas": inst.service_areas or [],
        "licence_number": inst.licence_number,
        "licence_expiry": inst.licence_expiry.isoformat() if inst.licence_expiry else None,
        "licence_review_status": inst.licence_review_status,
        "licence_source_type": inst.licence_source_type,
        "notes": inst.notes,
        "can_edit": mid == m.id or bool(r & {"owner", "admin", "office"}),
        "qualifications": [
            {
                "id": str(q.id),
                "qualification_code": q.qualification_code,
                "label": q.vehicle_category.replace("_", " ").title(),
                "status": q.review_status,
                "valid_from": None,
                "valid_to": q.valid_upto.isoformat() if q.valid_upto else None,
                "notes": None,
            }
            for q in quals
        ],
        "shifts": [
            {
                "id": str(s.id),
                "day_of_week": s.day_of_week,
                "start_time": s.start_time,
                "end_time": s.end_time,
                "shift_label": s.shift_label,
            }
            for s in shifts
        ],
    }


@router.patch("/instructors/{mid}")
def update_instructor(
    mid: UUID,
    data: InstructorProfileUpdate,
    db: DB,
    m: Member,
    actor: Actor,
):
    r = roles(db, m)
    require(mid == m.id or (r & {"owner", "admin", "office"}), 403, "Access denied")
    inst = db.scalar(
        select(Instructor).filter_by(school_id=m.school_id, member_id=mid)
    )
    require(inst is not None, 404, "Instructor unavailable")
    for field in data.model_fields_set:
        if field == "gender":
            try:
                inst.gender = normalize_gender(data.gender)
            except ValueError as exc:
                require(False, 422, str(exc))
        elif field == "phone":
            inst.phone = validate_and_normalize_phone(data.phone, field="phone")
        else:
            setattr(inst, field, getattr(data, field))
    audit(db, "instructor.profile_updated", inst, actor, m.school_id)
    return {"ok": True}


@router.get("/learners/{mid}/guardians")
def list_guardians(mid: UUID, db: DB, m: Member):
    learner(db, m, mid)
    rows = db.execute(
        select(Guardian, Membership, User)
        .join(
            Membership,
            (Membership.school_id == Guardian.school_id)
            & (Membership.id == Guardian.parent_id),
        )
        .join(User, User.id == Membership.user_id)
        .filter(
            Guardian.school_id == m.school_id,
            Guardian.learner_id == mid,
            Guardian.active.is_(True),
        )
        .order_by(User.name)
    ).all()
    return [
        {
            "parent_id": str(g.parent_id),
            "name": u.name,
            "email": u.email,
            "active": g.active,
            "relationship_type": g.relationship_type,
            "can_view_progress": g.can_view_progress,
            "can_view_documents": g.can_view_documents,
            "can_manage_enrollment": g.can_manage_enrollment,
            "can_pay_fees": g.can_pay_fees,
            "consent_recorded_at": g.consent_recorded_at,
        }
        for g, _, u in rows
    ]


class ProfileEdit(BaseModel):
    name: str = Field(min_length=1, max_length=100)


@router.patch("/profiles/{mid}")
def edit(mid: UUID, data: ProfileEdit, db: DB, m: Member, actor: Actor):
    require(mid == m.id or roles(db, m) & {"owner", "admin"})
    target = member(db, m.school_id, mid)
    assigned = roles(db, target)
    require(assigned & {"student", "instructor"}, 404, "Profile unavailable")
    for role, model in [("student", Learner), ("instructor", Instructor)]:
        if role in assigned:
            p = db.scalar(select(model).filter_by(school_id=m.school_id, member_id=mid))
            p.display_name = data.name
            audit(db, "profile.updated", p, actor, m.school_id)
    return {"ok": True}


class GuardianLinkUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    active: bool = True
    relationship_type: Literal["parent", "guardian", "sponsor", "representative"] = (
        "parent"
    )
    can_view_progress: bool = True
    can_view_documents: bool = False
    can_manage_enrollment: bool = True
    can_pay_fees: bool = True


@router.put("/learners/{mid}/guardians/{parent}")
def link(
    mid: UUID,
    parent: UUID,
    db: DB,
    m: Member,
    actor: Actor,
    active: bool | None = None,
    data: GuardianLinkUpdate | None = None,
):
    sid = m.school_id
    require(mid != parent and (mid == m.id or roles(db, m) & {"owner", "admin", "office"}))
    learner(db, m, mid)
    t = member(db, sid, parent)
    is_active = data.active if data is not None else (active if active is not None else True)
    require("parent" in roles(db, t) and (t.active or not is_active))
    fields = dict(school_id=sid, learner_id=mid, parent_id=parent)
    g = db.scalar(select(Guardian).filter_by(**fields)) or Guardian(**fields)
    g.active = is_active
    if data is not None:
        g.relationship_type = data.relationship_type
        g.can_view_progress = data.can_view_progress
        g.can_view_documents = data.can_view_documents
        g.can_manage_enrollment = data.can_manage_enrollment
        g.can_pay_fees = data.can_pay_fees
    if is_active and g.consent_recorded_at is None:
        g.consent_recorded_at = now()
    db.add(g)
    audit(db, "guardian.created" if is_active else "guardian.revoked", g, actor, sid)
    notify(
        db,
        t.user_id,
        "guardian.created" if is_active else "guardian.revoked",
        "Guardian link activated" if is_active else "Guardian link revoked",
        "Your parent/guardian link to a learner was updated.",
        school_id=sid,
        route="/learners",
        entity_type="guardian_links",
        entity_id=g.id,
    )
    return {"ok": True}


@router.get("/invitations")
def pending(db: DB, m: Manager):
    return [
        dict(id=t.id, email=t.email, role=t.role, expires=t.expires)
        for t in db.scalars(
            select(Token).filter_by(
                school_id=m.school_id, kind="invite", revoked=False, consumed=None
            )
        )
    ]
