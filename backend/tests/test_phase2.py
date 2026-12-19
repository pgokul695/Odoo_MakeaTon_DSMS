from datetime import datetime, timezone
from pydantic import BaseModel
from sqlalchemy import select

from app.core.extensions import EXTENSIONS, ExtensionDefinition
from app.db.models import Audit, Notification, School, SchoolExtension
from tests.test_foundation import login


class SampleExtensionConfig(BaseModel):
    max_bays: int = 2


def test_workspace_and_preferences_persistence_and_isolation(client, db):
    c = client
    s1 = login(c, "owner", "firstgear")

    res = c.get("/api/v1/workspace")
    assert res.status_code == 200
    ws = res.json()
    assert ws["active_school"]["id"] == s1["id"]
    assert "members.manage" in ws["active_school"]["permissions"]
    assert "core.workspace" in ws["active_school"]["capabilities"]

    # Update global + school-scoped preferences
    patch = c.patch(
        "/api/v1/preferences",
        json={
            "theme": "dark",
            "density": "compact",
            "reduced_motion": "reduce",
            "pinned_actions": ["users", "learners"],
            "widget_order": ["quick_links", "school_context"],
            "hidden_widgets": ["action_centre"],
            "sidebar_collapsed": True,
            "default_destination": "/users",
        },
    )
    assert patch.status_code == 200

    prefs = c.get("/api/v1/preferences").json()
    assert prefs["global"] == {
        "theme": "dark",
        "density": "compact",
        "reduced_motion": "reduce",
    }
    assert prefs["workspace"]["pinned_actions"] == ["users", "learners"]
    assert prefs["workspace"]["sidebar_collapsed"] is True
    assert prefs["workspace"]["default_destination"] == "/users"

    # Invalid action or widget IDs must be rejected
    bad_action = c.patch(
        "/api/v1/preferences", json={"pinned_actions": ["nonexistent.action"]}
    )
    assert bad_action.status_code == 422

    bad_widget = c.patch(
        "/api/v1/preferences", json={"widget_order": ["fake_widget"]}
    )
    assert bad_widget.status_code == 422

    # Cross-school preference access must be denied
    hilltop = db.scalar(select(School).filter_by(slug="hilltop"))
    cross = c.get(f"/api/v1/preferences?school_id={hilltop.id}")
    assert cross.status_code == 403

    cross_patch = c.patch(
        "/api/v1/preferences",
        json={"target_school_id": str(hilltop.id), "sidebar_collapsed": False},
    )
    assert cross_patch.status_code == 403

    # Reset workspace defaults
    reset = c.post(f"/api/v1/preferences/reset?school_id={s1['id']}")
    assert reset.status_code == 200
    after_reset = c.get("/api/v1/preferences").json()
    assert after_reset["workspace"]["pinned_actions"] is None
    assert after_reset["workspace"]["sidebar_collapsed"] is False
    assert after_reset["global"]["theme"] == "dark"


def test_global_search_authorization_and_scoping(client, db):
    c = client
    s1 = login(c, "owner", "firstgear")

    # Owner sees learners and members in FirstGear, never Hilltop
    res = c.get(f"/api/v1/search?school_id={s1['id']}&q=Firstgear")
    assert res.status_code == 200
    titles = [item["title"] for item in res.json()["results"]]
    assert any("Arya" in t for t in titles)
    assert not any("Hilltop" in t for t in titles)

    # Cross-school search is forbidden
    hilltop = db.scalar(select(School).filter_by(slug="hilltop"))
    assert c.get(f"/api/v1/search?school_id={hilltop.id}&q=Arya").status_code == 403

    # Parent Maya is linked only to Arya, not Dev
    c.post("/api/v1/auth/logout")
    login(c, "maya", "firstgear")
    maya_arya = c.get(f"/api/v1/search?school_id={s1['id']}&q=Arya").json()["results"]
    assert any(r["entity_type"] == "learner" and "Arya" in r["title"] for r in maya_arya)

    maya_dev = c.get(f"/api/v1/search?school_id={s1['id']}&q=Dev").json()["results"]
    assert not any(r["entity_type"] == "learner" and "Dev" in r["title"] for r in maya_dev)

    # Instructor Isha is assigned to Arya, not Dev
    c.post("/api/v1/auth/logout")
    login(c, "isha", "firstgear")
    isha_dev = c.get(f"/api/v1/search?school_id={s1['id']}&q=Dev").json()["results"]
    assert not any(r["entity_type"] == "learner" and "Dev" in r["title"] for r in isha_dev)


