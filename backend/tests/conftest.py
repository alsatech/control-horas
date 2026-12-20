import os
from decimal import Decimal

import pytest

os.environ.setdefault("JWT_SECRET", "test-secret-" + "x" * 32)
os.environ["GITHUB_TOKEN"] = ""
os.environ["GITHUB_REPOS"] = ""
# Tests drop and recreate every table, so they only ever run against TEST_DATABASE_URL.
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://postgres@/horas_test?host=/tmp&port=5433"
)
assert "test" in os.environ["DATABASE_URL"], "TEST_DATABASE_URL debe apuntar a una base de pruebas"

from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, get_db, get_engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Project, User  # noqa: E402
from app.security import hash_password  # noqa: E402

PW = "password-123"


@pytest.fixture()
def client():
    engine = get_engine()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    db = next(get_db())
    db.add_all([
        User(email="alfredo@x.com", name="Alfredo", password_hash=hash_password(PW), role="superadmin",
             bill_rate_usd=Decimal(15)),
        User(email="hector@x.com", name="Héctor", password_hash=hash_password(PW), role="member",
             bill_rate_usd=Decimal(15), monthly_pay_mxn=Decimal(16000)),
        User(email="carlos@x.com", name="Carlos", password_hash=hash_password(PW), role="viewer"),
        Project(name="SAGE"),
        Project(name="4DX"),
    ])
    db.commit()
    db.close()
    yield TestClient(app)


def login(client, email):
    r = client.post("/api/auth/login", json={"email": email, "password": PW})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture()
def admin(client):
    return login(client, "alfredo@x.com")


@pytest.fixture()
def hector(client):
    return login(client, "hector@x.com")


@pytest.fixture()
def carlos(client):
    return login(client, "carlos@x.com")
