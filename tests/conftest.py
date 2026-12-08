"""Tests use a throwaway SQLite database, so they never touch real data."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app import db as dbmod
from app.config import settings
from app.db import Base, get_session, make_engine
from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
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
    monkeypatch.setattr(dbmod, "SessionLocal", TestSession)   # background tasks too
    monkeypatch.setattr(dbmod, "engine", engine)
    monkeypatch.setattr("app.main.engine", engine)             # lifespan create_all
    monkeypatch.setattr(settings, "anthropic_api_key", "")     # never call a real AI
    monkeypatch.setattr(settings, "ai_provider", "none")
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def lead_payload():
    return {"name": "Dana Fixture", "email": "Dana@Example.com", "phone": "(586) 555-0142",
            "service": "ac_repair", "message": "AC blowing warm air", "source": "web_form"}
