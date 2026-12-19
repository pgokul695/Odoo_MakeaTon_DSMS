from dataclasses import dataclass, field
from typing import Any, Callable
from uuid import UUID

from fastapi import APIRouter, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.capabilities import enabled_school_extensions
from app.core.permissions import Actor, membership, roles
from app.db.models import (
    Course,
    Enquiry,
    Enrollment,
    Guardian,
    Instructor,
    InventoryPart,
    Invoice,
    Learner,
    LicenceJourney,
    Membership,
    ReferralCode,
    ScheduledLesson,
    School,
    TransportRecord,
    User,
    Vehicle,
    WorkOrder,
)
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


def _search_enquiries(
    db: Session, m: Membership, actor: User, q: str, limit: int
) -> list[SearchResultItem]:
    member_roles = roles(db, m)
    if not (member_roles & {"owner", "admin", "office", "instructor"}):
        return []
    pattern = f"%{q}%"
    stmt = select(Enquiry).filter(
        Enquiry.school_id == m.school_id,
        or_(
            Enquiry.name.ilike(pattern),
            Enquiry.phone.ilike(pattern),
            Enquiry.email.ilike(pattern),
            Enquiry.enquiry_code.ilike(pattern),
        ),
    )
    if not (member_roles & {"owner", "admin", "office"}):
        stmt = stmt.filter(
            or_(
                Enquiry.assigned_member_id == m.id,
                Enquiry.preferred_instructor_id == m.id,
            )
        )
    rows = db.scalars(stmt.order_by(Enquiry.updated.desc()).limit(limit)).all()
    return [
        SearchResultItem(
            entity_type="enquiry",
            entity_id=str(e.id),
            title=f"{e.name} ({e.enquiry_code})",
            subtitle=f"{e.status} · {e.phone or e.email or e.source}",
            route=f"/enquiries?selected={e.id}",
            metadata={"status": e.status},
        )
        for e in rows
    ]


def _search_courses(
    db: Session, m: Membership, actor: User, q: str, limit: int
) -> list[SearchResultItem]:
    pattern = f"%{q}%"
    rows = db.scalars(
        select(Course)
        .filter(
            Course.school_id == m.school_id,
            Course.active.is_(True),
            or_(Course.name.ilike(pattern), Course.code.ilike(pattern)),
        )
        .order_by(Course.name)
        .limit(limit)
    ).all()
    return [
        SearchResultItem(
            entity_type="course",
            entity_id=str(c.id),
            title=c.name,
            subtitle=f"₹{c.base_price_paise // 100} · {c.practical_lesson_count} lessons",
            route="/courses",
            metadata={"code": c.code},
        )
        for c in rows
    ]


def _search_enrollments(
    db: Session, m: Membership, actor: User, q: str, limit: int
) -> list[SearchResultItem]:
    member_roles = roles(db, m)
    privileged = bool(member_roles & {"owner", "admin", "office"})
    pattern = f"%{q}%"
    stmt = (
        select(Enrollment, Learner, Membership, User)
        .join(
            Learner,
            (Learner.school_id == Enrollment.school_id)
            & (Learner.member_id == Enrollment.learner_id),
        )
        .join(
            Membership,
            (Membership.school_id == Learner.school_id)
            & (Membership.id == Learner.member_id),
        )
        .join(User, User.id == Membership.user_id)
        .filter(
            Enrollment.school_id == m.school_id,
            or_(
                Enrollment.enrollment_code.ilike(pattern),
                User.name.ilike(pattern),
                Learner.display_name.ilike(pattern),
            ),
        )
    )
    if not privileged:
        conds = []
        if "student" in member_roles:
            conds.append(Enrollment.learner_id == m.id)
        if "instructor" in member_roles:
            conds.append(Learner.instructor_id == m.id)
        if "parent" in member_roles:
            linked_ids = select(Guardian.learner_id).filter_by(
                school_id=m.school_id, parent_id=m.id, active=True
            )
            conds.append(Enrollment.learner_id.in_(linked_ids))
        if not conds:
            return []
        stmt = stmt.filter(or_(*conds))
    rows = db.execute(stmt.order_by(Enrollment.updated.desc()).limit(limit)).all()
    return [
        SearchResultItem(
            entity_type="enrollment",
            entity_id=str(e.id),
            title=f"{e.enrollment_code} · {l_row.display_name or u_row.name}",
            subtitle=f"{e.course_snapshot.get('name', 'Course')} ({e.status})",
            route=f"/enrollments?selected={e.id}",
            metadata={"status": e.status},
        )
        for e, l_row, _, u_row in rows
    ]


