from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.config import settings
from app.storage.fixtures import store

router = APIRouter(prefix="/simulation", tags=["Simulation Controls (Dev Only)"])


def _require_dev():
    if settings.app_env == "production" or not settings.simulation_enabled:
        raise HTTPException(403, "Simulation controls are disabled in this environment")


class FaultModeInput(BaseModel):
    mode: Literal["none", "timeout", "server_error", "unavailable"]


class VehiclePatch(BaseModel):
    insurance_valid_upto: str | None = None
    puc_valid_upto: str | None = None
    vehicle_status: str | None = None
    blacklisted: bool | None = None


class ChallanCreate(BaseModel):
    challan_number: str
    registration_number: str
    violation_timestamp: str
    violation_location: str | None = None
    offence_code: str = "MVA-177"
    offence_description: str
    issuing_authority: str = "Traffic Police (Synthetic)"
    amount_paise: int = 50000
    status: str = "PENDING"


class ApplicationPatch(BaseModel):
    status: str | None = None
    test_result: str | None = None


@router.post("/reset")
def reset_fixtures():
    _require_dev()
    store.reset()
    return {"ok": True, "message": "Synthetic fixtures reset"}


@router.post("/fault")
def set_fault_mode(data: FaultModeInput):
    _require_dev()
    store.fault_mode = data.mode
    return {"ok": True, "fault_mode": store.fault_mode}


@router.patch("/vehicles/{registration_number}")
def update_vehicle(registration_number: str, data: VehiclePatch):
    _require_dev()
    key = registration_number.strip().upper()
    v = store.vehicles.get(key)
    if not v:
        raise HTTPException(404, "Vehicle fixture unavailable")
    for field in data.model_fields_set:
        v[field] = getattr(data, field)
    return v


@router.post("/challans", status_code=201)
def add_challan(data: ChallanCreate):
    _require_dev()
    reg = data.registration_number.strip().upper()
    items = store.challans_by_vehicle.setdefault(reg, [])
    rec = data.model_dump()
    rec["registration_number"] = reg
    rec["challan_number"] = data.challan_number.strip().upper()
    rec["payment_reference"] = None
    rec["court_status"] = None
    items.append(rec)
    return rec


@router.patch("/applications/{application_id}")
def update_application(application_id: str, data: ApplicationPatch):
    _require_dev()
    key = application_id.strip().upper()
    app_rec = store.applications.get(key)
    if not app_rec:
        raise HTTPException(404, "Application fixture unavailable")
    for field in data.model_fields_set:
        app_rec[field] = getattr(data, field)
    return app_rec
