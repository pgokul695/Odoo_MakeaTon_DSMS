from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.core.capabilities import effective_permissions
from app.core.pagination import paginate_scalars
from app.core.permissions import Actor, Member, roles
from app.core.security import audit, lock, require
from app.db.models import (
    Enrollment,
    Instructor,
    Learner,
    Membership,
    SchoolExtension,
    SimulatorBay,
    SimulatorSession,
    User,
)
from app.db.session import DB

router = APIRouter(prefix="/schools/{school_id}/simulators")


def _require_simulator_enabled(db: DB, school_id: UUID) -> None:
    ext = db.scalar(
        select(SchoolExtension).filter_by(
            school_id=school_id, extension_id="simulator", enabled=True
        )
    )
    require(ext is not None, 403, "Simulator Management extension is not enabled for this school")


def _require_sim_perm(db: DB, m: Member, perm: str) -> None:
    _require_simulator_enabled(db, m.school_id)
    perms = effective_permissions(db, m)
    r = roles(db, m)
    if perm in perms or bool(r & {"owner", "admin", "office"}):
        return
    if perm == "simulator.read" and bool(r & {"instructor", "student"}):
        return
    require(False, 403, "Insufficient simulator permissions")


class BayCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=2, max_length=32)
    name: str = Field(min_length=2, max_length=120)
    vehicle_category: Literal["car", "two_wheeler", "heavy_vehicle"] = "car"
    branch_id: UUID | None = None
    notes: str | None = Field(None, max_length=300)


class BayUpdateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(None, min_length=2, max_length=120)
    status: Literal["ACTIVE", "MAINTENANCE", "INACTIVE"] | None = None
    branch_id: UUID | None = None
    notes: str | None = Field(None, max_length=300)


class SessionCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bay_id: UUID
    learner_id: UUID
    enrollment_id: UUID | None = None
    instructor_id: UUID | None = None
    scheduled_start: datetime
    scheduled_end: datetime
    notes: str | None = Field(None, max_length=500)


class SessionUpdateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["COMPLETED", "CANCELLED", "NO_SHOW"] | None = None
    competency_score: int | None = Field(None, ge=0, le=100)
    notes: str | None = Field(None, max_length=500)


@router.get("/bays")
def list_bays(
    db: DB,
    m: Member,
    branch_id: UUID | None = Query(None),
):
    from app.modules.branches import resolve_branch_filter

    _require_sim_perm(db, m, "simulator.read")
    stmt = select(SimulatorBay).filter_by(school_id=m.school_id)
    branch_ids = resolve_branch_filter(db, m, branch_id)
    if branch_ids is not None:
        stmt = stmt.filter(SimulatorBay.branch_id.in_(branch_ids))
    rows = db.scalars(stmt.order_by(SimulatorBay.code.asc())).all()
    return {
        "items": [
            {
                "id": str(b.id),
                "code": b.code,
                "name": b.name,
                "vehicle_category": b.vehicle_category,
                "status": b.status,
                "branch_id": str(b.branch_id) if b.branch_id else None,
                "notes": b.notes,
                "created": b.created,
            }
            for b in rows
        ]
    }


@router.post("/bays", status_code=201)
def create_bay(data: BayCreateInput, db: DB, m: Member, actor: Actor):
    _require_sim_perm(db, m, "simulator.manage")
    code = data.code.strip().upper()
    existing = db.scalar(
        select(SimulatorBay).filter_by(school_id=m.school_id, code=code)
    )
    require(existing is None, 409, f"Simulator bay {code} already exists")
    bay = SimulatorBay(
        school_id=m.school_id,
        branch_id=data.branch_id,
        code=code,
        name=data.name.strip(),
        vehicle_category=data.vehicle_category,
        status="ACTIVE",
        notes=data.notes,
    )
    db.add(bay)
    db.flush()
    audit(db, "simulator.bay_created", bay, actor, m.school_id, code=code)
    return {"id": str(bay.id), "code": bay.code, "status": bay.status}


@router.patch("/bays/{bay_id}")
def update_bay(bay_id: UUID, data: BayUpdateInput, db: DB, m: Member, actor: Actor):
    _require_sim_perm(db, m, "simulator.manage")
    bay = db.scalar(select(SimulatorBay).filter_by(school_id=m.school_id, id=bay_id))
    require(bay is not None, 404, "Simulator bay not found")
    for field in data.model_fields_set:
        setattr(bay, field, getattr(data, field))
    audit(db, "simulator.bay_updated", bay, actor, m.school_id, status=bay.status)
    return {"ok": True, "status": bay.status}


