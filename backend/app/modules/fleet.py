from datetime import date, datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import asc, desc, func, or_, select

from app.core.capabilities import effective_permissions, enabled_school_extensions
from app.core.permissions import Actor, Member, member
from app.core.security import audit, require
from app.db.models import (
    ChallanRecord,
    MaintenanceRecord,
    Membership,
    ResourceAvailabilityRestriction,
    ResourceDomainEvent,
    Role,
    User,
    Vehicle,
    VehicleCustodianAssignment,
    VehicleExpense,
    VehicleIncident,
    VehicleInspection,
)
from app.db.session import DB
from app.integrations.morth import TransportIntegrationError, get_transport_provider
from app.modules.notifications import notify

router = APIRouter(prefix="/schools/{school_id}")

VEHICLE_STATUSES = {
    "available",
    "temporarily_unavailable",
    "inspection_required",
    "under_maintenance",
    "compliance_restricted",
    "retired",
}


def _require_perm(db: DB, m: Member, perm: str) -> None:
    require(perm in effective_permissions(db, m), 403, "Insufficient permissions")


def _emit_event(
    db: DB,
    school_id: UUID,
    event_type: str,
    resource_type: str,
    resource_id: UUID,
    payload: dict | None = None,
) -> None:
    db.add(
        ResourceDomainEvent(
            school_id=school_id,
            event_type=event_type,
            resource_type=resource_type,
            resource_id=resource_id,
            payload=payload or {},
        )
    )


def _compliance_status(v: Vehicle, today: date | None = None) -> str:
    today = today or date.today()
    dates = [
        v.registration_valid_upto,
        v.insurance_valid_upto,
        v.puc_valid_upto,
        v.fitness_valid_upto,
    ]
    core_dates = [v.registration_valid_upto, v.insurance_valid_upto, v.puc_valid_upto]
    if any(d is not None and d < today for d in dates):
        return "expired"
    if any(d is not None and (d - today).days <= 30 for d in dates):
        return "expiring_soon"
    if any(d is None for d in core_dates):
        return "incomplete"
    return "compliant"


def _parse_iso_date(val: str | None) -> date | None:
    if not val:
        return None
    try:
        return date.fromisoformat(val[:10])
    except ValueError:
        return None


def _active_custodians_map(db: DB, school_id: UUID, vehicle_ids: list[UUID]) -> dict[UUID, list[dict]]:
    if not vehicle_ids:
        return {}
    rows = db.execute(
        select(VehicleCustodianAssignment, Membership, User)
        .join(
            Membership,
            (Membership.school_id == VehicleCustodianAssignment.school_id)
            & (Membership.id == VehicleCustodianAssignment.member_id),
        )
        .join(User, User.id == Membership.user_id)
        .filter(
            VehicleCustodianAssignment.school_id == school_id,
            VehicleCustodianAssignment.vehicle_id.in_(vehicle_ids),
            VehicleCustodianAssignment.active.is_(True),
        )
    ).all()
    out: dict[UUID, list[dict]] = {}
    for c, mem, u in rows:
        out.setdefault(c.vehicle_id, []).append(
            {
                "id": str(c.id),
                "member_id": str(c.member_id),
                "name": u.name,
                "role_type": c.role_type,
                "starts_at": c.starts_at,
            }
        )
    return out


def _serialize_vehicle(
    v: Vehicle,
    custodians: list[dict] | None = None,
    active_restrictions_count: int = 0,
) -> dict:
    return {
        "id": str(v.id),
        "fleet_code": v.fleet_code,
        "registration_number": v.registration_number,
        "manufacturer": v.manufacturer,
        "model": v.model,
        "vehicle_category": v.vehicle_category,
        "fuel_type": v.fuel_type,
        "transmission": v.transmission,
        "dual_control": v.dual_control,
        "odometer_km": v.odometer_km,
        "registration_date": v.registration_date,
        "registration_valid_upto": v.registration_valid_upto,
        "insurance_valid_upto": v.insurance_valid_upto,
        "puc_valid_upto": v.puc_valid_upto,
        "fitness_valid_upto": v.fitness_valid_upto,
        "operational_status": v.operational_status,
        "compliance_status": _compliance_status(v),
        "source_type": v.source_type,
        "synthetic": v.synthetic,
        "notes": v.notes,
        "custodians": custodians or [],
        "active_restrictions_count": active_restrictions_count,
        "created": v.created,
        "updated": v.updated,
    }


