from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.storage.fixtures import store

client = TestClient(app)


def test_vahan_scenarios():
    store.reset()
    ok = client.get("/api/v1/vahan/vehicles/ZZ00XX0001")
    assert ok.status_code == 200
    assert ok.json()["synthetic"] is True
    assert ok.json()["vehicle_class"] == "LMV"

    bl = client.get("/api/v1/vahan/vehicles/ZZ00XX0003")
    assert bl.status_code == 200
    assert bl.json()["blacklisted"] is True

    inc = client.get("/api/v1/vahan/vehicles/ZZ00XX0004")
    assert inc.status_code == 200
    assert inc.json()["insurance_valid_upto"] is None

    assert client.get("/api/v1/vahan/vehicles/UNKNOWN99").status_code == 404


def test_sarathi_dl_ll_application_and_appointment():
    store.reset()
    dl = client.post(
        "/api/v1/sarathi/dl/lookup",
        json={"licence_number": "SYN-DL-2022-0001", "date_of_birth": "1998-05-14"},
    )
    assert dl.status_code == 200
    assert dl.json()["status"] == "ACTIVE"

    bad_dob = client.post(
        "/api/v1/sarathi/dl/lookup",
        json={"licence_number": "SYN-DL-2022-0001", "date_of_birth": "1990-01-01"},
    )
    assert bad_dob.status_code == 400

    ll = client.post(
        "/api/v1/sarathi/ll/lookup",
        json={"licence_number": "SYN-LL-2026-0001", "date_of_birth": "2004-09-12"},
    )
    assert ll.status_code == 200
    assert ll.json()["vehicle_categories"] == ["LMV"]

    assert client.get("/api/v1/sarathi/applications/SYN-APP-2026-001").status_code == 200
    assert client.get("/api/v1/sarathi/appointments/SYN-APT-2026-001").status_code == 200


def test_echallan_and_simulation_controls(monkeypatch):
    store.reset()
    ch = client.get("/api/v1/echallan/vehicles/ZZ00XX0002")
    assert ch.status_code == 200
    assert len(ch.json()["challans"]) == 2

    # Inject a new challan
    add = client.post(
        "/api/v1/simulation/challans",
        json={
            "challan_number": "SYN-CH-NEW-1",
            "registration_number": "ZZ00XX0001",
            "violation_timestamp": "2026-12-19T08:00:00Z",
            "offence_description": "Test offence",
        },
    )
    assert add.status_code == 201
    assert client.get("/api/v1/echallan/SYN-CH-NEW-1").status_code == 200

    # Fault simulation
    client.post("/api/v1/simulation/fault", json={"mode": "unavailable"})
    assert client.get("/api/v1/vahan/vehicles/ZZ00XX0001").status_code == 503

    # Reset restores clean state
    client.post("/api/v1/simulation/reset")
    assert client.get("/api/v1/vahan/vehicles/ZZ00XX0001").status_code == 200

    # Production blocks simulation controls
    monkeypatch.setattr(settings, "app_env", "production")
    assert client.post("/api/v1/simulation/reset").status_code == 403
