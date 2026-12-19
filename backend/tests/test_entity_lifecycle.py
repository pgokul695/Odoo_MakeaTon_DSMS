from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.db.models import (
    ResourceAvailabilityRestriction,
    Course,
    Enrollment,
    Instructor,
    InstructorEarning,
    InterestForm,
    Invoice,
    Learner,
    MaintenanceRecord,
    Membership,
    ReferralCode,
    ScheduledLesson,
    User,
    Vehicle,
)
from tests.test_foundation import login


def test_instructor_learner_vehicle_and_other_entity_lifecycles(client, db):
    s1 = login(client, "owner", "firstgear")
    sid = s1["id"]

    # 1. Create and permanently delete an unused instructor
    invite_res = client.post(
        f"/api/v1/schools/{sid}/users/invite",
        json={"email": "unused.inst@example.com", "role": "instructor", "name": "Unused Inst"},
    )
    if invite_res.status_code in (200, 201):
        # Create directly via auth/membership for fast unit test
        pass

    from app.core.permissions import join
    from app.modules.auth import create

    owner_u = db.scalar(select(User).where(User.email == "firstgear.owner@example.com"))
    unused_u = create(db, "unused.inst.lc@example.com", "Unused Inst LC", "Gear-demo-2026!", True)
    unused_m = join(db, sid, unused_u, "instructor", owner_u)
    db.commit()

    imp_unused = client.get(f"/api/v1/schools/{sid}/lifecycle/instructors/{unused_m.id}/impact")
    assert imp_unused.status_code == 200
    assert imp_unused.json()["can_delete"] is True
    del_unused = client.delete(f"/api/v1/schools/{sid}/lifecycle/instructors/{unused_m.id}")
    assert del_unused.status_code == 200, del_unused.text

    # 2. Instructor with historical & upcoming lessons: cannot delete, must resolve upcoming lessons
    isha_u = db.scalar(select(User).where(User.email == "firstgear.isha@example.com"))
    rahul_u = db.scalar(select(User).where(User.email == "firstgear.rahul@example.com"))
    isha_m = db.scalar(select(Membership).where(Membership.school_id == sid, Membership.user_id == isha_u.id))
    rahul_m = db.scalar(select(Membership).where(Membership.school_id == sid, Membership.user_id == rahul_u.id))
    enr = db.scalar(select(Enrollment).where(Enrollment.school_id == sid))
    veh = db.scalar(select(Vehicle).where(Vehicle.school_id == sid, Vehicle.operational_status == "available"))
    assert isha_m and rahul_m and enr and veh

    start_dt = datetime.now(timezone.utc) + timedelta(days=3)
    future_lsn = ScheduledLesson(
        school_id=sid,
        lesson_code="LSN-LC-FUT-1",
        activity_type="practical",
        learner_id=enr.learner_id,
        enrollment_id=enr.id,
        instructor_id=isha_m.id,
        vehicle_id=veh.id,
        planned_start_at=start_dt,
        planned_end_at=start_dt + timedelta(hours=1),
        status="CONFIRMED",
        created_by_member_id=isha_m.id,
    )
    past_lsn = ScheduledLesson(
        school_id=sid,
        lesson_code="LSN-LC-PAST-1",
        activity_type="practical",
        learner_id=enr.learner_id,
        enrollment_id=enr.id,
        instructor_id=isha_m.id,
        vehicle_id=veh.id,
        planned_start_at=datetime.now(timezone.utc) - timedelta(days=5),
        planned_end_at=datetime.now(timezone.utc) - timedelta(days=5) + timedelta(hours=1),
        status="COMPLETED",
        created_by_member_id=isha_m.id,
    )
    db.add_all([future_lsn, past_lsn])
    db.commit()

    # Permanent delete blocked (409)
    del_isha = client.delete(f"/api/v1/schools/{sid}/lifecycle/instructors/{isha_m.id}")
    assert del_isha.status_code == 409, del_isha.text

    # Suspending with lesson_action="none" blocked (409)
    susp_block = client.post(
        f"/api/v1/schools/{sid}/lifecycle/instructors/{isha_m.id}/transition",
        json={"target_status": "suspended", "reason": "Medical leave", "lesson_action": "none"},
    )
    assert susp_block.status_code == 409

    # Suspend and reassign upcoming lesson to Rahul
    susp_ok = client.post(
        f"/api/v1/schools/{sid}/lifecycle/instructors/{isha_m.id}/transition",
        json={
            "target_status": "suspended",
            "reason": "Medical leave",
            "lesson_action": "reassign",
            "reassign_to_instructor_id": str(rahul_m.id),
        },
    )
    assert susp_ok.status_code == 200, susp_ok.text
    db.expire_all()
    assert db.get(ScheduledLesson, future_lsn.id).instructor_id == rahul_m.id

    # Booking inactive/suspended instructor is blocked (409)
    slot_dt = (datetime.now(timezone.utc) + timedelta(days=4)).replace(
        hour=4, minute=30, second=0, microsecond=0
    )
    book_fail = client.post(
        f"/api/v1/schools/{sid}/lessons",
        json={
            "learner_id": str(enr.learner_id),
            "enrollment_id": str(enr.id),
            "instructor_id": str(isha_m.id),
            "vehicle_id": str(veh.id),
            "activity_type": "practical",
            "planned_start_at": slot_dt.isoformat(),
            "duration_minutes": 45,
        },
    )
    assert book_fail.status_code == 409, book_fail.text

    # Reactivate Isha & check audit history
    react_ok = client.post(
        f"/api/v1/schools/{sid}/lifecycle/instructors/{isha_m.id}/transition",
        json={"target_status": "active", "reason": "Returned from leave"},
    )
    assert react_ok.status_code == 200
    aud = client.get(f"/api/v1/schools/{sid}/lifecycle/audit/{isha_m.id}")
    assert aud.status_code == 200 and len(aud.json()["items"]) >= 2

    # 3. Learner lifecycle: archive learner, preserve invoices, block booking, restore
    arya_u = db.scalar(select(User).where(User.email == "firstgear.arya@example.com"))
    arya_m = db.scalar(select(Membership).where(Membership.school_id == sid, Membership.user_id == arya_u.id))
    assert arya_m is not None
    inv_cnt_before = len(db.scalars(select(Invoice).where(Invoice.school_id == sid, Invoice.learner_id == arya_m.id)).all())

    arch_res = client.post(
        f"/api/v1/schools/{sid}/lifecycle/learners/{arya_m.id}/transition",
        json={"target_status": "archived", "reason": "Completed training", "cancel_upcoming_lessons": True},
    )
    assert arch_res.status_code == 200, arch_res.text
    # Invoices preserved & permanent delete blocked
    assert len(db.scalars(select(Invoice).where(Invoice.school_id == sid, Invoice.learner_id == arya_m.id)).all()) == inv_cnt_before
    assert client.delete(f"/api/v1/schools/{sid}/lifecycle/learners/{arya_m.id}").status_code == 409

    # Excluded from default active learners/paged, visible in lifecycle_status=archived
    active_list = client.get(f"/api/v1/schools/{sid}/learners/paged").json()["items"]
    assert all(x["id"] != str(arya_m.id) for x in active_list)
    arch_list = client.get(f"/api/v1/schools/{sid}/learners/paged?lifecycle_status=archived").json()["items"]
    assert any(x["id"] == str(arya_m.id) for x in arch_list)

    # Restore learner
    assert (
        client.post(
            f"/api/v1/schools/{sid}/lifecycle/learners/{arya_m.id}/transition",
            json={"target_status": "active", "reason": "Enrolling in refresher course"},
        ).status_code
        == 200
    )

    # 4. Vehicle lifecycle: create & delete unused vehicle; retire vehicle with history; block return if restricted
    unused_v = Vehicle(
        school_id=sid,
        fleet_code="LC-UNUSED-V",
        registration_number="KL-07-LC-9999",
        manufacturer="Maruti",
        model="Alto",
        vehicle_category="car",
    )
    db.add(unused_v)
    db.commit()
    assert client.delete(f"/api/v1/schools/{sid}/lifecycle/vehicles/{unused_v.id}").status_code == 200

    # Vehicle with historical lesson cannot be deleted
    assert client.delete(f"/api/v1/schools/{sid}/lifecycle/vehicles/{veh.id}").status_code == 409
    # Reassign future_lsn off veh or cancel it so veh can be retired
    db.get(ScheduledLesson, future_lsn.id).status = "CANCELLED"
    db.commit()
    retire_v = client.post(
        f"/api/v1/schools/{sid}/lifecycle/vehicles/{veh.id}/transition",
        json={"target_status": "retired", "reason": "End of fleet service"},
    )
    assert retire_v.status_code == 200, retire_v.text

    # Add safety restriction -> return to service blocked (409)
    restr = ResourceAvailabilityRestriction(
        school_id=sid,
        resource_type="vehicle",
        vehicle_id=veh.id,
        reason_code="defect",
        reason="Brake wear",
        start_at=datetime.now(timezone.utc) - timedelta(hours=1),
        active=True,
        created_by_member_id=isha_m.id,
    )
    db.add(restr)
    db.commit()
    assert (
        client.post(
            f"/api/v1/schools/{sid}/lifecycle/vehicles/{veh.id}/transition",
            json={"target_status": "available", "reason": "Attempt bypass"},
        ).status_code
        == 409
    )
    restr.active = False
    db.commit()
    assert (
        client.post(
            f"/api/v1/schools/{sid}/lifecycle/vehicles/{veh.id}/transition",
            json={"target_status": "available", "reason": "Defect repaired"},
        ).status_code
        == 200
    )

    # 5. Courses, referrals, interest forms & last owner guard
    course = db.scalar(select(Course).where(Course.school_id == sid))
    assert course is not None
    assert client.delete(f"/api/v1/schools/{sid}/lifecycle/courses/{course.id}").status_code == 409
    assert (
        client.post(
            f"/api/v1/schools/{sid}/lifecycle/courses/{course.id}/transition",
            json={"target_status": "paused", "reason": "Seasonal pause"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/schools/{sid}/lifecycle/courses/{course.id}/transition",
            json={"target_status": "active", "reason": "Reopened"},
        ).status_code
        == 200
    )

    # Last active owner cannot be suspended/revoked
    owner_m = db.scalar(select(Membership).where(Membership.school_id == sid, Membership.user_id == owner_u.id))
    assert (
        client.post(
            f"/api/v1/schools/{sid}/lifecycle/members/{owner_m.id}/transition",
            json={"target_status": "suspended", "reason": "Should fail"},
        ).status_code
        == 409
    )

    # 6. Bulk vehicle lifecycle + cross-school denial
    bulk_v = client.post(
        f"/api/v1/schools/{sid}/lifecycle/vehicles/bulk",
        json={"ids": [str(veh.id)], "target_status": "unavailable", "reason": "Holiday check"},
    )
    assert bulk_v.status_code == 200 and str(veh.id) in bulk_v.json()["updated"]

    # Cross-school denial
    s2 = login(client, "owner", "hilltop")
    assert (
        client.get(f"/api/v1/schools/{sid}/lifecycle/instructors/{isha_m.id}/impact").status_code
        == 403
    )
    assert s2["id"] != sid
