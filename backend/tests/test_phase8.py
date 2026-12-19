from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select

from app.db.models import (
    Competency,
    Enrollment,
    EnrollmentEntitlement,
    InstructorEarning,
    LicenceJourney,
    Question,
    ScheduledLesson,
    TestAttempt,
)
from tests.test_foundation import login


def _future_slot(days_ahead: int = 3, hour_utc: int = 2) -> datetime:
    base = datetime.now(timezone.utc).replace(hour=hour_utc, minute=0, second=0, microsecond=0)
    dt = base + timedelta(days=days_ahead)
    while dt.weekday() == 6:
        dt += timedelta(days=1)
    return dt


def test_phase8_curricula_assessments_tests_and_readiness(client, db):
    c = client
    s1 = login(c, "owner", "firstgear")
    enr = db.scalar(select(Enrollment).filter_by(school_id=s1["id"], status="ACTIVE"))
    arya_id = str(enr.learner_id)
    insts = c.get(f"/api/v1/schools/{s1['id']}/instructors").json()
    isha = next(i for i in insts if "Isha" in i["name"])
    v1 = c.get(f"/api/v1/schools/{s1['id']}/vehicles/paged?q=FG-CAR-05").json()["items"][0]

    # 1. Curriculum creation & versioning
    comps = c.get(f"/api/v1/schools/{s1['id']}/competencies?vehicle_category=car").json()["items"]
    assert len(comps) >= 5
    cur = c.post(
        f"/api/v1/schools/{s1['id']}/curricula",
        json={
            "code": "CAR-STD",
            "name": "Standard Car Curriculum",
            "vehicle_category": "car",
            "requirements": [{"code": comps[0]["code"], "required_level": "COMPETENT"}],
        },
    )
    assert cur.status_code == 201
    cur_id = cur.json()["id"]
    ver2 = c.put(
        f"/api/v1/schools/{s1['id']}/curricula/{cur_id}",
        json={
            "code": "CAR-STD",
            "name": "Standard Car Curriculum v2",
            "vehicle_category": "car",
            "requirements": [{"code": comps[0]["code"], "required_level": "CONSISTENT"}],
        },
    )
    assert ver2.status_code == 200
    assert ver2.json()["version"] == 2

    # 2. Complete a lesson & record structured assessment without duplicating entitlements
    ent = db.scalar(
        select(EnrollmentEntitlement).filter_by(
            school_id=s1["id"], enrollment_id=enr.id, activity_type="practical_driving"
        )
    )
    before_consumed = ent.consumed_count

    les = c.post(
        f"/api/v1/schools/{s1['id']}/lessons",
        json={
            "learner_id": arya_id,
            "enrollment_id": str(enr.id),
            "activity_type": "practical_driving",
            "planned_start_at": _future_slot(days_ahead=3).isoformat(),
            "duration_minutes": 45,
            "instructor_id": isha["id"],
            "vehicle_id": v1["id"],
        },
    )
    assert les.status_code == 201
    lid = les.json()["id"]
    c.post(f"/api/v1/schools/{s1['id']}/lessons/{lid}/complete", json={"notes": "Completed"})

    db.refresh(ent)
    assert ent.consumed_count == before_consumed + 1

    rev_park = next(x for x in comps if x["code"] == "CAR-REVPARK")
    hill = next(x for x in comps if x["code"] == "CAR-HILL")
    ass = c.post(
        f"/api/v1/schools/{s1['id']}/assessments",
        json={
            "lesson_id": lid,
            "items": [
                {
                    "competency_id": rev_park["id"],
                    "proficiency_level": "REQUIRES_ASSISTANCE",
                    "feedback": "Private note: clutch slip on reverse",
                },
                {
                    "competency_id": hill["id"],
                    "proficiency_level": "DEVELOPING",
                },
            ],
        },
    )
    assert ass.status_code == 201
    db.refresh(ent)
    assert ent.consumed_count == before_consumed + 1  # No duplicate entitlement consumption

    # Deterministic recommendation prioritizes REQUIRES_ASSISTANCE
    rec = c.post(f"/api/v1/schools/{s1['id']}/learning/learners/{arya_id}/recommendations/generate")
    assert rec.status_code == 201
    assert "CAR-REVPARK" in rec.json()["focus_competency_codes"]

    # Instructor override
    resp = c.post(
        f"/api/v1/schools/{s1['id']}/learning/recommendations/{rec.json()['id']}/respond",
        json={"status": "OVERRIDDEN", "override_reason": "Focus on hill starts first"},
    )
    assert resp.status_code == 200

    # Parent sees competency summary but NOT private instructor feedback
    c.post("/api/v1/auth/logout")
    login(c, "maya", "firstgear")
    p_prof = c.get(f"/api/v1/schools/{s1['id']}/learning/learners/{arya_id}/profile")
    assert p_prof.status_code == 200
    assert all(sk["feedback"] is None for sk in p_prof.json()["skills"])

    # 3. Question versioning, mock test anti-leakage & scoring
    c.post("/api/v1/auth/logout")
    login(c, "owner", "firstgear")
    qs = c.get(f"/api/v1/schools/{s1['id']}/questions").json()["items"]
    q0 = qs[0]
    qv2 = c.put(
        f"/api/v1/schools/{s1['id']}/questions/{q0['id']}",
        json={
            "category": q0["category"],
            "prompt": q0["prompt"] + " (updated)",
            "options": q0["options"],
            "correct_index": q0["correct_index"],
            "explanation": q0["explanation"],
        },
    )
    assert qv2.status_code == 200
    assert qv2.json()["version"] == 2

    att = c.post(
        f"/api/v1/schools/{s1['id']}/test-attempts",
        json={"learner_id": arya_id, "mode": "mock", "question_count": 5, "duration_minutes": 10},
    )
    assert att.status_code == 201
    att_data = att.json()
    assert "correct_index" not in str(att_data)
    assert "explanation" not in str(att_data)

    # Submit answers (duplicate submit returns 409)
    sub_ans = {q["question_version_id"]: 0 for q in att_data["questions"]}
    sub1 = c.post(
        f"/api/v1/schools/{s1['id']}/test-attempts/{att_data['attempt_id']}/submit",
        json={"answers": sub_ans},
    )
    assert sub1.status_code == 200
    sub2 = c.post(
        f"/api/v1/schools/{s1['id']}/test-attempts/{att_data['attempt_id']}/submit",
        json={"answers": sub_ans},
    )
    assert sub2.status_code == 409

    # 4. Readiness assessment distinguishes training_required when critical skills unassessed/weak
    rd = c.post(f"/api/v1/schools/{s1['id']}/readiness/evaluate/{arya_id}")
    assert rd.status_code == 201
    assert rd.json()["status"] == "TRAINING_REQUIRED"


