"""AI lead scoring and reply drafting.

Claude reads the lead and returns JSON: a 0-100 score, hot/warm/cold priority,
a one-line reason, and a draft reply email. If the API key is missing or the
call fails, a simple rules-based scorer is used instead so leads are never stuck.
"""
import json
import logging
import re
from dataclasses import dataclass

import httpx

from app.config import settings
from app.models import Lead

log = logging.getLogger("leadflow.ai")
API_URL = "https://api.anthropic.com/v1/messages"


@dataclass
class Assessment:
    score: int
    priority: str
    reason: str
    reply_subject: str
    reply_body: str
    engine: str


SYSTEM = """You triage inbound leads for {company}, a residential HVAC company in Michigan.
Score how likely and how urgently the lead becomes paid work (0-100).
Urgent no-heat/no-cooling and new installs score high; vague or spam-like messages score low.
Then draft a short, friendly reply email from the company (under 120 words) that
references their specific problem and asks them to pick an appointment time.
Never promise prices or exact arrival times.
Respond with ONLY a JSON object with keys:
score (int), priority ("hot"|"warm"|"cold"), reason (one sentence),
reply_subject (string), reply_body (string)."""


def priority_for(score: int) -> str:
    return "hot" if score >= 70 else "warm" if score >= 40 else "cold"


def rules_assess(lead: Lead) -> Assessment:
    """Fallback scorer: transparent keyword rules, no AI."""
    base = {"install": 60, "furnace_repair": 55, "ac_repair": 55, "maintenance": 35, "other": 25}
    score = base.get(lead.service, 25)
    text = (lead.message or "").lower()
    if re.search(r"no heat|not heating|stopped|not working|broke|no (ac|cool)|not cooling|emergency|asap|urgent|today|newborn|baby|elderly|freezing|\b[3-5]\d degrees", text):
        score += 25
    if lead.phone:
        score += 10
    if len(text) < 10:
        score -= 15
    score = max(0, min(100, score))
    first = lead.name.split()[0]
    return Assessment(
        score=score, priority=priority_for(score),
        reason="Rules-based score (AI unavailable).",
        reply_subject=f"Your {lead.service.replace('_', ' ')} request — {settings.company_name}",
        reply_body=(f"Hi {first},\n\nThanks for reaching out to {settings.company_name}. "
                    "We received your request and a technician will follow up shortly. "
                    "Reply with a few times that work for you and we'll get you scheduled.\n\n"
                    f"— The {settings.company_name} team"),
        engine="rules",
    )


def _parse(text: str) -> dict:
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        raise ValueError("no JSON object in model output")
    data = json.loads(match.group(0))
    score = int(data["score"])
    if not 0 <= score <= 100:
        raise ValueError(f"score out of range: {score}")
    for key in ("reason", "reply_subject", "reply_body"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise ValueError(f"missing {key}")
    data["score"] = score
    data["priority"] = priority_for(score)  # derive from score so they never disagree
    return data


def claude_assess(lead: Lead, client: httpx.Client | None = None) -> Assessment:
    payload = {
        "model": settings.anthropic_model,
        "max_tokens": 600,
        "system": SYSTEM.format(company=settings.company_name),
        "messages": [{"role": "user", "content": json.dumps({
            "name": lead.name, "service": lead.service, "message": lead.message,
            "has_phone": bool(lead.phone), "source": lead.source})}],
    }
    headers = {"x-api-key": settings.anthropic_api_key,
               "anthropic-version": "2023-06-01", "content-type": "application/json"}
    own = client is None
    client = client or httpx.Client(timeout=30)
    try:
        r = client.post(API_URL, json=payload, headers=headers)
        r.raise_for_status()
        text = "".join(b.get("text", "") for b in r.json().get("content", []))
        d = _parse(text)
        return Assessment(d["score"], d["priority"], d["reason"].strip(),
                          d["reply_subject"].strip(), d["reply_body"].strip(),
                          settings.anthropic_model)
    finally:
        if own:
            client.close()


def _user_content(lead: Lead) -> str:
    return json.dumps({"name": lead.name, "service": lead.service, "message": lead.message,
                       "has_phone": bool(lead.phone), "source": lead.source})


def local_assess(lead: Lead, client: httpx.Client | None = None) -> Assessment:
    """LM Studio exposes an OpenAI-compatible API on your own Mac (free, private)."""
    payload = {
        "model": settings.local_model,
        "temperature": 0.2,
        "max_tokens": 600,
        "messages": [{"role": "system", "content": SYSTEM.format(company=settings.company_name)},
                     {"role": "user", "content": _user_content(lead)}],
    }
    own = client is None
    client = client or httpx.Client(timeout=90)  # local models are slower
    try:
        r = client.post(f"{settings.lmstudio_url}/v1/chat/completions", json=payload)
        r.raise_for_status()
        d = _parse(r.json()["choices"][0]["message"]["content"])
        return Assessment(d["score"], d["priority"], d["reason"].strip(),
                          d["reply_subject"].strip(), d["reply_body"].strip(),
                          f"local:{settings.local_model}")
    finally:
        if own:
            client.close()


def assess(lead: Lead, client: httpx.Client | None = None) -> Assessment:
    if settings.ai_provider == "anthropic" and settings.anthropic_api_key:
        fn = claude_assess
    elif settings.ai_provider == "lmstudio":
        fn = local_assess
    else:
        return rules_assess(lead)
    try:
        return fn(lead, client)
    except Exception as e:  # network error, bad JSON, rate limit...
        detail = str(e)[:200]
        if isinstance(e, httpx.HTTPStatusError):  # include the API's own error message
            detail = f"HTTP {e.response.status_code}: {e.response.text[:300]}"
        log.warning("AI scoring failed, using rules", extra={"extra_fields": {
            "lead_id": lead.id, "error": type(e).__name__, "detail": detail}})
        return rules_assess(lead)
