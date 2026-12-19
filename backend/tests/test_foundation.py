from datetime import timedelta
from sqlalchemy import select
import pytest
from app.db.models import Token, Audit, User
from app.integrations.email import provider
from app.accounts import status
from app.core.security import now, hasher

api = "/api/v1"
auth = api + "/auth/"
pwd = "Gear-demo-2026!"
email = "firstgear.arya@example.com"
new = "new@example.com"


def post(c, path, **data):
    return c.post(auth + path, json=data)


def login(c, alias="owner", school="firstgear"):
    assert (
        post(
            c, "login", email=f"{school}.{alias}@example.com", password=pwd
        ).status_code
        == 200
    )
    return c.get(auth + "me").json()["schools"][0]


def token():
    return provider.messages[-1]["text"].split("#")[1].split()[0]


def expire(db):
    db.scalar(select(Token).order_by(Token.expires.desc())).expires = now() - timedelta(
        hours=1
    )
    db.commit()


def register(c):
    assert (
        post(
            c,
            "register",
            email=new,
            name="New",
            school="firstgear",
            role="student",
            password=pwd,
        ).status_code
        == 202
    )
    return token()


def invite(c, recipient=new):
    s = login(c)
    res = post(c, "invitations", email=recipient, school_id=s["id"], role="student")
    assert res.status_code == 201
    return res.json()["id"], s["id"], token()


def test_session(client, db):
    c = client
    assert c.get("/health").status_code == 200
    assert c.get(auth + "me").status_code == 401
    assert post(c, "login", email=email, password="bad").status_code == 401
    login(c)
    assert "password" not in c.get(auth + "me").text
    assert post(c, "logout").is_success
    assert c.get(auth + "me").status_code == 401
    assert (
        c.post(auth + "logout", headers={"Origin": "https://other.example"}).status_code
        == 403
    )
    user = db.scalar(select(User).filter_by(email=email))
    assert user.password_hash != pwd and hasher.verify(user.password_hash, pwd)
    assert db.scalar(select(Audit).filter_by(event="login")).request_id


def test_verify(client, db):
    c = client
    raw = register(c)
    assert post(c, "login", email=new, password=pwd).status_code == 403
    assert post(c, "verify-email", token=raw).is_success
    assert post(c, "verify-email", token=raw).status_code == 400
    assert post(c, "login", email=new, password=pwd).is_success
    assert "Welcome" in provider.messages[-1]["html"]


@pytest.mark.parametrize(
    "flow", ["verify-email", "reset-password", "invitations/accept"]
)
def test_bad_links(client, db, flow):
    if flow == "verify-email":
        raw = register(client)
    elif flow == "reset-password":
        post(client, "forgot-password", email=email)
        raw = token()
    else:
        raw = invite(client)[2]
    expire(db)
    for value in [raw, "invalid"]:
        assert (
            post(
                client,
                flow,
                token=value,
                **({"password": pwd} if flow == "reset-password" else {}),
            ).status_code
            == 400
        )


def test_reset(client, db):
    c = client
    login(c, "arya")
    assert (
        post(c, "forgot-password", email=email).json()
        == post(c, "forgot-password", email=new).json()
    )
    raw = token()
    assert raw not in db.scalar(select(Token.digest))
    assert post(c, "reset-password", token=raw, password=pwd + "2").is_success
    assert "Password changed" in provider.messages[-1]["subject"]
    assert c.get(auth + "me").status_code == 401
    assert post(c, "reset-password", token=raw, password=pwd).status_code == 400
    assert post(c, "login", email=email, password=pwd + "2").is_success


def test_invite(client, db):
    raw = invite(client)[2]
    assert post(
        client, "invitations/accept", token=raw, name="Join", password=pwd
    ).is_success
    assert (
        post(
            client, "invitations/accept", token=raw, name="Join", password=pwd
        ).status_code
        == 400
    )
    assert post(client, "login", email=new, password=pwd).is_success
    assert db.scalar(select(Audit).filter_by(event="invitation.accepted"))


def test_existing(client):
    raw = invite(client, "hilltop.arya@example.com")[2]
    assert post(client, "invitations/accept", token=raw).status_code == 403
    login(client, "arya", "hilltop")
    assert post(client, "invitations/accept", token=raw).is_success
    assert len(client.get(auth + "me").json()["schools"]) == 2


