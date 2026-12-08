from datetime import timedelta

import pytest
from sqlalchemy import select

from app import db as dbmod
from app import followups
from app.models import FollowUp, utcnow


@pytest.fixture
def outbox(monkeypatch):
    sent = []
    monkeypatch.setattr(followups, "send_email", lambda to, subj, body: sent.append((to, subj)))
    return sent


def rows(lead_id):
    with dbmod.SessionLocal() as s:
        return s.scalars(select(FollowUp).where(FollowUp.lead_id == lead_id).order_by(FollowUp.step)).all()


def make_due(lead_id, step):
    with dbmod.SessionLocal() as s:
        f = s.scalars(select(FollowUp).where(FollowUp.lead_id == lead_id, FollowUp.step == step)).one()
        f.due_at = utcnow() - timedelta(minutes=1)
        s.commit()


def test_scoring_schedules_three_followups(client, lead_payload):
    lid = client.post("/leads", json=lead_payload).json()["lead"]["id"]
    assert [f.step for f in rows(lid)] == [1, 2, 3]
    assert all(f.status == "pending" for f in rows(lid))


def test_hot_lead_first_email_sends_immediately(client, lead_payload, outbox):
    lead_payload["message"] = "No heat, urgent, house is 50 degrees"
    lid = client.post("/leads", json=lead_payload).json()["lead"]["id"]
    r = client.post("/followups/run").json()
    assert r["sent"] == 1 and outbox[0][0] == "dana@example.com"
    assert client.get(f"/leads/{lid}").json()["status"] == "contacted"
    assert client.post("/followups/run").json()["sent"] == 0      # not sent twice


def test_booking_cancels_remaining(client, lead_payload, outbox):
    lid = client.post("/leads", json=lead_payload).json()["lead"]["id"]
    assert client.patch(f"/leads/{lid}/status", json={"status": "booked"}).status_code == 200
    make_due(lid, 2)
    assert client.post("/followups/run").json()["sent"] == 0
    assert {f.status for f in rows(lid)} == {"cancelled"}
    assert outbox == []


def test_send_failure_is_recorded(client, lead_payload, monkeypatch):
    def boom(*a):
        raise ConnectionError("smtp down")
    monkeypatch.setattr(followups, "send_email", boom)
    lead_payload["message"] = "no heat urgent"
    lid = client.post("/leads", json=lead_payload).json()["lead"]["id"]
    assert client.post("/followups/run").json()["failed"] == 1
    assert rows(lid)[0].status == "failed" and "smtp down" in rows(lid)[0].error


def test_bad_status_rejected(client, lead_payload):
    lid = client.post("/leads", json=lead_payload).json()["lead"]["id"]
    assert client.patch(f"/leads/{lid}/status", json={"status": "maybe"}).status_code == 422


def test_refuses_non_test_smtp(monkeypatch):
    monkeypatch.setattr(followups.settings, "smtp_host", "smtp.gmail.com")
    monkeypatch.setattr(followups.settings, "allow_real_email", False)
    with pytest.raises(RuntimeError, match="test inbox only"):
        followups.send_email("x@example.com", "s", "b")
