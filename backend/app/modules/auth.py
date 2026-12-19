from uuid import UUID

from fastapi import APIRouter, Request, Response
from sqlalchemy import select, update

from app.core.permissions import Actor, can_grant, join, member, roles
from app.core.security import (
    audit,
    current,
    hasher,
    lock,
    login_cookie,
    matches,
    now,
    redeem,
    require,
    rotate,
)
from app.db.models import Membership, School, Token, User
from app.db.session import DB
from app.integrations.email import submit
from app.modules.schemas import Accept, Email, Invitation, Link, Login, Register, Reset

router = APIRouter(prefix="/auth")
generic = {
    "message": "If eligible, check your inbox. If nothing arrives, retry later or contact support."
}


def identity(db, email):
    return db.scalar(select(User).filter_by(email=email))


def create(db, email, name, password, verified=False, phone=None):
    user = User(
        name=name,
        email=email,
        password_hash=hasher.hash(password),
        phone=phone,
        verified=verified,
    )
    db.add(user)
    audit(db, "account.created", user, user)
    return user


def issue(db, u, kind):
    prior = select(Token).filter_by(
        user_id=u.id, kind=kind, revoked=False, consumed=None
    )
    last = db.scalar(prior.order_by(Token.created.desc()))
    if last and (now() - last.created).total_seconds() < 60:
        return
    db.execute(update(Token).where(prior.whereclause).values(revoked=True))
    t = Token(user_id=u.id, kind=kind, email=u.email)
    raw = rotate(t)
    db.add(t)
    db.flush()
    submit(db, t, kind, u.email, raw)


@router.post("/register", status_code=202)
def register(data: Register, db: DB):
    s = db.scalar(select(School).filter_by(slug=data.school, registration=True))
    require(s, 403, "Registration unavailable for this school")
    lock(db, data.email)
    if not identity(db, data.email):
        u = create(db, data.email, data.name, data.password, phone=data.phone)
        join(db, s.id, u, data.role, u)
        issue(db, u, "verify")
    return generic


@router.post("/login")
def login(data: Login, response: Response, db: DB):
    u = identity(db, data.email)
    require(matches(u, data.password) and u.active, 401, "Invalid credentials")
    require(u.verified, 403, "Verify your email before signing in")
    u.last_login = now()
    audit(db, "login", u, u)
    login_cookie(response, u)
    return {"ok": True}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie("session")
    return {"ok": True}


@router.get("/me")
def me(db: DB, actor: Actor):
    rows = db.execute(
        select(Membership, School)
        .join(School)
        .filter(Membership.user_id == actor.id, Membership.active)
    )
    return dict(
        name=actor.name,
        email=actor.email,
        schools=[
            dict(
                id=s.id,
                name=s.name,
                timezone=s.timezone,
                member=m.id,
                roles=roles(db, m),
                grants=can_grant(db, m),
            )
            for m, s in rows
        ],
    )


@router.post("/resend-verification", status_code=202)
def resend(data: Email, db: DB):
    lock(db, data.email)
    u = identity(db, data.email)
    if u and u.active and not u.verified:
        issue(db, u, "verify")
    return generic


@router.post("/verify-email")
def verify(data: Link, db: DB):
    t = redeem(db, "verify", data.token)
    u = db.get(User, t.user_id)
    require(u.active and not u.verified)
    u.verified = True
    audit(db, "email.verified", u, u)
    submit(db, u, "welcome", u.email)
    return {"ok": True}


@router.post("/forgot-password", status_code=202)
def forgot(data: Email, db: DB):
    lock(db, data.email)
    u = identity(db, data.email)
    if u and u.active and u.verified:
        issue(db, u, "reset")
    return generic


@router.post("/reset-password")
def reset(data: Reset, db: DB):
    t = redeem(db, "reset", data.token)
    u = db.get(User, t.user_id)
    require(u.active and u.verified)
    u.password_hash = hasher.hash(data.password)
    u.version += 1
    db.execute(
        update(Token)
        .filter_by(user_id=u.id, kind="reset", consumed=None)
        .values(revoked=True)
    )
    audit(db, "password.reset", u, u)
    submit(db, u, "changed", u.email)
    return {"ok": True}


def authority(db, sid, actor, role):
    m = db.scalar(
        select(Membership).filter_by(school_id=sid, user_id=actor.id, active=True)
    )
    require(m and role in can_grant(db, m))
    return m


def send_invite(db, t, actor):
    require(t.email != actor.email, 403, "Cannot invite your own account")
    lock(db, t.email)
    prior = db.scalars(
        select(Token)
        .filter_by(
            school_id=t.school_id,
            email=t.email,
            role=t.role,
            kind="invite",
            consumed=None,
            revoked=False,
        )
        .with_for_update()
    ).all()
    for old in prior:
        require(
            (now() - old.created).total_seconds() >= 60,
            429,
            "Wait one minute before resending",
        )
        old.revoked = True
        audit(db, "invitation.revoked", old, actor, t.school_id)
    raw = rotate(t)
    db.add(t)
    audit(db, "invitation.created", t, actor, t.school_id, role=t.role)
    ok = submit(db, t, "invite", t.email, raw, db.get(School, t.school_id).name)
    require(
        ok, 502, "Invitation saved but email submission failed. Retry after one minute."
    )
    return {"id": t.id}


@router.post("/invitations", status_code=201)
def invite(data: Invitation, db: DB, actor: Actor):
    m = authority(db, data.school_id, actor, data.role)
    return send_invite(
        db, Token(**data.model_dump(), kind="invite", inviter=m.id), actor
    )


@router.post("/invitations/accept")
def accept(data: Accept, request: Request, db: DB):
    t = redeem(db, "invite", data.token)
    m = member(db, t.school_id, t.inviter)
    inviter = db.get(User, m.user_id)
    require(inviter.active and m.active and t.role in can_grant(db, m))
    u = identity(db, t.email)
    if u:
        require(current(request, db).id == u.id, 403, "Sign in with the invited email")
    else:
        require(data.name and data.password, 400, "Enter your name and a new password")
        u = create(db, t.email, data.name, data.password, True)
        audit(db, "email.verified", u, u)
    join(db, t.school_id, u, t.role, inviter)
    audit(db, "invitation.accepted", t, u, t.school_id)
    submit(db, t, "welcome", t.email)
    return {"ok": True}


def outstanding(db, sid, tid):
    query = select(Token).filter_by(
        school_id=sid, id=tid, kind="invite", revoked=False, consumed=None
    )
    email = db.scalar(query.with_only_columns(Token.email))
    if email:
        lock(db, email)
    t = db.scalar(query.with_for_update())
    require(t, 404, "Invitation unavailable")
    return t


@router.post("/invitations/{tid}/resend")
def reissue(tid: UUID, school_id: UUID, db: DB, actor: Actor):
    t = outstanding(db, school_id, tid)
    m = authority(db, school_id, actor, t.role)
    require(m.id == t.inviter or roles(db, m) & {"owner", "admin"})
    return send_invite(
        db,
        Token(
            school_id=school_id, email=t.email, kind="invite", role=t.role, inviter=m.id
        ),
        actor,
    )


@router.post("/invitations/{tid}/revoke")
def revoke(tid: UUID, school_id: UUID, db: DB, actor: Actor):
    t = outstanding(db, school_id, tid)
    m = authority(db, school_id, actor, t.role)
    require(m.id == t.inviter or roles(db, m) & {"owner", "admin"})
    t.revoked = True
    audit(db, "invitation.revoked", t, actor, school_id)
    return {"ok": True}
