from fastapi import APIRouter, HTTPException

from app.storage.fixtures import store

router = APIRouter(prefix="/echallan", tags=["eChallan (Synthetic)"])


@router.get("/vehicles/{registration_number}")
def list_vehicle_challans(registration_number: str):
    store.check_fault()
    key = registration_number.strip().upper()
    if key not in store.vehicles and key not in store.challans_by_vehicle:
        raise HTTPException(404, "Synthetic vehicle fixture unavailable")
    items = store.challans_by_vehicle.get(key, [])
    return {
        "registration_number": key,
        "synthetic": True,
        "source": "MOCK_MORTH_ECHALLAN",
        "challans": items,
    }


@router.get("/{challan_number}")
def get_challan(challan_number: str):
    store.check_fault()
    key = challan_number.strip().upper()
    for items in store.challans_by_vehicle.values():
        for ch in items:
            if ch["challan_number"] == key:
                return {**ch, "synthetic": True, "source": "MOCK_MORTH_ECHALLAN"}
    raise HTTPException(404, "Synthetic challan fixture unavailable")
