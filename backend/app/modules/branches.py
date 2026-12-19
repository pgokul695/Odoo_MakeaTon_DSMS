from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.core.permissions import Actor, Member, roles
from app.core.security import audit, now, require
from app.db.models import (
    Branch,
    BranchMembership,
    Enquiry,
    Enrollment,
    EnrollmentStatusHistory,
    Instructor,
    Invoice,
    Membership,
    Payment,
    ScheduledLesson,
    School,
    SchoolExtension,
    SimulatorBay,
    SimulatorSession,
    User,
    Vehicle,
    VehicleBranchTransfer,
    VehicleExpense,
    WorkOrder,
)
from app.db.session import DB

router = APIRouter(prefix="/schools/{school_id}/branches")


def is_multi_branch_enabled(db: DB, school_id: UUID) -> bool:
    return (
        db.scalar(
            select(SchoolExtension).filter_by(
                school_id=school_id, extension_id="multi_branch", enabled=True
            )
        )
        is not None
    )


def _require_multi_branch(db: DB, school_id: UUID) -> None:
    require(
        is_multi_branch_enabled(db, school_id),
        403,
        "Multi-Branch Operations extension is not enabled",
    )


def permitted_branch_ids(db: DB, m: Member) -> set[UUID] | None:
    """Returns None for org-wide owner/admin; otherwise set of assigned active branch IDs."""
    r = roles(db, m)
    if r & {"owner", "admin"}:
        return None
    rows = db.scalars(
        select(BranchMembership.branch_id).filter_by(
            school_id=m.school_id, member_id=m.id, active=True
        )
    ).all()
    return set(rows)


def require_branch_access(db: DB, m: Member, branch_id: UUID) -> None:
    allowed = permitted_branch_ids(db, m)
    if allowed is not None:
        require(branch_id in allowed, 403, "Access denied for this branch")


class BranchCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=2, max_length=24)
    name: str = Field(min_length=2, max_length=120)
    address: str | None = Field(None, max_length=300)
    lat: float | None = Field(None, ge=-90, le=90)
    lon: float | None = Field(None, ge=-180, le=180)
    phone: str | None = Field(None, max_length=32)
    email: str | None = Field(None, max_length=120)
    operating_hours: dict = Field(default_factory=dict)
    service_areas: list[str] = Field(default_factory=list)
    available_categories: list[str] = Field(default_factory=lambda: ["car", "two_wheeler"])
    manager_member_id: UUID | None = None


class BranchUpdateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(None, min_length=2, max_length=120)
    address: str | None = Field(None, max_length=300)
    lat: float | None = Field(None, ge=-90, le=90)
    lon: float | None = Field(None, ge=-180, le=180)
    phone: str | None = Field(None, max_length=32)
    email: str | None = Field(None, max_length=120)
    operating_hours: dict | None = None
    service_areas: list[str] | None = None
    available_categories: list[str] | None = None
    manager_member_id: UUID | None = None
    active: bool | None = None


class BranchMemberAssignInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    branch_role: Literal["branch_manager", "office", "instructor", "mechanic"] = "office"
    is_primary: bool = False
    active: bool = True


class VehicleTransferInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    to_branch_id: UUID
    odometer_km: int | None = Field(None, ge=0)
    notes: str | None = Field(None, max_length=300)


class EnrollmentTransferInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    to_branch_id: UUID
    reason: str = Field(min_length=3, max_length=300)


def _serialize_branch(b: Branch) -> dict:
    return {
        "id": str(b.id),
        "code": b.code,
        "name": b.name,
        "is_primary": b.is_primary,
        "address": b.address,
        "lat": b.lat,
        "lon": b.lon,
        "phone": b.phone,
        "email": b.email,
        "operating_hours": b.operating_hours or {},
        "service_areas": b.service_areas or [],
        "available_categories": b.available_categories or [],
        "manager_member_id": str(b.manager_member_id) if b.manager_member_id else None,
        "active": b.active,
    }


