from datetime import date, timedelta
from sqlalchemy import select

from app.db.models import Course, Enrollment, School, Vehicle
from tests.test_foundation import login


def test_phase5_courses_entitlements_and_availability(client, db):
    c = client
    s1 = login(c, "owner", "firstgear")

    # 1. Courses include structured activity requirements & configurable defaults
    courses = c.get(f"/api/v1/schools/{s1['id']}/courses").json()["items"]
    car = next(x for x in courses if x["code"] == "CAR-LEARNER")
    assert car["extra_lesson_price_paise"] == 45000
    assert car["cancellation_hours"] == 3
    assert len(car["activity_requirements"]) >= 3

    # 2. Enrollment entitlements initialized & negative adjustment rejected
    enr = db.scalar(select(Enrollment).filter_by(school_id=s1["id"], status="ACTIVE"))
    assert enr is not None
    ents = c.get(f"/api/v1/schools/{s1['id']}/enrollments/{enr.id}/entitlements")
    assert ents.status_code == 200
    items = ents.json()["items"]
    assert any(i["activity_type"] == "practical_driving" and i["remaining_balance"] >= 20 for i in items)

    bad_adj = c.post(
        f"/api/v1/schools/{s1['id']}/enrollments/{enr.id}/entitlements/adjust",
        json={
            "activity_type": "practical_driving",
            "delta": -50,
            "reason": "Invalid negative test",
        },
    )
    assert bad_adj.status_code == 422

    ok_adj = c.post(
        f"/api/v1/schools/{s1['id']}/enrollments/{enr.id}/entitlements/adjust",
        json={
            "activity_type": "practical_driving",
            "delta": 2,
            "reason": "Complimentary bonus lessons",
        },
    )
    assert ok_adj.status_code == 200
    assert ok_adj.json()["remaining_balance"] >= 22

    # 3. Instructor shifts (overlap rejected) & leave review
    insts = c.get(f"/api/v1/schools/{s1['id']}/instructors").json()
    isha = next(i for i in insts if "Isha" in i["name"])

    overlap = c.put(
        f"/api/v1/schools/{s1['id']}/instructors/{isha['id']}/shifts",
        json={
            "shifts": [
                {"day_of_week": 0, "start_time": "06:00", "end_time": "10:00"},
                {"day_of_week": 0, "start_time": "09:00", "end_time": "12:00"},
            ]
        },
    )
    assert overlap.status_code == 422

    ex = c.post(
        f"/api/v1/schools/{s1['id']}/instructors/{isha['id']}/exceptions",
        json={
            "kind": "planned_leave",
            "start_at": "2026-12-25T00:00:00Z",
            "end_at": "2026-12-25T23:59:59Z",
            "reason": "Holiday leave",
        },
    )
    assert ex.status_code == 201
    ex_id = ex.json()["id"]

    rev = c.post(
        f"/api/v1/schools/{s1['id']}/instructors/exceptions/{ex_id}/review",
        json={"approval_status": "APPROVED"},
    )
    assert rev.status_code == 200

    # 4. Scheduling resources API reflects leave on target_date
    sched = c.get(
        f"/api/v1/schools/{s1['id']}/scheduling/resources?target_date=2026-12-25"
    )
    assert sched.status_code == 200
    sched_data = sched.json()
    isha_res = next(
        i for i in sched_data["eligible_instructors"] if i["instructor_id"] == isha["id"]
    )
    assert isha_res["eligible_now"] is False


