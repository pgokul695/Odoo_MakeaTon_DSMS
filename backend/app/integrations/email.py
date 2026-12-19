import json
import logging
import re
import time
from pathlib import Path
from typing import Protocol
from uuid import UUID, uuid4

import resend
from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy.orm import Session

from app.core.config import settings as cfg
from app.core.security import audit, now
from app.db.models import Audit, EmailDelivery

logger = logging.getLogger("firstgear.email")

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

_SECRET_RE = re.compile(r"re_[A-Za-z0-9_]{8,}")


def _sanitize_error(exc: Exception) -> str:
    msg = f"{type(exc).__name__}: {exc}".replace("\n", " ").strip()
    msg = _SECRET_RE.sub("[REDACTED]", msg)
    return msg[:400]


class Provider(Protocol):
    def send(self, message: dict) -> str: ...


class DevelopmentEmailProvider:
    def send(self, message):
        if cfg.app_env != "development":
            raise RuntimeError("DevelopmentEmailProvider requires app_env=development")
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
        api_key = cfg.resend_api_key.get_secret_value()
        if not api_key or not cfg.email_from:
            raise RuntimeError("Resend API key or sender address is not configured")
        resend.api_key = api_key
        resend.default_http_client = resend.RequestsClient(timeout=8)
        payload = dict(message)
        if isinstance(payload.get("to"), str):
            payload["to"] = [payload["to"]]
        if cfg.email_reply_to and not payload.get("reply_to"):
            payload["reply_to"] = cfg.email_reply_to
        resp = resend.Emails.send({"from": cfg.email_from, **payload})
        msg_id = resp.get("id") if isinstance(resp, dict) else getattr(resp, "id", None)
        if not msg_id:
            raise RuntimeError("Resend API did not return a message identifier")
        return str(msg_id)


provider: Provider = {
    "development": DevelopmentEmailProvider,
    "test": TestEmailProvider,
    "resend": ResendEmailProvider,
}[cfg.email_provider]()


def _deliver_with_retries(message: dict, max_retries: int = 2) -> tuple[str | None, int, str | None]:
    last_err: str | None = None
    for attempt in range(max_retries + 1):
        try:
            key = provider.send(dict(message))
            return key, attempt, None
        except Exception as exc:
            last_err = _sanitize_error(exc)
            if attempt < max_retries and cfg.email_provider != "test":
                time.sleep(0.25 * (attempt + 1))
    return None, max_retries, last_err


def _record_audit_by_ids(
    db: Session,
    event: str,
    target_type: str | None,
    target_id: UUID | None,
    school_id: UUID | None,
    **details,
) -> None:
    if not target_type or not target_id:
        return
    db.add(
        Audit(
            school_id=school_id,
            actor=None,
            event=event,
            target_type=target_type,
            target_id=target_id,
            details={k: str(v) if isinstance(v, UUID) else v for k, v in details.items()},
        )
    )


def deliver_delivery(
    db: Session,
    delivery_id: UUID,
    target_type: str | None,
    target_id: UUID | None,
    sid: UUID | None,
    kind: str,
    message: dict,
) -> bool:
    delivery = db.get(EmailDelivery, delivery_id)
    key, retries, err = _deliver_with_retries(message)
    attempted = now()
    if delivery is not None:
        delivery.attempted_at = attempted
        delivery.retry_count = retries
    if err is not None or key is None:
        logger.error("Email submission failed (%s): %s", kind, err)
        if delivery is not None:
            delivery.status = "FAILED"
            delivery.error_message = err
        _record_audit_by_ids(
            db, "email.failed", target_type, target_id, sid, kind=kind, error=err
        )
        db.commit()
        return False

    if delivery is not None:
        delivery.status = "SUBMITTED"
        delivery.provider_message_id = key
        delivery.error_message = None
    _record_audit_by_ids(
        db, "email.submitted", target_type, target_id, sid, kind=kind, message_id=key
    )
    db.commit()
    return True


