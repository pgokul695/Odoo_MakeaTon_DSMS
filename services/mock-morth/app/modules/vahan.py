from fastapi import APIRouter, HTTPException

from app.storage.fixtures import store

router = APIRouter(prefix="/vahan", tags=["VAHAN (Synthetic)"])


@router.get("/vehicles/{registration_number}")
def lookup_vehicle(registration_number: str):
    store.check_fault()
    key = registration_number.strip().upper()
    record = store.vehicles.get(key)
    if not record:
        raise HTTPException(404, "Synthetic vehicle fixture unavailable")
    return {**record, "synthetic": True, "source": "MOCK_MORTH_VAHAN"}
