import httpx
import pytest

from app import ai
from app.models import Lead


def make_lead(**kw):
    d = dict(id=1, name="Sam Test", email="s@example.com", phone="586-555-0100",
             service="furnace_repair", message="No heat since last night, urgent", source="web_form")
    d.update(kw)
    return Lead(**d)


def fake_client(text=None, status=200):
    def handler(request):
        assert request.headers["x-api-key"] == "test-key"
        if status != 200:
            return httpx.Response(status, json={"error": "boom"})
        return httpx.Response(200, json={"content": [{"type": "text", "text": text}]})
    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.fixture
def with_key(monkeypatch):
    monkeypatch.setattr(ai.settings, "anthropic_api_key", "test-key")
    monkeypatch.setattr(ai.settings, "ai_provider", "anthropic")


def test_rules_urgent_furnace_is_hot():
    a = ai.rules_assess(make_lead())
    assert a.priority == "hot" and a.engine == "rules"
    assert "Sam" in a.reply_body


def test_rules_vague_maintenance_is_cold():
    a = ai.rules_assess(make_lead(service="maintenance", message="hi", phone=None))
    assert a.priority == "cold"


def test_claude_json_is_parsed(with_key):
    text = ('Sure! {"score": 88, "priority": "warm", "reason": "No heat, urgent.", '
            '"reply_subject": "We can help", "reply_body": "Hi Sam..."}')
    a = ai.assess(make_lead(), client=fake_client(text))
    assert a.score == 88
    assert a.priority == "hot"        # derived from score, model's label ignored
    assert a.engine == ai.settings.anthropic_model


@pytest.mark.parametrize("text", ["not json", '{"score": 150, "reason": "x", "reply_subject": "s", "reply_body": "b"}',
                                  '{"score": 50, "reason": "", "reply_subject": "s", "reply_body": "b"}'])
def test_bad_model_output_falls_back_to_rules(with_key, text):
    assert ai.assess(make_lead(), client=fake_client(text)).engine == "rules"


def test_api_error_falls_back_to_rules(with_key):
    assert ai.assess(make_lead(), client=fake_client(status=529)).engine == "rules"


def test_no_key_uses_rules(monkeypatch):
    monkeypatch.setattr(ai.settings, "ai_provider", "anthropic")
    monkeypatch.setattr(ai.settings, "anthropic_api_key", "")
    assert ai.assess(make_lead()).engine == "rules"


def test_local_lmstudio_parsed(monkeypatch):
    monkeypatch.setattr(ai.settings, "ai_provider", "lmstudio")
    text = '{"score": 30, "reason": "Vague.", "reply_subject": "Hi", "reply_body": "Hello"}'
    client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(
        200, json={"choices": [{"message": {"content": text}}]})))
    a = ai.assess(make_lead(), client=client)
    assert a.score == 30 and a.priority == "cold" and a.engine.startswith("local:")


def test_local_down_falls_back(monkeypatch):
    monkeypatch.setattr(ai.settings, "ai_provider", "lmstudio")
    client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(503)))
    assert ai.assess(make_lead(), client=client).engine == "rules"