def test_revoked(client):
    tid, sid, raw = invite(client)
    assert post(client, f"invitations/{tid}/revoke?school_id={sid}").is_success
    assert post(client, "invitations/accept", token=raw).status_code == 400


def directory(c):
    s = login(c)
    url = api + "/schools/" + s["id"]
    return (
        s,
        url,
        {
            i["email"].split(".")[1].split("@")[0]: i["id"]
            for i in c.get(url + "/members").json()
        },
    )


def test_isolation(client):
    c = client
    s, url, ids = directory(c)
    path = url + "/learners/"
    for alias in ["arya", "maya", "isha"]:
        login(c, alias)
        assert c.get(path + ids["arya"]).is_success
        assert c.get(path + ids["dev"]).status_code == 404
        assert c.get(url + "/members").status_code == 403
        assert (
            post(
                c, "invitations", email=new, role="admin", school_id=s["id"]
            ).status_code
            == 403
        )
    login(c, "owner", "hilltop")
    assert c.get(url + "/members").status_code == 403
    assert c.get(path + ids["arya"]).status_code == 403
    login(c)
    assert c.put(
        path + ids["arya"] + "/guardians/" + ids["maya"] + "?active=false"
    ).is_success
    login(c, "maya")
    assert c.get(path + ids["arya"]).status_code == 404


def test_admin(client, db):
    c = client
    s, url, ids = directory(c)
    login(c, "admin")
    path = url + "/members/"
    assert c.patch(path + ids["admin"], json={"add": "owner"}).status_code == 403
    assert c.patch(path + ids["arya"], json={"add": "admin"}).status_code == 403
    assert c.patch(path + ids["arya"], json={"add": "parent"}).is_success
    assert c.patch(path + ids["arya"], json={"active": False}).is_success
    assert post(c, "login", email=email, password=pwd).is_success
    assert c.get(url + "/learners/" + ids["arya"]).status_code == 403
    status(db, email, False)
    db.commit()
    assert c.get(auth + "me").status_code == 401
    assert post(c, "login", email=email, password=pwd).status_code == 401


def test_rotation(client, db):
    tid, sid, raw = invite(client)
    path = f"invitations/{tid}/resend?school_id={sid}"
    assert post(client, path).status_code == 429
    db.scalar(select(Token)).created = now() - timedelta(minutes=2)
    db.commit()
    assert post(client, path).is_success
    assert token() != raw
    assert (
        post(
            client, "invitations/accept", token=raw, name="Test", password=pwd
        ).status_code
        == 400
    )


def test_verification_resend(client, db):
    old = register(client)
    post(client, "resend-verification", email=new)
    assert len(provider.messages) == 1
    db.scalar(select(Token)).created = now() - timedelta(minutes=2)
    db.commit()
    post(client, "resend-verification", email=new)
    assert token() != old
    assert post(client, "verify-email", token=old).status_code == 400
    assert post(client, "verify-email", token=token()).is_success


def test_email_failure(client, db, monkeypatch):
    def reject(message):
        raise RuntimeError()

    monkeypatch.setattr(provider, "send", reject)
    s = login(client)
    res = post(client, "invitations", email=new, school_id=s["id"], role="student")
    assert res.status_code == 502
    assert db.scalar(select(Audit).filter_by(event="email.failed"))
    assert not db.scalar(select(Audit).filter_by(event="email.submitted"))


def test_composite_constraint(db):
    from sqlalchemy.exc import IntegrityError
    from app.db.models import School, Guardian

    g = db.scalar(select(Guardian))
    other = db.scalar(select(School).where(School.id != g.school_id))
    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(
            Guardian(school_id=other.id, learner_id=g.learner_id, parent_id=g.parent_id)
        )
        db.flush()


def test_inviter_lost_authority(client, db):
    s, url, ids = directory(client)
    login(client, "isha")
    assert post(
        client, "invitations", email=new, role="student", school_id=s["id"]
    ).is_success
    raw = token()
    login(client)
    assert client.patch(
        url + "/members/" + ids["isha"], json={"active": False}
    ).is_success
    assert (
        post(
            client, "invitations/accept", token=raw, name="Test", password=pwd
        ).status_code
        == 403
    )


