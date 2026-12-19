import json
import logging
from pathlib import Path
from typing import Protocol
from uuid import uuid4

import resend
from sqlalchemy.orm import Session
from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.core.config import settings as cfg
from app.core.security import audit

root = Path(__file__).resolve().parents[2]
templates = Environment(
    loader=FileSystemLoader(root / "templates/email"), autoescape=select_autoescape()
)
copy = {
    "invite": (
        "Join your school",
        "Join {school} as {role}. Review the invitation before accepting.",
        "Accept invitation",
        "invite",
    ),
    "verify": (
        "Verify your email",
        "Confirm your address to access your school.",
        "Verify email",
        "verify-email",
    ),
    "reset": (
        "Reset your password",
        "Choose a new password. Ignore this message if you did not request a reset.",
        "Reset password",
        "reset-password",
    ),
    "welcome": (
        "Welcome aboard",
        "Your account is ready. Sign in to open your school workspace.",
        "Sign in",
        "login",
    ),
    "changed": (
        "Password changed",
        "Your password was changed and previous sessions expired. Contact support immediately if this was unexpected.",
        "Sign in",
        "login",
    ),
}


class Provider(Protocol):
    def send(self, message: dict) -> str: ...


class DevelopmentEmailProvider:
    def send(self, message):
        if cfg.app_env != "development":
            raise RuntimeError()
        path = root / ".outbox"
        path.mkdir(mode=0o700, exist_ok=True)
        key = str(uuid4())
        file = path / f"{key}.json"
        file.touch(mode=0o600, exist_ok=False)
        file.write_text(json.dumps(message, indent=2))
        return key


class TestEmailProvider:
    def __init__(self):
        self.messages = []

    def send(self, message):
        self.messages.append(message)
        return str(uuid4())


class ResendEmailProvider:
    def send(self, message):
        resend.api_key = cfg.resend_api_key.get_secret_value()
        resend.default_http_client = resend.RequestsClient(timeout=8)
        if cfg.email_reply_to:
            message["reply_to"] = cfg.email_reply_to
        return resend.Emails.send({"from": cfg.email_from, **message})["id"]


provider: Provider = {
    "development": DevelopmentEmailProvider,
    "test": TestEmailProvider,
    "resend": ResendEmailProvider,
}[cfg.email_provider]()


def submit(db, target, kind, email, raw=None, school="", *, tasks=None):
    title, body, label, page = copy[kind]
    url = f"{cfg.frontend_url}/{page}" + ("#" + raw if raw else "")
    values = dict(
        app=cfg.app_name,
        title=title,
        body=body.format(school=school, role=getattr(target, "role", None)),
        label=label,
        url=url,
        expires=target.expires if raw else None,
    )
    message = {
        "to": [email],
        "subject": f"{cfg.app_name} · {title}",
        "html": templates.get_template("message.html").render(values),
        "text": templates.get_template("message.txt").render(values),
    }
    sid = getattr(target, "school_id", None)
    audit(db, "email.pending", target, school=sid, kind=kind)
    db.commit()
    if tasks is not None:
        # Avoid exposing provider latency through public account recovery responses.
        tasks.add_task(
            deliver_after_response, db.get_bind(), target, kind, sid, message
        )
        return
    return deliver(db, target, kind, sid, message)


def deliver_after_response(bind, target, kind, sid, message):
    with Session(bind, join_transaction_mode="create_savepoint") as session:
        deliver(session, target, kind, sid, message)


def deliver(db, target, kind, sid, message):
    try:
        key = provider.send(message)
    except Exception:
        logging.error("Email submission failed (%s)", kind)
        audit(db, "email.failed", target, school=sid, kind=kind)
        db.commit()
        return False
    audit(db, "email.submitted", target, school=sid, kind=kind, message_id=key)
    db.commit()
    return True
