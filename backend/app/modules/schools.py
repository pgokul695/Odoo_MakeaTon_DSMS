from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select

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
from app.core.security import audit, lock, now, require
from app.db.models import (
    Audit,
    Guardian,
    Instructor,
    Learner,
    Membership,
    Role,
    Token,
    User,
)
from app.db.session import DB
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


@router.patch("/members/{mid}")
def change(mid: UUID, data: Change, db: DB, m: Manager, actor: Actor):
    sid = m.school_id
    lock(db, str(sid))
    t = member(db, sid, mid)
    allowed = can_grant(db, m)
    old = roles(db, t)
    require(t.id != m.id and old <= allowed and "office" in allowed)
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


@router.get("/learners")
def list_learners(db: DB, m: Member):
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
        .filter(Learner.school_id == sid, Membership.active.is_(True))
    )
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
            "can_edit": learner_row.member_id == m.id or bool(r & {"owner", "admin"}),
        }
        for learner_row, _, user_row in rows
    ]


@router.get("/members/paged")
def directory_paged(
    db: DB,
    m: Member,
    q: str | None = Query(None, max_length=100),
    role: str | None = Query(None),
    status: Literal["all", "active", "inactive", "pending"] = Query("all"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
):
    require(roles(db, m) & {"owner", "admin", "office"})
    stmt = select(Membership, User).join(User).filter(Membership.school_id == m.school_id)
    if q and q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.filter(or_(User.name.ilike(pat), User.email.ilike(pat)))
    if role:
        role_sub = select(Role.member_id).filter_by(school_id=m.school_id, role=role)
        stmt = stmt.filter(Membership.id.in_(role_sub))
    if status == "active":
        stmt = stmt.filter(Membership.active.is_(True), User.verified.is_(True))
    elif status == "inactive":
        stmt = stmt.filter(Membership.active.is_(False))
    elif status == "pending":
        stmt = stmt.filter(Membership.active.is_(True), User.verified.is_(False))

    total = int(
        db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    )
    rows = db.execute(
        stmt.order_by(User.name).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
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
            }
            for t, u in rows
        ],
    }


@router.get("/members/{mid}")
def member_detail(mid: UUID, db: DB, m: Manager):
    t = member(db, m.school_id, mid)
    u = db.get(User, t.user_id)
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
        "instructor_id": str(p.instructor_id) if p.instructor_id else None,
        "notes": p.notes if (r & {"owner", "admin", "office", "instructor"}) else None,
        "can_edit": mid == m.id or bool(r & {"owner", "admin", "office"}),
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
    require(mid == m.id or privileged, 403, "Cannot modify this learner profile")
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

    for field in (
        "display_name",
        "dob",
        "phone",
        "email",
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

    if not p.learner_code:
        p.learner_code = f"LRN-{str(mid)[:8].upper()}"
    audit(db, "learner.profile_updated", p, actor, m.school_id)
    return {"ok": True}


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
            "notes": inst.notes,
        }
        for inst, _, u in rows
    ]


class InstructorProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str | None = Field(None, min_length=1, max_length=100)
    phone: str | None = Field(None, max_length=24)
    engagement_status: Literal["active", "on_leave", "inactive"] | None = None
    vehicle_categories: list[str] | None = Field(None, max_length=10)
    licence_number: str | None = Field(None, max_length=40)
    licence_expiry: date | None = None
    working_days: list[str] | None = Field(None, max_length=7)
    preferred_shifts: list[str] | None = Field(None, max_length=5)
    service_areas: list[str] | None = Field(None, max_length=20)
    notes: str | None = Field(None, max_length=1000)


@router.patch("/instructors/{mid}")
def update_instructor(
    mid: UUID,
    data: InstructorProfileUpdate,
    db: DB,
    m: Member,
    actor: Actor,
):
    r = roles(db, m)
    require(mid == m.id or (r & {"owner", "admin"}), 403, "Access denied")
    inst = db.scalar(
        select(Instructor).filter_by(school_id=m.school_id, member_id=mid)
    )
    require(inst is not None, 404, "Instructor unavailable")
    for field in data.model_fields_set:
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
