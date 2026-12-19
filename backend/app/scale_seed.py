"""
Opt-in synthetic scale-test seeder (separate school: `scale-test-school`).
Seeds:
- 2,000 learners, 1,000 linked parents, 50 instructors, 75 vehicles
- 3,000 enquiries, 2,500 enrollments, 20,000 lessons
- 5,000 invoices, 8,000 payments, 10,000 notifications

Usage (development/testing only, NEVER production):
  cd backend && .venv/bin/python -m app.scale_seed
"""
from datetime import date, datetime, timedelta, timezone
import sys
from uuid import uuid4

from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hasher
from app.db.models import (
    Course,
    Enquiry,
    Enrollment,
    Guardian,
    Instructor,
    Invoice,
    Learner,
    Membership,
    Notification,
    Payment,
    Role,
    ScheduledLesson,
    School,
    SchoolBillingConfig,
    User,
    Vehicle,
)
from app.db.session import engine

SCALE_PASSWORD = "Gear-demo-2026!"


def run_scale_seed() -> None:
    if settings.app_env == "production":
        print("ERROR: scale_seed must never run in production.", file=sys.stderr)
        sys.exit(1)

    pw_hash = hasher.hash(SCALE_PASSWORD)
    now_utc = datetime.now(timezone.utc)
    today = date.today()

    with Session(engine) as db, db.begin():
        school = db.scalar(select(School).filter_by(slug="scale-test-school"))
        if school:
            existing_l = db.scalar(
                select(func.count(Learner.member_id)).filter_by(school_id=school.id)
            ) or 0
            if existing_l >= 2000:
                print("Scale-test school already seeded (>= 2000 learners). Skipping.")
                return
        else:
            school = School(
                id=uuid4(),
                name="Scale Test Driving Academy",
                slug="scale-test-school",
                timezone="Asia/Kolkata",
            )
            db.add(school)
            db.flush()

        sid = school.id
        db.add(SchoolBillingConfig(school_id=sid, legal_name="Scale Test Driving Academy"))

        # Owner
        owner_uid = uuid4()
        owner_mid = uuid4()
        db.execute(
            insert(User),
            [{"id": owner_uid, "name": "Scale Owner", "email": "scale.owner@example.com", "password_hash": pw_hash, "verified": True, "active": True}],
        )
        db.execute(
            insert(Membership),
            [{"id": owner_mid, "school_id": sid, "user_id": owner_uid, "active": True}],
        )
        db.execute(
            insert(Role),
            [{"id": uuid4(), "school_id": sid, "member_id": owner_mid, "role": "owner"}],
        )

        # 50 Instructors
        inst_users, inst_mems, inst_roles, inst_rows = [], [], [], []
        inst_mids = []
        for i in range(1, 51):
            uid, mid = uuid4(), uuid4()
            inst_mids.append(mid)
            inst_users.append({"id": uid, "name": f"Scale Instructor {i:02d}", "email": f"scale.inst{i}@example.com", "password_hash": pw_hash, "verified": True, "active": True})
            inst_mems.append({"id": mid, "school_id": sid, "user_id": uid, "active": True})
            inst_roles.append({"id": uuid4(), "school_id": sid, "member_id": mid, "role": "instructor"})
            inst_rows.append({"school_id": sid, "member_id": mid, "display_name": f"Scale Instructor {i:02d}", "vehicle_categories": ["car", "two_wheeler"], "engagement_status": "active"})
        db.execute(insert(User), inst_users)
        db.execute(insert(Membership), inst_mems)
        db.execute(insert(Role), inst_roles)
        db.execute(insert(Instructor), inst_rows)

        # 2,000 Learners
        lr_users, lr_mems, lr_roles, lr_rows = [], [], [], []
        learner_mids = []
        for i in range(1, 2001):
            uid, mid = uuid4(), uuid4()
            learner_mids.append(mid)
            lr_users.append({"id": uid, "name": f"Scale Learner {i:04d}", "email": f"scale.learner{i}@example.com", "password_hash": pw_hash, "verified": True, "active": True})
            lr_mems.append({"id": mid, "school_id": sid, "user_id": uid, "active": True})
            lr_roles.append({"id": uuid4(), "school_id": sid, "member_id": mid, "role": "student"})
            lr_rows.append({
                "school_id": sid,
                "member_id": mid,
                "display_name": f"Scale Learner {i:04d}",
                "phone": f"+919700{i:06d}",
                "instructor_id": inst_mids[i % 50],
                "vehicle_interest": "car" if i % 4 != 0 else "two_wheeler",
            })
        db.execute(insert(User), lr_users)
        db.execute(insert(Membership), lr_mems)
        db.execute(insert(Role), lr_roles)
        db.execute(insert(Learner), lr_rows)

        # 1,000 Parents
        pr_users, pr_mems, pr_roles, pr_links = [], [], [], []
        for i in range(1, 1001):
            uid, mid = uuid4(), uuid4()
            pr_users.append({"id": uid, "name": f"Scale Parent {i:04d}", "email": f"scale.parent{i}@example.com", "password_hash": pw_hash, "verified": True, "active": True})
            pr_mems.append({"id": mid, "school_id": sid, "user_id": uid, "active": True})
            pr_roles.append({"id": uuid4(), "school_id": sid, "member_id": mid, "role": "parent"})
            pr_links.append({"id": uuid4(), "school_id": sid, "learner_id": learner_mids[i - 1], "parent_id": mid, "relationship_type": "parent", "active": True})
        db.execute(insert(User), pr_users)
        db.execute(insert(Membership), pr_mems)
        db.execute(insert(Role), pr_roles)
        db.execute(insert(Guardian), pr_links)

        # 4 Courses
        course_ids = []
        course_rows = []
        for code, name, cat, price, cnt, dur in [
            ("SC_CAR", "Car Learner", "car", 750000, 20, 45),
            ("SC_CAR_LIC", "Car + Licence", "car", 1050000, 20, 45),
            ("SC_2W", "Two-Wheeler", "two_wheeler", 350000, 10, 30),
            ("SC_REF", "Refresher", "refresher", 70000, 5, 60),
        ]:
            cid = uuid4()
            course_ids.append((cid, name, price))
            course_rows.append({
                "id": cid, "school_id": sid, "code": code, "name": name,
                "description": f"{name} package", "vehicle_category": cat,
                "pricing_model": "package", "base_price_paise": price,
                "extra_lesson_price_paise": 45000, "cancellation_hours": 3,
                "practical_lesson_count": cnt, "lesson_duration_minutes": dur,
                "active": True,
            })
        db.execute(insert(Course), course_rows)

        # 75 Vehicles
        veh_ids = []
        veh_rows = []
        for i in range(1, 76):
            vid = uuid4()
            veh_ids.append(vid)
            is_car = i <= 50
            veh_rows.append({
                "id": vid, "school_id": sid,
                "fleet_code": f"SC-V-{i:03d}",
                "registration_number": f"ZZ99SC{1000 + i}",
                "manufacturer": "Maruti Suzuki" if is_car else "Honda",
                "model": "Swift" if is_car else "Activa",
                "vehicle_category": "car" if is_car else "two_wheeler",
                "transmission": "manual" if (is_car and i % 3 != 0) else "automatic",
                "dual_control": is_car,
                "operational_status": "available" if i % 15 != 0 else "restricted",
            })
        db.execute(insert(Vehicle), veh_rows)

        # 3,000 Enquiries
        statuses = ["NEW", "CONTACTED", "INTERESTED", "CONVERTED", "CLOSED"]
        enq_rows = [
            {
                "id": uuid4(), "school_id": sid,
                "enquiry_code": f"SC-ENQ-{i:05d}",
                "name": f"Scale Prospect {i:04d}",
                "phone": f"+919600{i:06d}",
                "source": "walk_in" if i % 2 == 0 else "phone",
                "status": statuses[i % 5],
            }
            for i in range(1, 3001)
        ]
        db.execute(insert(Enquiry), enq_rows)

        # 2,500 Enrollments
        enr_ids = []
        enr_rows = []
        for i in range(1, 2501):
            eid = uuid4()
            lid = learner_mids[(i - 1) % 2000]
            cid, cname, cprice = course_ids[i % 4]
            enr_ids.append((eid, lid, cprice))
            enr_rows.append({
                "id": eid, "school_id": sid,
                "enrollment_code": f"SC-ENR-{i:05d}",
                "learner_id": lid, "course_id": cid,
                "course_snapshot": {"name": cname},
                "agreed_price_paise": cprice,
                "status": "ACTIVE" if i % 5 != 0 else "COMPLETED",
                "created_by_member_id": owner_mid,
            })
        db.execute(insert(Enrollment), enr_rows)

        # 20,000 Lessons (batched in chunks of 5,000)
        lesson_rows = []
        l_statuses = ["COMPLETED", "COMPLETED", "COMPLETED", "CONFIRMED", "CANCELLED"]
        for i in range(1, 20001):
            eid, lid, _ = enr_ids[i % 2500]
            st = now_utc - timedelta(days=(i % 180) - 7, hours=(i % 10))
            lesson_rows.append({
                "id": uuid4(), "school_id": sid,
                "lesson_code": f"SC-LSN-{i:05d}",
                "learner_id": lid, "enrollment_id": eid,
                "activity_type": "practical_driving",
                "booking_source": "staff",
                "status": l_statuses[i % 5],
                "planned_start_at": st,
                "planned_end_at": st + timedelta(minutes=45),
                "instructor_id": inst_mids[i % 50],
                "vehicle_id": veh_ids[i % 50],
                "created_by_member_id": owner_mid,
            })
            if len(lesson_rows) >= 5000:
                db.execute(insert(ScheduledLesson), lesson_rows)
                lesson_rows.clear()
        if lesson_rows:
            db.execute(insert(ScheduledLesson), lesson_rows)

        # 5,000 Invoices + 8,000 Payments
        inv_rows = []
        inv_ids = []
        for i in range(1, 5001):
            iid = uuid4()
            eid, lid, price = enr_ids[i % 2500]
            paid = price if i % 3 == 0 else (price // 2 if i % 3 == 1 else 0)
            inv_ids.append((iid, lid, paid))
            inv_rows.append({
                "id": iid, "school_id": sid,
                "invoice_number": f"SC-INV-{i:05d}",
                "learner_id": lid, "enrollment_id": eid,
                "billing_category": "course_enrollment",
                "document_status": "ISSUED",
                "issue_date": today - timedelta(days=i % 90),
                "due_date": today + timedelta(days=15 - (i % 30)),
                "subtotal_paise": price, "total_paise": price, "paid_paise": paid,
                "created_by_member_id": owner_mid,
            })
        db.execute(insert(Invoice), inv_rows)

        pmt_rows = []
        for i in range(1, 8001):
            iid, lid, _ = inv_ids[i % 5000]
            pmt_rows.append({
                "id": uuid4(), "school_id": sid,
                "receipt_number": f"SC-RCP-{i:05d}",
                "learner_id": lid, "invoice_id": iid,
                "amount_paise": 100000, "allocated_paise": 100000,
                "method": "upi" if i % 2 == 0 else "cash",
                "source": "manual",
                "received_at": now_utc - timedelta(days=i % 90),
                "recorded_by_member_id": owner_mid,
            })
            if len(pmt_rows) >= 4000:
                db.execute(insert(Payment), pmt_rows)
                pmt_rows.clear()
        if pmt_rows:
            db.execute(insert(Payment), pmt_rows)

        # 10,000 Notifications for scale.owner@example.com
        notif_rows = []
        for i in range(1, 10001):
            notif_rows.append({
                "id": uuid4(), "school_id": sid, "user_id": owner_uid,
                "kind": "lesson.reminder" if i % 2 == 0 else "payment.received",
                "title": f"Scale Notification {i:05d}",
                "body": f"Synthetic notification record #{i}",
                "route": "/schedule",
            })
            if len(notif_rows) >= 5000:
                db.execute(insert(Notification), notif_rows)
                notif_rows.clear()
        if notif_rows:
            db.execute(insert(Notification), notif_rows)


if __name__ == "__main__":
    run_scale_seed()
    print("Scale-test dataset seeded successfully (2,000 learners, 20,000 lessons).")
