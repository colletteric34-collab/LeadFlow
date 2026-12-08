def test_empty_report(client):
    r = client.get("/reports/summary").json()
    assert r["total_leads"] == 0 and r["booked_rate"] is None
    assert "no new leads" in client.get("/reports/summary.txt").text


def test_report_counts_real_rows(client, lead_payload, monkeypatch):
    from app import followups
    monkeypatch.setattr(followups, "send_email", lambda *a: None)
    lead_payload["message"] = "no heat urgent"
    a = client.post("/leads", json=lead_payload).json()["lead"]["id"]
    lead_payload.update(email="b@example.com", service="maintenance", message="tune up sometime")
    b = client.post("/leads", json=lead_payload).json()["lead"]["id"]
    client.patch(f"/leads/{b}/status", json={"status": "won"})
    client.post("/followups/run")

    r = client.get("/reports/summary").json()
    assert r["total_leads"] == 2
    assert r["by_service"] == {"ac_repair": 1, "maintenance": 1}
    assert r["won"] == 1 and r["booked_rate"] == 0.5
    assert r["emails"]["sent"] == 1 and r["emails"]["cancelled"] == 3
    assert r["ai_fallbacks"] == 2          # tests run without AI
    text = client.get("/reports/summary.txt").text
    assert "New leads: 2" in text and "Booked or won: 50%" in text


def test_report_days_validated(client):
    assert client.get("/reports/summary?days=0").status_code == 422