def test_self_grant_and_policy(client):
    s = login(client, "isha")
    assert (
        post(
            client,
            "invitations",
            school_id=s["id"],
            email="firstgear.isha@example.com",
            role="student",
        ).status_code
        == 403
    )
    assert (
        post(
            client,
            "register",
            email=new,
            name="Example",
            password=pwd,
            school="hilltop",
            role="student",
        ).status_code
        == 403
    )
    assert (
        post(
            client,
            "register",
            email=new,
            name="Example",
            password=pwd,
            school="firstgear",
            role="admin",
        ).status_code
        == 422
    )


def test_resend_adapter(monkeypatch):
    from app.integrations.email import ResendEmailProvider, resend, cfg

    monkeypatch.setattr(cfg, "email_from", "sender@example.com")
    monkeypatch.setattr(resend, "api_key", None)
    monkeypatch.setattr(resend, "default_http_client", None)

    def capture(message):
        assert message["from"] == "sender@example.com"
        assert message["to"] == [new]
        return {"id": "fake-id"}

    monkeypatch.setattr(resend.Emails, "send", capture)
    assert (
        ResendEmailProvider().send(
            {"to": [new], "html": "test", "text": "test", "subject": "test"}
        )
        == "fake-id"
    )


def test_preferences(client, db):
    from app.db.models import Membership

    home = login(client)
    other = login(client, "arya", "hilltop")
    login(client)
    path = auth + "preferences"
    assert client.patch(path, json={"school_id": other["id"]}).status_code == 403
    assert client.patch(path, json={"theme": "custom"}).status_code == 422
    assert client.patch(
        path, json={"school_id": home["id"], "theme": "dark"}
    ).is_success
    account = client.get(auth + "me").json()
    assert account["theme"] == "dark" and account["school_id"] == home["id"]
    assert "members.manage" in account["schools"][0]["permissions"]
    assert db.scalar(select(Audit).filter_by(event="school.selected"))
    db.scalar(
        select(Membership).filter_by(school_id=home["id"], id=home["member"])
    ).active = False
    db.commit()
    assert client.get(auth + "me").json()["school_id"] is None
    assert client.patch(path, json={"school_id": home["id"]}).status_code == 403


def test_preview(client):
    tid, sid, raw = invite(client)

    def check():
        return post(client, "links/preview", kind="invite", token=raw)

    assert check().json()["school"] == "FirstGear Driving School"
    assert check().json()["email"] == new
    assert post(client, "links/preview", kind="verify", token=raw).status_code == 400
    post(client, f"invitations/{tid}/revoke?school_id={sid}")
    assert "revoked" in check().json()["detail"]


def test_session_expired_and_csrf(client):
    import jwt
    from app.core.config import settings

    login(client)
    key = settings.jwt_secret_key.get_secret_value()
    claims = jwt.decode(client.cookies["session"], key, algorithms=["HS256"])
    claims["exp"] = now() - timedelta(seconds=1)
    client.cookies.clear()
    client.cookies.set("session", jwt.encode(claims, key, algorithm="HS256"))
    assert client.get(auth + "me").status_code == 401
    assert (
        client.post(
            auth + "login",
            headers={"X-CSRF": ""},
            json={"email": email, "password": pwd},
        ).status_code
        == 403
    )


def test_trusted_urls_and_validation(client, db):
    from app.core.config import settings

    res = post(
        client, "login", email=email, password=pwd, return_url="https://invalid.example"
    )
    assert res.status_code == 422 and pwd not in res.text
    raw = register(client)
    message = provider.messages[-1]
    for part in ("text", "html"):
        assert settings.frontend_url + "/verify-email#" + raw in message[part]
        assert pwd not in message[part]
    assert post(client, "links/preview", kind="verify", token=raw).is_success
    assert post(client, "verify-email", token=raw).is_success
    assert (
        "used"
        in post(client, "links/preview", kind="verify", token=raw).json()["detail"]
    )
    assert all(raw not in str(a.details) for a in db.scalars(select(Audit)))


def test_throttle(client):
    for _ in range(40):
        post(client, "logout")
    res = post(client, "login", email=email, password=pwd)
    assert res.status_code == 429 and res.headers["retry-after"] == "60"
