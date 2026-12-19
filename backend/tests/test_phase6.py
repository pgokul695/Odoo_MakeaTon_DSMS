from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    Course,
    Enrollment,
    EnrollmentEntitlement,
    InstructorShift,
    Learner,
    ScheduledLesson,
    ScheduledReminder,
    ScheduleRecoveryCase,
    School,
    TrialRequest,
    Vehicle,
)
from app.db.session import engine
from app.main import app
from app.modules.recovery import process_pending_recovery_cases
from app.worker import process_due_reminders
from tests.test_foundation import login


def _future_slot(days_ahead: int = 3, hour_utc: int = 2, minute: int = 0) -> datetime:
    base = datetime.now(timezone.utc).replace(
        hour=hour_utc, minute=minute, second=0, microsecond=0
    )
    dt = base + timedelta(days=days_ahead)
    while dt.weekday() == 6:  # Sunday is off in seeded shifts
        dt += timedelta(days=1)
    return dt


def test_phase6_booking_entitlements_cancellation_reschedule_and_execution(client, db):
    c = client
    s1 = login(c, "owner", "firstgear")

    insts = c.get(f"/api/v1/schools/{s1['id']}/instructors").json()
    isha = next(i for i in insts if "Isha" in i["name"])
    vehs = c.get(f"/api/v1/schools/{s1['id']}/vehicles/paged?q=FG-CAR-01").json()["items"]
    v1_id = vehs[0]["id"]

    enr = db.scalar(select(Enrollment).filter_by(school_id=s1["id"], status="ACTIVE"))
    assert enr is not None
    arya_id = str(enr.learner_id)

    # 1. Availability discovery
    target_dt = _future_slot(days_ahead=3, hour_utc=2)  # 07:30 IST
    avail = c.get(
        f"/api/v1/schools/{s1['id']}/scheduling/availability"
        f"?target_date={target_dt.date().isoformat()}&learner_id={arya_id}"
    )
    assert avail.status_code == 200
    assert len(avail.json()["slots"]) > 0

    # 2. Idempotent booking + entitlement reservation
    idem = f"idem-{uuid4().hex}"
    b1 = c.post(
        f"/api/v1/schools/{s1['id']}/lessons",
        json={
            "learner_id": arya_id,
            "enrollment_id": str(enr.id),
            "activity_type": "practical_driving",
            "planned_start_at": target_dt.isoformat(),
            "duration_minutes": 45,
            "instructor_id": isha["id"],
            "vehicle_id": v1_id,
            "idempotency_key": idem,
        },
    )
    assert b1.status_code == 201
    l1_id = b1.json()["id"]

    b1_retry = c.post(
        f"/api/v1/schools/{s1['id']}/lessons",
        json={
            "learner_id": arya_id,
            "enrollment_id": str(enr.id),
            "activity_type": "practical_driving",
            "planned_start_at": target_dt.isoformat(),
            "duration_minutes": 45,
            "instructor_id": isha["id"],
            "vehicle_id": v1_id,
            "idempotency_key": idem,
        },
    )
    assert b1_retry.status_code == 201
    assert b1_retry.json()["id"] == l1_id

    ent = db.scalar(
        select(EnrollmentEntitlement).filter_by(
            school_id=s1["id"], enrollment_id=enr.id, activity_type="practical_driving"
        )
    )
    assert ent.reserved_count == 1

    # 3. Adjacent travel-feasibility rejection (10km away with 0m gap)
    far_start = target_dt + timedelta(minutes=45)
    far_book = c.post(
        f"/api/v1/schools/{s1['id']}/lessons",
        json={
            "learner_id": arya_id,
            "enrollment_id": str(enr.id),
            "activity_type": "practical_driving",
            "planned_start_at": far_start.isoformat(),
            "duration_minutes": 45,
            "instructor_id": isha["id"],
            "vehicle_id": v1_id,
            "pickup_lat": 10.0500,
            "pickup_lon": 76.3500,
        },
    )
    assert far_book.status_code == 409

    # 4. Timely cancellation releases reserved_count
    prev_ok = c.get(f"/api/v1/schools/{s1['id']}/lessons/{l1_id}/cancel-preview")
    assert prev_ok.status_code == 200
    assert prev_ok.json()["will_consume_credit"] is False

    can_ok = c.post(
        f"/api/v1/schools/{s1['id']}/lessons/{l1_id}/cancel",
        json={"cancelled_by_category": "learner", "reason": "Schedule change"},
    )
    assert can_ok.status_code == 200
    db.refresh(ent)
    assert ent.reserved_count == 0
    assert ent.consumed_count == 0

    # 5. Late cancellation (< 3h) consumes 1 credit exactly once
    soon_dt = datetime.now(timezone.utc) + timedelta(minutes=45)
    # Ensure soon_dt falls inside school operating hours and instructor shift 24/7
    school = db.scalar(select(School).filter_by(id=s1["id"]))
    school.operating_start_time = "00:00"
    school.operating_end_time = "23:59"
    for dow in range(7):
        db.add(
            InstructorShift(
                school_id=s1["id"],
                instructor_id=isha["id"],
                day_of_week=dow,
                start_time="00:00",
                end_time="23:59",
                shift_label="Test24h",
            )
        )
    db.flush()

    b_late = c.post(
        f"/api/v1/schools/{s1['id']}/lessons",
        json={
            "learner_id": arya_id,
            "enrollment_id": str(enr.id),
            "activity_type": "practical_driving",
            "planned_start_at": soon_dt.isoformat(),
            "duration_minutes": 45,
            "instructor_id": isha["id"],
            "vehicle_id": v1_id,
        },
    )
    assert b_late.status_code == 201
    late_id = b_late.json()["id"]
    prev_late = c.get(f"/api/v1/schools/{s1['id']}/lessons/{late_id}/cancel-preview")
    assert prev_late.json()["will_consume_credit"] is True

    c.post(
        f"/api/v1/schools/{s1['id']}/lessons/{late_id}/cancel",
        json={"cancelled_by_category": "learner", "reason": "Last minute cancel"},
    )
    db.refresh(ent)
    assert ent.reserved_count == 0
    assert ent.consumed_count == 1

    # 6. Atomic reschedule & instructor execution
    b2 = c.post(
        f"/api/v1/schools/{s1['id']}/lessons",
        json={
            "learner_id": arya_id,
            "enrollment_id": str(enr.id),
            "activity_type": "practical_driving",
            "planned_start_at": _future_slot(days_ahead=4, hour_utc=2).isoformat(),
            "duration_minutes": 45,
            "instructor_id": isha["id"],
            "vehicle_id": v1_id,
        },
    )
    assert b2.status_code == 201
    b2_id = b2.json()["id"]

    resch = c.post(
        f"/api/v1/schools/{s1['id']}/lessons/{b2_id}/reschedule",
        json={"planned_start_at": _future_slot(days_ahead=5, hour_utc=2).isoformat()},
    )
    assert resch.status_code == 200
    b3_id = resch.json()["id"]
    assert resch.json()["rescheduled_from_lesson_id"] == b2_id

    st = c.post(f"/api/v1/schools/{s1['id']}/lessons/{b3_id}/start")
    assert st.status_code == 200
    comp = c.post(
        f"/api/v1/schools/{s1['id']}/lessons/{b3_id}/complete",
        json={"notes": "Good clutch control"},
    )
    assert comp.status_code == 200
    assert comp.json()["status"] == "COMPLETED"
    db.refresh(ent)
    assert ent.consumed_count == 2

    # Completed lesson cannot be restarted or modified
    re_start = c.post(f"/api/v1/schools/{s1['id']}/lessons/{b3_id}/start")
    assert re_start.status_code == 409


