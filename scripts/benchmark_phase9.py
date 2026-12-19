"""
Reproducible Phase 9 performance benchmark script.
Measures median and P95 latencies against the live local FastAPI app & PostgreSQL.
Usage:
  cd backend && .venv/bin/python ../scripts/benchmark_phase9.py
"""
import statistics
import time

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import School
from app.db.session import engine
from app.main import app
from app.optimization.benchmarks import run_benchmark_suite


def measure(fn, runs: int = 10) -> tuple[float, float]:
    times = []
    for _ in range(runs):
        t0 = time.perf_counter()
        fn()
        times.append((time.perf_counter() - t0) * 1000.0)
    times.sort()
    p50 = statistics.median(times)
    p95 = times[min(int(len(times) * 0.95), len(times) - 1)]
    return round(p50, 2), round(p95, 2)


def main() -> None:
    with Session(engine) as db:
        school = db.scalar(select(School).filter_by(slug="firstgear"))
        if not school:
            print("Run app.seed first.")
            return
        school_id = str(school.id)

    client = TestClient(app)
    r = client.post(
        "/api/v1/auth/login",
        json={"email": "firstgear.owner@example.com", "password": "Gear-demo-2026!"},
        headers={"Origin": "http://localhost:3000", "X-CSRF": "1"},
    )
    assert r.status_code == 200, r.text

    ops = {
        "health_check": lambda: client.get("/health"),
        "workspace_init": lambda: client.get("/api/v1/workspace"),
        "user_directory": lambda: client.get(f"/api/v1/schools/{school_id}/users?page=1&page_size=25"),
        "global_search": lambda: client.get(f"/api/v1/schools/{school_id}/search?q=firstgear"),
        "analytics_overview": lambda: client.get(f"/api/v1/schools/{school_id}/analytics/overview?period=month"),
        "capacity_planning": lambda: client.get(f"/api/v1/schools/{school_id}/analytics/capacity-planning"),
        "availability_lessons": lambda: client.get(f"/api/v1/schools/{school_id}/lessons"),
    }

    print(f"Benchmarking against school={school_id} (10 iterations each):")
    for name, fn in ops.items():
        p50, p95 = measure(fn, runs=10)
        print(f"  {name}: p50={p50} ms, p95={p95} ms")

    print("Running solver benchmark (6 vehicles, 18 requests & 18 vehicles, 72 requests):")
    for row in run_benchmark_suite(
        scenarios=[("Medium fleet (6v/18r)", 6, 18, 800), ("FirstGear fleet (18v/72r)", 18, 72, 1200)]
    ):
        print(f"  {row}")


if __name__ == "__main__":
    main()