def deliver_after_response(
    bind,
    delivery_id: UUID,
    target_type: str | None,
    target_id: UUID | None,
    sid: UUID | None,
    kind: str,
    message: dict,
) -> None:
    with Session(bind, join_transaction_mode="create_savepoint") as session:
        deliver_delivery(session, delivery_id, target_type, target_id, sid, kind, message)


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
    subject = f"{cfg.app_name} · {title}"
    message = {
        "to": [email],
        "subject": subject,
        "html": templates.get_template("message.html").render(values),
        "text": templates.get_template("message.txt").render(values),
    }
    sid = getattr(target, "school_id", None)
    target_type = getattr(target, "__tablename__", None)
    target_id = getattr(target, "id", None)
    user_id = getattr(target, "user_id", None) or (
        target_id if target_type == "users" else None
    )
    delivery = EmailDelivery(
        school_id=sid,
        user_id=user_id,
        event_type=f"auth.{kind}",
        template_id="message",
        target_type=target_type,
        target_id=target_id,
        recipient_email=email,
        subject=subject,
        provider=cfg.email_provider,
        status="QUEUED",
    )
    db.add(delivery)
    db.flush()
    audit(db, "email.pending", target, school=sid, kind=kind, delivery_id=str(delivery.id))
    db.commit()
    if tasks is not None:
        # Avoid exposing provider latency through public account recovery responses.
        tasks.add_task(
            deliver_after_response,
            db.get_bind(),
            delivery.id,
            target_type,
            target_id,
            sid,
            kind,
            message,
        )
        return True
    return deliver_delivery(
        db, delivery.id, target_type, target_id, sid, kind, message
    )


def send_transactional_email(
    db: Session,
    *,
    event_type: str,
    recipient_email: str,
    subject: str,
    title: str,
    body: str,
    school_id: UUID | None = None,
    school_name: str = "",
    user_id: UUID | None = None,
    target_type: str | None = None,
    target_id: UUID | None = None,
    details: list[tuple[str, str]] | None = None,
    action_label: str | None = None,
    action_url: str | None = None,
    next_steps: str | None = None,
    template_id: str = "transactional",
    tasks=None,
) -> EmailDelivery:
    values = {
        "app": cfg.app_name,
        "school_name": school_name or cfg.app_name,
        "title": title,
        "body": body,
        "details": details or [],
        "action_label": action_label,
        "action_url": action_url,
        "next_steps": next_steps,
    }
    message = {
        "to": [recipient_email],
        "subject": subject,
        "html": templates.get_template(f"{template_id}.html").render(values),
        "text": templates.get_template(f"{template_id}.txt").render(values),
    }
    delivery = EmailDelivery(
        school_id=school_id,
        user_id=user_id,
        event_type=event_type,
        template_id=template_id,
        target_type=target_type,
        target_id=target_id,
        recipient_email=recipient_email,
        subject=subject,
        provider=cfg.email_provider,
        status="QUEUED",
    )
    db.add(delivery)
    db.flush()
    _record_audit_by_ids(
        db,
        "email.pending",
        target_type,
        target_id,
        school_id,
        kind=event_type,
        delivery_id=str(delivery.id),
    )
    db.commit()
    if tasks is not None:
        tasks.add_task(
            deliver_after_response,
            db.get_bind(),
            delivery.id,
            target_type,
            target_id,
            school_id,
            event_type,
            message,
        )
        return delivery
    deliver_delivery(
        db, delivery.id, target_type, target_id, school_id, event_type, message
    )
    db.refresh(delivery)
    return delivery


def sync_resend_delivery_status(db: Session, delivery: EmailDelivery) -> EmailDelivery:
    if delivery.provider != "resend" or not delivery.provider_message_id:
        return delivery
    api_key = cfg.resend_api_key.get_secret_value()
    if not api_key:
        return delivery
    resend.api_key = api_key
    resend.default_http_client = resend.RequestsClient(timeout=8)
    try:
        info = resend.Emails.get(delivery.provider_message_id)
        last_event = (
            info.get("last_event")
            if isinstance(info, dict)
            else getattr(info, "last_event", None)
        )
        mapping = {
            "queued": "SUBMITTED",
            "sent": "SENT",
            "delivered": "DELIVERED",
            "bounced": "BOUNCED",
            "delivery_delayed": "DELAYED",
        }
        if last_event in mapping:
            delivery.status = mapping[last_event]
            if last_event == "delivered" and delivery.delivered_at is None:
                delivery.delivered_at = now()
            db.commit()
    except Exception as exc:
        logger.warning("Resend status sync failed for %s: %s", delivery.id, _sanitize_error(exc))
    return delivery
