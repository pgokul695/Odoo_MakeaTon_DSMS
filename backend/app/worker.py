"""
Standalone lightweight operational worker for Phase 6 schedule recovery
and lesson reminders. Runs natively without Redis or Celery:
  cd backend && .venv/bin/python -m app.worker --once
"""
import argparse
from datetime import datetime, timezone
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import ScheduledLesson, ScheduledReminder, User
from app.db.session import engine
from app.modules.notifications import notify
from app.modules.recovery import process_pending_recovery_cases


def process_due_reminders(db: Session) -> int:
    now_utc = datetime.now(timezone.utc)
    due = db.scalars(
        select(ScheduledReminder)
        .filter(
            ScheduledReminder.status == "PENDING",
            ScheduledReminder.remind_at <= now_utc,
        )
        .limit(50)
    ).all()
    sent = 0
    for rem in due:
        l = db.scalar(
            select(ScheduledLesson).filter_by(
                school_id=rem.school_id, id=rem.lesson_id
            )
        )
        if (
            not l
            or l.status not in {"CONFIRMED", "CHECK_IN_PENDING"}
            or l.schedule_version != rem.schedule_version
        ):
            rem.status = "CANCELLED"
            continue
        u = db.scalar(select(User).filter_by(id=rem.recipient_user_id))
        if u and u.active:
            notify(
                db,
                u.id,
                "lesson.reminder",
                f"Upcoming lesson reminder: {l.lesson_code}",
                f"Your {l.activity_type.replace('_', ' ')} lesson starts at {l.planned_start_at.isoformat()}.",
                school_id=rem.school_id,
                route="/schedule",
                entity_type="scheduled_lessons",
                entity_id=l.id,
            )
            rem.status = "SENT"
            rem.sent_at = now_utc
            sent += 1
        else:
            rem.status = "CANCELLED"
    return sent


def run_worker_cycle() -> dict:
    with Session(engine) as db, db.begin():
        rec = process_pending_recovery_cases(db)
        rem_sent = process_due_reminders(db)
    return {"recovery": rec, "reminders_sent": rem_sent}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="FirstGear Scheduling & Recovery Worker")
    parser.add_argument("--once", action="store_true", help="Run a single cycle and exit")
    parser.add_argument("--interval", type=int, default=30, help="Poll interval seconds")
    args = parser.parse_args()

    if args.once:
        print(run_worker_cycle())
    else:
        while True:
            print(run_worker_cycle())
            time.sleep(args.interval)
