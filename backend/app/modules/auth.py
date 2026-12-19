from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Request, Response, HTTPException
from sqlalchemy import select, update

from app.core.capabilities import effective_capabilities, effective_permissions
from app.core.permissions import Actor, can_grant, join, member, roles
from app.modules.notifications import notify
from app.core.security import (
    audit,
    current,
    hasher,
    inspect_link,
    lock,
    login_cookie,
    matches,
    now,
    redeem,
    require,
    rotate,
)
from app.db.models import Membership, Role, School, Token, User, Preference
from app.db.session import DB
from app.integrations.email import submit
from app.modules.schemas import (
    Accept,
    Email,
    Invitation,
    Link,
    Login,
    Register,
    Reset,
    Preview,
    Preferences,
)

router = APIRouter(prefix="/auth")
COOLDOWN = 60
generic = {
    "retry_after": COOLDOWN,
    "message": "If eligible, check your inbox. If nothing arrives, retry later or contact support.",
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


def issue(db, u, kind, tasks):
    prior = select(Token).filter_by(
        user_id=u.id, kind=kind, revoked=False, consumed=None
    )
    last = db.scalar(prior.order_by(Token.created.desc()))
    if last and (now() - last.created).total_seconds() < COOLDOWN:
        return
    db.execute(update(Token).where(prior.whereclause).values(revoked=True))
    t = Token(user_id=u.id, kind=kind, email=u.email)
    raw = rotate(t)
    db.add(t)
    db.flush()
    submit(db, t, kind, u.email, raw, tasks=tasks)


@router.post("/register", status_code=202)
def register(tasks: BackgroundTasks, data: Register, db: DB):
    s = db.scalar(select(School).filter_by(slug=data.school, registration=True))
    require(s, 403, "Registration unavailable for this school")
    lock(db, data.email)
    existing = identity(db, data.email)
    if not existing:
        u = create(db, data.email, data.name, data.password, phone=data.phone)
        join(db, s.id, u, data.role, u)
        issue(db, u, "verify", tasks)
    else:
        # Keep the Argon2 cost comparable for a duplicate registration.
        hasher.hash(data.password)
    return generic


@router.post("/login")
def login(data: Login, response: Response, db: DB):
    u = identity(db, data.email)
    if not matches(u, data.password):
        if u:
            audit(db, "login.failed", u)
            db.commit()
        raise HTTPException(401, "Email or password is incorrect.")
    if not u.active or not u.verified:
        audit(db, "login.blocked", u, u)
        db.commit()
        if not u.active:
            raise HTTPException(401, "Account disabled. Contact your school.")
        raise HTTPException(
            403,
            {
                "code": "verification_required",
                "message": "Verify your email before signing in.",
            },
        )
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
        .filter(
            Membership.user_id == actor.id,
            Membership.active.is_(True),
            School.active.is_(True),
        )
    )
    pref = db.scalar(select(Preference).filter_by(user_id=actor.id))
    rows = rows.all()
    selected = (
        pref.school_id
        if pref and any(s.id == pref.school_id for m, s in rows)
        else None
    )
    return dict(
        theme=pref.theme if pref else None,
        school_id=selected,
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
                permissions=effective_permissions(db, m),
                capabilities=effective_capabilities(db, s.id),
            )
            for m, s in rows
        ],
    )


@router.post("/resend-verification", status_code=202)
def resend(tasks: BackgroundTasks, data: Email, db: DB):
    lock(db, data.email)
    u = identity(db, data.email)
    if u and u.active and not u.verified:
        issue(db, u, "verify", tasks)
    return generic


@router.post("/verify-email")
def verify(data: Link, db: DB):
    t = redeem(db, "verify", data.token)
    u = db.get(User, t.user_id)
    require(u.active and not u.verified)
    u.verified = True
    audit(db, "email.verified", u, u)
    pending_schools = db.scalars(
        select(School)
        .join(Membership, Membership.school_id == School.id)
        .join(
            Role,
            (Role.school_id == Membership.school_id)
            & (Role.member_id == Membership.id),
        )
        .filter(
            Membership.user_id == u.id,
            Membership.active.is_(True),
            Role.role == "owner",
            School.active.is_(False),
        )
    ).all()
    for school in pending_schools:
        school.active = True
        audit(db, "school.activated", school, u, school.id)
    submit(db, u, "welcome", u.email)
    return {"ok": True}


@router.post("/forgot-password", status_code=202)
def forgot(tasks: BackgroundTasks, data: Email, db: DB):
    lock(db, data.email)
    u = identity(db, data.email)
    if u and u.active and u.verified:
        issue(db, u, "reset", tasks)
    return generic


@router.post("/reset-password")
def reset(data: Reset, db: DB, response: Response):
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
    response.delete_cookie("session")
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
            (now() - old.created).total_seconds() >= COOLDOWN,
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
    notify(
        db,
        inviter.id,
        "invitation.accepted",
        f"Invitation accepted ({t.role})",
        f"{u.name} joined as {t.role}.",
        school_id=t.school_id,
        route="/users",
        entity_type="tokens",
        entity_id=t.id,
    )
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


@router.post("/links/preview")
def preview(data: Preview, db: DB, request: Request):
    t = inspect_link(db, data.kind, data.token)
    if t.kind != "invite":
        return {"valid": True}
    m = member(db, t.school_id, t.inviter)
    require(
        m.active and db.get(User, m.user_id).active and t.role in can_grant(db, m),
        403,
        "Invitation unavailable. Ask the school for another invitation.",
    )
    u = identity(db, t.email)
    signed_in = False
    if u:
        require(u.active, 403, "Account disabled. Contact your school.")
        try:
            signed_in = current(request, db).id == u.id
        except HTTPException:
            pass
    return dict(
        school=db.get(School, t.school_id).name,
        role=t.role,
        email=t.email,
        existing=bool(u),
        signed_in=signed_in,
        needs_verification=bool(u and not u.verified),
    )


@router.patch("/preferences")
def preferences(data: Preferences, db: DB, actor: Actor):
    require(data.theme or data.school_id, 422, "Choose a theme or school.")
    lock(db, str(actor.id))
    pref = db.scalar(select(Preference).filter_by(user_id=actor.id))
    if not pref:
        pref = Preference(user_id=actor.id)
        db.add(pref)
    if data.theme:
        pref.theme = data.theme
    if data.school_id:
        membership = db.scalar(
            select(Membership)
            .join(School, School.id == Membership.school_id)
            .filter(
                Membership.user_id == actor.id,
                Membership.school_id == data.school_id,
                Membership.active.is_(True),
                School.active.is_(True),
            )
            .with_for_update()
        )
        require(membership, 403, "School unavailable. Choose an active membership.")
        if pref.school_id != data.school_id:
            pref.school_id = data.school_id
            audit(db, "school.selected", membership, actor, data.school_id)
    return {"ok": True}
