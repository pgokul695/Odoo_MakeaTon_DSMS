from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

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
    if data.remove is not None:
        require(data.remove in old and len(roles(db, t)) > 1)
        db.delete(
            db.scalar(
                select(Role).filter_by(school_id=sid, member_id=mid, role=data.remove)
            )
        )
        audit(db, "role.removed", t, actor, sid, role=data.remove)
    if data.active is not None:
        t.active = data.active
        audit(
            db,
            "membership.activated" if t.active else "membership.deactivated",
            t,
            actor,
            sid,
        )
    return {"ok": True}


@router.get("/learners/{mid}")
def read(mid: UUID, db: DB, m: Member):
    p = learner(db, m, mid)
    return dict(
        id=mid,
        name=p.display_name or db.get(User, member(db, m.school_id, mid).user_id).name,
    )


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
