from hashlib import sha256
import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.pagination import paginate_scalars, resolve_sort
from app.core.permissions import Actor, Member, learner, roles
from app.core.security import audit, now, require
from app.db.models import Learner, TransportRecord, TransportSyncEvent
from app.db.session import DB
from app.integrations.morth import (
    TransportIntegrationError,
    TransportProvider,
    get_transport_provider,
)

router = APIRouter(prefix="/schools/{school_id}/transport")


def _require_staff(db: DB, m: Member) -> None:
    require(
        roles(db, m) & {"owner", "admin", "office"},
        403,
        "Transport integration access requires staff authorization",
    )


def _reconcile_record(
    db: Session,
    *,
    school_id: UUID,
    actor_member_id: UUID,
    record_type: str,
    external_key: str,
    source_type: str,
    source_provider: str,
    synthetic: bool,
    incoming: dict,
    learner_id: UUID | None = None,
) -> tuple[TransportRecord, str, list[str]]:
    """Idempotently upsert a normalized transport record without overwriting valid local fields with nulls."""
    existing = db.scalar(
        select(TransportRecord).filter_by(
            school_id=school_id, record_type=record_type, external_key=external_key
        )
    )
    payload_hash = sha256(
        json.dumps(incoming, sort_keys=True, default=str).encode()
    ).hexdigest()

    if not existing:
        rec = TransportRecord(
            school_id=school_id,
            record_type=record_type,
            external_key=external_key,
            learner_id=learner_id,
            source_type=source_type,
            source_provider=source_provider,
            synthetic=synthetic,
            normalized_data=incoming,
            response_hash=payload_hash,
            last_synced_at=now(),
            review_status="PENDING_REVIEW",
        )
        db.add(rec)
        db.flush()
        db.add(
            TransportSyncEvent(
                school_id=school_id,
                transport_record_id=rec.id,
                actor_member_id=actor_member_id,
                source_type=source_type,
                outcome="CREATED",
                changed_fields=sorted(incoming.keys()),
            )
        )
        return rec, "CREATED", sorted(incoming.keys())

    previous = dict(existing.normalized_data or {})
    merged = dict(previous)
    changed: list[str] = []
    for k, v in incoming.items():
        # Do not overwrite valid existing values with missing/null external values
        if v is None and previous.get(k) is not None:
            continue
        if previous.get(k) != v:
            merged[k] = v
            changed.append(k)

    existing.last_synced_at = now()
    existing.source_type = source_type
    existing.source_provider = source_provider
    existing.synthetic = synthetic
    if learner_id is not None and existing.learner_id is None:
        existing.learner_id = learner_id

    outcome = "UPDATED" if changed else "UNCHANGED"
    if changed:
        existing.normalized_data = merged
        existing.response_hash = payload_hash
        if existing.review_status == "ACCEPTED":
            existing.review_status = "PENDING_REVIEW"

    db.add(
        TransportSyncEvent(
            school_id=school_id,
            transport_record_id=existing.id,
            actor_member_id=actor_member_id,
            source_type=source_type,
            outcome=outcome,
            changed_fields=changed,
            previous_snapshot=previous if changed else None,
        )
    )
    return existing, outcome, changed


def _serialize_record(rec: TransportRecord) -> dict:
    return {
        "id": str(rec.id),
        "record_type": rec.record_type,
        "external_key": rec.external_key,
        "learner_id": str(rec.learner_id) if rec.learner_id else None,
        "source_type": rec.source_type,
        "source_provider": rec.source_provider,
        "synthetic": rec.synthetic,
        "normalized_data": rec.normalized_data,
        "last_synced_at": rec.last_synced_at,
        "review_status": rec.review_status,
        "reviewed_at": rec.reviewed_at,
    }


class VehicleLookupInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    registration_number: str = Field(min_length=4, max_length=20)


class LicenceLookupInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    licence_number: str = Field(min_length=4, max_length=32)
    date_of_birth: str = Field(min_length=8, max_length=16)
    learner_id: UUID | None = None


class TransportReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["ACCEPTED", "REJECTED"]
    apply_to_learner: bool = False


@router.get("/health")
def transport_health(db: DB, m: Member):
    _require_staff(db, m)
    provider: TransportProvider = get_transport_provider()
    try:
        res = provider.health()
        return {
            "available": True,
            "source_type": provider.source_type,
            "provider": provider.provider_name,
            "synthetic": True,
            "upstream": res,
        }
    except TransportIntegrationError as exc:
        return {
            "available": False,
            "source_type": provider.source_type,
            "provider": provider.provider_name,
            "synthetic": True,
            "error": str(exc),
        }


