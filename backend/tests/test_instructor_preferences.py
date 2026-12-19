from datetime import datetime, timedelta, timezone
from uuid import UUID

from app.core.security import hasher
from app.db.models import (
    Course,
    Enrollment,
    EnrollmentEntitlement,
    Guardian,
    Instructor,
    Learner,
    Membership,
    Role,
    School,
    User,
    Vehicle,
)
from app.integrations.routing import CachedRoutingService
from app.optimization.models import FleetResourceInput, SolverConfig, TrainingRequestInput
from app.optimization.solvers import solve_fleet_routes


def _make_user(db, email: str, name: str = "User") -> User:
    u = User(
        email=email,
        name=name,
        password_hash=hasher.hash("Password!123"),
        active=True,
        verified=True,
    )
    db.add(u)
    db.flush()
    return u


def _setup_school_with_instructors(client, db):
    owner_u = _make_user(db, "pref-owner@example.com", "Pref Owner")
    school = School(name="Pref School", slug="pref-school", timezone="Asia/Kolkata")
    db.add(school)
    db.flush()
    sid = school.id
    school_id = str(sid)
    m_owner = Membership(school_id=sid, user_id=owner_u.id, active=True)
    db.add(m_owner)
    db.flush()
    db.add(Role(school_id=sid, member_id=m_owner.id, role="owner"))
    db.commit()
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": "pref-owner@example.com", "password": "Password!123"},
    )
    assert login_res.status_code == 200

    woman_u = _make_user(db, "inst-woman@example.com", "Inst Woman")
    man_u = _make_user(db, "inst-man@example.com", "Inst Unspec")
    learner_u = _make_user(db, "pref-learner@example.com", "Pref Learner")
    parent_u = _make_user(db, "pref-parent@example.com", "Pref Parent")

    m_woman = Membership(school_id=sid, user_id=woman_u.id, active=True)
    m_man = Membership(school_id=sid, user_id=man_u.id, active=True)
    m_learner = Membership(school_id=sid, user_id=learner_u.id, active=True)
    m_parent = Membership(school_id=sid, user_id=parent_u.id, active=True)
    db.add_all([m_woman, m_man, m_learner, m_parent])
    db.flush()

    for mem, rname in [
        (m_woman, "instructor"),
        (m_man, "instructor"),
        (m_learner, "student"),
        (m_parent, "parent"),
    ]:
        db.add(Role(school_id=sid, member_id=mem.id, role=rname))

    inst_w = Instructor(
        school_id=sid,
        member_id=m_woman.id,
        display_name="Inst Woman",
        engagement_status="active",
        vehicle_categories=["manual_car", "automatic_car"],
        gender="not_specified",
    )
    inst_m = Instructor(
        school_id=sid,
        member_id=m_man.id,
        display_name="Inst Unspec",
        engagement_status="active",
        vehicle_categories=["manual_car", "automatic_car"],
        gender="not_specified",
    )
    lr = Learner(
        school_id=sid,
        member_id=m_learner.id,
        display_name="Pref Learner",
        gender="woman",
    )
    db.add(lr)
    db.flush()
    guardian = Guardian(
        school_id=sid, parent_id=m_parent.id, learner_id=m_learner.id, active=True
    )
    course = Course(
        school_id=sid,
        code="CAR-101",
        name="Car Learner",
        description="Standard car course",
        vehicle_category="car",
        base_price_paise=750000,
        practical_lesson_count=20,
        lesson_duration_minutes=45,
    )
    veh1 = Vehicle(
        school_id=sid,
        fleet_code="CAR-01",
        registration_number="KL07AB1001",
        manufacturer="Maruti",
        model="Swift",
        vehicle_category="car",
        transmission="manual",
        operational_status="available",
    )
    veh2 = Vehicle(
        school_id=sid,
        fleet_code="CAR-02",
        registration_number="KL07AB1002",
        manufacturer="Maruti",
        model="Baleno",
        vehicle_category="car",
        transmission="manual",
        operational_status="available",
    )
    db.add_all([inst_w, inst_m, guardian, course, veh1, veh2])
    db.commit()

    return {
        "school_id": school_id,
        "sid": sid,
        "owner_u": owner_u,
        "woman_u": woman_u,
        "man_u": man_u,
        "learner_u": learner_u,
        "parent_u": parent_u,
        "m_woman": m_woman,
        "m_man": m_man,
        "m_learner": m_learner,
        "course": course,
        "veh1": veh1,
        "veh2": veh2,
    }


