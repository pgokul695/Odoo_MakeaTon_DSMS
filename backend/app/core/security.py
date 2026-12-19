from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from uuid import UUID

import jwt
from argon2 import PasswordHasher, exceptions
from fastapi import HTTPException, Request
from sqlalchemy import select, text

from app.core.config import settings as cfg
from app.db.models import Audit, Token, User
from app.db.session import DB

hasher = PasswordHasher()
dummy = hasher.hash(token_urlsafe())
correlation = ContextVar("request_id", default=None)


def now():
    return datetime.now(UTC)


def require(condition, status=403, message="Access denied"):
    if not condition:
        raise HTTPException(status, message)


def audit(db, event, target, actor=None, school=None, **details):
    db.flush()
    db.add(
        Audit(
            event=event,
            target_type=target.__tablename__,
            target_id=target.id,
            actor=actor.id if actor else None,
            school_id=school,
            request_id=correlation.get(),
            details=details,
        )
    )


def matches(user, password):
    try:
        return hasher.verify(user.password_hash if user else dummy, password) and bool(
            user
        )
    except exceptions.VerifyMismatchError:
        return False


def login_cookie(response, user):
    ttl = cfg.access_token_expire_minutes * 60
    token = jwt.encode(
        dict(sub=str(user.id), v=user.version, exp=now() + timedelta(seconds=ttl)),
        cfg.jwt_secret_key.get_secret_value(),
        algorithm="HS256",
    )
    response.set_cookie(
        "session",
        token,
        httponly=True,
        secure=cfg.frontend_url.startswith("https:"),
        samesite="lax",
        max_age=ttl,
    )


def current(request: Request, db: DB):
    try:
        payload = jwt.decode(
            request.cookies.get("session", ""),
            cfg.jwt_secret_key.get_secret_value(),
            algorithms=["HS256"],
            options={"require": ["exp", "sub", "v"]},
        )
        user = db.get(User, UUID(payload["sub"]))
        require(
            user and user.active and user.verified and user.version == payload["v"],
            401,
            "Please sign in again",
        )
        return user
    except (ValueError, jwt.InvalidTokenError):
        raise HTTPException(401, "Please sign in again")


def lock(db, key):
    db.execute(
        text("select pg_advisory_xact_lock(hashtextextended(:key,0))"), {"key": key}
    )


def rotate(token):
    raw = token_urlsafe(32)
    token.digest = sha256(raw.encode()).hexdigest()
    token.expires = (
        now()
        + {
            "invite": timedelta(hours=cfg.invitation_token_expire_hours),
            "verify": timedelta(hours=cfg.email_verification_expire_hours),
            "reset": timedelta(minutes=cfg.password_reset_expire_minutes),
        }[token.kind]
    )
    return raw


def redeem(db, kind, raw):
    query = select(Token).filter_by(kind=kind, digest=sha256(raw.encode()).hexdigest())
    email = db.scalar(query.with_only_columns(Token.email))
    if email:
        lock(db, email)
    token = db.scalar(query.with_for_update())
    require(
        token and not token.revoked and not token.consumed and token.expires > now(),
        400,
        "Invalid, expired or already used link",
    )
    token.consumed = now()
    return token