def _search_referrals(
    db: Session, m: Membership, actor: User, q: str, limit: int
) -> list[SearchResultItem]:
    member_roles = roles(db, m)
    privileged = bool(member_roles & {"owner", "admin", "office"})
    pattern = f"%{q}%"
    stmt = select(ReferralCode).filter(
        ReferralCode.school_id == m.school_id,
        or_(ReferralCode.code.ilike(pattern), ReferralCode.label.ilike(pattern)),
    )
    if not privileged:
        stmt = stmt.filter(ReferralCode.owner_member_id == m.id)
    rows = db.scalars(stmt.order_by(ReferralCode.created.desc()).limit(limit)).all()
    return [
        SearchResultItem(
            entity_type="referral",
            entity_id=str(ref.id),
            title=f"{ref.code} · {ref.label}",
            subtitle=f"{ref.source_type} referral",
            route="/referrals",
            metadata={"active": ref.active},
        )
        for ref in rows
    ]


def _search_transport_records(
    db: Session, m: Membership, actor: User, q: str, limit: int
) -> list[SearchResultItem]:
    if not (roles(db, m) & {"owner", "admin", "office"}):
        return []
    pattern = f"%{q}%"
    rows = db.scalars(
        select(TransportRecord)
        .filter(
            TransportRecord.school_id == m.school_id,
            TransportRecord.external_key.ilike(pattern),
        )
        .order_by(TransportRecord.last_synced_at.desc())
        .limit(limit)
    ).all()
    return [
        SearchResultItem(
            entity_type="transport",
            entity_id=str(r.id),
            title=f"{r.external_key} ({r.record_type.replace('_', ' ')})",
            subtitle=f"{'Synthetic · ' if r.synthetic else ''}{r.review_status}",
            route="/transport",
            metadata={"record_type": r.record_type, "synthetic": r.synthetic},
        )
        for r in rows
    ]


def _search_vehicles(
    db: Session, m: Membership, actor: User, q: str, limit: int
) -> list[SearchResultItem]:
    if not (roles(db, m) & {"owner", "admin", "office", "instructor", "mechanic", "garage_manager"}):
        return []
    pattern = f"%{q}%"
    rows = db.scalars(
        select(Vehicle)
        .filter(
            Vehicle.school_id == m.school_id,
            or_(
                Vehicle.registration_number.ilike(pattern),
                Vehicle.fleet_code.ilike(pattern),
                Vehicle.manufacturer.ilike(pattern),
                Vehicle.model.ilike(pattern),
            ),
        )
        .order_by(Vehicle.fleet_code)
        .limit(limit)
    ).all()
    return [
        SearchResultItem(
            entity_type="vehicle",
            entity_id=str(v.id),
            title=f"{v.fleet_code} · {v.registration_number}",
            subtitle=f"{v.manufacturer} {v.model} ({v.operational_status.replace('_', ' ')})",
            route=f"/fleet?selected={v.id}",
            metadata={"vehicle_category": v.vehicle_category, "status": v.operational_status},
        )
        for v in rows
    ]


def _search_garage(
    db: Session, m: Membership, actor: User, q: str, limit: int
) -> list[SearchResultItem]:
    if "garage" not in enabled_school_extensions(db, m.school_id):
        return []
    if not (roles(db, m) & {"owner", "admin", "garage_manager", "mechanic"}):
        return []
    pattern = f"%{q}%"
    out: list[SearchResultItem] = []
    wos = db.scalars(
        select(WorkOrder)
        .filter(
            WorkOrder.school_id == m.school_id,
            or_(
                WorkOrder.work_order_code.ilike(pattern),
                WorkOrder.reported_problem.ilike(pattern),
            ),
        )
        .order_by(WorkOrder.created.desc())
        .limit(limit)
    ).all()
    for wo in wos:
        out.append(
            SearchResultItem(
                entity_type="work_order",
                entity_id=str(wo.id),
                title=wo.work_order_code,
                subtitle=f"{wo.status} · {wo.reported_problem[:60]}",
                route="/garage",
                metadata={"status": wo.status, "priority": wo.priority},
            )
        )
    parts = db.scalars(
        select(InventoryPart)
        .filter(
            InventoryPart.school_id == m.school_id,
            or_(
                InventoryPart.part_code.ilike(pattern),
                InventoryPart.name.ilike(pattern),
            ),
        )
        .order_by(InventoryPart.part_code)
        .limit(max(1, limit - len(out)))
    ).all()
    for p in parts:
        out.append(
            SearchResultItem(
                entity_type="inventory_part",
                entity_id=str(p.id),
                title=f"{p.part_code} · {p.name}",
                subtitle=f"Stock: {p.quantity} {p.unit}",
                route="/garage",
                metadata={"quantity": p.quantity},
            )
        )
    return out[:limit]