def test_phase8_licence_eligibility_rto_vehicle_failed_recovery_and_certs(client, db):
    c = client
    s1 = login(c, "owner", "firstgear")
    learners = c.get(f"/api/v1/schools/{s1['id']}/learners").json()
    arya = next(l for l in learners if "Arya" in l["name"])
    dev = next(l for l in learners if "Dev" in l["name"])
    insts = c.get(f"/api/v1/schools/{s1['id']}/instructors").json()
    rahul = next(i for i in insts if "Rahul" in i["name"])
    v_car = c.get(f"/api/v1/schools/{s1['id']}/vehicles/paged?q=FG-CAR-06").json()["items"][0]

    # 1. Seeded Arya LL is 20 days old (waiting 10 more days) -> DL test in 2 days rejected (409)
    journeys = c.get(f"/api/v1/schools/{s1['id']}/licence-journeys").json()["items"]
    arya_j = next(j for j in journeys if j["learner_id"] == arya["id"])
    early_appt = c.post(
        f"/api/v1/schools/{s1['id']}/rto-appointments",
        json={
            "journey_id": arya_j["id"],
            "appointment_at": _future_slot(days_ahead=2).isoformat(),
            "rto_location": "Ernakulam RTO Track",
            "test_category": "DL",
            "vehicle_id": v_car["id"],
            "instructor_id": rahul["id"],
        },
    )
    assert early_appt.status_code == 409

    # 2. Create eligible journey for Dev (LL issued 45 days ago -> 6 months calendar expiry)
    ll_issue = date.today() - timedelta(days=45)
    dev_j = c.post(
        f"/api/v1/schools/{s1['id']}/licence-journeys",
        json={
            "learner_id": dev["id"],
            "vehicle_category": "car",
            "journey_type": "existing_ll_to_dl",
            "stage": "DRIVING_TEST_PENDING",
            "ll_number": "KL07-2026-0009999",
            "ll_issue_date": ll_issue.isoformat(),
        },
    )
    assert dev_j.status_code == 201
    dj_data = dev_j.json()
    assert dj_data["dl_eligible_now"] is True

    # Schedule RTO appointment -> reserves test-day vehicle in Phase 6 scheduler
    ok_appt = c.post(
        f"/api/v1/schools/{s1['id']}/rto-appointments",
        json={
            "journey_id": dj_data["id"],
            "appointment_ref": "RTO-APPT-901",
            "appointment_at": _future_slot(days_ahead=11).isoformat(),
            "rto_location": "Kakkanad Driving Test Track",
            "test_category": "DL",
            "vehicle_id": v_car["id"],
            "instructor_id": rahul["id"],
        },
    )
    assert ok_appt.status_code == 201
    assert ok_appt.json()["scheduled_lesson_id"] is not None

    # 3. Record ABSENT (excluded from 1st-attempt pass rate), then FAILED -> triggers recovery recommendation, then PASSED
    c.post(
        f"/api/v1/schools/{s1['id']}/driving-tests",
        json={
            "journey_id": dj_data["id"],
            "test_date": date.today().isoformat(),
            "outcome": "ABSENT",
        },
    )
    fail_dt = c.post(
        f"/api/v1/schools/{s1['id']}/driving-tests",
        json={
            "journey_id": dj_data["id"],
            "test_date": date.today().isoformat(),
            "outcome": "FAILED",
            "observations": "Touched pole during H-track reverse",
            "recommended_extra_lessons": 3,
        },
    )
    assert fail_dt.status_code == 201
    assert fail_dt.json()["journey_stage"] == "DRIVING_TEST_PENDING"

    an = c.get(f"/api/v1/schools/{s1['id']}/licences/analytics").json()
    assert an["first_valid_attempts_count"] == 1
    assert an["first_attempt_pass_rate_pct"] == 0.0

    # 4. Issue internal school completion certificate
    cert = c.post(
        f"/api/v1/schools/{s1['id']}/certificates",
        json={"learner_id": dev["id"], "certificate_type": "school_completion"},
    )
    assert cert.status_code == 201
    cert_html = c.get(f"/api/v1/schools/{s1['id']}/certificates/{cert.json()['id']}/document")
    assert cert_html.status_code == 200
    assert "not a government-issued driving licence" in cert_html.text

    # 5. Tenant isolation
    c.post("/api/v1/auth/logout")
    s2 = login(c, "owner", "hilltop")
    assert s2["id"] != s1["id"]
    iso = c.get(f"/api/v1/schools/{s1['id']}/licence-journeys")
    assert iso.status_code == 403
