from dataclasses import dataclass
from datetime import datetime
from typing import Callable
from uuid import UUID

from fastapi import APIRouter, Query
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.core.permissions import Actor, membership
from app.core.security import now, require
from app.db.models import Membership, Notification
from app.db.session import DB

router = APIRouter()


@dataclass(frozen=True)
class ActionItem:
    """Normalized unresolved operational action item."""

    id: str
    module: str
    entity_type: str
    entity_id: str
    priority: str
    status: str
    title: str
    description: str
    route: str
    due_at: datetime | None = None
    responsible_member_id: str | None = None


ActionItemProvider = Callable[[Session, Membership], list[ActionItem]]
_action_providers: list[ActionItemProvider] = []


def register_action_provider(provider: ActionItemProvider) -> None:
    """Register a module provider for unresolved operational action items."""
    if provider not in _action_providers:
        _action_providers.append(provider)


def notify(
    db: Session,
    user_id: UUID,
    kind: str,
    title: str,
    body: str,
    *,
    school_id: UUID | None = None,
    route: str | None = None,
    entity_type: str | None = None,
    entity_id: UUID | None = None,
) -> Notification:
    """Persist a real database-backed notification in the current transaction."""
    item = Notification(
        user_id=user_id,
        school_id=school_id,
        kind=kind,
        title=title,
        body=body,
        route=route,
        entity_type=entity_type,
        entity_id=entity_id,
    )
    db.add(item)
    return item


def unread_notification_count(
    db: Session, user_id: UUID, school_id: UUID | None = None
) -> int:
    stmt = select(func.count(Notification.id)).filter(
        Notification.user_id == user_id, Notification.read_at.is_(None)
    )
    if school_id is not None:
        stmt = stmt.filter(
            or_(Notification.school_id == school_id, Notification.school_id.is_(None))
        )
    return int(db.scalar(stmt) or 0)


@router.get("/notifications")
def list_notifications(
    db: DB,
    actor: Actor,
    school_id: UUID | None = Query(None),
    limit: int = Query(30, ge=1, le=100),
):
    if school_id is not None:
        membership(school_id, actor, db)
    stmt = select(Notification).filter(Notification.user_id == actor.id)
    if school_id is not None:
        stmt = stmt.filter(
            or_(Notification.school_id == school_id, Notification.school_id.is_(None))
        )
    rows = db.scalars(stmt.order_by(Notification.created.desc()).limit(limit)).all()
    return {
        "unread_count": unread_notification_count(db, actor.id, school_id),
        "items": [
            {
                "id": str(n.id),
                "school_id": str(n.school_id) if n.school_id else None,
                "kind": n.kind,
                "title": n.title,
                "body": n.body,
                "route": n.route,
                "entity_type": n.entity_type,
                "entity_id": str(n.entity_id) if n.entity_id else None,
                "read_at": n.read_at,
                "created": n.created,
            }
            for n in rows
        ],
    }


@router.post("/notifications/{notification_id}/read")
def mark_read(notification_id: UUID, db: DB, actor: Actor):
    n = db.scalar(
        select(Notification).filter_by(id=notification_id, user_id=actor.id)
    )
    require(n, 404, "Notification unavailable")
    if n.read_at is None:
        n.read_at = now()
    return {"ok": True, "read_at": n.read_at}


@router.post("/notifications/read-all")
def mark_all_read(
    db: DB,
    actor: Actor,
    school_id: UUID | None = Query(None),
):
    if school_id is not None:
        membership(school_id, actor, db)
    stmt = update(Notification).where(
        Notification.user_id == actor.id, Notification.read_at.is_(None)
    )
    if school_id is not None:
        stmt = stmt.where(
            or_(Notification.school_id == school_id, Notification.school_id.is_(None))
        )
    db.execute(stmt.values(read_at=now()))
    return {"ok": True}


@router.get("/action-items")
def list_action_items(
    db: DB,
    actor: Actor,
    school_id: UUID = Query(...),
):
    m = membership(school_id, actor, db)
    items: list[ActionItem] = []
    for provider in _action_providers:
        items.extend(provider(db, m))
    return {
        "items": [
            {
                "id": item.id,
                "module": item.module,
                "entity_type": item.entity_type,
                "entity_id": item.entity_id,
                "priority": item.priority,
                "status": item.status,
                "title": item.title,
                "description": item.description,
                "route": item.route,
                "due_at": item.due_at,
                "responsible_member_id": item.responsible_member_id,
            }
            for item in items
        ]
    }
