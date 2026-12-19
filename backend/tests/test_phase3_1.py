from sqlalchemy import select

from app.db.models import Audit, School
from tests.test_foundation import login


def test_members_paged_sort_filter_and_group_counts(client, db):
    c = client
    s1 = login(c, "owner", "firstgear")

    # Multi-role filter + sort + school-wide group counts
    res = c.get(
        f"/api/v1/schools/{s1['id']}/members/paged"
        "?role=student&role=instructor&sort_by=role&sort_dir=asc&group_by=role&page=1&page_size=2"
    )
    assert res.status_code == 200
    data = res.json()
    assert data["total"] == 12  # 10 instructors + arya, dev
    assert len(data["items"]) == 2
    assert data["group_counts"] == {"instructor": 10, "student": 2}
    assert "last_login" in data["items"][0]

    # Search by email/name
    q_res = c.get(f"/api/v1/schools/{s1['id']}/members/paged?q=arya")
    assert q_res.status_code == 200
    assert q_res.json()["total"] == 1


def test_bulk_status_and_role_security(client, db):
    c = client
    s1 = login(c, "owner", "firstgear")
    hilltop = db.scalar(select(School).filter_by(slug="hilltop"))

    members = c.get(f"/api/v1/schools/{s1['id']}/members").json()
    owner_m = next(m for m in members if "owner" in m["roles"])
    admin_m = next(m for m in members if "admin" in m["roles"])
    arya_m = next(m for m in members if "arya" in m["email"])
    dev_m = next(m for m in members if "dev" in m["email"])

    # Cross-school member id
    c.post("/api/v1/auth/logout")
    s2 = login(c, "owner", "hilltop")
    hilltop_members = c.get(f"/api/v1/schools/{s2['id']}/members").json()
    hilltop_arya = next(m for m in hilltop_members if "arya" in m["email"])

    c.post("/api/v1/auth/logout")
    login(c, "owner", "firstgear")

    # Bulk deactivate: arya succeeds, owner self fails, hilltop_arya fails
    bulk_deact = c.post(
        f"/api/v1/schools/{s1['id']}/members/bulk/status",
        json={
            "member_ids": [arya_m["id"], owner_m["id"], hilltop_arya["id"]],
            "active": False,
        },
    )
    assert bulk_deact.status_code == 200
    res_data = bulk_deact.json()
    assert res_data["updated"] == [arya_m["id"]]
    failed_ids = {f["id"] for f in res_data["failed"]}
    assert owner_m["id"] in failed_ids
    assert hilltop_arya["id"] in failed_ids
    assert db.scalar(select(Audit).filter_by(event="membership.deactivated")) is not None

    # Reactivate arya
    assert (
        c.post(
            f"/api/v1/schools/{s1['id']}/members/bulk/status",
            json={"member_ids": [arya_m["id"]], "active": True},
        ).json()["updated"]
        == [arya_m["id"]]
    )

    # Bulk add role preserves existing student role on dev
    add_role = c.post(
        f"/api/v1/schools/{s1['id']}/members/bulk/roles",
        json={"member_ids": [dev_m["id"]], "operation": "add", "role": "parent"},
    )
    assert add_role.status_code == 200
    assert add_role.json()["updated"] == [dev_m["id"]]
    dev_detail = c.get(f"/api/v1/schools/{s1['id']}/members/{dev_m['id']}").json()
    assert set(dev_detail["roles"]) == {"student", "parent"}

    # Removing last role is rejected
    rem_both = c.post(
        f"/api/v1/schools/{s1['id']}/members/bulk/roles",
        json={"member_ids": [arya_m["id"]], "operation": "remove", "role": "student"},
    )
    assert rem_both.status_code == 200
    assert rem_both.json()["failed"][0]["id"] == arya_m["id"]

    # Admin cannot escalate privileges by adding admin role
    c.post("/api/v1/auth/logout")
    login(c, "admin", "firstgear")
    esc = c.post(
        f"/api/v1/schools/{s1['id']}/members/bulk/roles",
        json={"member_ids": [dev_m["id"]], "operation": "add", "role": "admin"},
    )
    assert esc.status_code == 403
    assert admin_m["id"]


def test_invitations_paged_bulk_and_view_prefs(client, db):
    c = client
    s1 = login(c, "owner", "firstgear")

    inv1 = c.post(
        "/api/v1/auth/invitations",
        json={"school_id": s1["id"], "email": "bulk1@example.com", "role": "student"},
    )
    assert inv1.status_code == 201
    inv_id = inv1.json()["id"]

    paged = c.get(f"/api/v1/schools/{s1['id']}/invitations/paged?status=pending")
    assert paged.status_code == 200
    assert paged.json()["counts"]["pending"] >= 1

    # Immediate bulk resend hits 60s cooldown and reports per-record failure
    resend = c.post(
        f"/api/v1/schools/{s1['id']}/invitations/bulk/resend",
        json={"invitation_ids": [inv_id]},
    )
    assert resend.status_code == 200
    assert len(resend.json()["failed"]) == 1

    # Bulk revoke succeeds
    revoke = c.post(
        f"/api/v1/schools/{s1['id']}/invitations/bulk/revoke",
        json={"invitation_ids": [inv_id]},
    )
    assert revoke.status_code == 200
    assert revoke.json()["updated"] == [inv_id]

    # Save users_view_prefs
    pref_res = c.patch(
        "/api/v1/preferences",
        json={
            "users_view_prefs": {
                "default_tab": "invitations",
                "sort_by": "email",
                "sort_dir": "desc",
                "group_by": "role",
                "page_size": 50,
                "visible_columns": ["email", "roles", "status"],
            }
        },
    )
    assert pref_res.status_code == 200
    ws = c.get("/api/v1/workspace").json()
    assert ws["workspace_preferences"]["users_view_prefs"]["page_size"] == 50
    assert ws["workspace_preferences"]["users_view_prefs"]["default_tab"] == "invitations"