@router.get("/sessions")
def list_sessions(
    db: DB,
    m: Member,
    bay_id: UUID | None = Query(None),
    learner_id: UUID | None = Query(None),
    branch_id: UUID | None = Query(None),
    status: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
):
    from app.modules.branches import resolve_branch_filter

    _require_sim_perm(db, m, "simulator.read")
    stmt = select(SimulatorSession).filter(SimulatorSession.school_id == m.school_id)
    r = roles(db, m)
    if not (r & {"owner", "admin", "office", "instructor"}) and "student" in r:
        stmt = stmt.filter(SimulatorSession.learner_id == m.id)
    else:
        branch_ids = resolve_branch_filter(db, m, branch_id)
        if branch_ids is not None:
            bay_ids_subq = select(SimulatorBay.id).filter(
                SimulatorBay.school_id == m.school_id,
                SimulatorBay.branch_id.in_(branch_ids),
            )
            stmt = stmt.filter(SimulatorSession.bay_id.in_(bay_ids_subq))
    if bay_id is not None:
        stmt = stmt.filter(SimulatorSession.bay_id == bay_id)
    if learner_id is not None:
        stmt = stmt.filter(SimulatorSession.learner_id == learner_id)
    if status:
        stmt = stmt.filter(SimulatorSession.status == status)
    rows, meta = paginate_scalars(
        db, stmt.order_by(SimulatorSession.scheduled_start.desc()), page=page, page_size=page_size
    )
    bays = {
        b.id: b
        for b in db.scalars(select(SimulatorBay).filter_by(school_id=m.school_id)).all()
    }
    learners_map = {
        mem.id: u.name
        for mem, u in db.execute(
            select(Membership, User)
            .join(User, User.id == Membership.user_id)
            .filter(Membership.school_id == m.school_id)
        ).all()
    }
    return {
        "items": [
            {
                "id": str(s.id),
                "bay_id": str(s.bay_id),
                "bay_name": bays[s.bay_id].name if s.bay_id in bays else None,
                "bay_code": bays[s.bay_id].code if s.bay_id in bays else None,
                "learner_id": str(s.learner_id),
                "learner_name": learners_map.get(s.learner_id),
                "enrollment_id": str(s.enrollment_id) if s.enrollment_id else None,
                "instructor_id": str(s.instructor_id) if s.instructor_id else None,
                "instructor_name": learners_map.get(s.instructor_id) if s.instructor_id else None,
                "scheduled_start": s.scheduled_start,
                "scheduled_end": s.scheduled_end,
                "status": s.status,
                "competency_score": s.competency_score,
                "notes": s.notes,
            }
            for s in rows
        ],
        **meta,
    }


@router.post("/sessions", status_code=201)
def create_session(data: SessionCreateInput, db: DB, m: Member, actor: Actor):
    _require_sim_perm(db, m, "simulator.manage")
    require(data.scheduled_end > data.scheduled_start, 422, "Session end must be after start")
    bay = db.scalar(select(SimulatorBay).filter_by(school_id=m.school_id, id=data.bay_id))
    require(bay is not None, 404, "Simulator bay not found")
    require(bay.status == "ACTIVE", 409, f"Simulator bay {bay.code} is {bay.status}")

    lr = db.scalar(select(Learner).filter_by(school_id=m.school_id, member_id=data.learner_id))
    require(lr is not None, 404, "Learner not found")
    if data.enrollment_id is not None:
        enr = db.scalar(
            select(Enrollment).filter_by(
                school_id=m.school_id, id=data.enrollment_id, learner_id=data.learner_id
            )
        )
        require(enr is not None, 404, "Enrollment not found for learner")
    if data.instructor_id is not None:
        inst = db.scalar(
            select(Instructor).filter_by(school_id=m.school_id, member_id=data.instructor_id)
        )
        require(inst is not None, 404, "Instructor not found")

    lock(db, f"sim_bay:{bay.id}")
    bay_conflict = db.scalar(
        select(SimulatorSession).filter(
            SimulatorSession.school_id == m.school_id,
            SimulatorSession.bay_id == bay.id,
            SimulatorSession.status == "SCHEDULED",
            SimulatorSession.scheduled_start < data.scheduled_end,
            SimulatorSession.scheduled_end > data.scheduled_start,
        )
    )
    require(bay_conflict is None, 409, f"Simulator bay {bay.code} is already booked in this window")

    learner_conflict = db.scalar(
        select(SimulatorSession).filter(
            SimulatorSession.school_id == m.school_id,
            SimulatorSession.learner_id == data.learner_id,
            SimulatorSession.status == "SCHEDULED",
            SimulatorSession.scheduled_start < data.scheduled_end,
            SimulatorSession.scheduled_end > data.scheduled_start,
        )
    )
    require(learner_conflict is None, 409, "Learner already has a simulator session in this window")

    if data.instructor_id is not None:
        inst_conflict = db.scalar(
            select(SimulatorSession).filter(
                SimulatorSession.school_id == m.school_id,
                SimulatorSession.instructor_id == data.instructor_id,
                SimulatorSession.status == "SCHEDULED",
                SimulatorSession.scheduled_start < data.scheduled_end,
                SimulatorSession.scheduled_end > data.scheduled_start,
            )
        )
        require(inst_conflict is None, 409, "Instructor is already assigned to a simulator session in this window")

    sess = SimulatorSession(
        school_id=m.school_id,
        bay_id=bay.id,
        learner_id=data.learner_id,
        enrollment_id=data.enrollment_id,
        instructor_id=data.instructor_id,
        scheduled_start=data.scheduled_start,
        scheduled_end=data.scheduled_end,
        status="SCHEDULED",
        notes=data.notes,
    )
    db.add(sess)
    db.flush()
    audit(db, "simulator.session_scheduled", sess, actor, m.school_id, bay_code=bay.code)
    return {"id": str(sess.id), "status": sess.status}


