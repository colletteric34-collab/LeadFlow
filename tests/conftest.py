"""Tests use a throwaway SQLite database, so they never touch real data."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.db import Base, get_session, make_engine
from app.main import app


@pytest.fixture
def client(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    TestSession = sessionmaker(bind=engine, expire_on_commit=False)

    def override():
        s = TestSession()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_session] = override
    app.router.on_startup.clear()  # don't connect to real Postgres in tests
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def lead_payload():
    return {"name": "Dana Fixture", "email": "Dana@Example.com", "phone": "(586) 555-0142",
            "service": "ac_repair", "message": "AC blowing warm air", "source": "web_form"}