def test_instructor_gender_learner_preference_and_scheduling(client, db):
    ctx = _setup_school_with_instructors(client, db)
    sid = ctx["school_id"]

    # 1. Instructor gender controlled options & invalid rejection
    bad_g = client.patch(
        f"/api/v1/schools/{sid}/instructors/{ctx['m_woman'].id}",
        json={"gender": "invalid_option"},
    )
    assert bad_g.status_code == 422

    ok_g = client.patch(
        f"/api/v1/schools/{sid}/instructors/{ctx['m_woman'].id}",
        json={
            "gender": "woman",
            "vehicle_categories": ["manual_car"],
            "working_days": ["mon", "tue", "wed"],
            "preferred_shifts": ["morning"],
            "service_areas": ["Kakkanad"],
        },
    )
    assert ok_g.status_code == 200

    # Gender filter on paged instructors
    woman_list = client.get(f"/api/v1/schools/{sid}/instructors/paged?gender=woman")
    assert woman_list.status_code == 200
    assert len(woman_list.json()["items"]) == 1
    assert woman_list.json()["items"][0]["gender"] == "woman"

    # 2. Eligibility enforcement: non-woman enquiry cannot select woman_only
    bad_enq = client.post(
        f"/api/v1/schools/{sid}/enquiries",
        json={
            "name": "Ineligible Prospect",
            "phone": "9876543211",
            "gender": "man",
            "instructor_preference": "woman_only",
            "course_id": str(ctx["course"].id),
        },
    )
    assert bad_enq.status_code == 422
    assert bad_enq.json()["detail"]["error_code"] == "INELIGIBLE_PREFERENCE"

    # Enquiry -> Enrollment preference propagation for eligible woman learner
    enq_res = client.post(
        f"/api/v1/schools/{sid}/enquiries",
        json={
            "name": "Pref Learner",
            "phone": "9876543210",
            "gender": "woman",
            "instructor_preference": "woman_only",
            "course_id": str(ctx["course"].id),
        },
    )
    assert enq_res.status_code == 201
    assert enq_res.json()["instructor_preference"] == "woman_only"

    enr_res = client.post(
        f"/api/v1/schools/{sid}/enrollments",
        json={
            "learner_id": str(ctx["m_learner"].id),
            "course_id": str(ctx["course"].id),
            "enquiry_id": enq_res.json()["id"],
        },
    )
    assert enr_res.status_code == 201
    enr_detail = client.get(
        f"/api/v1/schools/{sid}/enrollments/{enr_res.json()['id']}"
    ).json()
    assert enr_detail["instructor_preference"] == "woman_only"
    assert enr_detail["effective_instructor_preference"] == "woman_only"

    # Activate enrollment & add entitlement for scheduling
    enr_id = UUID(enr_res.json()["id"])
    enr_row = db.get(Enrollment, enr_id)
    enr_row.status = "ACTIVE"
    db.add(
        EnrollmentEntitlement(
            school_id=ctx["sid"],
            enrollment_id=enr_id,
            activity_type="practical_driving",
            purchased_count=10,
            reserved_count=0,
            consumed_count=0,
        )
    )
    db.commit()

    # 3. Strict woman_only rejects manual booking with not_specified instructor
    start_dt = (datetime.now(timezone.utc) + timedelta(days=2)).replace(
        hour=4, minute=30, second=0, microsecond=0
    )
    rej = client.post(
        f"/api/v1/schools/{sid}/lessons",
        json={
            "learner_id": str(ctx["m_learner"].id),
            "enrollment_id": str(enr_id),
            "activity_type": "practical_driving",
            "planned_start_at": start_dt.isoformat(),
            "duration_minutes": 45,
            "instructor_id": str(ctx["m_man"].id),
            "vehicle_id": str(ctx["veh1"].id),
        },
    )
    assert rej.status_code == 409

    # 4. Auto-assign under woman_only picks woman instructor
    auto_ok = client.post(
        f"/api/v1/schools/{sid}/lessons",
        json={
            "learner_id": str(ctx["m_learner"].id),
            "enrollment_id": str(enr_id),
            "activity_type": "practical_driving",
            "planned_start_at": start_dt.isoformat(),
            "duration_minutes": 45,
        },
    )
    assert auto_ok.status_code == 201
    assert auto_ok.json()["instructor_id"] == str(ctx["m_woman"].id)
    assert auto_ok.json()["instructor_preference_snapshot"] == "woman_only"

    # 5. Flexible prefer_woman requires confirmation if non-woman instructor assigned
    client.patch(
        f"/api/v1/schools/{sid}/enrollments/{enr_id}",
        json={"instructor_preference": "prefer_woman"},
    )
    start_dt2 = start_dt + timedelta(hours=2)
    need_conf = client.post(
        f"/api/v1/schools/{sid}/lessons",
        json={
            "learner_id": str(ctx["m_learner"].id),
            "enrollment_id": str(enr_id),
            "activity_type": "practical_driving",
            "planned_start_at": start_dt2.isoformat(),
            "duration_minutes": 45,
            "instructor_id": str(ctx["m_man"].id),
            "vehicle_id": str(ctx["veh2"].id),
        },
    )
    assert need_conf.status_code == 409

    with_conf = client.post(
        f"/api/v1/schools/{sid}/lessons",
        json={
            "learner_id": str(ctx["m_learner"].id),
            "enrollment_id": str(enr_id),
            "activity_type": "practical_driving",
            "planned_start_at": start_dt2.isoformat(),
            "duration_minutes": 45,
            "instructor_id": str(ctx["m_man"].id),
            "vehicle_id": str(ctx["veh2"].id),
            "accept_preference_exception": True,
            "preference_exception_note": "Learner accepted alternative slot",
        },
    )
    assert with_conf.status_code == 201
    assert with_conf.json()["preference_exception_accepted"] is True

    # 6. Preference change does not silently modify confirmed lessons; reports affected ones
    lr_upd = client.patch(
        f"/api/v1/schools/{sid}/learners/{ctx['m_learner'].id}",
        json={"instructor_preference": "no_preference"},
    )
    assert lr_upd.status_code == 200
    lr_upd2 = client.patch(
        f"/api/v1/schools/{sid}/learners/{ctx['m_learner'].id}",
        json={"instructor_preference": "woman_only"},
    )
    assert lr_upd2.status_code == 200
    assert len(lr_upd2.json()["affected_future_lessons"]) == 1

    # 7. Scheduling report includes preference_capacity metrics
    rep = client.get(f"/api/v1/schools/{sid}/reports/scheduling")
    assert rep.status_code == 200
    assert rep.json()["preference_capacity"]["active_woman_instructors"] == 1