@router.patch("/sessions/{session_id}")
def update_session(
    session_id: UUID, data: SessionUpdateInput, db: DB, m: Member, actor: Actor
):
    _require_sim_perm(db, m, "simulator.manage")
    sess = db.scalar(
        select(SimulatorSession).filter_by(school_id=m.school_id, id=session_id)
    )
    require(sess is not None, 404, "Simulator session not found")
    if data.status is not None:
        require(
            sess.status == "SCHEDULED",
            409,
            f"Cannot update session in status {sess.status}",
        )
        sess.status = data.status
    if data.competency_score is not None:
        sess.competency_score = data.competency_score
    if data.notes is not None:
        sess.notes = data.notes
    audit(db, "simulator.session_updated", sess, actor, m.school_id, status=sess.status)
    return {"ok": True, "status": sess.status, "competency_score": sess.competency_score}


@router.get("/analytics")
def simulator_analytics(db: DB, m: Member, branch_id: UUID | None = Query(None)):
    from app.modules.branches import resolve_branch_filter

    _require_sim_perm(db, m, "simulator.read")
    bays_stmt = select(SimulatorBay).filter_by(school_id=m.school_id)
    branch_ids = resolve_branch_filter(db, m, branch_id)
    if branch_ids is not None:
        bays_stmt = bays_stmt.filter(SimulatorBay.branch_id.in_(branch_ids))
    bays = db.scalars(bays_stmt.order_by(SimulatorBay.code.asc())).all()
    bay_ids = [b.id for b in bays]
    sessions = (
        db.scalars(
            select(SimulatorSession).filter(
                SimulatorSession.school_id == m.school_id,
                SimulatorSession.bay_id.in_(bay_ids),
            )
        ).all()
        if bay_ids
        else []
    )
    scores = [s.competency_score for s in sessions if s.competency_score is not None]
    per_bay = []
    for b in bays:
        b_sess = [s for s in sessions if s.bay_id == b.id]
        comp = sum(1 for s in b_sess if s.status == "COMPLETED")
        sched = sum(1 for s in b_sess if s.status == "SCHEDULED")
        canc = sum(1 for s in b_sess if s.status in ("CANCELLED", "NO_SHOW"))
        per_bay.append(
            {
                "bay_id": str(b.id),
                "code": b.code,
                "name": b.name,
                "status": b.status,
                "completed_sessions": comp,
                "scheduled_sessions": sched,
                "cancelled_sessions": canc,
                "total_sessions": len(b_sess),
            }
        )
    return {
        "total_bays": len(bays),
        "active_bays": sum(1 for b in bays if b.status == "ACTIVE"),
        "maintenance_bays": sum(1 for b in bays if b.status == "MAINTENANCE"),
        "total_sessions": len(sessions),
        "scheduled_sessions": sum(1 for s in sessions if s.status == "SCHEDULED"),
        "completed_sessions": sum(1 for s in sessions if s.status == "COMPLETED"),
        "cancelled_sessions": sum(1 for s in sessions if s.status in ("CANCELLED", "NO_SHOW")),
        "avg_competency_score": round(sum(scores) / len(scores), 1) if scores else None,
        "bays": per_bay,
    }