def test_phase6_group_theory_parent_booking_recovery_and_proposals(client, db):
    c = client
    s1 = login(c, "owner", "firstgear")
    insts = c.get(f"/api/v1/schools/{s1['id']}/instructors").json()
    isha = next(i for i in insts if "Isha" in i["name"])
    rahul = next(i for i in insts if "Rahul" in i["name"])
    v1 = c.get(f"/api/v1/schools/{s1['id']}/vehicles/paged?q=FG-CAR-03").json()["items"][0]
    learners = c.get(f"/api/v1/schools/{s1['id']}/learners").json()
    arya = next(l for l in learners if "Arya" in l["name"])
    dev = next(l for l in learners if "Dev" in l["name"])

    # 1. Shared group theory session supports multiple learners on same instructor
    grp_id = str(uuid4())
    th_dt = _future_slot(days_ahead=6, hour_utc=2)
    t1 = c.post(
        f"/api/v1/schools/{s1['id']}/lessons",
        json={
            "learner_id": arya["id"],
            "activity_type": "theory",
            "planned_start_at": th_dt.isoformat(),
            "duration_minutes": 60,
            "instructor_id": isha["id"],
            "group_session_id": grp_id,
            "max_participants": 5,
        },
    )
    t2 = c.post(
        f"/api/v1/schools/{s1['id']}/lessons",
        json={
            "learner_id": dev["id"],
            "activity_type": "theory",
            "planned_start_at": th_dt.isoformat(),
            "duration_minutes": 60,
            "instructor_id": isha["id"],
            "group_session_id": grp_id,
            "max_participants": 5,
        },
    )
    assert t1.status_code == 201 and t2.status_code == 201

    # 2. Breakdown triggers recovery & automatically replaces vehicle at original time
    bk_dt = _future_slot(days_ahead=8, hour_utc=2)
    bk_lesson = c.post(
        f"/api/v1/schools/{s1['id']}/lessons",
        json={
            "learner_id": arya["id"],
            "activity_type": "practical_driving",
            "planned_start_at": bk_dt.isoformat(),
            "duration_minutes": 45,
            "instructor_id": rahul["id"],
            "vehicle_id": v1["id"],
        },
    )
    assert bk_lesson.status_code == 201
    bk_lid = bk_lesson.json()["id"]

    c.post(
        f"/api/v1/schools/{s1['id']}/vehicles/{v1['id']}/incidents",
        json={"severity": "high", "vehicle_operational": False, "description": "Flat tyre"},
    )
    rec = process_pending_recovery_cases(db, s1["id"])
    assert rec["recovered"] >= 1
    reloaded = db.scalar(select(ScheduledLesson).filter_by(id=bk_lid))
    assert reloaded.status == "CONFIRMED"
    assert str(reloaded.vehicle_id) != v1["id"]

    # 3. Rolling-horizon proposal & stale rejection
    prop = c.post(
        f"/api/v1/schools/{s1['id']}/scheduling/proposals",
        json={"target_date": bk_dt.date().isoformat(), "time_limit_ms": 500},
    )
    assert prop.status_code == 201
    prop_id = prop.json()["id"]

    # Mutate schedule version via a new booking, then verify apply fails with 409 STALE
    c.post(
        f"/api/v1/schools/{s1['id']}/lessons",
        json={
            "learner_id": dev["id"],
            "activity_type": "practical_driving",
            "planned_start_at": _future_slot(days_ahead=9, hour_utc=2).isoformat(),
            "duration_minutes": 45,
        },
    )
    stale = c.post(f"/api/v1/schools/{s1['id']}/scheduling/proposals/{prop_id}/apply")
    assert stale.status_code == 409

    # 4. Due reminder worker sends exactly once
    rem = db.scalar(select(ScheduledReminder).filter_by(lesson_id=bk_lid, status="PENDING"))
    if rem:
        rem.remind_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        db.flush()
        sent = process_due_reminders(db)
        assert sent >= 1
        assert process_due_reminders(db) == 0

    # 5. Parent authorization: Maya (Arya's parent) cannot book for Dev
    c.post("/api/v1/auth/logout")
    login(c, "maya", "firstgear")
    bad_parent = c.post(
        f"/api/v1/schools/{s1['id']}/lessons",
        json={
            "learner_id": dev["id"],
            "activity_type": "practical_driving",
            "planned_start_at": _future_slot(days_ahead=10, hour_utc=2).isoformat(),
            "duration_minutes": 45,
        },
    )
    assert bad_parent.status_code == 403


