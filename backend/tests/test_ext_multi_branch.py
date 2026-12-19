from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.db.models import (
    Branch,
    BranchMembership,
    Enrollment,
    Learner,
    Role,
    ScheduledLesson,
    Membership,
    User,
    Vehicle,
)
from app.modules.branches import seed_multi_branch_demo
from tests.test_foundation import login


def test_multi_branch_operations_permissions_transfers_and_analytics(client, db):
    s1 = login(client, "owner", "firstgear")
    school_id = s1["id"]

    # 1. Disabled -> 403
    assert client.get(f"/api/v1/schools/{school_id}/branches").status_code == 403
    assert client.get(f"/api/v1/schools/{school_id}/branches/analytics").status_code == 403

    # 2. Enable multi_branch
    assert (
        client.put(
            f"/api/v1/schools/{school_id}/extensions/multi_branch",
            json={"enabled": True},
        ).status_code
        == 200
    )

    # 3. Seed demo branches via internal helper (no public seed endpoint)
    assert client.post(f"/api/v1/schools/{school_id}/branches/seed-demo").status_code in (404, 405)
    seed_multi_branch_demo(db, school_id)
    db.commit()

    branches_res = client.get(f"/api/v1/schools/{school_id}/branches")
    assert branches_res.status_code == 200, branches_res.text
    branches = branches_res.json()["items"]
    names = {b["name"] for b in branches}
    assert "Kakkanad — Main Branch" in names
    assert "Edappally Branch" in names
    assert "Aluva Branch" in names

    kakkanad = next(b for b in branches if b["name"] == "Kakkanad — Main Branch")
    edappally = next(b for b in branches if b["name"] == "Edappally Branch")
    aluva = next(b for b in branches if b["name"] == "Aluva Branch")

    # 4. Create custom branch & test deactivation protection
    custom_res = client.post(
        f"/api/v1/schools/{school_id}/branches",
        json={
            "code": "VYT",
            "name": "Vyttila Hub",
            "address": "Vyttila Mobility Hub, Kochi",
            "lat": 9.9673,
            "lon": 76.3183,
            "available_categories": ["car"],
        },
    )
    assert custom_res.status_code == 201, custom_res.text
    vyttila = custom_res.json()

    # Empty custom branch can be deactivated
    deact_ok = client.patch(
        f"/api/v1/schools/{school_id}/branches/{vyttila['id']}",
        json={"active": False},
    )
    assert deact_ok.status_code == 200, deact_ok.text
    assert deact_ok.json()["active"] is False

    # Branch with active vehicles or enrollments cannot be deactivated (409)
    has_active = db.scalar(
        select(Vehicle).where(Vehicle.school_id == school_id, Vehicle.branch_id == kakkanad["id"])
    ) or db.scalar(
        select(Enrollment).where(
            Enrollment.school_id == school_id, Enrollment.branch_id == kakkanad["id"]
        )
    )
    if has_active:
        deact_blocked = client.patch(
            f"/api/v1/schools/{school_id}/branches/{kakkanad['id']}",
            json={"active": False},
        )
        assert deact_blocked.status_code == 409, deact_blocked.text

    # 5. Vehicle branch transfer & conflict check
    vehicle = db.scalar(
        select(Vehicle).where(Vehicle.school_id == school_id, Vehicle.operational_status != "retired")
    )
    assert vehicle is not None
    target_branch_id = edappally["id"] if str(vehicle.branch_id) != edappally["id"] else aluva["id"]
    transfer_v = client.post(
        f"/api/v1/schools/{school_id}/branches/vehicles/{vehicle.id}/transfer",
        json={
            "to_branch_id": target_branch_id,
            "odometer_km": 12500,
            "notes": "Rebalancing fleet",
        },
    )
    assert transfer_v.status_code == 200, transfer_v.text
    assert transfer_v.json()["branch_id"] == target_branch_id
    db.expire_all()
    assert str(db.get(Vehicle, vehicle.id).branch_id) == target_branch_id

    # If a vehicle has a future confirmed lesson, transferring it must return 409
    enr_for_lesson = db.scalar(select(Enrollment).where(Enrollment.school_id == school_id))
    owner_member = db.scalar(select(Membership).where(Membership.school_id == school_id))
    assert enr_for_lesson is not None and owner_member is not None
    start_dt = datetime.now(timezone.utc) + timedelta(days=2)
    future_lesson = ScheduledLesson(
        school_id=school_id,
        lesson_code="LSN-TEST-XFER-1",
        activity_type="practical",
        learner_id=enr_for_lesson.learner_id,
        enrollment_id=enr_for_lesson.id,
        vehicle_id=vehicle.id,
        branch_id=target_branch_id,
        planned_start_at=start_dt,
        planned_end_at=start_dt + timedelta(hours=1),
        status="CONFIRMED",
        created_by_member_id=owner_member.id,
    )
    db.add(future_lesson)
    db.commit()
    conflict_v = client.post(
        f"/api/v1/schools/{school_id}/branches/vehicles/{vehicle.id}/transfer",
        json={"to_branch_id": kakkanad["id"], "notes": "Should fail"},
    )
    assert conflict_v.status_code == 409, conflict_v.text
    db.delete(future_lesson)
    db.commit()

    # 6. Enrollment branch transfer preserves learner identity without duplicating learner
    enrollment = db.scalar(select(Enrollment).where(Enrollment.school_id == school_id))
    assert enrollment is not None
    orig_learner_id = enrollment.learner_id
    learner_count_before = len(
        db.scalars(select(Learner).where(Learner.school_id == school_id)).all()
    )
    target_e_branch = aluva["id"] if str(enrollment.branch_id) != aluva["id"] else edappally["id"]
    transfer_e = client.post(
        f"/api/v1/schools/{school_id}/branches/enrollments/{enrollment.id}/transfer",
        json={"to_branch_id": target_e_branch, "reason": "Learner relocated"},
    )
    assert transfer_e.status_code == 200, transfer_e.text
    assert transfer_e.json()["branch_id"] == target_e_branch
    db.expire_all()
    assert str(db.get(Enrollment, enrollment.id).branch_id) == target_e_branch
    assert db.get(Enrollment, enrollment.id).learner_id == orig_learner_id
    assert len(db.scalars(select(Learner).where(Learner.school_id == school_id)).all()) == learner_count_before

    # 7. Workspace preferences persist selected_branch_id for owner
    pref_ok = client.patch(
        "/api/v1/preferences",
        json={"selected_branch_id": kakkanad["id"]},
    )
    assert pref_ok.status_code == 200, pref_ok.text
    assert (
        client.get("/api/v1/preferences").json()["workspace"]["selected_branch_id"]
        == kakkanad["id"]
    )

    # 8. Consolidated & comparative analytics
    analytics_res = client.get(f"/api/v1/schools/{school_id}/branches/analytics")
    assert analytics_res.status_code == 200, analytics_res.text
    analytics = analytics_res.json()
    assert "consolidated" in analytics
    assert "branches" in analytics
    assert len(analytics["branches"]) >= 3

    # 9. Branch-restricted staff permissions
    # Find an office or instructor member in firstgear (isha is seeded instructor)
    isha_user = db.scalar(select(User).where(User.email == "firstgear.isha@example.com"))
    assert isha_user is not None
    isha_member = db.scalar(
        select(Membership).where(
            Membership.school_id == school_id,
            Membership.user_id == isha_user.id,
        )
    )
    assert isha_member is not None

    assign_res = client.put(
        f"/api/v1/schools/{school_id}/branches/{kakkanad['id']}/members/{isha_member.id}",
        json={"branch_role": "instructor", "is_primary": True, "active": True},
    )
    assert assign_res.status_code == 200, assign_res.text

    # Log in as isha (branch-restricted to Kakkanad only)
    login(client, "isha", "firstgear")
    isha_branches = client.get(f"/api/v1/schools/{school_id}/branches")
    assert isha_branches.status_code == 200
    isha_ids = {b["id"] for b in isha_branches.json()["items"]}
    assert kakkanad["id"] in isha_ids
    assert edappally["id"] not in isha_ids

    # Isha cannot access Edappally members or select Edappally in preferences
    assert (
        client.get(f"/api/v1/schools/{school_id}/branches/{edappally['id']}/members").status_code
        == 403
    )
    assert (
        client.patch(
            "/api/v1/preferences",
            json={"selected_branch_id": edappally["id"]},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            "/api/v1/preferences",
            json={"selected_branch_id": kakkanad["id"]},
        ).status_code
        == 200
    )
