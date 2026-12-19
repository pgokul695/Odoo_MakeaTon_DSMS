from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Callable
from uuid import UUID

from fastapi import APIRouter, Query
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.core.capabilities import enabled_school_extensions
from app.core.pagination import paginate_scalars
from app.core.permissions import Actor, membership, roles
from app.core.security import now, require
from app.db.models import (
    CashHandover,
    DocumentProcessingJob,
    Enquiry,
    Enrollment,
    FollowUp,
    InstructorAvailabilityException,
    InventoryPart,
    Invoice,
    LearnerDocument,
    LicenceJourney,
    Membership,
    Notification,
    ScheduleRecoveryCase,
    TrialRequest,
    Vehicle,
    VehicleIncident,
    WorkOrder,
)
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


@router.get("/notifications/paged")
def list_notifications_paged(
    db: DB,
    actor: Actor,
    school_id: UUID | None = Query(None),
    q: str = Query("", max_length=120),
    unread_only: bool = Query(False),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
):
    if school_id is not None:
        membership(school_id, actor, db)
    stmt = select(Notification).filter(Notification.user_id == actor.id)
    if school_id is not None:
        stmt = stmt.filter(
            or_(Notification.school_id == school_id, Notification.school_id.is_(None))
        )
    if unread_only:
        stmt = stmt.filter(Notification.read_at.is_(None))
    if q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.filter(or_(Notification.title.ilike(pat), Notification.body.ilike(pat)))
    rows, meta = paginate_scalars(
        db,
        stmt.order_by(Notification.created.desc(), Notification.id.desc()),
        page=page,
        page_size=page_size,
    )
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
        **meta,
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


def _crm_and_enrollment_action_items(
    db: Session, m: Membership
) -> list[ActionItem]:
    r = roles(db, m)
    items: list[ActionItem] = []
    if r & {"owner", "admin", "office"}:
        overdue = db.execute(
            select(FollowUp, Enquiry)
            .join(
                Enquiry,
                (Enquiry.school_id == FollowUp.school_id)
                & (Enquiry.id == FollowUp.enquiry_id),
            )
            .filter(
                FollowUp.school_id == m.school_id,
                FollowUp.completed.is_(False),
                FollowUp.due_at < now(),
            )
            .order_by(FollowUp.due_at.asc())
            .limit(10)
        ).all()
        for f, e in overdue:
            items.append(
                ActionItem(
                    id=f"followup:{f.id}",
                    module="crm",
                    entity_type="follow_ups",
                    entity_id=str(f.id),
                    priority="high",
                    status="overdue",
                    title=f"Overdue follow-up: {e.name}",
                    description=f"Enquiry {e.enquiry_code} via {f.contact_method}",
                    route=f"/enquiries?selected={e.id}",
                    due_at=f.due_at,
                    responsible_member_id=str(f.assigned_member_id),
                )
            )

        trials = db.execute(
            select(TrialRequest, Enquiry)
            .join(
                Enquiry,
                (Enquiry.school_id == TrialRequest.school_id)
                & (Enquiry.id == TrialRequest.enquiry_id),
            )
            .filter(
                TrialRequest.school_id == m.school_id,
                TrialRequest.status == "AWAITING_SCHEDULING",
            )
            .order_by(TrialRequest.created.asc())
            .limit(5)
        ).all()
        for tr, e in trials:
            items.append(
                ActionItem(
                    id=f"trial:{tr.id}",
                    module="crm",
                    entity_type="trial_requests",
                    entity_id=str(tr.id),
                    priority="medium",
                    status=tr.status.lower(),
                    title=f"Trial request pending: {e.name}",
                    description=f"{tr.lesson_type} ({e.enquiry_code})",
                    route=f"/enquiries?selected={e.id}",
                )
            )

        pending_enr = db.scalars(
            select(Enrollment)
            .filter_by(school_id=m.school_id, status="PENDING_APPROVAL")
            .order_by(Enrollment.updated.asc())
            .limit(5)
        ).all()
        for enr in pending_enr:
            items.append(
                ActionItem(
                    id=f"enrollment:{enr.id}",
                    module="enrollments",
                    entity_type="enrollments",
                    entity_id=str(enr.id),
                    priority="medium",
                    status="pending_approval",
                    title=f"Enrollment awaiting approval: {enr.enrollment_code}",
                    description=enr.course_snapshot.get("name", "Course enrollment"),
                    route=f"/enrollments?selected={enr.id}",
                )
            )

        pending_docs = db.scalars(
            select(LearnerDocument)
            .filter_by(school_id=m.school_id, review_status="PENDING")
            .order_by(LearnerDocument.created.asc())
            .limit(5)
        ).all()
        for doc in pending_docs:
            items.append(
                ActionItem(
                    id=f"document:{doc.id}",
                    module="documents",
                    entity_type="learner_documents",
                    entity_id=str(doc.id),
                    priority="medium",
                    status="pending_review",
                    title=f"Document review pending: {doc.category.replace('_', ' ')}",
                    description=doc.original_filename,
                    route="/documents",
                )
            )

        failed_jobs = db.execute(
            select(DocumentProcessingJob, LearnerDocument)
            .join(
                LearnerDocument,
                (LearnerDocument.school_id == DocumentProcessingJob.school_id)
                & (LearnerDocument.id == DocumentProcessingJob.document_id),
            )
            .filter(
                DocumentProcessingJob.school_id == m.school_id,
                DocumentProcessingJob.status == "FAILED",
            )
            .limit(5)
        ).all()
        for job, doc in failed_jobs:
            items.append(
                ActionItem(
                    id=f"docjob:{job.id}",
                    module="documents",
                    entity_type="document_processing_jobs",
                    entity_id=str(job.id),
                    priority="medium",
                    status="failed",
                    title=f"Extraction failed: {doc.original_filename}",
                    description=job.error_message or "Manual review required",
                    route="/documents",
                )
            )
    elif "student" in r:
        repl_docs = db.scalars(
            select(LearnerDocument)
            .filter_by(
                school_id=m.school_id,
                learner_id=m.id,
                review_status="REPLACEMENT_REQUESTED",
            )
            .limit(5)
        ).all()
        for doc in repl_docs:
            items.append(
                ActionItem(
                    id=f"document:{doc.id}",
                    module="documents",
                    entity_type="learner_documents",
                    entity_id=str(doc.id),
                    priority="high",
                    status="replacement_requested",
                    title=f"Replacement requested: {doc.category.replace('_', ' ')}",
                    description=doc.review_remarks or doc.original_filename,
                    route=f"/learners?selected={m.id}",
                )
            )
    return items


