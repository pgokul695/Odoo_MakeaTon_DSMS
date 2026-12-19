from typing import Annotated
from uuid import UUID

from fastapi import Depends
from sqlalchemy import select

from app.core.security import audit, current, require
from app.db.models import Guardian, Instructor, Learner, Membership, Role, School, SchoolExtension, User
from app.db.session import DB

Actor = Annotated[User, Depends(current)]
grants = {
    "owner": {"admin", "office", "instructor", "parent", "student"},
    "admin": {"office", "instructor", "parent", "student"},
    "office": {"student", "parent"},
    "instructor": {"student"},
}


def roles(db, m):
    return set(
        db.scalars(select(Role.role).filter_by(school_id=m.school_id, member_id=m.id))
    )


def can_grant(db, m):
    member_roles = roles(db, m)
    allowed = set().union(*(grants.get(r, set()) for r in member_roles))
    if member_roles & {"owner", "admin"}:
        garage_enabled = db.scalar(
            select(SchoolExtension.id).filter_by(
                school_id=m.school_id, extension_id="garage", enabled=True
            )
        )
        if garage_enabled:
            allowed |= {"mechanic", "garage_manager"}
    return allowed


def member(db, sid, mid):
    m = db.scalar(select(Membership).filter_by(school_id=sid, id=mid))
    require(m, 404, "Unknown membership")
    return m


def membership(school_id: UUID, actor: Actor, db: DB):
    m = db.scalar(
        select(Membership)
        .join(School, School.id == Membership.school_id)
        .filter(
            Membership.user_id == actor.id,
            Membership.school_id == school_id,
            Membership.active.is_(True),
            School.active.is_(True),
        )
    )
    require(m)
    return m


Member = Annotated[Membership, Depends(membership)]


def management(db: DB, m: Member):
    require(roles(db, m) & {"owner", "admin"})
    return m


Manager = Annotated[Membership, Depends(management)]


def assign(db, m, role, actor):
    if role in roles(db, m):
        return
    fields = dict(school_id=m.school_id, member_id=m.id)
    db.add(Role(**fields, role=role))
    model = {"student": Learner, "instructor": Instructor}.get(role)
    if model and not db.scalar(select(model).filter_by(**fields)):
        db.add(model(**fields))
    audit(db, "role.added", m, actor, m.school_id, role=role)


def join(db, sid, user, role, actor):
    m = db.scalar(select(Membership).filter_by(school_id=sid, user_id=user.id))
    if not m:
        m = Membership(user_id=user.id, school_id=sid)
        db.add(m)
        db.flush()
    require(m.active)
    assign(db, m, role, actor)
    return m


def learner(db, m, mid):
    sid = m.school_id
    profile = db.scalar(select(Learner).filter_by(school_id=sid, member_id=mid))
    r = roles(db, m)
    privileged = r & {"owner", "admin", "office"}
    linked = "parent" in r and db.scalar(
        select(Guardian).filter_by(
            school_id=sid, parent_id=m.id, learner_id=mid, active=True
        )
    )
    require(
        profile
        and (
            privileged
            or m.id == mid
            or linked
            or ("instructor" in r and profile.instructor_id == m.id)
        ),
        404,
        "Learner unavailable",
    )
    target = member(db, sid, mid)
    require(target.active and "student" in roles(db, target))
    return profile
