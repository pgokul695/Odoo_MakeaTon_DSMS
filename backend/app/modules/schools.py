from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import or_, select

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
from app.core.security import audit, lock, require
from app.db.models import Guardian, Instructor, Learner, Membership, Role, Token, User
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


@router.get("/learners/{mid}")
def read(mid: UUID, db: DB, m: Member):
    p = learner(db, m, mid)
    return dict(
        id=mid,
        name=p.display_name or db.get(User, member(db, m.school_id, mid).user_id).name,
        instructor_id=str(p.instructor_id) if p.instructor_id else None,
    )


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
        {"parent_id": str(g.parent_id), "name": u.name, "active": g.active}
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


@router.put("/learners/{mid}/guardians/{parent}")
def link(mid: UUID, parent: UUID, active: bool, db: DB, m: Member, actor: Actor):
    sid = m.school_id
    require(mid != parent and (mid == m.id or roles(db, m) & {"owner", "admin"}))
    learner(db, m, mid)
    t = member(db, sid, parent)
    require("parent" in roles(db, t) and (t.active or not active))
    fields = dict(school_id=sid, learner_id=mid, parent_id=parent)
    g = db.scalar(select(Guardian).filter_by(**fields)) or Guardian(**fields)
    g.active = active
    db.add(g)
    audit(db, "guardian.created" if active else "guardian.revoked", g, actor, sid)
    notify(
        db,
        t.user_id,
        "guardian.created" if active else "guardian.revoked",
        "Guardian link activated" if active else "Guardian link revoked",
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