register_action_provider(_crm_and_enrollment_action_items)


def _fleet_availability_and_garage_action_items(
    db: Session, m: Membership
) -> list[ActionItem]:
    member_roles = roles(db, m)
    items: list[ActionItem] = []

    if member_roles & {"owner", "admin", "office", "garage_manager", "mechanic"}:
        incidents = db.scalars(
            select(VehicleIncident)
            .filter(
                VehicleIncident.school_id == m.school_id,
                VehicleIncident.status == "OPEN",
            )
            .order_by(VehicleIncident.created.desc())
            .limit(8)
        ).all()
        for inc in incidents:
            items.append(
                ActionItem(
                    id=f"incident:{inc.id}",
                    module="fleet",
                    entity_type="vehicle_incidents",
                    entity_id=str(inc.id),
                    priority="high" if not inc.vehicle_operational else "medium",
                    status="open",
                    title=f"Vehicle issue ({inc.severity})",
                    description=inc.description[:120],
                    route=f"/fleet?selected={inc.vehicle_id}",
                    responsible_member_id=str(inc.responsible_member_id)
                    if inc.responsible_member_id
                    else None,
                )
            )

    if member_roles & {"owner", "admin", "office"}:
        today = date.today()
        soon = today + timedelta(days=30)
        vehicles = db.scalars(
            select(Vehicle)
            .filter_by(school_id=m.school_id)
            .order_by(Vehicle.fleet_code)
            .limit(40)
        ).all()
        for v in vehicles:
            for label, dt in (
                ("Insurance", v.insurance_valid_upto),
                ("PUC", v.puc_valid_upto),
                ("Fitness", v.fitness_valid_upto),
            ):
                if dt is not None and dt <= soon:
                    expired = dt < today
                    items.append(
                        ActionItem(
                            id=f"vehicle_doc:{v.id}:{label.lower()}",
                            module="fleet",
                            entity_type="vehicles",
                            entity_id=str(v.id),
                            priority="high" if expired else "medium",
                            status="expired" if expired else "expiring_soon",
                            title=f"{v.fleet_code} {label} {'expired' if expired else 'expiring soon'}",
                            description=f"{v.registration_number} valid upto {dt.isoformat()}",
                            route=f"/fleet?selected={v.id}",
                        )
                    )
                    break

        pending_leave = db.scalars(
            select(InstructorAvailabilityException)
            .filter_by(school_id=m.school_id, approval_status="PENDING")
            .order_by(InstructorAvailabilityException.start_at)
            .limit(8)
        ).all()
        for ex in pending_leave:
            items.append(
                ActionItem(
                    id=f"leave:{ex.id}",
                    module="availability",
                    entity_type="instructor_availability_exceptions",
                    entity_id=str(ex.id),
                    priority="medium",
                    status="pending",
                    title="Instructor absence awaiting review",
                    description=f"{ex.kind.replace('_', ' ')} ({ex.start_at.date().isoformat()})",
                    route="/availability",
                    due_at=ex.start_at,
                )
            )

    if "garage" in enabled_school_extensions(db, m.school_id) and (
        member_roles & {"owner", "admin", "garage_manager", "mechanic"}
    ):
        awaiting = db.scalars(
            select(WorkOrder)
            .filter(
                WorkOrder.school_id == m.school_id,
                WorkOrder.status.in_(["REPAIR_COMPLETED", "AWAITING_INSPECTION"]),
            )
            .order_by(WorkOrder.updated.desc())
            .limit(8)
        ).all()
        for wo in awaiting:
            items.append(
                ActionItem(
                    id=f"work_order:{wo.id}",
                    module="garage",
                    entity_type="work_orders",
                    entity_id=str(wo.id),
                    priority="high",
                    status=wo.status.lower(),
                    title=f"{wo.work_order_code} awaiting post-repair inspection",
                    description=wo.reported_problem[:120],
                    route="/garage",
                    responsible_member_id=str(wo.assigned_mechanic_id)
                    if wo.assigned_mechanic_id
                    else None,
                )
            )
        low_parts = db.scalars(
            select(InventoryPart)
            .filter(
                InventoryPart.school_id == m.school_id,
                InventoryPart.quantity <= InventoryPart.min_quantity,
            )
            .limit(6)
        ).all()
        for p in low_parts:
            items.append(
                ActionItem(
                    id=f"part:{p.id}",
                    module="garage",
                    entity_type="inventory_parts",
                    entity_id=str(p.id),
                    priority="medium",
                    status="low_stock",
                    title=f"Low stock: {p.part_code} ({p.name})",
                    description=f"{p.quantity} {p.unit} remaining (min {p.min_quantity})",
                    route="/garage",
                )
            )

    return items


