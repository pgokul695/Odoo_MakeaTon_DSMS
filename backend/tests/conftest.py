import os
import secrets
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from dotenv import dotenv_values

url = os.environ["TEST_DATABASE_URL"]
target = make_url(url)
dev = os.getenv("DATABASE_URL") or dotenv_values(".env").get("DATABASE_URL")
if not (
    target.drivername == "postgresql+psycopg"
    and target.database.endswith("_test")
    and target.host in (None, "localhost", "127.0.0.1")
    and set(target.query) <= {"host", "port"}
    and str(target.query.get("host", "/")).startswith("/")
    and (not dev or target.database != make_url(dev).database)
):
    raise RuntimeError("Provide a separate local PostgreSQL database ending in _test")
os.environ.update(
    APP_ENV="test",
    EMAIL_PROVIDER="test",
    DATABASE_URL=url,
    JWT_SECRET_KEY=secrets.token_hex(32),
    FRONTEND_URL="http://localhost:3000",
)

from app.main import app, attempts
from app.db.models import Base
from app.db.session import database, engine
from app.seed import seed
from app.integrations.email import provider


@pytest.fixture(scope="session")
def connection():
    with engine.connect() as c, c.begin() as outer:
        assert c.scalar(text("select current_database()")) == target.database
        schema = "checks_" + uuid4().hex
        c.execute(text("create schema if not exists ext"))
        c.execute(text("create extension if not exists btree_gist schema ext"))
        c.execute(text(f"create schema {schema}"))
        c.execute(text(f"set local search_path to {schema}, ext"))
        Base.metadata.create_all(c)
        with Session(c, join_transaction_mode="create_savepoint") as db:
            seed(db)
            db.commit()
        yield c
        outer.rollback()


@pytest.fixture
def db(connection):
    with connection.begin_nested() as savepoint:
        with Session(
            connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
        ) as session:
            yield session
        savepoint.rollback()


@pytest.fixture
def client(db):
    attempts.clear()
    provider.messages.clear()

    def override():
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise

    app.dependency_overrides[database] = override
    with TestClient(
        app, headers={"Origin": "http://localhost:3000", "X-CSRF": "1"}
    ) as c:
        yield c
    app.dependency_overrides.clear()
