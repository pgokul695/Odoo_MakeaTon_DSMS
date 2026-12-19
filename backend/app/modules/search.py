from dataclasses import dataclass, field
from typing import Any, Callable
from uuid import UUID

from fastapi import APIRouter, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.permissions import Actor, membership, roles
from app.db.models import Guardian, Instructor, Learner, Membership, School, User
from app.db.session import DB

router = APIRouter()


@dataclass(frozen=True)
class SearchResultItem:
    entity_type: str
    entity_id: str
    title: str
    subtitle: str | None
    route: str
    metadata: dict[str, Any] = field(default_factory=dict)


SearchProvider = Callable[
    [Session, Membership, User, str, int], list[SearchResultItem]
]
_providers: list[SearchProvider] = []


def register_search_provider(provider: SearchProvider) -> None:
    """Register a controlled search provider for an entity domain."""
    if provider not in _providers:
        _providers.append(provider)


def _search_schools(
    db: Session, m: Membership, actor: User, q: str, limit: int
) -> list[SearchResultItem]:
    pattern = f"%{q}%"
    rows = db.scalars(
        select(School)
        .join(Membership)
        .filter(
            Membership.user_id == actor.id,
            Membership.active.is_(True),
            or_(School.name.ilike(pattern), School.slug.ilike(pattern)),
        )
        .order_by(School.name)
        .limit(limit)
    ).all()
    return [
        SearchResultItem(
            entity_type="school",
            entity_id=str(s.id),
            title=s.name,
            subtitle="Active school" if s.id == m.school_id else "Switch school",
            route="/dashboard",
            metadata={"school_id": str(s.id), "timezone": s.timezone},
        )
        for s in rows
    ]


def _search_members(
    db: Session, m: Membership, actor: User, q: str, limit: int
) -> list[SearchResultItem]:
    if not (roles(db, m) & {"owner", "admin", "office"}):
        return []
    pattern = f"%{q}%"
    rows = db.execute(
        select(Membership, User)
        .join(User)
        .filter(
            Membership.school_id == m.school_id,
            or_(User.name.ilike(pattern), User.email.ilike(pattern)),
        )
        .order_by(User.name)
        .limit(limit)
    ).all()
    return [
        SearchResultItem(
            entity_type="member",
            entity_id=str(member_row.id),
            title=user_row.name,
            subtitle=user_row.email,
            route="/users",
            metadata={
                "active": member_row.active,
                "roles": sorted(roles(db, member_row)),
            },
        )
        for member_row, user_row in rows
    ]


def _search_learners(
    db: Session, m: Membership, actor: User, q: str, limit: int
) -> list[SearchResultItem]:
    pattern = f"%{q}%"
    member_roles = roles(db, m)
    privileged = bool(member_roles & {"owner", "admin", "office"})

    stmt = (
        select(Learner, Membership, User)
        .join(
            Membership,
            (Membership.school_id == Learner.school_id)
            & (Membership.id == Learner.member_id),
        )
        .join(User, User.id == Membership.user_id)
        .filter(
            Learner.school_id == m.school_id,
            Membership.active.is_(True),
            or_(Learner.display_name.ilike(pattern), User.name.ilike(pattern)),
        )
    )

    if not privileged:
        conditions = []
        if "student" in member_roles:
            conditions.append(Learner.member_id == m.id)
        if "instructor" in member_roles:
            conditions.append(Learner.instructor_id == m.id)
        if "parent" in member_roles:
            linked_ids = select(Guardian.learner_id).filter_by(
                school_id=m.school_id, parent_id=m.id, active=True
            )
            conditions.append(Learner.member_id.in_(linked_ids))
        if not conditions:
            return []
        stmt = stmt.filter(or_(*conditions))

    rows = db.execute(stmt.order_by(User.name).limit(limit)).all()
    return [
        SearchResultItem(
            entity_type="learner",
            entity_id=str(learner_row.member_id),
            title=learner_row.display_name or user_row.name,
            subtitle="Learner profile",
            route=f"/learners?selected={learner_row.member_id}",
            metadata={"member_id": str(learner_row.member_id)},
        )
        for learner_row, _, user_row in rows
    ]


def _search_instructors(
    db: Session, m: Membership, actor: User, q: str, limit: int
) -> list[SearchResultItem]:
    if not (roles(db, m) & {"owner", "admin", "office", "instructor"}):
        return []
    pattern = f"%{q}%"
    rows = db.execute(
        select(Instructor, Membership, User)
        .join(
            Membership,
            (Membership.school_id == Instructor.school_id)
            & (Membership.id == Instructor.member_id),
        )
        .join(User, User.id == Membership.user_id)
        .filter(
            Instructor.school_id == m.school_id,
            Membership.active.is_(True),
            or_(Instructor.display_name.ilike(pattern), User.name.ilike(pattern)),
        )
        .order_by(User.name)
        .limit(limit)
    ).all()
    return [
        SearchResultItem(
            entity_type="instructor",
            entity_id=str(inst.member_id),
            title=inst.display_name or user_row.name,
            subtitle="Instructor",
            route="/users",
            metadata={"member_id": str(inst.member_id)},
        )
        for inst, _, user_row in rows
    ]


for _builtin in (
    _search_learners,
    _search_members,
    _search_instructors,
    _search_schools,
):
    register_search_provider(_builtin)


@router.get("/search")
def global_search(
    db: DB,
    actor: Actor,
    school_id: UUID = Query(...),
    q: str = Query(..., min_length=1, max_length=100),
    limit: int = Query(15, ge=1, le=50),
):
    m = membership(school_id, actor, db)
    query_text = q.strip()
    if not query_text:
        return {"results": []}

    results: list[SearchResultItem] = []
    per_provider_limit = min(limit, 10)
    for provider in _providers:
        results.extend(provider(db, m, actor, query_text, per_provider_limit))
        if len(results) >= limit:
            break

    return {
        "results": [
            {
                "entity_type": item.entity_type,
                "entity_id": item.entity_id,
                "title": item.title,
                "subtitle": item.subtitle,
                "route": item.route,
                "metadata": item.metadata,
            }
            for item in results[:limit]
        ]
    }