@router.post("/vahan/lookup")
def lookup_vehicle(
    data: VehicleLookupInput, db: DB, m: Member, actor: Actor
):
    _require_staff(db, m)
    provider = get_transport_provider()
    try:
        v = provider.lookup_vehicle(data.registration_number)
    except TransportIntegrationError as exc:
        raise HTTPException(exc.status_code, str(exc))

    rec, outcome, changed = _reconcile_record(
        db,
        school_id=m.school_id,
        actor_member_id=m.id,
        record_type="vehicle",
        external_key=v.registration_number,
        source_type=provider.source_type,
        source_provider=provider.provider_name,
        synthetic=v.synthetic,
        incoming=v.model_dump(),
    )
    audit(
        db,
        "transport.vahan_lookup",
        rec,
        actor,
        m.school_id,
        outcome=outcome,
        synthetic=v.synthetic,
    )
    return {"outcome": outcome, "changed_fields": changed, "record": _serialize_record(rec)}


@router.post("/sarathi/dl-lookup")
def lookup_dl(data: LicenceLookupInput, db: DB, m: Member, actor: Actor):
    _require_staff(db, m)
    if data.learner_id is not None:
        learner(db, m, data.learner_id)
    provider = get_transport_provider()
    try:
        dl = provider.lookup_driving_licence(data.licence_number, data.date_of_birth)
    except TransportIntegrationError as exc:
        raise HTTPException(exc.status_code, str(exc))

    rec, outcome, changed = _reconcile_record(
        db,
        school_id=m.school_id,
        actor_member_id=m.id,
        record_type="driving_licence",
        external_key=dl.licence_number,
        source_type=provider.source_type,
        source_provider=provider.provider_name,
        synthetic=dl.synthetic,
        incoming=dl.model_dump(),
        learner_id=data.learner_id,
    )
    audit(db, "transport.sarathi_dl_lookup", rec, actor, m.school_id, outcome=outcome)
    return {"outcome": outcome, "changed_fields": changed, "record": _serialize_record(rec)}


@router.post("/sarathi/ll-lookup")
def lookup_ll(data: LicenceLookupInput, db: DB, m: Member, actor: Actor):
    _require_staff(db, m)
    if data.learner_id is not None:
        learner(db, m, data.learner_id)
    provider = get_transport_provider()
    try:
        ll = provider.lookup_learner_licence(data.licence_number, data.date_of_birth)
    except TransportIntegrationError as exc:
        raise HTTPException(exc.status_code, str(exc))

    rec, outcome, changed = _reconcile_record(
        db,
        school_id=m.school_id,
        actor_member_id=m.id,
        record_type="learner_licence",
        external_key=ll.learner_licence_number,
        source_type=provider.source_type,
        source_provider=provider.provider_name,
        synthetic=ll.synthetic,
        incoming=ll.model_dump(),
        learner_id=data.learner_id,
    )
    audit(db, "transport.sarathi_ll_lookup", rec, actor, m.school_id, outcome=outcome)
    return {"outcome": outcome, "changed_fields": changed, "record": _serialize_record(rec)}


@router.get("/sarathi/applications/{application_id}")
def lookup_application(application_id: str, db: DB, m: Member, actor: Actor):
    _require_staff(db, m)
    provider = get_transport_provider()
    try:
        app_rec = provider.get_application_status(application_id)
    except TransportIntegrationError as exc:
        raise HTTPException(exc.status_code, str(exc))

    rec, outcome, changed = _reconcile_record(
        db,
        school_id=m.school_id,
        actor_member_id=m.id,
        record_type="application",
        external_key=app_rec.application_id,
        source_type=provider.source_type,
        source_provider=provider.provider_name,
        synthetic=app_rec.synthetic,
        incoming=app_rec.model_dump(),
    )
    audit(db, "transport.sarathi_application_sync", rec, actor, m.school_id, outcome=outcome)
    return {"outcome": outcome, "changed_fields": changed, "record": _serialize_record(rec)}