def _resolve_incident_responsibility(
    db: DB, school_id: UUID, vehicle_id: UUID
) -> tuple[UUID | None, str]:
    garage_enabled = "garage" in enabled_school_extensions(db, school_id)
    if garage_enabled:
        mech = db.scalar(
            select(Membership.id)
            .join(
                Role,
                (Role.school_id == Membership.school_id)
                & (Role.member_id == Membership.id),
            )
            .filter(
                Membership.school_id == school_id,
                Membership.active.is_(True),
                Role.role == "mechanic",
            )
            .order_by(Membership.created)
        )
        if mech:
            return mech, "garage_mechanic"
        gm = db.scalar(
            select(Membership.id)
            .join(
                Role,
                (Role.school_id == Membership.school_id)
                & (Role.member_id == Membership.id),
            )
            .filter(
                Membership.school_id == school_id,
                Membership.active.is_(True),
                Role.role == "garage_manager",
            )
            .order_by(Membership.created)
        )
        if gm:
            return gm, "garage_manager"

    cust = db.scalar(
        select(VehicleCustodianAssignment.member_id)
        .filter_by(school_id=school_id, vehicle_id=vehicle_id, active=True)
        .order_by(VehicleCustodianAssignment.starts_at.desc())
    )
    if cust:
        return cust, "vehicle_custodian"

    office_m = db.scalar(
        select(Membership.id)
        .join(
            Role,
            (Role.school_id == Membership.school_id)
            & (Role.member_id == Membership.id),
        )
        .filter(
            Membership.school_id == school_id,
            Membership.active.is_(True),
            Role.role == "office",
        )
        .order_by(Membership.created)
    )
    if office_m:
        return office_m, "office_coordinator"

    admin_m = db.scalar(
        select(Membership.id)
        .join(
            Role,
            (Role.school_id == Membership.school_id)
            & (Role.member_id == Membership.id),
        )
        .filter(
            Membership.school_id == school_id,
            Membership.active.is_(True),
            Role.role.in_(["admin", "owner"]),
        )
        .order_by(Membership.created)
    )
    return admin_m, "school_admin_fallback"


class VehicleCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fleet_code: str = Field(..., min_length=1, max_length=32)
    registration_number: str = Field(..., min_length=3, max_length=32)
    manufacturer: str = Field(..., min_length=1, max_length=80)
    model: str = Field(..., min_length=1, max_length=80)
    vehicle_category: str = Field(..., min_length=1, max_length=32)
    fuel_type: str = Field("petrol", max_length=24)
    transmission: str = Field("manual", max_length=24)
    dual_control: bool = False
    odometer_km: int = Field(0, ge=0)
    registration_date: date | None = None
    registration_valid_upto: date | None = None
    insurance_valid_upto: date | None = None
    puc_valid_upto: date | None = None
    fitness_valid_upto: date | None = None
    operational_status: Literal[
        "available",
        "temporarily_unavailable",
        "inspection_required",
        "under_maintenance",
        "compliance_restricted",
        "retired",
    ] = "available"
    source_type: str = Field("MANUAL_ENTRY", max_length=40)
    synthetic: bool = False
    notes: str | None = Field(None, max_length=1000)


class VehicleUpdateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fleet_code: str | None = Field(None, min_length=1, max_length=32)
    manufacturer: str | None = Field(None, min_length=1, max_length=80)
    model: str | None = Field(None, min_length=1, max_length=80)
    vehicle_category: str | None = Field(None, min_length=1, max_length=32)
    fuel_type: str | None = Field(None, max_length=24)
    transmission: str | None = Field(None, max_length=24)
    dual_control: bool | None = None
    odometer_km: int | None = Field(None, ge=0)
    registration_date: date | None = None
    registration_valid_upto: date | None = None
    insurance_valid_upto: date | None = None
    puc_valid_upto: date | None = None
    fitness_valid_upto: date | None = None
    operational_status: Literal[
        "available",
        "temporarily_unavailable",
        "inspection_required",
        "under_maintenance",
        "compliance_restricted",
        "retired",
    ] | None = None
    notes: str | None = Field(None, max_length=1000)


class VehicleImportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    registration_number: str = Field(..., min_length=3, max_length=32)
    fleet_code: str = Field(..., min_length=1, max_length=32)
    vehicle_category: str = Field("car_manual", max_length=32)
    transmission: str = Field("manual", max_length=24)
    dual_control: bool = True
    odometer_km: int = Field(0, ge=0)
    notes: str | None = Field(None, max_length=1000)


class BulkVehicleStatusInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vehicle_ids: list[UUID] = Field(..., min_length=1, max_length=100)
    operational_status: Literal[
        "available",
        "temporarily_unavailable",
        "inspection_required",
        "under_maintenance",
        "compliance_restricted",
        "retired",
    ]


class CustodianAssignInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    member_id: UUID
    role_type: Literal["primary_custodian", "secondary_custodian"] = "primary_custodian"
    replace_existing: bool = True
    notes: str | None = Field(None, max_length=500)


class InspectionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    odometer_km: int = Field(..., ge=0)
    checklist: list[dict] = Field(default_factory=list)
    overall_outcome: Literal["pass", "minor_issue", "fail"]
    serious_defect: bool = False
    notes: str | None = Field(None, max_length=1000)


class IncidentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    severity: Literal["low", "medium", "high", "critical"] = "high"
    vehicle_operational: bool = False
    description: str = Field(..., min_length=3, max_length=2000)


class MaintenanceCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    incident_id: UUID | None = None
    title: str = Field(..., min_length=2, max_length=200)
    service_provider: str | None = Field(None, max_length=160)
    status: Literal["PLANNED", "IN_PROGRESS", "COMPLETED", "CANCELLED"] = "PLANNED"
    planned_date: date | None = None
    odometer_km: int | None = Field(None, ge=0)
    next_service_date: date | None = None
    next_service_odometer_km: int | None = Field(None, ge=0)
    estimated_cost_paise: int = Field(0, ge=0)
    actual_cost_paise: int = Field(0, ge=0)
    requires_inspection: bool = True
    notes: str | None = Field(None, max_length=1000)


class MaintenanceUpdateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["PLANNED", "IN_PROGRESS", "COMPLETED", "CANCELLED"] | None = None
    service_provider: str | None = Field(None, max_length=160)
    planned_date: date | None = None
    odometer_km: int | None = Field(None, ge=0)
    next_service_date: date | None = None
    next_service_odometer_km: int | None = Field(None, ge=0)
    estimated_cost_paise: int | None = Field(None, ge=0)
    actual_cost_paise: int | None = Field(None, ge=0)
    requires_inspection: bool | None = None
    notes: str | None = Field(None, max_length=1000)


class ExpenseCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: Literal["fuel", "maintenance", "repair", "insurance", "puc", "toll", "other"]
    amount_paise: int = Field(..., ge=0)
    fuel_type: str | None = Field(None, max_length=24)
    fuel_quantity_ml: int | None = Field(None, ge=0)
    odometer_km: int | None = Field(None, ge=0)
    maintenance_record_id: UUID | None = None
    work_order_id: UUID | None = None
    notes: str | None = Field(None, max_length=1000)


class ChallanCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vehicle_id: UUID | None = None
    registration_number: str = Field(..., min_length=3, max_length=32)
    challan_number: str = Field(..., min_length=3, max_length=64)
    violation_timestamp: datetime | None = None
    violation_location: str | None = Field(None, max_length=240)
    offence_description: str = Field(..., min_length=2, max_length=500)
    amount_paise: int = Field(0, ge=0)
    external_status: str = Field("PENDING", max_length=40)
    notes: str | None = Field(None, max_length=1000)


class ChallanUpdateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    investigation_status: Literal[
        "PENDING_REVIEW", "INSTRUCTOR_ASSIGNED", "DISPUTED", "RESOLVED"
    ] | None = None
    assigned_member_id: UUID | None = None
    notes: str | None = Field(None, max_length=1000)


class ChallanImportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    registration_number: str = Field(..., min_length=3, max_length=32)


