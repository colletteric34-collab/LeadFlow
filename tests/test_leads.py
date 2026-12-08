def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "database": "ok"}


def test_create_lead_saves_and_normalizes(client, lead_payload):
    r = client.post("/leads", json=lead_payload)
    assert r.status_code == 201
    body = r.json()
    assert body["duplicate"] is False
    lead = body["lead"]
    assert lead["email"] == "dana@example.com"          # lowercased
    assert lead["phone"] == "586-555-0142"              # normalized
    assert lead["status"] == "new"
    assert lead["score"] is None


def test_duplicate_within_30_days_returns_existing(client, lead_payload):
    first = client.post("/leads", json=lead_payload).json()["lead"]
    lead_payload["email"] = "DANA@example.com"         # same person, different case
    r = client.post("/leads", json=lead_payload)
    assert r.status_code == 200
    assert r.json()["duplicate"] is True
    assert r.json()["lead"]["id"] == first["id"]
    kinds = [a["kind"] for a in client.get(f"/leads/{first['id']}").json()["activities"]]
    assert kinds == ["created", "scored", "sequence_scheduled", "duplicate_attempt"]


def test_rejects_bad_email(client, lead_payload):
    lead_payload["email"] = "not-an-email"
    assert client.post("/leads", json=lead_payload).status_code == 422


def test_rejects_bad_phone(client, lead_payload):
    lead_payload["phone"] = "12345"
    assert client.post("/leads", json=lead_payload).status_code == 422


def test_rejects_unknown_service(client, lead_payload):
    lead_payload["service"] = "plumbing"
    assert client.post("/leads", json=lead_payload).status_code == 422


def test_phone_optional(client, lead_payload):
    lead_payload.pop("phone")
    r = client.post("/leads", json=lead_payload)
    assert r.status_code == 201 and r.json()["lead"]["phone"] is None


def test_list_and_filter(client, lead_payload):
    client.post("/leads", json=lead_payload)
    lead_payload["email"] = "other@example.com"
    client.post("/leads", json=lead_payload)
    assert len(client.get("/leads").json()) == 2
    assert len(client.get("/leads?status=scored").json()) == 2
    assert client.get("/leads?status=won").json() == []
    assert client.get("/leads?status=bogus").status_code == 422


def test_get_missing_lead_404(client):
    assert client.get("/leads/999").status_code == 404


def test_new_lead_is_scored_automatically(client, lead_payload):
    lead_id = client.post("/leads", json=lead_payload).json()["lead"]["id"]
    detail = client.get(f"/leads/{lead_id}").json()
    assert detail["status"] == "scored"
    assert detail["ai"]["priority"] in ("hot", "warm", "cold")
    assert detail["ai"]["engine"] == "rules"           # no API key in tests
    assert [a["kind"] for a in detail["activities"]] == ["created", "scored", "sequence_scheduled"]


def test_rescore_endpoint(client, lead_payload):
    lead_id = client.post("/leads", json=lead_payload).json()["lead"]["id"]
    r = client.post(f"/leads/{lead_id}/score")
    assert r.status_code == 200 and 0 <= r.json()["score"] <= 100
    assert client.post("/leads/999/score").status_code == 404
