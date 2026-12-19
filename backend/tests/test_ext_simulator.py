from datetime import timedelta

from app.core.security import now
from tests.test_foundation import login


def test_simulator_extension_lifecycle_and_conflict_checks(client, db):
    s1 = login(client, "owner", "firstgear")

    # Disabled by default -> 403
    r_dis = client.get(f"/api/v1/schools/{s1['id']}/simulators/bays")
    assert r_dis.status_code == 403

    # Enable simulator extension
    r_en = client.put(
        f"/api/v1/schools/{s1['id']}/extensions/simulator",
        json={"enabled": True},
    )
    assert r_en.status_code == 200

    # Create bay
    r_bay = client.post(
        f"/api/v1/schools/{s1['id']}/simulators/bays",
        json={"code": "SIM-01", "name": "Car Sim Bay 1", "vehicle_category": "car"},
    )
    assert r_bay.status_code == 201, r_bay.text
    bay_id = r_bay.json()["id"]

    # Schedule session
    learners = client.get(f"/api/v1/schools/{s1['id']}/learners").json()
    arya = next(l for l in learners if "Arya" in l["name"])
    dev = next(l for l in learners if "Dev" in l["name"])
    t0 = now() + timedelta(days=1)
    t1 = t0 + timedelta(minutes=45)

    r_sess = client.post(
        f"/api/v1/schools/{s1['id']}/simulators/sessions",
        json={
            "bay_id": bay_id,
            "learner_id": arya["id"],
            "scheduled_start": t0.isoformat(),
            "scheduled_end": t1.isoformat(),
        },
    )
    assert r_sess.status_code == 201, r_sess.text
    sess_id = r_sess.json()["id"]

    # Overlapping bay booking rejected -> 409
    r_conf = client.post(
        f"/api/v1/schools/{s1['id']}/simulators/sessions",
        json={
            "bay_id": bay_id,
            "learner_id": dev["id"],
            "scheduled_start": (t0 + timedelta(minutes=15)).isoformat(),
            "scheduled_end": (t1 + timedelta(minutes=15)).isoformat(),
        },
    )
    assert r_conf.status_code == 409

    # Complete with competency score
    r_comp = client.patch(
        f"/api/v1/schools/{s1['id']}/simulators/sessions/{sess_id}",
        json={"status": "COMPLETED", "competency_score": 88},
    )
    assert r_comp.status_code == 200
    assert r_comp.json()["competency_score"] == 88

    # Cross-school isolated
    s2 = login(client, "owner", "hilltop")
    assert client.get(f"/api/v1/schools/{s1['id']}/simulators/bays").status_code == 403
    assert client.get(f"/api/v1/schools/{s2['id']}/simulators/bays").status_code == 403
