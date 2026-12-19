from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.core.capabilities import effective_permissions, enabled_school_extensions
from app.core.pagination import paginate_scalars, resolve_sort
from app.core.permissions import Actor, Member, member
from app.core.security import audit, lock, require
from app.db.models import (
    InventoryMovement,
    InventoryPart,
    Membership,
    ResourceAvailabilityRestriction,
    ResourceDomainEvent,
    Role,
    User,
    Vehicle,
    VehicleInspection,
    WorkOrder,
)
from app.db.session import DB
from app.modules.notifications import notify

router = APIRouter(prefix="/schools/{school_id}/garage")

WORK_ORDER_TRANSITIONS: dict[str, set[str]] = {
    "OPEN": {"ASSIGNED", "IN_PROGRESS", "WAITING_FOR_PARTS", "CANCELLED"},
    "ASSIGNED": {"IN_PROGRESS", "WAITING_FOR_PARTS", "REPAIR_COMPLETED", "CANCELLED"},
    "IN_PROGRESS": {"WAITING_FOR_PARTS", "REPAIR_COMPLETED", "AWAITING_INSPECTION", "CANCELLED"},
    "WAITING_FOR_PARTS": {"IN_PROGRESS", "REPAIR_COMPLETED", "CANCELLED"},
    "REPAIR_COMPLETED": {"AWAITING_INSPECTION", "CLOSED"},
    "AWAITING_INSPECTION": {"IN_PROGRESS", "CLOSED"},
    "CLOSED": set(),
    "CANCELLED": set(),
}


def _require_garage(db: DB, m: Member, perm: str) -> None:
    require(
        "garage" in enabled_school_extensions(db, m.school_id),
        403,
        "Garage Management extension is not enabled for this school",
    )
    require(perm in effective_permissions(db, m), 403, "Insufficient garage permissions")


def _serialize_wo(wo: WorkOrder, vehicle: Vehicle | None = None, mech_name: str | None = None) -> dict:
    return {
        "id": str(wo.id),
        "work_order_code": wo.work_order_code,
        "vehicle_id": str(wo.vehicle_id),
        "vehicle_fleet_code": vehicle.fleet_code if vehicle else None,
        "vehicle_registration": vehicle.registration_number if vehicle else None,
        "incident_id": str(wo.incident_id) if wo.incident_id else None,
        "assigned_mechanic_id": str(wo.assigned_mechanic_id) if wo.assigned_mechanic_id else None,
        "assigned_mechanic_name": mech_name,
        "priority": wo.priority,
        "status": wo.status,
        "reported_problem": wo.reported_problem,
        "diagnosis": wo.diagnosis,
        "planned_work": wo.planned_work,
        "completed_work": wo.completed_work,
        "estimated_cost_paise": wo.estimated_cost_paise,
        "actual_cost_paise": wo.actual_cost_paise,
        "requires_inspection": wo.requires_inspection,
        "started_at": wo.started_at,
        "completed_at": wo.completed_at,
        "created": wo.created,
        "updated": wo.updated,
    }


class WorkOrderCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vehicle_id: UUID
    incident_id: UUID | None = None
    assigned_mechanic_id: UUID | None = None
    priority: Literal["low", "medium", "high", "urgent"] = "medium"
    reported_problem: str = Field(..., min_length=3, max_length=2000)
    diagnosis: str | None = Field(None, max_length=2000)
    planned_work: str | None = Field(None, max_length=2000)
    estimated_cost_paise: int = Field(0, ge=0)
    requires_inspection: bool = True
    take_vehicle_offline: bool = True


class WorkOrderUpdateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    assigned_mechanic_id: UUID | None = None
    priority: Literal["low", "medium", "high", "urgent"] | None = None
    status: Literal[
        "OPEN",
        "ASSIGNED",
        "IN_PROGRESS",
        "WAITING_FOR_PARTS",
        "REPAIR_COMPLETED",
        "AWAITING_INSPECTION",
        "CLOSED",
        "CANCELLED",
    ] | None = None
    diagnosis: str | None = Field(None, max_length=2000)
    planned_work: str | None = Field(None, max_length=2000)
    completed_work: str | None = Field(None, max_length=2000)
    estimated_cost_paise: int | None = Field(None, ge=0)
    actual_cost_paise: int | None = Field(None, ge=0)
    release_vehicle: bool = False


class PartCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    part_code: str = Field(..., min_length=1, max_length=40)
    name: str = Field(..., min_length=1, max_length=160)
    vehicle_category: str | None = Field(None, max_length=32)
    quantity: int = Field(0, ge=0)
    unit: str = Field("pcs", max_length=24)
    min_quantity: int = Field(2, ge=0)
    unit_cost_paise: int = Field(0, ge=0)


class PartMovementInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    movement_type: Literal["IN", "OUT", "ADJUSTMENT"]
    quantity_delta: int
    work_order_id: UUID | None = None
    note: str | None = Field(None, max_length=500)


@router.get("/overview")
def garage_overview(db: DB, m: Member):
    _require_garage(db, m, "garage.read")
    wos = db.scalars(select(WorkOrder).filter_by(school_id=m.school_id)).all()
    parts = db.scalars(select(InventoryPart).filter_by(school_id=m.school_id)).all()
    mech_rows = db.execute(
        select(Membership, User, Role.role)
        .join(User, User.id == Membership.user_id)
        .join(
            Role,
            (Role.school_id == Membership.school_id)
            & (Role.member_id == Membership.id),
        )
        .filter(
            Membership.school_id == m.school_id,
            Membership.active.is_(True),
            Role.role.in_(["mechanic", "garage_manager"]),
        )
        .order_by(User.name)
    ).all()
    mechanics = []
    seen_mids: set[UUID] = set()
    for mem, u, role in mech_rows:
        if mem.id in seen_mids:
            continue
        seen_mids.add(mem.id)
        mechanics.append({"member_id": str(mem.id), "name": u.name, "role": role})

    return {
        "open_work_orders": sum(1 for w in wos if w.status in {"OPEN", "ASSIGNED"}),
        "in_progress": sum(1 for w in wos if w.status in {"IN_PROGRESS", "WAITING_FOR_PARTS"}),
        "awaiting_inspection": sum(
            1 for w in wos if w.status in {"REPAIR_COMPLETED", "AWAITING_INSPECTION"}
        ),
        "closed_work_orders": sum(1 for w in wos if w.status == "CLOSED"),
        "low_stock_parts": sum(1 for p in parts if p.quantity <= p.min_quantity),
        "mechanics": mechanics,
    }