def test_phase5_fleet_inspections_breakdowns_and_garage(client, db):
    c = client
    s1 = login(c, "owner", "firstgear")

    # 1. Paged fleet directory + search + school isolation
    paged = c.get(f"/api/v1/schools/{s1['id']}/vehicles/paged?q=FG-CAR-02")
    assert paged.status_code == 200
    assert paged.json()["total"] == 1
    v_id = paged.json()["items"][0]["id"]

    # 2. Serious defect inspection restricts vehicle & blocks unsafe bulk status
    insp_fail = c.post(
        f"/api/v1/schools/{s1['id']}/vehicles/{v_id}/inspections",
        json={
            "odometer_km": 15000,
            "overall_outcome": "fail",
            "serious_defect": True,
            "checklist": [{"item": "Dual brakes", "ok": False}],
            "notes": "Brake pedal soft",
        },
    )
    assert insp_fail.status_code == 201
    assert insp_fail.json()["vehicle_status"] == "inspection_required"

    bulk_try = c.post(
        f"/api/v1/schools/{s1['id']}/vehicles/bulk/status",
        json={"vehicle_ids": [v_id], "operational_status": "available"},
    )
    assert bulk_try.status_code == 200
    assert len(bulk_try.json()["failed"]) == 1

    # 3. Breakdown incident assigns to garage mechanic when garage enabled
    inc = c.post(
        f"/api/v1/schools/{s1['id']}/vehicles/{v_id}/incidents",
        json={
            "severity": "high",
            "vehicle_operational": False,
            "description": "Brake master cylinder leak",
        },
    )
    assert inc.status_code == 201
    assert inc.json()["assignment_reason"] == "garage_mechanic"

    # 4. Garage work order lifecycle: repair completion does not release without inspection
    wo = c.post(
        f"/api/v1/schools/{s1['id']}/garage/work-orders",
        json={
            "vehicle_id": v_id,
            "incident_id": inc.json()["id"],
            "priority": "high",
            "reported_problem": "Brake master cylinder leak",
            "requires_inspection": True,
        },
    )
    assert wo.status_code == 201
    wo_id = wo.json()["id"]

    # Cannot disable garage while active work orders exist
    dis = c.put(
        f"/api/v1/schools/{s1['id']}/extensions/garage",
        json={"enabled": False},
    )
    assert dis.status_code == 409

    c.patch(
        f"/api/v1/schools/{s1['id']}/garage/work-orders/{wo_id}",
        json={"status": "IN_PROGRESS"},
    )
    comp = c.patch(
        f"/api/v1/schools/{s1['id']}/garage/work-orders/{wo_id}",
        json={"status": "REPAIR_COMPLETED"},
    )
    assert comp.status_code == 200

    # Closing before post-repair passing inspection fails with 409
    close_early = c.patch(
        f"/api/v1/schools/{s1['id']}/garage/work-orders/{wo_id}",
        json={"status": "CLOSED", "release_vehicle": True},
    )
    assert close_early.status_code == 409

    # Record passing inspection then close & release
    c.post(
        f"/api/v1/schools/{s1['id']}/vehicles/{v_id}/inspections",
        json={
            "odometer_km": 15010,
            "overall_outcome": "pass",
            "serious_defect": False,
            "checklist": [{"item": "Dual brakes", "ok": True}],
            "notes": "Verified post repair",
        },
    )
    close_ok = c.patch(
        f"/api/v1/schools/{s1['id']}/garage/work-orders/{wo_id}",
        json={"status": "CLOSED", "release_vehicle": True},
    )
    assert close_ok.status_code == 200
    assert close_ok.json()["status"] == "CLOSED"

    # 5. Inventory parts movement prevents negative stock
    parts = c.get(f"/api/v1/schools/{s1['id']}/garage/parts").json()
    part_id = parts[0]["id"]
    neg_mv = c.post(
        f"/api/v1/schools/{s1['id']}/garage/parts/{part_id}/movements",
        json={"movement_type": "OUT", "quantity_delta": 999, "note": "Too many"},
    )
    assert neg_mv.status_code == 409

    # 6. Cross-school isolation: hilltop cannot access firstgear vehicle
    c.post("/api/v1/auth/logout")
    s2 = login(c, "owner", "hilltop")
    assert s2["id"] != s1["id"]
    iso = c.get(f"/api/v1/schools/{s1['id']}/vehicles/{v_id}")
    assert iso.status_code == 403
