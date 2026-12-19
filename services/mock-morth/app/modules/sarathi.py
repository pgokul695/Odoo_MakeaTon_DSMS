from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.storage.fixtures import store

router = APIRouter(prefix="/sarathi", tags=["SARATHI (Synthetic)"])


class LicenceLookupRequest(BaseModel):
    licence_number: str
    date_of_birth: str


@router.post("/dl/lookup")
def lookup_driving_licence(data: LicenceLookupRequest):
    store.check_fault()
    key = data.licence_number.strip().upper()
    rec = store.driving_licences.get(key)
    if not rec:
        raise HTTPException(404, "Synthetic driving licence fixture unavailable")
    if rec["dob"] != data.date_of_birth.strip():
        raise HTTPException(400, "Date of birth does not match synthetic record")
    return {**rec, "synthetic": True, "source": "MOCK_MORTH_SARATHI"}


@router.post("/ll/lookup")
def lookup_learner_licence(data: LicenceLookupRequest):
    store.check_fault()
    key = data.licence_number.strip().upper()
    rec = store.learner_licences.get(key)
    if not rec:
        raise HTTPException(404, "Synthetic learner licence fixture unavailable")
    if rec["dob"] != data.date_of_birth.strip():
        raise HTTPException(400, "Date of birth does not match synthetic record")
    return {**rec, "synthetic": True, "source": "MOCK_MORTH_SARATHI_SIM"}


@router.get("/applications/{application_id}")
def get_application(application_id: str):
    store.check_fault()
    key = application_id.strip().upper()
    rec = store.applications.get(key)
    if not rec:
        raise HTTPException(404, "Synthetic application fixture unavailable")
    return {**rec, "synthetic": True, "source": "MOCK_MORTH_SARATHI_SIM"}


@router.get("/appointments/{appointment_id}")
def get_appointment(appointment_id: str):
    store.check_fault()
    key = appointment_id.strip().upper()
    rec = store.appointments.get(key)
    if not rec:
        raise HTTPException(404, "Synthetic appointment fixture unavailable")
    return {**rec, "synthetic": True, "source": "MOCK_MORTH_SARATHI_SIM"}