@router.get("/work-orders/paged")
def list_work_orders_paged(
    db: DB,
    m: Member,
    q: str = Query("", max_length=120),
    status: str = Query("all"),
    priority: str = Query("all"),
    sort_by: Literal["created", "priority", "status"] = Query("created"),
    sort_dir: Literal["asc", "desc"] = Query("desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
):
    _require_garage(db, m, "garage.read")
    stmt = select(WorkOrder).filter_by(school_id=m.school_id)
    if status != "all":
        stmt = stmt.filter(WorkOrder.status == status)
    if priority != "all":
        stmt = stmt.filter(WorkOrder.priority == priority)
    if q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.filter((WorkOrder.work_order_number.ilike(pat)) | (WorkOrder.title.ilike(pat)))
    p_col, s_col = resolve_sort(
        sort_by,
        sort_dir,
        {"created": WorkOrder.created, "priority": WorkOrder.priority, "status": WorkOrder.status},
        "created",
        WorkOrder.id,
    )
    rows, meta = paginate_scalars(db, stmt.order_by(p_col, s_col), page=page, page_size=page_size)
    v_ids = list({w.vehicle_id for w in rows})
    v_map = (
        {
            v.id: v
            for v in db.scalars(
                select(Vehicle).filter(Vehicle.school_id == m.school_id, Vehicle.id.in_(v_ids))
            ).all()
        }
        if v_ids
        else {}
    )
    mech_ids = list({w.assigned_mechanic_id for w in rows if w.assigned_mechanic_id})
    mech_map = (
        {
            mem.id: u.name
            for mem, u in db.execute(
                select(Membership, User)
                .join(User, User.id == Membership.user_id)
                .filter(Membership.school_id == m.school_id, Membership.id.in_(mech_ids))
            ).all()
        }
        if mech_ids
        else {}
    )
    return {
        "items": [_serialize_wo(w, v_map.get(w.vehicle_id), mech_map.get(w.assigned_mechanic_id)) for w in rows],
        **meta,
    }


@router.get("/parts/paged")
def list_parts_paged(
    db: DB,
    m: Member,
    q: str = Query("", max_length=120),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
):
    _require_garage(db, m, "garage.inventory.read")
    stmt = select(InventoryPart).filter_by(school_id=m.school_id)
    if q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.filter((InventoryPart.name.ilike(pat)) | (InventoryPart.sku.ilike(pat)))
    rows, meta = paginate_scalars(db, stmt.order_by(InventoryPart.name.asc(), InventoryPart.id.asc()), page=page, page_size=page_size)
    return {
        "items": [
            {
                "id": str(p.id),
                "sku": p.sku,
                "name": p.name,
                "quantity_on_hand": p.quantity_on_hand,
                "reorder_threshold": p.reorder_threshold,
                "unit_cost_paise": p.unit_cost_paise,
            }
            for p in rows
        ],
        **meta,
    }


@router.get("/work-orders")
def list_work_orders(
    db: DB,
    m: Member,
    status: str = Query("", max_length=32),
    priority: str = Query("", max_length=16),
    vehicle_id: UUID | None = None,
):
    _require_garage(db, m, "garage.read")
    stmt = select(WorkOrder).filter_by(school_id=m.school_id)
    if status:
        stmt = stmt.filter(WorkOrder.status == status)
    if priority:
        stmt = stmt.filter(WorkOrder.priority == priority)
    if vehicle_id:
        stmt = stmt.filter(WorkOrder.vehicle_id == vehicle_id)
    rows = db.scalars(stmt.order_by(WorkOrder.created.desc())).all()

    v_ids = list({w.vehicle_id for w in rows})
    v_map = (
        {
            v.id: v
            for v in db.scalars(
                select(Vehicle).filter(Vehicle.school_id == m.school_id, Vehicle.id.in_(v_ids))
            ).all()
        }
        if v_ids
        else {}
    )
    mech_ids = list({w.assigned_mechanic_id for w in rows if w.assigned_mechanic_id})
    mech_map = (
        {
            mem.id: u.name
            for mem, u in db.execute(
                select(Membership, User)
                .join(User, User.id == Membership.user_id)
                .filter(Membership.school_id == m.school_id, Membership.id.in_(mech_ids))
            ).all()
        }
        if mech_ids
        else {}
    )
    return [_serialize_wo(w, v_map.get(w.vehicle_id), mech_map.get(w.assigned_mechanic_id)) for w in rows]


@router.post("/work-orders", status_code=201)
def create_work_order(data: WorkOrderCreateInput, db: DB, m: Member, actor: Actor):
    _require_garage(db, m, "garage.work_orders.create")
    v = db.scalar(select(Vehicle).filter_by(school_id=m.school_id, id=data.vehicle_id))
    require(v is not None, 404, "Vehicle not found")

    if data.assigned_mechanic_id:
        mech = member(db, m.school_id, data.assigned_mechanic_id)
        require(mech.active, 400, "Assigned mechanic is inactive")

    lock(db, f"wo:{m.school_id}")
    count = db.scalar(
        select(func.count(WorkOrder.id)).filter_by(school_id=m.school_id)
    ) or 0
    code = f"WO-{count + 1:04d}"

    wo = WorkOrder(
        school_id=m.school_id,
        work_order_code=code,
        vehicle_id=v.id,
        incident_id=data.incident_id,
        assigned_mechanic_id=data.assigned_mechanic_id,
        priority=data.priority,
        status="ASSIGNED" if data.assigned_mechanic_id else "OPEN",
        reported_problem=data.reported_problem.strip(),
        diagnosis=data.diagnosis,
        planned_work=data.planned_work,
        estimated_cost_paise=data.estimated_cost_paise,
        requires_inspection=data.requires_inspection,
    )
    db.add(wo)
    db.flush()

    if data.take_vehicle_offline:
        v.operational_status = "under_maintenance"
        existing_restr = db.scalar(
            select(ResourceAvailabilityRestriction.id).filter_by(
                school_id=m.school_id,
                vehicle_id=v.id,
                reason_code="work_order",
                active=True,
            )
        )
        if not existing_restr:
            db.add(
                ResourceAvailabilityRestriction(
                    school_id=m.school_id,
                    resource_type="vehicle",
                    vehicle_id=v.id,
                    reason_code="work_order",
                    reason=f"{code}: {data.reported_problem.strip()[:200]}",
                    created_by_member_id=m.id,
                )
            )

    db.add(
        ResourceDomainEvent(
            school_id=m.school_id,
            event_type="WorkOrderCreated",
            resource_type="work_order",
            resource_id=wo.id,
            payload={"vehicle_id": str(v.id), "code": code},
        )
    )
    audit(db, "garage.work_order_created", wo, actor, m.school_id, code=code)
    if data.assigned_mechanic_id:
        mech_m = member(db, m.school_id, data.assigned_mechanic_id)
        notify(
            db,
            mech_m.user_id,
            "garage.work_order_assigned",
            f"Work order assigned: {code}",
            f"{v.fleet_code} ({v.registration_number}): {data.reported_problem.strip()[:120]}",
            school_id=m.school_id,
            route="/garage",
            entity_type="work_orders",
            entity_id=wo.id,
        )
    return _serialize_wo(wo, v)


@router.patch("/work-orders/{wo_id}")
def update_work_order(
    wo_id: UUID,
    data: WorkOrderUpdateInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_garage(db, m, "garage.work_orders.update")
    perms = set(effective_permissions(db, m))

    wo = db.scalar(select(WorkOrder).filter_by(school_id=m.school_id, id=wo_id))
    require(wo is not None, 404, "Work order not found")
    v = db.scalar(select(Vehicle).filter_by(school_id=m.school_id, id=wo.vehicle_id))

    if "assigned_mechanic_id" in data.model_fields_set and data.assigned_mechanic_id != wo.assigned_mechanic_id:
        require("garage.work_orders.assign" in perms, 403, "Not authorized to assign work orders")
        if data.assigned_mechanic_id:
            mech = member(db, m.school_id, data.assigned_mechanic_id)
            require(mech.active, 400, "Mechanic is inactive")
        wo.assigned_mechanic_id = data.assigned_mechanic_id
        if wo.status == "OPEN" and data.assigned_mechanic_id and not data.status:
            wo.status = "ASSIGNED"

    if data.status and data.status != wo.status:
        require(
            data.status in WORK_ORDER_TRANSITIONS.get(wo.status, set()),
            409,
            f"Invalid work order transition from {wo.status} to {data.status}",
        )
        now = datetime.now(timezone.utc)
        if data.status in {"IN_PROGRESS", "WAITING_FOR_PARTS"}:
            if not wo.started_at:
                wo.started_at = now
            if v:
                v.operational_status = "under_maintenance"
        elif data.status in {"REPAIR_COMPLETED", "AWAITING_INSPECTION"}:
            require(
                "garage.work_orders.complete" in perms,
                403,
                "Not authorized to mark repairs completed",
            )
            if not wo.completed_at:
                wo.completed_at = now
            if v and wo.requires_inspection:
                # Repair completion does not automatically mark vehicle ready for lessons.
                v.operational_status = "inspection_required"
        elif data.status == "CLOSED":
            require(
                "garage.inspections.manage" in perms or "fleet.restrictions.resolve" in perms,
                403,
                "Only garage manager or fleet authority can close and certify work orders",
            )
            if wo.requires_inspection:
                passed_insp = db.scalar(
                    select(VehicleInspection.id).filter(
                        VehicleInspection.school_id == m.school_id,
                        VehicleInspection.vehicle_id == wo.vehicle_id,
                        VehicleInspection.overall_outcome == "pass",
                        VehicleInspection.serious_defect.is_(False),
                        VehicleInspection.created >= wo.created,
                    )
                )
                require(
                    passed_insp is not None,
                    409,
                    "Post-repair passing inspection is required before closing this work order",
                )
            if data.release_vehicle and v:
                restrs = db.scalars(
                    select(ResourceAvailabilityRestriction).filter_by(
                        school_id=m.school_id, vehicle_id=v.id, active=True
                    )
                ).all()
                for r in restrs:
                    r.active = False
                    r.resolved_by_member_id = m.id
                    r.resolved_at = now
                v.operational_status = "available"
        wo.status = data.status

    for field in ("priority", "diagnosis", "planned_work", "completed_work", "estimated_cost_paise", "actual_cost_paise"):
        if field in data.model_fields_set:
            setattr(wo, field, getattr(data, field))

    audit(db, "garage.work_order_updated", wo, actor, m.school_id, status=wo.status)
    return _serialize_wo(wo, v)


@router.get("/parts")
def list_parts(db: DB, m: Member):
    _require_garage(db, m, "garage.inventory.read")
    rows = db.scalars(
        select(InventoryPart)
        .filter_by(school_id=m.school_id)
        .order_by(InventoryPart.part_code)
    ).all()
    return [
        {
            "id": str(p.id),
            "part_code": p.part_code,
            "name": p.name,
            "vehicle_category": p.vehicle_category,
            "quantity": p.quantity,
            "unit": p.unit,
            "min_quantity": p.min_quantity,
            "unit_cost_paise": p.unit_cost_paise,
            "low_stock": p.quantity <= p.min_quantity,
        }
        for p in rows
    ]


@router.post("/parts", status_code=201)
def create_part(data: PartCreateInput, db: DB, m: Member, actor: Actor):
    _require_garage(db, m, "garage.inventory.manage")
    code = data.part_code.strip().upper()
    dup = db.scalar(
        select(InventoryPart.id).filter_by(school_id=m.school_id, part_code=code)
    )
    require(dup is None, 409, "Part code already exists")
    p = InventoryPart(
        school_id=m.school_id,
        part_code=code,
        name=data.name.strip(),
        vehicle_category=data.vehicle_category,
        quantity=data.quantity,
        unit=data.unit,
        min_quantity=data.min_quantity,
        unit_cost_paise=data.unit_cost_paise,
    )
    db.add(p)
    db.flush()
    if data.quantity > 0:
        db.add(
            InventoryMovement(
                school_id=m.school_id,
                part_id=p.id,
                movement_type="IN",
                quantity_delta=data.quantity,
                actor_member_id=m.id,
                note="Initial stock",
            )
        )
    audit(db, "garage.part_created", p, actor, m.school_id, part_code=code)
    return {"id": str(p.id), "part_code": p.part_code, "quantity": p.quantity}


@router.post("/parts/{part_id}/movements", status_code=201)
def record_part_movement(
    part_id: UUID,
    data: PartMovementInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_garage(db, m, "garage.inventory.manage")
    p = db.scalar(
        select(InventoryPart)
        .filter_by(school_id=m.school_id, id=part_id)
        .with_for_update()
    )
    require(p is not None, 404, "Part not found")

    delta = data.quantity_delta
    if data.movement_type == "OUT" and delta > 0:
        delta = -delta
    elif data.movement_type == "IN" and delta < 0:
        delta = abs(delta)

    require(p.quantity + delta >= 0, 409, "Insufficient spare parts stock")
    p.quantity += delta
    mv = InventoryMovement(
        school_id=m.school_id,
        part_id=p.id,
        work_order_id=data.work_order_id,
        movement_type=data.movement_type,
        quantity_delta=delta,
        actor_member_id=m.id,
        note=data.note,
    )
    db.add(mv)
    db.flush()
    audit(
        db,
        "garage.part_movement",
        mv,
        actor,
        m.school_id,
        part_code=p.part_code,
        quantity_delta=delta,
        new_quantity=p.quantity,
    )
    return {"id": str(mv.id), "quantity": p.quantity}
