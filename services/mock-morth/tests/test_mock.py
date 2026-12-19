from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_fixture():
    assert client.get("/vahan/vehicles/ZZ00XX0001").json()["synthetic"]


def test_missing():
    assert client.get("/vahan/vehicles/unknown").status_code == 404