@router.get("")
def list_branches(db: DB, m: Member):
    _require_multi_branch(db, m.school_id)
    allowed = permitted_branch_ids(db, m)
    stmt = select(Branch).filter_by(school_id=m.school_id)
    if allowed is not None:
        stmt = stmt.filter(Branch.id.in_(allowed))
    rows = db.scalars(stmt.order_by(Branch.is_primary.desc(), Branch.name.asc())).all()
    return {"items": [_serialize_branch(b) for b in rows]}


@router.post("", status_code=201)
def create_branch(data: BranchCreateInput, db: DB, m: Member, actor: Actor):
    _require_multi_branch(db, m.school_id)
    require(
        bool(roles(db, m) & {"owner", "admin"}),
        403,
        "Only owners or administrators can create branches",
    )
    code = data.code.strip().upper()
    dup = db.scalar(select(Branch).filter_by(school_id=m.school_id, code=code))
    require(dup is None, 409, f"Branch code {code} already exists")
    if data.manager_member_id is not None:
        mgr = db.scalar(
            select(Membership).filter_by(
                school_id=m.school_id, id=data.manager_member_id, active=True
            )
        )
        require(mgr is not None, 404, "Branch manager member not found")
    b = Branch(
        school_id=m.school_id,
        code=code,
        name=data.name.strip(),
        is_primary=False,
        address=data.address,
        lat=data.lat,
        lon=data.lon,
        phone=data.phone,
        email=data.email,
        operating_hours=data.operating_hours,
        service_areas=data.service_areas,
        available_categories=data.available_categories,
        manager_member_id=data.manager_member_id,
        active=True,
    )
    db.add(b)
    db.flush()
    audit(db, "branch.created", b, actor, m.school_id, code=code)
    return _serialize_branch(b)


@router.patch("/{branch_id}")
def update_branch(
    branch_id: UUID, data: BranchUpdateInput, db: DB, m: Member, actor: Actor
):
    _require_multi_branch(db, m.school_id)
    require(
        bool(roles(db, m) & {"owner", "admin"}),
        403,
        "Only owners or administrators can update branches",
    )
    b = db.scalar(select(Branch).filter_by(school_id=m.school_id, id=branch_id))
    require(b is not None, 404, "Branch not found")
    if data.active is False and b.active:
        require(not b.is_primary, 409, "Cannot deactivate the primary branch")
        active_enrs = (
            db.scalar(
                select(func.count(Enrollment.id)).filter(
                    Enrollment.school_id == m.school_id,
                    Enrollment.branch_id == b.id,
                    Enrollment.status.in_(
                        ["DRAFT", "PENDING_DOCUMENTS", "PENDING_AGREEMENT", "PENDING_APPROVAL", "APPROVED", "ACTIVE"]
                    ),
                )
            )
            or 0
        )
        require(
            active_enrs == 0,
            409,
            "Cannot deactivate branch with active or pending enrollments",
        )
        future_lessons = (
            db.scalar(
                select(func.count(ScheduledLesson.id)).filter(
                    ScheduledLesson.school_id == m.school_id,
                    ScheduledLesson.branch_id == b.id,
                    ScheduledLesson.status == "CONFIRMED",
                    ScheduledLesson.planned_end_at >= now(),
                )
            )
            or 0
        )
        require(
            future_lessons == 0,
            409,
            "Cannot deactivate branch with upcoming confirmed lessons",
        )
        active_vehicles = (
            db.scalar(
                select(func.count(Vehicle.id)).filter(
                    Vehicle.school_id == m.school_id,
                    Vehicle.branch_id == b.id,
                    Vehicle.operational_status != "retired",
                )
            )
            or 0
        )
        require(
            active_vehicles == 0,
            409,
            "Transfer active vehicles to another branch before deactivating",
        )
    for field in data.model_fields_set:
        setattr(b, field, getattr(data, field))
    audit(db, "branch.updated", b, actor, m.school_id, active=b.active)
    return _serialize_branch(b)


