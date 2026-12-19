from datetime import date

from tests.test_foundation import login


def test_payroll_extension_lifecycle_and_duplicate_period_prevention(client, db):
    s1 = login(client, "owner", "firstgear")

    # Disabled -> 403
    assert client.get(f"/api/v1/schools/{s1['id']}/payroll/runs").status_code == 403

    # Enable payroll extension
    assert (
        client.put(
            f"/api/v1/schools/{s1['id']}/extensions/payroll",
            json={"enabled": True},
        ).status_code
        == 200
    )

    insts = client.get(f"/api/v1/schools/{s1['id']}/instructors").json()
    isha = next(i for i in insts if "isha" in i["email"])

    # Upsert profile
    r_prof = client.put(
        f"/api/v1/schools/{s1['id']}/payroll/profiles/{isha['id']}",
        json={"employment_type": "full_time", "base_salary_paise": 2500000},
    )
    assert r_prof.status_code == 200, r_prof.text

    # Generate payroll run
    p0 = date(2026, 12, 1)
    p1 = date(2026, 12, 31)
    r_run = client.post(
        f"/api/v1/schools/{s1['id']}/payroll/runs",
        json={"period_start": p0.isoformat(), "period_end": p1.isoformat()},
    )
    assert r_run.status_code == 201, r_run.text
    run_id = r_run.json()["id"]
    assert r_run.json()["total_gross_paise"] >= 2500000

    # Duplicate run for same period blocked -> 409
    r_dup = client.post(
        f"/api/v1/schools/{s1['id']}/payroll/runs",
        json={"period_start": p0.isoformat(), "period_end": p1.isoformat()},
    )
    assert r_dup.status_code == 409

    # Approve & mark paid
    assert (
        client.post(
            f"/api/v1/schools/{s1['id']}/payroll/runs/{run_id}/approve", json={}
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/schools/{s1['id']}/payroll/runs/{run_id}/mark-paid", json={}
        ).status_code
        == 200
    )

    # Non-owner/admin (arya) denied
    login(client, "arya", "firstgear")
    assert client.get(f"/api/v1/schools/{s1['id']}/payroll/runs").status_code == 403