@router.get("/sarathi/appointments/{appointment_id}")
def lookup_appointment(appointment_id: str, db: DB, m: Member, actor: Actor):
    _require_staff(db, m)
    provider = get_transport_provider()
    try:
        apt = provider.get_appointment(appointment_id)
    except TransportIntegrationError as exc:
        raise HTTPException(exc.status_code, str(exc))

    rec, outcome, changed = _reconcile_record(
        db,
        school_id=m.school_id,
        actor_member_id=m.id,
        record_type="appointment",
        external_key=apt.appointment_id,
        source_type=provider.source_type,
        source_provider=provider.provider_name,
        synthetic=apt.synthetic,
        incoming=apt.model_dump(),
    )
    audit(db, "transport.sarathi_appointment_sync", rec, actor, m.school_id, outcome=outcome)
    return {"outcome": outcome, "changed_fields": changed, "record": _serialize_record(rec)}


@router.post("/echallan/sync")
def sync_challans(data: VehicleLookupInput, db: DB, m: Member, actor: Actor):
    _require_staff(db, m)
    provider = get_transport_provider()
    try:
        challans = provider.get_vehicle_challans(data.registration_number)
    except TransportIntegrationError as exc:
        raise HTTPException(exc.status_code, str(exc))

    synced = []
    for ch in challans:
        rec, outcome, _ = _reconcile_record(
            db,
            school_id=m.school_id,
            actor_member_id=m.id,
            record_type="challan",
            external_key=ch.challan_number,
            source_type=provider.source_type,
            source_provider=provider.provider_name,
            synthetic=ch.synthetic,
            incoming=ch.model_dump(),
        )
        synced.append({"outcome": outcome, "record": _serialize_record(rec)})
    return {"count": len(synced), "items": synced}


@router.get("/records")
def list_transport_records(
    db: DB,
    m: Member,
    record_type: str | None = Query(None),
    learner_id: UUID | None = Query(None),
    review_status: str | None = Query(None),
):
    _require_staff(db, m)
    stmt = select(TransportRecord).filter_by(school_id=m.school_id)
    if record_type:
        stmt = stmt.filter_by(record_type=record_type)
    if learner_id:
        stmt = stmt.filter_by(learner_id=learner_id)
    if review_status:
        stmt = stmt.filter_by(review_status=review_status)
    rows = db.scalars(stmt.order_by(TransportRecord.last_synced_at.desc()).limit(100)).all()
    return {"items": [_serialize_record(r) for r in rows]}


@router.get("/records/paged")
def list_transport_records_paged(
    db: DB,
    m: Member,
    q: str = Query("", max_length=120),
    record_type: str = Query("all"),
    review_status: str = Query("all"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
):
    _require_staff(db, m)
    stmt = select(TransportRecord).filter_by(school_id=m.school_id)
    if record_type != "all":
        stmt = stmt.filter_by(record_type=record_type)
    if review_status != "all":
        stmt = stmt.filter_by(review_status=review_status)
    if q.strip():
        stmt = stmt.filter(TransportRecord.external_key.ilike(f"%{q.strip()}%"))
    rows, meta = paginate_scalars(
        db,
        stmt.order_by(TransportRecord.last_synced_at.desc(), TransportRecord.id.desc()),
        page=page,
        page_size=page_size,
    )
    return {"items": [_serialize_record(r) for r in rows], **meta}


@router.post("/records/{record_id}/review")
def review_transport_record(
    record_id: UUID,
    data: TransportReviewInput,
    db: DB,
    m: Member,
    actor: Actor,
):
    _require_staff(db, m)
    rec = db.scalar(
        select(TransportRecord).filter_by(school_id=m.school_id, id=record_id)
    )
    require(rec is not None, 404, "Transport record unavailable")
    rec.review_status = data.status
    rec.reviewed_by_member_id = m.id
    rec.reviewed_at = now()
    if data.status == "ACCEPTED" and data.apply_to_learner and rec.learner_id:
        l_row = db.scalar(
            select(Learner).filter_by(school_id=m.school_id, member_id=rec.learner_id)
        )
        if l_row:
            status_val = str(rec.normalized_data.get("status", "")).lower()
            mapped = "active" if status_val == "active" else ("expired" if status_val == "expired" else None)
            if mapped and rec.record_type == "learner_licence":
                l_row.learner_licence_status = mapped
            elif mapped and rec.record_type == "driving_licence":
                l_row.driving_licence_status = mapped
    audit(
        db,
        "transport.record_reviewed",
        rec,
        actor,
        m.school_id,
        status=data.status,
        synthetic=rec.synthetic,
    )
    return {"ok": True, "record": _serialize_record(rec)}