register_action_provider(_fleet_availability_and_garage_action_items)


def _scheduling_recovery_action_items(
    db: Session, m: Membership
) -> list[ActionItem]:
    if not (roles(db, m) & {"owner", "admin", "office"}):
        return []
    rows = db.scalars(
        select(ScheduleRecoveryCase)
        .filter(
            ScheduleRecoveryCase.school_id == m.school_id,
            ScheduleRecoveryCase.status.in_(["PENDING", "PROPOSAL_READY", "ESCALATED"]),
        )
        .order_by(ScheduleRecoveryCase.created.desc())
        .limit(10)
    ).all()
    return [
        ActionItem(
            id=f"recovery:{c.id}",
            module="scheduling",
            entity_type="schedule_recovery_cases",
            entity_id=str(c.id),
            priority="high" if c.status == "ESCALATED" else "medium",
            status=c.status.lower(),
            title=f"Schedule recovery ({c.trigger_type.replace('_', ' ')})",
            description=c.resolution_note or "Affected lesson needs recovery action",
            route="/schedule",
        )
        for c in rows
    ]


register_action_provider(_scheduling_recovery_action_items)


def _finance_action_items(db: Session, m: Membership) -> list[ActionItem]:
    if not (roles(db, m) & {"owner", "admin", "office"}):
        return []
    items: list[ActionItem] = []
    today = date.today()
    overdue = db.scalars(
        select(Invoice)
        .filter(
            Invoice.school_id == m.school_id,
            Invoice.document_status == "ISSUED",
            Invoice.due_date < today,
            Invoice.paid_paise < Invoice.total_paise,
        )
        .order_by(Invoice.due_date.asc())
        .limit(6)
    ).all()
    for inv in overdue:
        items.append(
            ActionItem(
                id=f"invoice:{inv.id}",
                module="finance",
                entity_type="invoices",
                entity_id=str(inv.id),
                priority="medium",
                status="overdue",
                title=f"Overdue invoice {inv.invoice_number}",
                description=f"Outstanding ₹{(inv.total_paise - inv.paid_paise) / 100:.0f}",
                route="/finance",
            )
        )
    discrepancies = db.scalars(
        select(CashHandover)
        .filter_by(school_id=m.school_id, status="DISCREPANCY")
        .limit(5)
    ).all()
    for ho in discrepancies:
        items.append(
            ActionItem(
                id=f"handover:{ho.id}",
                module="finance",
                entity_type="cash_handovers",
                entity_id=str(ho.id),
                priority="high",
                status="discrepancy",
                title="Cash handover discrepancy",
                description=f"Difference: ₹{(ho.difference_paise or 0) / 100:.0f}",
                route="/finance",
            )
        )
    return items


register_action_provider(_finance_action_items)


def _learning_and_licence_action_items(
    db: Session, m: Membership
) -> list[ActionItem]:
    if not (roles(db, m) & {"owner", "admin", "office"}):
        return []
    today = date.today()
    soon = today + timedelta(days=30)
    expiring = db.scalars(
        select(LicenceJourney)
        .filter(
            LicenceJourney.school_id == m.school_id,
            LicenceJourney.ll_expiry_date.is_not(None),
            LicenceJourney.ll_expiry_date <= soon,
        )
        .order_by(LicenceJourney.ll_expiry_date.asc())
        .limit(6)
    ).all()
    return [
        ActionItem(
            id=f"ll_expiry:{j.id}",
            module="licences",
            entity_type="licence_journeys",
            entity_id=str(j.id),
            priority="high" if j.ll_expiry_date and j.ll_expiry_date < today else "medium",
            status="expired" if j.ll_expiry_date and j.ll_expiry_date < today else "expiring_soon",
            title=f"Learner licence {'expired' if j.ll_expiry_date and j.ll_expiry_date < today else 'expiring soon'}",
            description=f"{j.ll_number or 'LL'} valid upto {j.ll_expiry_date.isoformat() if j.ll_expiry_date else ''}",
            route="/licences",
        )
        for j in expiring
    ]


register_action_provider(_learning_and_licence_action_items)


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