def test_route_optimization_and_recovery_respect_woman_only():
    resources = [
        FleetResourceInput(
            vehicle_id="v1",
            fleet_code="C1",
            vehicle_category="car",
            start_lat=10.0,
            start_lon=76.3,
            instructor_id="i1",
            instructor_name="Inst Man",
            instructor_gender="man",
        ),
        FleetResourceInput(
            vehicle_id="v2",
            fleet_code="C2",
            vehicle_category="car",
            start_lat=10.05,
            start_lon=76.35,
            instructor_id="i2",
            instructor_name="Inst Woman",
            instructor_gender="woman",
        ),
    ]
    req_strict = TrainingRequestInput(
        request_id="r1",
        learner_id="l1",
        pickup_lat=10.0,
        pickup_lon=76.3,
        earliest_start_min=480,
        latest_start_min=600,
        duration_minutes=45,
        vehicle_category="car",
        instructor_preference="woman_only",
    )
    for solver in ("greedy", "ortools_gls"):
        res = solve_fleet_routes(
            db=None,
            routing_service=CachedRoutingService(),
            requests=[req_strict],
            resources=resources,
            config=SolverConfig(solver_name=solver, time_limit_ms=500),
        )
        assert not res.constraint_violations
        served_insts = [rt.instructor_id for rt in res.routes if rt.stops]
        assert served_insts == ["i2"]

    res_unserved = solve_fleet_routes(
        db=None,
        routing_service=CachedRoutingService(),
        requests=[req_strict],
        resources=[resources[0]],
        config=SolverConfig(solver_name="ortools_gls", time_limit_ms=500),
    )
    assert len(res_unserved.unserved_requests) == 1
    assert res_unserved.unserved_requests[0].reason_code == "no_woman_instructor"


def test_parent_can_update_linked_learner_preference(client, db):
    ctx = _setup_school_with_instructors(client, db)
    sid = ctx["school_id"]

    client.post(
        "/api/v1/auth/login",
        json={"email": "pref-parent@example.com", "password": "Password!123"},
    )
    res = client.patch(
        f"/api/v1/schools/{sid}/learners/{ctx['m_learner'].id}",
        json={"instructor_preference": "prefer_woman"},
    )
    assert res.status_code == 200

    res_forbid = client.patch(
        f"/api/v1/schools/{sid}/learners/{ctx['m_learner'].id}",
        json={"notes": "Should fail"},
    )
    assert res_forbid.status_code == 403