@router.get("/{branch_id}/members")
def list_branch_members(branch_id: UUID, db: DB, m: Member):
    _require_multi_branch(db, m.school_id)
    require_branch_access(db, m, branch_id)
    rows = db.execute(
        select(BranchMembership, User)
        .join(
            Membership,
            (Membership.school_id == BranchMembership.school_id)
            & (Membership.id == BranchMembership.member_id),
        )
        .join(User, User.id == Membership.user_id)
        .filter(
            BranchMembership.school_id == m.school_id,
            BranchMembership.branch_id == branch_id,
        )
    ).all()
    return {
        "items": [
            {
                "id": str(bm.id),
                "member_id": str(bm.member_id),
                "name": u.name,
                "email": u.email,
                "branch_role": bm.branch_role,
                "is_primary": bm.is_primary,
                "active": bm.active,
            }
            for bm, u in rows
        ]
    }


@router.put("/{branch_id}/members/{member_id}")
def assign_branch_member(
    branch_id: UUID,
    member_id: UUID,
    data: BranchMemberAssignInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_multi_branch(db, m.school_id)
    require(
        bool(roles(db, m) & {"owner", "admin"}),
        403,
        "Only owners or administrators can assign branch staff",
    )
    b = db.scalar(select(Branch).filter_by(school_id=m.school_id, id=branch_id))
    require(b is not None, 404, "Branch not found")
    mem = db.scalar(
        select(Membership).filter_by(school_id=m.school_id, id=member_id, active=True)
    )
    require(mem is not None, 404, "Member not found")
    bm = db.scalar(
        select(BranchMembership).filter_by(
            school_id=m.school_id, branch_id=branch_id, member_id=member_id
        )
    )
    if bm is None:
        bm = BranchMembership(
            school_id=m.school_id, branch_id=branch_id, member_id=member_id
        )
        db.add(bm)
    bm.branch_role = data.branch_role
    bm.is_primary = data.is_primary
    bm.active = data.active
    db.flush()
    audit(db, "branch.member_assigned", bm, actor, m.school_id, branch_role=data.branch_role)
    return {"ok": True, "id": str(bm.id)}


@router.post("/vehicles/{vehicle_id}/transfer")
def transfer_vehicle(
    vehicle_id: UUID,
    data: VehicleTransferInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_multi_branch(db, m.school_id)
    require(
        bool(roles(db, m) & {"owner", "admin", "office"}),
        403,
        "Only authorized staff can transfer vehicles",
    )
    veh = db.scalar(select(Vehicle).filter_by(school_id=m.school_id, id=vehicle_id))
    require(veh is not None, 404, "Vehicle not found")
    dest = db.scalar(
        select(Branch).filter_by(
            school_id=m.school_id, id=data.to_branch_id, active=True
        )
    )
    require(dest is not None, 404, "Destination branch not found or inactive")
    require(veh.branch_id != dest.id, 409, "Vehicle is already assigned to this branch")

    future_lessons = (
        db.scalar(
            select(func.count(ScheduledLesson.id)).filter(
                ScheduledLesson.school_id == m.school_id,
                ScheduledLesson.vehicle_id == veh.id,
                ScheduledLesson.status == "CONFIRMED",
                ScheduledLesson.planned_end_at >= now(),
            )
        )
        or 0
    )
    require(
        future_lessons == 0,
        409,
        "Cannot transfer vehicle with upcoming confirmed lessons",
    )
    open_wo = (
        db.scalar(
            select(func.count(WorkOrder.id)).filter(
                WorkOrder.school_id == m.school_id,
                WorkOrder.vehicle_id == veh.id,
                WorkOrder.status.in_(["OPEN", "ASSIGNED", "IN_PROGRESS"]),
            )
        )
        or 0
    )
    require(open_wo == 0, 409, "Cannot transfer vehicle with open maintenance work orders")

    prev_branch_id = veh.branch_id
    veh.branch_id = dest.id
    if data.odometer_km is not None:
        veh.odometer_km = max(veh.odometer_km, data.odometer_km)
    tr = VehicleBranchTransfer(
        school_id=m.school_id,
        vehicle_id=veh.id,
        from_branch_id=prev_branch_id,
        to_branch_id=dest.id,
        transferred_by_member_id=m.id,
        odometer_km=data.odometer_km,
        status="COMPLETED",
        notes=data.notes,
    )
    db.add(tr)
    db.flush()
    audit(
        db,
        "vehicle.branch_transferred",
        veh,
        actor,
        m.school_id,
        from_branch_id=str(prev_branch_id) if prev_branch_id else None,
        to_branch_id=str(dest.id),
    )
    return {"ok": True, "transfer_id": str(tr.id), "branch_id": str(dest.id)}


@router.post("/enrollments/{enrollment_id}/transfer")
def transfer_enrollment_branch(
    enrollment_id: UUID,
    data: EnrollmentTransferInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_multi_branch(db, m.school_id)
    require(
        bool(roles(db, m) & {"owner", "admin", "office"}),
        403,
        "Only authorized staff can transfer learner enrollments",
    )
    enr = db.scalar(
        select(Enrollment).filter_by(school_id=m.school_id, id=enrollment_id)
    )
    require(enr is not None, 404, "Enrollment not found")
    dest = db.scalar(
        select(Branch).filter_by(
            school_id=m.school_id, id=data.to_branch_id, active=True
        )
    )
    require(dest is not None, 404, "Destination branch not found or inactive")
    require(enr.branch_id != dest.id, 409, "Enrollment is already at this branch")

    prev_branch_id = enr.branch_id
    enr.branch_id = dest.id
    db.add(
        EnrollmentStatusHistory(
            school_id=m.school_id,
            enrollment_id=enr.id,
            from_status=enr.status,
            to_status=enr.status,
            changed_by_member_id=m.id,
            note=f"Transferred to branch {dest.name}: {data.reason.strip()}",
        )
    )
    audit(
        db,
        "enrollment.branch_transferred",
        enr,
        actor,
        m.school_id,
        from_branch_id=str(prev_branch_id) if prev_branch_id else None,
        to_branch_id=str(dest.id),
        reason=data.reason.strip(),
    )
    return {"ok": True, "branch_id": str(dest.id)}


@router.get("/analytics")
def branch_analytics(db: DB, m: Member):
    _require_multi_branch(db, m.school_id)
    allowed = permitted_branch_ids(db, m)
    stmt = select(Branch).filter_by(school_id=m.school_id)
    if allowed is not None:
        stmt = stmt.filter(Branch.id.in_(allowed))
    branches = db.scalars(stmt.order_by(Branch.is_primary.desc(), Branch.name.asc())).all()

    rows = []
    for b in branches:
        enq_total = (
            db.scalar(
                select(func.count(Enquiry.id)).filter(
                    Enquiry.school_id == m.school_id,
                    Enquiry.branch_id == b.id,
                    Enquiry.duplicate_of_enquiry_id.is_(None),
                )
            )
            or 0
        )
        enq_conv = (
            db.scalar(
                select(func.count(Enquiry.id)).filter(
                    Enquiry.school_id == m.school_id,
                    Enquiry.branch_id == b.id,
                    Enquiry.duplicate_of_enquiry_id.is_(None),
                    Enquiry.status == "CONVERTED",
                )
            )
            or 0
        )
        active_enr = (
            db.scalar(
                select(func.count(Enrollment.id)).filter(
                    Enrollment.school_id == m.school_id,
                    Enrollment.branch_id == b.id,
                    Enrollment.status == "ACTIVE",
                )
            )
            or 0
        )
        inv_tot, inv_paid = db.execute(
            select(
                func.coalesce(func.sum(Invoice.total_paise), 0),
                func.coalesce(func.sum(Invoice.paid_paise), 0),
            ).filter(
                Invoice.school_id == m.school_id,
                Invoice.branch_id == b.id,
                Invoice.document_status != "VOID",
            )
        ).one()
        expenses_p = (
            db.scalar(
                select(func.coalesce(func.sum(VehicleExpense.amount_paise), 0)).filter(
                    VehicleExpense.school_id == m.school_id,
                    VehicleExpense.branch_id == b.id,
                )
            )
            or 0
        )
        veh_cnt = (
            db.scalar(
                select(func.count(Vehicle.id)).filter(
                    Vehicle.school_id == m.school_id, Vehicle.branch_id == b.id
                )
            )
            or 0
        )
        inst_cnt = (
            db.scalar(
                select(func.count(Instructor.id)).filter(
                    Instructor.school_id == m.school_id, Instructor.branch_id == b.id
                )
            )
            or 0
        )
        les_tot = (
            db.scalar(
                select(func.count(ScheduledLesson.id)).filter(
                    ScheduledLesson.school_id == m.school_id,
                    ScheduledLesson.branch_id == b.id,
                )
            )
            or 0
        )
        les_comp = (
            db.scalar(
                select(func.count(ScheduledLesson.id)).filter(
                    ScheduledLesson.school_id == m.school_id,
                    ScheduledLesson.branch_id == b.id,
                    ScheduledLesson.status == "COMPLETED",
                )
            )
            or 0
        )
        sim_sess = (
            db.scalar(
                select(func.count(SimulatorSession.id))
                .join(
                    SimulatorBay,
                    (SimulatorBay.school_id == SimulatorSession.school_id)
                    & (SimulatorBay.id == SimulatorSession.bay_id),
                )
                .filter(
                    SimulatorSession.school_id == m.school_id,
                    SimulatorBay.branch_id == b.id,
                )
            )
            or 0
        )
        rows.append(
            {
                "branch_id": str(b.id),
                "code": b.code,
                "name": b.name,
                "active": b.active,
                "enquiries_count": int(enq_total),
                "converted_enquiries": int(enq_conv),
                "conversion_rate_pct": round((enq_conv / enq_total * 100.0), 1)
                if enq_total > 0
                else 0.0,
                "active_enrollments": int(active_enr),
                "invoiced_paise": int(inv_tot),
                "collected_paise": int(inv_paid),
                "receivables_paise": max(0, int(inv_tot) - int(inv_paid)),
                "operating_expenses_paise": int(expenses_p),
                "vehicles_count": int(veh_cnt),
                "instructors_count": int(inst_cnt),
                "lessons_total": int(les_tot),
                "lessons_completed": int(les_comp),
                "completion_rate_pct": round((les_comp / les_tot * 100.0), 1)
                if les_tot > 0
                else 0.0,
                "simulator_sessions": int(sim_sess),
            }
        )

    tot_enq = sum(r["enquiries_count"] for r in rows)
    tot_conv = sum(r["converted_enquiries"] for r in rows)
    tot_les = sum(r["lessons_total"] for r in rows)
    tot_comp = sum(r["lessons_completed"] for r in rows)
    return {
        "consolidated": {
            "enquiries_count": tot_enq,
            "converted_enquiries": tot_conv,
            "conversion_rate_pct": round((tot_conv / tot_enq * 100.0), 1)
            if tot_enq > 0
            else 0.0,
            "active_enrollments": sum(r["active_enrollments"] for r in rows),
            "invoiced_paise": sum(r["invoiced_paise"] for r in rows),
            "collected_paise": sum(r["collected_paise"] for r in rows),
            "receivables_paise": sum(r["receivables_paise"] for r in rows),
            "operating_expenses_paise": sum(r["operating_expenses_paise"] for r in rows),
            "completion_rate_pct": round((tot_comp / tot_les * 100.0), 1)
            if tot_les > 0
            else 0.0,
        },
        "branches": rows,
    }


def seed_multi_branch_demo(db: DB, school_id: UUID) -> dict:
    specs = [
        {
            "code": "KAKKANAD",
            "name": "Kakkanad — Main Branch",
            "is_primary": True,
            "address": "Seaport-Airport Rd, Kakkanad, Kochi",
            "lat": 10.0159,
            "lon": 76.3419,
            "service_areas": ["Kakkanad", "Infopark", "Vazhakkala"],
        },
        {
            "code": "EDAPPALLY",
            "name": "Edappally Branch",
            "is_primary": False,
            "address": "NH 66 Bypass, Edappally, Kochi",
            "lat": 10.0261,
            "lon": 76.3125,
            "service_areas": ["Edappally", "Palarivattom", "Kalamassery"],
        },
        {
            "code": "ALUVA",
            "name": "Aluva Branch",
            "is_primary": False,
            "address": "Bank Junction, Aluva, Ernakulam",
            "lat": 10.1004,
            "lon": 76.3570,
            "service_areas": ["Aluva", "Perumbavoor", "Angamaly"],
        },
    ]
    existing_main = db.scalar(
        select(Branch).filter_by(school_id=school_id, is_primary=True)
    )
    created_or_updated: list[Branch] = []
    for idx, sp in enumerate(specs):
        b = db.scalar(
            select(Branch).filter_by(school_id=school_id, code=sp["code"])
        )
        if b is None and idx == 0 and existing_main is not None:
            b = existing_main
            b.code = sp["code"]
        if b is None:
            b = Branch(
                school_id=school_id,
                code=sp["code"],
                name=sp["name"],
                is_primary=sp["is_primary"],
                address=sp["address"],
                lat=sp["lat"],
                lon=sp["lon"],
                service_areas=sp["service_areas"],
                available_categories=["car", "two_wheeler"],
                active=True,
            )
            db.add(b)
            db.flush()
        else:
            b.name = sp["name"]
            b.address = sp["address"]
            b.lat = sp["lat"]
            b.lon = sp["lon"]
            b.service_areas = sp["service_areas"]
        created_or_updated.append(b)

    # Distribute vehicles & instructors across the 3 branches deterministically
    vehs = db.scalars(
        select(Vehicle).filter_by(school_id=school_id).order_by(Vehicle.fleet_code)
    ).all()
    for i, v in enumerate(vehs):
        v.branch_id = created_or_updated[i % len(created_or_updated)].id

    insts = db.scalars(
        select(Instructor).filter_by(school_id=school_id).order_by(Instructor.id)
    ).all()
    for i, inst in enumerate(insts):
        primary_b = created_or_updated[i % len(created_or_updated)]
        inst.branch_id = primary_b.id
        # Assign multi-branch membership to Kakkanad & Edappally for first instructor
        for b_idx, br in enumerate(created_or_updated[: (2 if i == 0 else 1)]):
            bm = db.scalar(
                select(BranchMembership).filter_by(
                    school_id=school_id, branch_id=br.id, member_id=inst.member_id
                )
            )
            if bm is None:
                db.add(
                    BranchMembership(
                        school_id=school_id,
                        branch_id=br.id,
                        member_id=inst.member_id,
                        is_primary=(br.id == primary_b.id),
                        branch_role="instructor",
                        active=True,
                    )
                )

    return {"branches": [_serialize_branch(b) for b in created_or_updated]}


@router.post("/seed-demo")
def trigger_seed_demo(db: DB, m: Member, actor: Actor):
    _require_multi_branch(db, m.school_id)
    require(
        bool(roles(db, m) & {"owner", "admin"}),
        403,
        "Only owners or administrators can seed branch demo data",
    )
    res = seed_multi_branch_demo(db, m.school_id)
    audit(db, "branch.demo_seeded", m, actor, m.school_id)
    return res
