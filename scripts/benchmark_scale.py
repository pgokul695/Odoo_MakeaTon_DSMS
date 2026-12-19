"""
Reproducible Scale-Test Performance Benchmark (Phase 9.2).
Measures p50 & p95 latencies against `scale-test-school` (2,000 learners, 20,000 lessons, 5,000 invoices, 10,000 notifications)
plus PostgreSQL EXPLAIN ANALYZE.
Usage:
  cd backend && PYTHONPATH=. .venv/bin/python ../scripts/benchmark_scale.py
"""
import statistics
import time

from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db.models import School
from app.db.session import engine
from app.main import app


def measure(fn, runs: int = 10) -> tuple[float, float, dict]:
    times = []
    last = {}
    for _ in range(runs):
        t0 = time.perf_counter()
        resp = fn()
        times.append((time.perf_counter() - t0) * 1000.0)
        assert resp.status_code == 200, resp.text
        last = resp.json()
    times.sort()
    p50 = statistics.median(times)
    p95 = times[min(int(len(times) * 0.95), len(times) - 1)]
    return round(p50, 2), round(p95, 2), last


def main() -> None:
    with Session(engine) as db:
        school = db.scalar(select(School).filter_by(slug="scale-test-school"))
        if not school:
            print("Run `python -m app.scale_seed` first.")
            return
        sid = str(school.id)

        print("=== PostgreSQL EXPLAIN ANALYZE ===")
        plan1 = db.execute(
            text(
                "EXPLAIN ANALYZE SELECT id, lesson_code, planned_start_at "
                "FROM scheduled_lessons WHERE school_id = :sid "
                "ORDER BY planned_start_at DESC, id DESC LIMIT 25 OFFSET 5000"
            ),
            {"sid": school.id},
        ).all()
        for r in plan1[:6]:
            print(" ", r[0])

    client = TestClient(app)
    r = client.post(
        "/api/v1/auth/login",
        json={"email": "scale.owner@example.com", "password": "Gear-demo-2026!"},
        headers={"Origin": "http://localhost:3000", "X-CSRF": "1"},
    )
    assert r.status_code == 200, r.text

    cases = {
        "learners_p1_25": lambda: client.get(f"/api/v1/schools/{sid}/learners/paged?page=1&page_size=25"),
        "learners_p40_25": lambda: client.get(f"/api/v1/schools/{sid}/learners/paged?page=40&page_size=25"),
        "learners_search_1850": lambda: client.get(f"/api/v1/schools/{sid}/learners/paged?q=1850&page=1&page_size=25"),
        "enquiries_p1_25": lambda: client.get(f"/api/v1/schools/{sid}/enquiries?page=1&page_size=25"),
        "enrollments_p1_25": lambda: client.get(f"/api/v1/schools/{sid}/enrollments/paged?page=1&page_size=25"),
        "lessons_p1_25": lambda: client.get(f"/api/v1/schools/{sid}/lessons/paged?page=1&page_size=25"),
        "lessons_p400_25": lambda: client.get(f"/api/v1/schools/{sid}/lessons/paged?page=400&page_size=25"),
        "lessons_search_19500": lambda: client.get(f"/api/v1/schools/{sid}/lessons/paged?q=19500&page=1&page_size=25"),
        "invoices_overdue_p1": lambda: client.get(f"/api/v1/schools/{sid}/invoices/paged?payment_status=overdue&page=1&page_size=25"),
        "payments_p1_25": lambda: client.get(f"/api/v1/schools/{sid}/payments/paged?page=1&page_size=25"),
        "notifications_p1_25": lambda: client.get(f"/api/v1/notifications/paged?school_id={sid}&page=1&page_size=25"),
    }

    print(f"\n=== Scale Benchmark (school={sid}) ===")
    for name, fn in cases.items():
        p50, p95, sample = measure(fn, runs=10)
        print(f"  {name}: p50={p50} ms, p95={p95} ms, total={sample.get('total')}, returned={len(sample.get('items', []))}")


if __name__ == "__main__":
    main()