def _search_lessons(
    db: Session, m: Membership, actor: User, q: str, limit: int
) -> list[SearchResultItem]:
    r = roles(db, m)
    pattern = f"%{q}%"
    stmt = select(ScheduledLesson).filter(
        ScheduledLesson.school_id == m.school_id,
        or_(
            ScheduledLesson.lesson_code.ilike(pattern),
            ScheduledLesson.activity_type.ilike(pattern),
        ),
    )
    if r & {"owner", "admin", "office"}:
        pass
    elif "instructor" in r:
        stmt = stmt.filter(ScheduledLesson.instructor_id == m.id)
    elif "student" in r:
        stmt = stmt.filter(ScheduledLesson.learner_id == m.id)
    elif "parent" in r:
        linked = list(
            db.scalars(
                select(Guardian.learner_id).filter_by(
                    school_id=m.school_id, parent_id=m.id, active=True
                )
            ).all()
        )
        if not linked:
            return []
        stmt = stmt.filter(ScheduledLesson.learner_id.in_(linked))
    else:
        return []
    rows = db.scalars(stmt.order_by(ScheduledLesson.planned_start_at.desc()).limit(limit)).all()
    return [
        SearchResultItem(
            entity_type="lesson",
            entity_id=str(l.id),
            title=f"{l.lesson_code} · {l.activity_type.replace('_', ' ')}",
            subtitle=f"{l.status} · {l.planned_start_at.strftime('%Y-%m-%d %H:%M')}",
            route="/schedule",
            metadata={"status": l.status},
        )
        for l in rows
    ]


def _search_invoices(
    db: Session, m: Membership, actor: User, q: str, limit: int
) -> list[SearchResultItem]:
    r = roles(db, m)
    pattern = f"%{q}%"
    stmt = select(Invoice).filter(
        Invoice.school_id == m.school_id,
        Invoice.invoice_number.ilike(pattern),
    )
    if r & {"owner", "admin", "office", "instructor"}:
        pass
    elif "student" in r:
        stmt = stmt.filter(Invoice.learner_id == m.id)
    elif "parent" in r:
        linked = list(
            db.scalars(
                select(Guardian.learner_id).filter_by(
                    school_id=m.school_id, parent_id=m.id, active=True
                )
            ).all()
        )
        if not linked:
            return []
        stmt = stmt.filter(Invoice.learner_id.in_(linked))
    else:
        return []
    rows = db.scalars(stmt.order_by(Invoice.created.desc()).limit(limit)).all()
    return [
        SearchResultItem(
            entity_type="invoice",
            entity_id=str(inv.id),
            title=inv.invoice_number,
            subtitle=f"Total ₹{inv.total_paise / 100:.0f} · Paid ₹{inv.paid_paise / 100:.0f}",
            route="/finance",
            metadata={"billing_category": inv.billing_category},
        )
        for inv in rows
    ]


def _search_licences(
    db: Session, m: Membership, actor: User, q: str, limit: int
) -> list[SearchResultItem]:
    r = roles(db, m)
    pattern = f"%{q}%"
    stmt = select(LicenceJourney).filter(
        LicenceJourney.school_id == m.school_id,
        or_(
            LicenceJourney.ll_number.ilike(pattern),
            LicenceJourney.application_number.ilike(pattern),
            LicenceJourney.stage.ilike(pattern),
        ),
    )
    if r & {"owner", "admin", "office", "instructor"}:
        pass
    elif "student" in r:
        stmt = stmt.filter(LicenceJourney.learner_id == m.id)
    elif "parent" in r:
        linked = list(
            db.scalars(
                select(Guardian.learner_id).filter_by(
                    school_id=m.school_id, parent_id=m.id, active=True
                )
            ).all()
        )
        if not linked:
            return []
        stmt = stmt.filter(LicenceJourney.learner_id.in_(linked))
    else:
        return []
    rows = db.scalars(stmt.order_by(LicenceJourney.updated.desc()).limit(limit)).all()
    return [
        SearchResultItem(
            entity_type="licence_journey",
            entity_id=str(j.id),
            title=j.ll_number or j.application_number or j.stage.replace("_", " "),
            subtitle=f"{j.vehicle_category} · {j.stage.replace('_', ' ')}",
            route="/licences",
            metadata={"stage": j.stage},
        )
        for j in rows
    ]


for _builtin in (
    _search_learners,
    _search_lessons,
    _search_invoices,
    _search_licences,
    _search_enquiries,
    _search_enrollments,
    _search_vehicles,
    _search_garage,
    _search_members,
    _search_instructors,
    _search_courses,
    _search_referrals,
    _search_transport_records,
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
