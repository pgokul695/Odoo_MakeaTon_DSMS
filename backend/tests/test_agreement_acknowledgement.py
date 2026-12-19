from sqlalchemy import select

from app.db.models import School
from tests.test_foundation import login


def _create_enrollment(
    client, school_id: str, learner_name_substr: str = "Arya", course_index: int = 0
) -> dict:
    courses = client.get(f"/api/v1/schools/{school_id}/courses").json()["items"]
    learners = client.get(f"/api/v1/schools/{school_id}/learners").json()
    learner = next(l for l in learners if learner_name_substr in l["name"])
    for course in courses[course_index:]:
        res = client.post(
            f"/api/v1/schools/{school_id}/enrollments",
            json={"learner_id": learner["id"], "course_id": course["id"]},
        )
        if res.status_code == 201:
            return res.json()
        assert res.status_code == 409, res.text
    raise AssertionError(f"No available course for {learner_name_substr}")


def test_agreement_template_and_detail_metadata(client, db):
    s1 = login(client, "owner", "firstgear")
    tpl = client.get(f"/api/v1/schools/{s1['id']}/enrollments/agreement-template")
    assert tpl.status_code == 200
    tpl_body = tpl.json()
    assert tpl_body["agreement_version"]
    assert "terms_text" in tpl_body and len(tpl_body["terms_text"]) > 20

    enr = _create_enrollment(client, s1["id"], "Dev")
    detail = client.get(f"/api/v1/schools/{s1['id']}/enrollments/{enr['id']}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["learner_name"]
    assert body["applicable_agreement"]["agreement_version"] == tpl_body["agreement_version"]


def test_agreement_validation_and_in_person_recording(client, db):
    s1 = login(client, "owner", "firstgear")
    enr = _create_enrollment(client, s1["id"], "Dev")
    detail = client.get(f"/api/v1/schools/{s1['id']}/enrollments/{enr['id']}").json()
    version = detail["applicable_agreement"]["agreement_version"]

    # Missing accepted_terms -> 422
    r_missing = client.post(
        f"/api/v1/schools/{s1['id']}/enrollments/{enr['id']}/agreement",
        json={"signature_name": "Dev Firstgear", "agreement_version": version},
    )
    assert r_missing.status_code == 422

    # accepted_terms=False -> 422
    r_false = client.post(
        f"/api/v1/schools/{s1['id']}/enrollments/{enr['id']}/agreement",
        json={
            "signature_name": "Dev Firstgear",
            "agreement_version": version,
            "accepted_terms": False,
            "acknowledgement_method": "in_person_recorded",
            "signer_relationship": "self",
        },
    )
    assert r_false.status_code == 422

    # Stale agreement_version -> 409
    r_stale = client.post(
        f"/api/v1/schools/{s1['id']}/enrollments/{enr['id']}/agreement",
        json={
            "signature_name": "Dev Firstgear",
            "agreement_version": "v0-stale",
            "accepted_terms": True,
            "acknowledgement_method": "in_person_recorded",
            "signer_relationship": "self",
        },
    )
    assert r_stale.status_code == 409

    # Staff cannot impersonate learner_electronic -> 403
    r_impersonate = client.post(
        f"/api/v1/schools/{s1['id']}/enrollments/{enr['id']}/agreement",
        json={
            "signature_name": "Dev Firstgear",
            "agreement_version": version,
            "accepted_terms": True,
            "acknowledgement_method": "learner_electronic",
            "signer_relationship": "self",
        },
    )
    assert r_impersonate.status_code == 403

    # Owner records in-person acknowledgement -> 201
    r_ok = client.post(
        f"/api/v1/schools/{s1['id']}/enrollments/{enr['id']}/agreement",
        json={
            "signature_name": "Dev Firstgear",
            "agreement_version": version,
            "accepted_terms": True,
            "acknowledgement_method": "in_person_recorded",
            "signer_relationship": "self",
            "notes": "Signed paper form at front desk",
        },
    )
    assert r_ok.status_code == 201, r_ok.text
    ack = r_ok.json()
    assert ack["signature_name"] == "Dev Firstgear"
    assert ack["agreement_version"] == version
    assert ack["acknowledgement_method"] == "in_person_recorded"
    assert ack["signer_relationship"] == "self"
    assert ack["recorded_by_name"]

    # Duplicate acknowledgement -> 409
    r_dup = client.post(
        f"/api/v1/schools/{s1['id']}/enrollments/{enr['id']}/agreement",
        json={
            "signature_name": "Dev Firstgear",
            "agreement_version": version,
            "accepted_terms": True,
            "acknowledgement_method": "in_person_recorded",
            "signer_relationship": "self",
        },
    )
    assert r_dup.status_code == 409

    # Persisted on GET /enrollments/{id} with human-readable history
    after = client.get(f"/api/v1/schools/{s1['id']}/enrollments/{enr['id']}").json()
    assert after["agreement"]["signature_name"] == "Dev Firstgear"
    assert after["agreement"]["acknowledgement_method"] == "in_person_recorded"
    assert any("accepted in person" in (h["note"] or "") for h in after["status_history"])

    # Cross-school access denied
    hilltop = db.scalar(select(School).filter_by(slug="hilltop"))
    r_cross = client.post(
        f"/api/v1/schools/{hilltop.id}/enrollments/{enr['id']}/agreement",
        json={
            "signature_name": "Dev Firstgear",
            "agreement_version": version,
            "accepted_terms": True,
            "acknowledgement_method": "in_person_recorded",
            "signer_relationship": "self",
        },
    )
    assert r_cross.status_code == 403


def test_learner_and_parent_electronic_acknowledgement(client, db):
    s1 = login(client, "owner", "firstgear")
    arya_enr = _create_enrollment(client, s1["id"], "Arya")
    dev_enr = _create_enrollment(client, s1["id"], "Dev")
    version = client.get(
        f"/api/v1/schools/{s1['id']}/enrollments/agreement-template"
    ).json()["agreement_version"]

    # Learner (Arya) signs her own enrollment electronically
    login(client, "arya", "firstgear")
    r_self = client.post(
        f"/api/v1/schools/{s1['id']}/enrollments/{arya_enr['id']}/agreement",
        json={
            "signature_name": "Arya Firstgear",
            "agreement_version": version,
            "accepted_terms": True,
            "acknowledgement_method": "learner_electronic",
            "signer_relationship": "self",
        },
    )
    assert r_self.status_code == 201, r_self.text
    assert r_self.json()["acknowledgement_method"] == "learner_electronic"

    # Learner cannot sign another learner's enrollment
    r_other = client.post(
        f"/api/v1/schools/{s1['id']}/enrollments/{dev_enr['id']}/agreement",
        json={
            "signature_name": "Arya Firstgear",
            "agreement_version": version,
            "accepted_terms": True,
            "acknowledgement_method": "learner_electronic",
            "signer_relationship": "self",
        },
    )
    assert r_other.status_code in (403, 404)

    # Parent (Maya) signs linked learner (Arya)'s second enrollment electronically
    s1 = login(client, "owner", "firstgear")
    arya_enr2 = _create_enrollment(client, s1["id"], "Arya")
    learners = client.get(f"/api/v1/schools/{s1['id']}/learners").json()
    arya = next(l for l in learners if "Arya" in l["name"])
    members = client.get(f"/api/v1/schools/{s1['id']}/members").json()
    maya = next(m for m in members if "maya" in m["email"])
    assert (
        client.put(
            f"/api/v1/schools/{s1['id']}/learners/{arya['id']}/guardians/{maya['id']}",
            json={
                "active": True,
                "relationship_type": "parent",
                "can_manage_enrollment": True,
            },
        ).status_code
        == 200
    )
    login(client, "maya", "firstgear")
    r_parent = client.post(
        f"/api/v1/schools/{s1['id']}/enrollments/{arya_enr2['id']}/agreement",
        json={
            "signature_name": "Maya Firstgear",
            "agreement_version": version,
            "accepted_terms": True,
            "acknowledgement_method": "parent_electronic",
            "signer_relationship": "parent",
        },
    )
    assert r_parent.status_code == 201, r_parent.text
    assert r_parent.json()["acknowledgement_method"] == "parent_electronic"
    assert r_parent.json()["signer_relationship"] == "parent"