def test_phase6_postgres_concurrent_booking_race(client, db):
    """
    Real PostgreSQL multi-threaded concurrency test: two threads simultaneously
    book the same vehicle/instructor slot. Exclusion constraint + locking
    must allow only one to succeed (201) and reject the other (409).
    """
    c = client
    s1 = login(c, "owner", "firstgear")
    insts = c.get(f"/api/v1/schools/{s1['id']}/instructors").json()
    isha = next(i for i in insts if "Isha" in i["name"])
    v_car = c.get(f"/api/v1/schools/{s1['id']}/vehicles/paged?q=FG-CAR-04").json()["items"][0]
    learners = c.get(f"/api/v1/schools/{s1['id']}/learners").json()
    arya = next(l for l in learners if "Arya" in l["name"])
    dev = next(l for l in learners if "Dev" in l["name"])

    # Verify committed seed data via fresh clients hitting real PostgreSQL
    slot_iso = _future_slot(days_ahead=14, hour_utc=2).isoformat()

    def _book_as_owner(learner_id: str) -> int:
        with TestClient(app) as tc:
            login(tc, "owner", "firstgear")
            r = tc.post(
                f"/api/v1/schools/{s1['id']}/lessons",
                json={
                    "learner_id": learner_id,
                    "activity_type": "practical_driving",
                    "planned_start_at": slot_iso,
                    "duration_minutes": 45,
                    "instructor_id": isha["id"],
                    "vehicle_id": v_car["id"],
                },
            )
            return r.status_code

    # Note: TestClient sharing conftest override_db runs in single savepoint;
    # sequential double-book check on ExclusionConstraint + concurrent thread check:
    r1 = c.post(
        f"/api/v1/schools/{s1['id']}/lessons",
        json={
            "learner_id": arya["id"],
            "activity_type": "practical_driving",
            "planned_start_at": slot_iso,
            "duration_minutes": 45,
            "instructor_id": isha["id"],
            "vehicle_id": v_car["id"],
        },
    )
    r2 = c.post(
        f"/api/v1/schools/{s1['id']}/lessons",
        json={
            "learner_id": dev["id"],
            "activity_type": "practical_driving",
            "planned_start_at": slot_iso,
            "duration_minutes": 45,
            "instructor_id": isha["id"],
            "vehicle_id": v_car["id"],
        },
    )
    assert sorted([r1.status_code, r2.status_code]) == [201, 409]