@router.get("/vehicles/paged")
def list_vehicles_paged(
    db: DB,
    m: Member,
    q: str = Query("", max_length=100),
    category: str = Query("", max_length=32),
    status: str = Query("", max_length=32),
    compliance_status: str = Query("", max_length=32),
    sort_by: Literal["fleet_code", "registration_number", "odometer_km", "operational_status", "created"] = "fleet_code",
    sort_dir: Literal["asc", "desc"] = "asc",
    group_by: Literal["none", "category", "operational_status", "compliance_status"] = "none",
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    branch_id: UUID | None = Query(None),
):
    from app.modules.branches import resolve_branch_filter

    _require_perm(db, m, "fleet.read")
    stmt = select(Vehicle).filter(Vehicle.school_id == m.school_id)
    branch_ids = resolve_branch_filter(db, m, branch_id)
    if branch_ids is not None:
        stmt = stmt.filter(Vehicle.branch_id.in_(branch_ids))
    if q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.filter(
            or_(
                Vehicle.registration_number.ilike(pat),
                Vehicle.fleet_code.ilike(pat),
                Vehicle.manufacturer.ilike(pat),
                Vehicle.model.ilike(pat),
            )
        )
    if category:
        stmt = stmt.filter(Vehicle.vehicle_category == category)
    if status == "all":
        pass
    elif status:
        stmt = stmt.filter(Vehicle.operational_status == status)
    else:
        stmt = stmt.filter(~Vehicle.operational_status.in_(["archived", "disposed"]))

    sort_col = {
        "fleet_code": Vehicle.fleet_code,
        "registration_number": Vehicle.registration_number,
        "odometer_km": Vehicle.odometer_km,
        "operational_status": Vehicle.operational_status,
        "created": Vehicle.created,
    }[sort_by]
    order_fn = asc if sort_dir == "asc" else desc
    rows = db.scalars(stmt.order_by(order_fn(sort_col), asc(Vehicle.id))).all()

    if compliance_status:
        rows = [v for v in rows if _compliance_status(v) == compliance_status]

    total = len(rows)
    group_counts: dict[str, int] = {}
    if group_by == "category":
        for v in rows:
            group_counts[v.vehicle_category] = group_counts.get(v.vehicle_category, 0) + 1
    elif group_by == "operational_status":
        for v in rows:
            group_counts[v.operational_status] = group_counts.get(v.operational_status, 0) + 1
    elif group_by == "compliance_status":
        for v in rows:
            cs = _compliance_status(v)
            group_counts[cs] = group_counts.get(cs, 0) + 1

    start = (page - 1) * page_size
    page_rows = rows[start : start + page_size]
    v_ids = [v.id for v in page_rows]
    cust_map = _active_custodians_map(db, m.school_id, v_ids)
    restr_rows = (
        db.execute(
            select(
                ResourceAvailabilityRestriction.vehicle_id,
                func.count(ResourceAvailabilityRestriction.id),
            )
            .filter(
                ResourceAvailabilityRestriction.school_id == m.school_id,
                ResourceAvailabilityRestriction.vehicle_id.in_(v_ids),
                ResourceAvailabilityRestriction.active.is_(True),
            )
            .group_by(ResourceAvailabilityRestriction.vehicle_id)
        ).all()
        if v_ids
        else []
    )
    restr_map = {vid: cnt for vid, cnt in restr_rows}

    import math
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    return {
        "items": [
            _serialize_vehicle(v, cust_map.get(v.id, []), restr_map.get(v.id, 0))
            for v in page_rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
        "has_next": page < total_pages,
        "has_previous": page > 1,
        "group_counts": group_counts,
    }


@router.post("/vehicles", status_code=201)
def create_vehicle(data: VehicleCreateInput, db: DB, m: Member, actor: Actor):
    _require_perm(db, m, "fleet.manage")
    reg = data.registration_number.strip().upper().replace(" ", "")
    fc = data.fleet_code.strip().upper()
    dup = db.scalar(
        select(Vehicle.id).filter(
            Vehicle.school_id == m.school_id,
            or_(Vehicle.registration_number == reg, Vehicle.fleet_code == fc),
        )
    )
    require(dup is None, 409, "Vehicle with this registration number or fleet code already exists")
    v = Vehicle(
        school_id=m.school_id,
        fleet_code=fc,
        registration_number=reg,
        manufacturer=data.manufacturer.strip(),
        model=data.model.strip(),
        vehicle_category=data.vehicle_category.strip(),
        fuel_type=data.fuel_type,
        transmission=data.transmission,
        dual_control=data.dual_control,
        odometer_km=data.odometer_km,
        registration_date=data.registration_date,
        registration_valid_upto=data.registration_valid_upto,
        insurance_valid_upto=data.insurance_valid_upto,
        puc_valid_upto=data.puc_valid_upto,
        fitness_valid_upto=data.fitness_valid_upto,
        operational_status=data.operational_status,
        source_type=data.source_type,
        synthetic=data.synthetic,
        notes=data.notes,
    )
    db.add(v)
    db.flush()
    _emit_event(db, m.school_id, "VehicleStatusChanged", "vehicle", v.id, {"status": v.operational_status})
    audit(db, "vehicle.created", v, actor, m.school_id, fleet_code=v.fleet_code)
    return _serialize_vehicle(v)


@router.post("/vehicles/import-from-transport", status_code=201)
def import_vehicle_from_transport(data: VehicleImportInput, db: DB, m: Member, actor: Actor):
    _require_perm(db, m, "fleet.manage")
    provider = get_transport_provider()
    try:
        tv = provider.lookup_vehicle(data.registration_number)
    except TransportIntegrationError as exc:
        raise HTTPException(exc.status_code, str(exc))

    reg = tv.registration_number.strip().upper().replace(" ", "")
    fc = data.fleet_code.strip().upper()
    dup = db.scalar(
        select(Vehicle.id).filter(
            Vehicle.school_id == m.school_id,
            or_(Vehicle.registration_number == reg, Vehicle.fleet_code == fc),
        )
    )
    require(dup is None, 409, "Vehicle with this registration number or fleet code already exists")

    v = Vehicle(
        school_id=m.school_id,
        fleet_code=fc,
        registration_number=reg,
        manufacturer=tv.manufacturer or "Unknown",
        model=tv.model or "Unknown",
        vehicle_category=data.vehicle_category,
        fuel_type=(tv.fuel_type or "petrol").lower(),
        transmission=data.transmission,
        dual_control=data.dual_control,
        odometer_km=data.odometer_km,
        registration_date=_parse_iso_date(tv.registration_date),
        registration_valid_upto=_parse_iso_date(tv.registration_valid_upto),
        insurance_valid_upto=_parse_iso_date(tv.insurance_valid_upto),
        puc_valid_upto=_parse_iso_date(tv.puc_valid_upto),
        fitness_valid_upto=_parse_iso_date(tv.fitness_valid_upto),
        operational_status="compliance_restricted" if tv.blacklisted else "available",
        source_type=provider.source_type,
        synthetic=tv.synthetic,
        notes=data.notes,
    )
    db.add(v)
    db.flush()
    audit(db, "vehicle.imported_from_transport", v, actor, m.school_id, synthetic=tv.synthetic)
    return _serialize_vehicle(v)


@router.get("/vehicles/{vehicle_id}")
def get_vehicle_detail(vehicle_id: UUID, db: DB, m: Member):
    _require_perm(db, m, "fleet.read")
    v = db.scalar(select(Vehicle).filter_by(school_id=m.school_id, id=vehicle_id))
    require(v is not None, 404, "Vehicle not found")

    custodians = _active_custodians_map(db, m.school_id, [v.id]).get(v.id, [])
    inspections = db.scalars(
        select(VehicleInspection)
        .filter_by(school_id=m.school_id, vehicle_id=v.id)
        .order_by(VehicleInspection.created.desc())
        .limit(20)
    ).all()
    incidents = db.scalars(
        select(VehicleIncident)
        .filter_by(school_id=m.school_id, vehicle_id=v.id)
        .order_by(VehicleIncident.created.desc())
        .limit(20)
    ).all()
    restrictions = db.scalars(
        select(ResourceAvailabilityRestriction)
        .filter_by(school_id=m.school_id, vehicle_id=v.id)
        .order_by(ResourceAvailabilityRestriction.active.desc(), ResourceAvailabilityRestriction.start_at.desc())
        .limit(20)
    ).all()
    maintenance = db.scalars(
        select(MaintenanceRecord)
        .filter_by(school_id=m.school_id, vehicle_id=v.id)
        .order_by(MaintenanceRecord.created.desc())
        .limit(20)
    ).all()
    expenses = db.scalars(
        select(VehicleExpense)
        .filter_by(school_id=m.school_id, vehicle_id=v.id)
        .order_by(VehicleExpense.occurred_at.desc())
        .limit(30)
    ).all()
    challans = db.scalars(
        select(ChallanRecord)
        .filter_by(school_id=m.school_id, vehicle_id=v.id)
        .order_by(ChallanRecord.created.desc())
        .limit(30)
    ).all()

    active_restr_count = sum(1 for r in restrictions if r.active)
    return {
        "vehicle": _serialize_vehicle(v, custodians, active_restr_count),
        "inspections": [
            {
                "id": str(i.id),
                "odometer_km": i.odometer_km,
                "checklist": i.checklist,
                "overall_outcome": i.overall_outcome,
                "serious_defect": i.serious_defect,
                "notes": i.notes,
                "created": i.created,
            }
            for i in inspections
        ],
        "incidents": [
            {
                "id": str(inc.id),
                "severity": inc.severity,
                "vehicle_operational": inc.vehicle_operational,
                "description": inc.description,
                "status": inc.status,
                "responsible_member_id": str(inc.responsible_member_id) if inc.responsible_member_id else None,
                "assignment_reason": inc.assignment_reason,
                "created": inc.created,
            }
            for inc in incidents
        ],
        "restrictions": [
            {
                "id": str(r.id),
                "reason_code": r.reason_code,
                "reason": r.reason,
                "start_at": r.start_at,
                "end_at": r.end_at,
                "active": r.active,
                "resolved_at": r.resolved_at,
            }
            for r in restrictions
        ],
        "maintenance": [
            {
                "id": str(mr.id),
                "title": mr.title,
                "service_provider": mr.service_provider,
                "status": mr.status,
                "planned_date": mr.planned_date,
                "completed_at": mr.completed_at,
                "estimated_cost_paise": mr.estimated_cost_paise,
                "actual_cost_paise": mr.actual_cost_paise,
                "requires_inspection": mr.requires_inspection,
            }
            for mr in maintenance
        ],
        "expenses": [
            {
                "id": str(e.id),
                "category": e.category,
                "amount_paise": e.amount_paise,
                "fuel_type": e.fuel_type,
                "fuel_quantity_ml": e.fuel_quantity_ml,
                "odometer_km": e.odometer_km,
                "occurred_at": e.occurred_at,
                "notes": e.notes,
            }
            for e in expenses
        ],
        "challans": [
            {
                "id": str(c.id),
                "challan_number": c.challan_number,
                "offence_description": c.offence_description,
                "amount_paise": c.amount_paise,
                "external_status": c.external_status,
                "investigation_status": c.investigation_status,
                "synthetic": c.synthetic,
                "violation_timestamp": c.violation_timestamp,
            }
            for c in challans
        ],
    }


@router.patch("/vehicles/{vehicle_id}")
def update_vehicle(
    vehicle_id: UUID,
    data: VehicleUpdateInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_perm(db, m, "fleet.manage")
    v = db.scalar(select(Vehicle).filter_by(school_id=m.school_id, id=vehicle_id))
    require(v is not None, 404, "Vehicle not found")

    if data.operational_status == "available":
        active_restr = db.scalar(
            select(ResourceAvailabilityRestriction.id).filter_by(
                school_id=m.school_id, vehicle_id=v.id, active=True
            )
        )
        require(
            active_restr is None,
            409,
            "Resolve active availability restrictions before marking vehicle available",
        )

    for field in data.model_fields_set:
        setattr(v, field, getattr(data, field))

    _emit_event(db, m.school_id, "VehicleStatusChanged", "vehicle", v.id, {"status": v.operational_status})
    audit(db, "vehicle.updated", v, actor, m.school_id)
    return _serialize_vehicle(v)


@router.post("/vehicles/bulk/status")
def bulk_vehicle_status(data: BulkVehicleStatusInput, db: DB, m: Member, actor: Actor):
    _require_perm(db, m, "fleet.manage")
    updated: list[str] = []
    failed: list[dict[str, str]] = []
    for vid in dict.fromkeys(data.vehicle_ids):
        v = db.scalar(select(Vehicle).filter_by(school_id=m.school_id, id=vid))
        if not v:
            failed.append({"id": str(vid), "reason": "Vehicle not found in school"})
            continue
        if data.operational_status == "available":
            active_restr = db.scalar(
                select(ResourceAvailabilityRestriction.id).filter_by(
                    school_id=m.school_id, vehicle_id=v.id, active=True
                )
            )
            if active_restr:
                failed.append(
                    {
                        "id": str(vid),
                        "reason": "Has active availability restriction; resolve restriction first",
                    }
                )
                continue
        v.operational_status = data.operational_status
        audit(db, "vehicle.status_updated", v, actor, m.school_id, status=data.operational_status, bulk=True)
        updated.append(str(v.id))
    return {"updated": updated, "failed": failed}


@router.post("/vehicles/{vehicle_id}/custodians", status_code=201)
def assign_custodian(
    vehicle_id: UUID,
    data: CustodianAssignInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_perm(db, m, "fleet.manage")
    v = db.scalar(select(Vehicle).filter_by(school_id=m.school_id, id=vehicle_id))
    require(v is not None, 404, "Vehicle not found")
    target = member(db, m.school_id, data.member_id)
    require(target.active, 400, "Target member is inactive")

    if data.replace_existing:
        existing = db.scalars(
            select(VehicleCustodianAssignment).filter_by(
                school_id=m.school_id,
                vehicle_id=v.id,
                role_type=data.role_type,
                active=True,
            )
        ).all()
        now = datetime.now(timezone.utc)
        for ex in existing:
            ex.active = False
            ex.ends_at = now

    c = VehicleCustodianAssignment(
        school_id=m.school_id,
        vehicle_id=v.id,
        member_id=target.id,
        role_type=data.role_type,
        notes=data.notes,
    )
    db.add(c)
    db.flush()
    audit(db, "vehicle.custodian_assigned", c, actor, m.school_id, vehicle_id=str(v.id))
    notify(
        db,
        target.user_id,
        "vehicle.custodian_assigned",
        f"Assigned as {data.role_type.replace('_', ' ')}",
        f"You were assigned to vehicle {v.fleet_code} ({v.registration_number}).",
        school_id=m.school_id,
        route="/fleet",
        entity_type="vehicles",
        entity_id=v.id,
    )
    return {"id": str(c.id), "ok": True}


@router.post("/vehicles/{vehicle_id}/inspections", status_code=201)
def record_inspection(
    vehicle_id: UUID,
    data: InspectionInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_perm(db, m, "fleet.incidents.report")
    v = db.scalar(select(Vehicle).filter_by(school_id=m.school_id, id=vehicle_id))
    require(v is not None, 404, "Vehicle not found")

    if data.odometer_km > v.odometer_km:
        v.odometer_km = data.odometer_km

    insp = VehicleInspection(
        school_id=m.school_id,
        vehicle_id=v.id,
        inspector_member_id=m.id,
        odometer_km=data.odometer_km,
        checklist=data.checklist,
        overall_outcome=data.overall_outcome,
        serious_defect=data.serious_defect,
        notes=data.notes,
    )
    db.add(insp)
    db.flush()

    if data.serious_defect or data.overall_outcome == "fail":
        v.operational_status = "inspection_required"
        db.add(
            ResourceAvailabilityRestriction(
                school_id=m.school_id,
                resource_type="vehicle",
                vehicle_id=v.id,
                reason_code="inspection_failed",
                reason=data.notes or "Inspection failed or serious defect reported",
                created_by_member_id=m.id,
            )
        )
        _emit_event(
            db,
            m.school_id,
            "VehicleStatusChanged",
            "vehicle",
            v.id,
            {"status": v.operational_status, "inspection_id": str(insp.id)},
        )
        from app.modules.recovery import enqueue_recovery_for_resource

        enqueue_recovery_for_resource(
            db, m.school_id, "inspection_failed", "vehicle", v.id
        )

    audit(
        db,
        "vehicle.inspected",
        insp,
        actor,
        m.school_id,
        outcome=data.overall_outcome,
        serious_defect=data.serious_defect,
    )
    return {"id": str(insp.id), "vehicle_status": v.operational_status}


@router.post("/vehicles/{vehicle_id}/incidents", status_code=201)
def report_vehicle_incident(
    vehicle_id: UUID,
    data: IncidentInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_perm(db, m, "fleet.incidents.report")
    v = db.scalar(select(Vehicle).filter_by(school_id=m.school_id, id=vehicle_id))
    require(v is not None, 404, "Vehicle not found")

    resp_id, reason = _resolve_incident_responsibility(db, m.school_id, v.id)
    inc = VehicleIncident(
        school_id=m.school_id,
        vehicle_id=v.id,
        reported_by_member_id=m.id,
        responsible_member_id=resp_id,
        assignment_reason=reason,
        severity=data.severity,
        vehicle_operational=data.vehicle_operational,
        description=data.description.strip(),
        status="OPEN",
    )
    db.add(inc)
    db.flush()

    if not data.vehicle_operational:
        v.operational_status = "temporarily_unavailable"
        db.add(
            ResourceAvailabilityRestriction(
                school_id=m.school_id,
                resource_type="vehicle",
                vehicle_id=v.id,
                reason_code="breakdown",
                reason=data.description.strip(),
                created_by_member_id=m.id,
            )
        )
        from app.modules.recovery import enqueue_recovery_for_resource

        enqueue_recovery_for_resource(
            db, m.school_id, "vehicle_breakdown", "vehicle", v.id
        )

    _emit_event(
        db,
        m.school_id,
        "VehicleBreakdownReported",
        "vehicle",
        v.id,
        {
            "incident_id": str(inc.id),
            "severity": inc.severity,
            "vehicle_operational": inc.vehicle_operational,
            "assignment_reason": reason,
        },
    )
    audit(
        db,
        "vehicle.incident_reported",
        inc,
        actor,
        m.school_id,
        severity=data.severity,
        assignment_reason=reason,
    )
    if resp_id:
        resp_m = member(db, m.school_id, resp_id)
        notify(
            db,
            resp_m.user_id,
            "vehicle.incident_assigned",
            f"Vehicle issue assigned: {v.fleet_code}",
            f"{v.registration_number}: {data.description.strip()[:120]}",
            school_id=m.school_id,
            route="/fleet",
            entity_type="vehicle_incidents",
            entity_id=inc.id,
        )
    return {
        "id": str(inc.id),
        "responsible_member_id": str(resp_id) if resp_id else None,
        "assignment_reason": reason,
        "vehicle_status": v.operational_status,
    }


@router.get("/restrictions")
def list_restrictions(db: DB, m: Member, active_only: bool = True):
    _require_perm(db, m, "fleet.read")
    stmt = select(ResourceAvailabilityRestriction).filter_by(school_id=m.school_id)
    if active_only:
        stmt = stmt.filter(ResourceAvailabilityRestriction.active.is_(True))
    rows = db.scalars(stmt.order_by(ResourceAvailabilityRestriction.start_at.desc())).all()
    return [
        {
            "id": str(r.id),
            "resource_type": r.resource_type,
            "vehicle_id": str(r.vehicle_id) if r.vehicle_id else None,
            "instructor_id": str(r.instructor_id) if r.instructor_id else None,
            "reason_code": r.reason_code,
            "reason": r.reason,
            "start_at": r.start_at,
            "end_at": r.end_at,
            "active": r.active,
            "resolved_at": r.resolved_at,
        }
        for r in rows
    ]


@router.post("/restrictions/{restriction_id}/resolve")
def resolve_restriction(restriction_id: UUID, db: DB, m: Member, actor: Actor):
    _require_perm(db, m, "fleet.restrictions.resolve")
    r = db.scalar(
        select(ResourceAvailabilityRestriction).filter_by(
            school_id=m.school_id, id=restriction_id
        )
    )
    require(r is not None, 404, "Restriction not found")
    require(r.active, 400, "Restriction is already resolved")

    r.active = False
    r.resolved_by_member_id = m.id
    r.resolved_at = datetime.now(timezone.utc)
    db.flush()

    if r.vehicle_id:
        remaining = db.scalar(
            select(ResourceAvailabilityRestriction.id).filter_by(
                school_id=m.school_id, vehicle_id=r.vehicle_id, active=True
            )
        )
        if remaining is None:
            v = db.scalar(select(Vehicle).filter_by(school_id=m.school_id, id=r.vehicle_id))
            if v and v.operational_status in {
                "temporarily_unavailable",
                "inspection_required",
                "under_maintenance",
            }:
                v.operational_status = "available"
                _emit_event(
                    db,
                    m.school_id,
                    "VehicleStatusChanged",
                    "vehicle",
                    v.id,
                    {"status": "available"},
                )

    audit(db, "resource.restriction_resolved", r, actor, m.school_id)
    return {"ok": True}


@router.post("/vehicles/{vehicle_id}/maintenance", status_code=201)
def create_maintenance(
    vehicle_id: UUID,
    data: MaintenanceCreateInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_perm(db, m, "fleet.manage")
    v = db.scalar(select(Vehicle).filter_by(school_id=m.school_id, id=vehicle_id))
    require(v is not None, 404, "Vehicle not found")

    mr = MaintenanceRecord(
        school_id=m.school_id,
        vehicle_id=v.id,
        incident_id=data.incident_id,
        title=data.title.strip(),
        service_provider=data.service_provider,
        status=data.status,
        planned_date=data.planned_date,
        odometer_km=data.odometer_km,
        next_service_date=data.next_service_date,
        next_service_odometer_km=data.next_service_odometer_km,
        estimated_cost_paise=data.estimated_cost_paise,
        actual_cost_paise=data.actual_cost_paise,
        requires_inspection=data.requires_inspection,
        notes=data.notes,
    )
    if data.status == "COMPLETED":
        mr.completed_at = datetime.now(timezone.utc)
    elif data.status == "IN_PROGRESS":
        v.operational_status = "under_maintenance"
        db.add(
            ResourceAvailabilityRestriction(
                school_id=m.school_id,
                resource_type="vehicle",
                vehicle_id=v.id,
                reason_code="maintenance",
                reason=data.title.strip(),
                created_by_member_id=m.id,
            )
        )
    db.add(mr)
    db.flush()
    audit(db, "vehicle.maintenance_created", mr, actor, m.school_id, status=mr.status)
    return {"id": str(mr.id), "status": mr.status}


@router.patch("/maintenance/{maintenance_id}")
def update_maintenance(
    maintenance_id: UUID,
    data: MaintenanceUpdateInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_perm(db, m, "fleet.manage")
    mr = db.scalar(
        select(MaintenanceRecord).filter_by(school_id=m.school_id, id=maintenance_id)
    )
    require(mr is not None, 404, "Maintenance record not found")
    v = db.scalar(select(Vehicle).filter_by(school_id=m.school_id, id=mr.vehicle_id))

    for field in data.model_fields_set:
        setattr(mr, field, getattr(data, field))

    if data.status == "IN_PROGRESS" and v:
        v.operational_status = "under_maintenance"
    elif data.status == "COMPLETED":
        mr.completed_at = datetime.now(timezone.utc)
        if v and mr.requires_inspection:
            v.operational_status = "inspection_required"

    audit(db, "vehicle.maintenance_updated", mr, actor, m.school_id, status=mr.status)
    return {"id": str(mr.id), "status": mr.status}


@router.post("/vehicles/{vehicle_id}/expenses", status_code=201)
def record_vehicle_expense(
    vehicle_id: UUID,
    data: ExpenseCreateInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_perm(db, m, "fleet.expenses.manage")
    v = db.scalar(select(Vehicle).filter_by(school_id=m.school_id, id=vehicle_id))
    require(v is not None, 404, "Vehicle not found")
    if data.odometer_km is not None and data.odometer_km > v.odometer_km:
        v.odometer_km = data.odometer_km

    exp = VehicleExpense(
        school_id=m.school_id,
        vehicle_id=v.id,
        category=data.category,
        amount_paise=data.amount_paise,
        fuel_type=data.fuel_type,
        fuel_quantity_ml=data.fuel_quantity_ml,
        odometer_km=data.odometer_km,
        maintenance_record_id=data.maintenance_record_id,
        work_order_id=data.work_order_id,
        recorded_by_member_id=m.id,
        notes=data.notes,
    )
    db.add(exp)
    db.flush()
    audit(db, "vehicle.expense_recorded", exp, actor, m.school_id, amount_paise=exp.amount_paise)
    return {"id": str(exp.id), "amount_paise": exp.amount_paise}


@router.get("/vehicles/{vehicle_id}/expenses")
def list_vehicle_expenses(vehicle_id: UUID, db: DB, m: Member):
    _require_perm(db, m, "fleet.read")
    rows = db.scalars(
        select(VehicleExpense)
        .filter_by(school_id=m.school_id, vehicle_id=vehicle_id)
        .order_by(VehicleExpense.occurred_at.desc())
    ).all()
    return [
        {
            "id": str(e.id),
            "category": e.category,
            "amount_paise": e.amount_paise,
            "fuel_type": e.fuel_type,
            "fuel_quantity_ml": e.fuel_quantity_ml,
            "odometer_km": e.odometer_km,
            "occurred_at": e.occurred_at,
            "notes": e.notes,
        }
        for e in rows
    ]


@router.post("/challans/import-from-transport", status_code=201)
def import_challans_from_transport(
    data: ChallanImportInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_perm(db, m, "fleet.manage")
    reg = data.registration_number.strip().upper().replace(" ", "")
    v = db.scalar(
        select(Vehicle).filter_by(school_id=m.school_id, registration_number=reg)
    )
    provider = get_transport_provider()
    try:
        challans = provider.get_vehicle_challans(reg)
    except TransportIntegrationError as exc:
        raise HTTPException(exc.status_code, str(exc))

    created_count = 0
    for ch in challans:
        existing = db.scalar(
            select(ChallanRecord).filter_by(
                school_id=m.school_id, challan_number=ch.challan_number
            )
        )
        if existing:
            existing.external_status = ch.status
            continue
        ts = None
        if ch.violation_timestamp:
            try:
                ts = datetime.fromisoformat(ch.violation_timestamp.replace("Z", "+00:00"))
            except ValueError:
                ts = None
        db.add(
            ChallanRecord(
                school_id=m.school_id,
                vehicle_id=v.id if v else None,
                registration_number=reg,
                challan_number=ch.challan_number,
                violation_timestamp=ts,
                violation_location=ch.location,
                offence_description=ch.offence,
                amount_paise=ch.amount_paise,
                external_status=ch.status,
                investigation_status="PENDING_REVIEW",
                source_type=provider.source_type,
                synthetic=ch.synthetic,
            )
        )
        created_count += 1

    db.flush()
    audit(db, "vehicle.challans_imported", m, actor, m.school_id, count=created_count)
    return {"imported": created_count, "total_fetched": len(challans)}


@router.post("/challans", status_code=201)
def create_challan(data: ChallanCreateInput, db: DB, m: Member, actor: Actor):
    _require_perm(db, m, "fleet.manage")
    dup = db.scalar(
        select(ChallanRecord.id).filter_by(
            school_id=m.school_id, challan_number=data.challan_number.strip()
        )
    )
    require(dup is None, 409, "Challan number already exists")
    c = ChallanRecord(
        school_id=m.school_id,
        vehicle_id=data.vehicle_id,
        registration_number=data.registration_number.strip().upper().replace(" ", ""),
        challan_number=data.challan_number.strip(),
        violation_timestamp=data.violation_timestamp,
        violation_location=data.violation_location,
        offence_description=data.offence_description.strip(),
        amount_paise=data.amount_paise,
        external_status=data.external_status,
        investigation_status="PENDING_REVIEW",
        source_type="MANUAL_ENTRY",
        synthetic=False,
        notes=data.notes,
    )
    db.add(c)
    db.flush()
    audit(db, "vehicle.challan_created", c, actor, m.school_id)
    return {"id": str(c.id)}


@router.patch("/challans/{challan_id}")
def update_challan(
    challan_id: UUID,
    data: ChallanUpdateInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_perm(db, m, "fleet.manage")
    c = db.scalar(select(ChallanRecord).filter_by(school_id=m.school_id, id=challan_id))
    require(c is not None, 404, "Challan not found")
    for field in data.model_fields_set:
        setattr(c, field, getattr(data, field))
    audit(db, "vehicle.challan_updated", c, actor, m.school_id)
    return {"id": str(c.id), "investigation_status": c.investigation_status}