def test_extensions_registry_dependencies_and_authorization(client, db, monkeypatch):
    c = client
    s1 = login(c, "owner", "firstgear")

    # Planned extension (referrals_advanced) cannot be enabled
    planned = c.put(
        f"/api/v1/schools/{s1['id']}/extensions/referrals_advanced",
        json={"enabled": True},
    )
    assert planned.status_code == 400

    # Register isolated test-only extensions to verify enable/disable/dependency/config
    monkeypatch.setitem(
        EXTENSIONS,
        "test_base",
        ExtensionDefinition(
            id="test_base",
            name="Test Base",
            description="Test-only base extension",
            status="available",
            capabilities=("test.base",),
            permissions=("test.read",),
            config_schema=SampleExtensionConfig,
            test_only=True,
        ),
    )
    monkeypatch.setitem(
        EXTENSIONS,
        "test_child",
        ExtensionDefinition(
            id="test_child",
            name="Test Child",
            description="Test-only dependent extension",
            status="available",
            dependencies=("test_base",),
            capabilities=("test.child",),
            test_only=True,
        ),
    )

    # Cannot enable child before base
    missing_dep = c.put(
        f"/api/v1/schools/{s1['id']}/extensions/test_child",
        json={"enabled": True},
    )
    assert missing_dep.status_code == 409

    # Invalid config rejected
    bad_cfg = c.put(
        f"/api/v1/schools/{s1['id']}/extensions/test_base",
        json={"enabled": True, "config": {"max_bays": "not-an-int"}},
    )
    assert bad_cfg.status_code == 422

    # Enable base with valid config, then child
    ok_base = c.put(
        f"/api/v1/schools/{s1['id']}/extensions/test_base",
        json={"enabled": True, "config": {"max_bays": 4}},
    )
    assert ok_base.status_code == 200
    assert "test.base" in ok_base.json()["capabilities"]

    ok_child = c.put(
        f"/api/v1/schools/{s1['id']}/extensions/test_child",
        json={"enabled": True},
    )
    assert ok_child.status_code == 200
    assert "test.child" in ok_child.json()["capabilities"]

    # Cannot disable base while child is enabled
    blocked_disable = c.put(
        f"/api/v1/schools/{s1['id']}/extensions/test_base",
        json={"enabled": False},
    )
    assert blocked_disable.status_code == 409

    # Disable child then base preserves historical row
    assert (
        c.put(
            f"/api/v1/schools/{s1['id']}/extensions/test_child",
            json={"enabled": False},
        ).status_code
        == 200
    )
    assert (
        c.put(
            f"/api/v1/schools/{s1['id']}/extensions/test_base",
            json={"enabled": False},
        ).status_code
        == 200
    )
    row = db.scalar(
        select(SchoolExtension).filter_by(school_id=s1["id"], extension_id="test_base")
    )
    assert row is not None and row.enabled is False and row.config == {"max_bays": 4}
    assert db.scalar(select(Audit).filter_by(event="extension.enabled")) is not None

    # Non-manager cannot inspect or modify extensions
    c.post("/api/v1/auth/logout")
    login(c, "office", "firstgear")
    assert c.get(f"/api/v1/schools/{s1['id']}/extensions").status_code == 403
    assert (
        c.put(
            f"/api/v1/schools/{s1['id']}/extensions/test_base",
            json={"enabled": True},
        ).status_code
        == 403
    )


def test_notifications_and_action_items(client, db):
    c = client
    s1 = login(c, "owner", "firstgear")

    # Action items endpoint returns real operational items (no fabricated items)
    actions = c.get(f"/api/v1/action-items?school_id={s1['id']}")
    assert actions.status_code == 200
    assert isinstance(actions.json()["items"], list)

    # Create a notification for Arya and verify isolation
    arya_school = None
    c.post("/api/v1/auth/logout")
    arya_school = login(c, "arya", "firstgear")
    arya_me = c.get("/api/v1/workspace").json()["user"]

    n = Notification(
        user_id=arya_me["id"],
        school_id=arya_school["id"],
        kind="test.notice",
        title="Welcome",
        body="Workspace ready",
        route="/dashboard",
    )
    db.add(n)
    db.commit()

    listed = c.get(f"/api/v1/notifications?school_id={arya_school['id']}").json()
    assert listed["unread_count"] >= 1
    nid = listed["items"][0]["id"]

    # Another user cannot mark Arya's notification as read
    c.post("/api/v1/auth/logout")
    login(c, "dev", "firstgear")
    assert c.post(f"/api/v1/notifications/{nid}/read").status_code == 404

    # Arya marks it read
    c.post("/api/v1/auth/logout")
    login(c, "arya", "firstgear")
    assert c.post(f"/api/v1/notifications/{nid}/read").status_code == 200
    after = c.get(f"/api/v1/notifications?school_id={arya_school['id']}").json()
    assert after["unread_count"] == 0
