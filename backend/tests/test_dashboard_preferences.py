from tests.test_foundation import login


def test_dashboard_widget_sizes_and_extension_widgets_persist(client):
    c = client
    s = login(c, "owner", "firstgear")

    res = c.patch(
        "/api/v1/preferences",
        json={
            "target_school_id": s["id"],
            "widget_order": [
                "quick_links",
                "action_centre",
                "simulator_overview",
                "payroll_overview",
                "accounting_overview",
                "branch_overview",
            ],
            "hidden_widgets": ["account_security"],
            "widget_sizes": {
                "quick_links": "full",
                "action_centre": "half",
                "simulator_overview": "small",
            },
        },
    )
    assert res.status_code == 200, res.text

    ws = c.get("/api/v1/workspace")
    assert ws.status_code == 200
    wp = ws.json()["workspace_preferences"]
    assert wp["widget_sizes"]["action_centre"] == "half"
    assert wp["widget_sizes"]["simulator_overview"] == "small"
    assert "simulator_overview" in wp["widget_order"]
    assert "account_security" in wp["hidden_widgets"]

    # Partial update merges widget_sizes without wiping previous keys
    res2 = c.patch(
        "/api/v1/preferences",
        json={
            "target_school_id": s["id"],
            "widget_sizes": {"action_centre": "full"},
        },
    )
    assert res2.status_code == 200
    wp2 = c.get("/api/v1/workspace").json()["workspace_preferences"]
    assert wp2["widget_sizes"]["action_centre"] == "full"
    assert wp2["widget_sizes"]["simulator_overview"] == "small"

    # Reject unknown widget ID or invalid size
    bad_size = c.patch(
        "/api/v1/preferences",
        json={
            "target_school_id": s["id"],
            "widget_sizes": {"action_centre": "giant"},
        },
    )
    assert bad_size.status_code == 422

    bad_widget = c.patch(
        "/api/v1/preferences",
        json={
            "target_school_id": s["id"],
            "widget_sizes": {"nonexistent_widget": "half"},
        },
    )
    assert bad_widget.status_code == 422

    # Reset clears widget_sizes
    rst = c.post(f"/api/v1/preferences/reset?school_id={s['id']}")
    assert rst.status_code == 200
    wp3 = c.get("/api/v1/workspace").json()["workspace_preferences"]
    assert wp3["widget_sizes"] == {}
    assert wp3["widget_order"] is None
    assert wp3["hidden_widgets"] == []
