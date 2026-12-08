"""Business performance report built from real database rows (no invented numbers)."""
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AIResult, FollowUp, Lead, utcnow


def summary(db: Session, days: int = 7) -> dict:
    since = utcnow() - timedelta(days=days)
    leads = db.scalars(select(Lead).where(Lead.created_at >= since)).all()
    total = len(leads)

    def count_by(attr):
        out: dict[str, int] = {}
        for lead in leads:
            key = getattr(lead, attr)
            out[key] = out.get(key, 0) + 1
        return dict(sorted(out.items(), key=lambda kv: -kv[1]))

    ids = [l.id for l in leads] or [-1]
    latest_ai = {}
    for r in db.scalars(select(AIResult).where(AIResult.lead_id.in_(ids)).order_by(AIResult.id)):
        latest_ai[r.lead_id] = r
    priorities: dict[str, int] = {}
    for r in latest_ai.values():
        priorities[r.priority] = priorities.get(r.priority, 0) + 1
    scores = [l.score for l in leads if l.score is not None]
    emails = dict(db.execute(select(FollowUp.status, func.count())
                             .where(FollowUp.lead_id.in_(ids)).group_by(FollowUp.status)).all())
    won = sum(1 for l in leads if l.status == "won")
    booked = sum(1 for l in leads if l.status in ("booked", "won"))
    return {
        "period_days": days,
        "total_leads": total,
        "by_status": count_by("status"),
        "by_service": count_by("service"),
        "by_source": count_by("source"),
        "by_priority": priorities,
        "avg_score": round(sum(scores) / len(scores), 1) if scores else None,
        "booked_rate": round(booked / total, 3) if total else None,
        "won": won,
        "emails": {k: emails.get(k, 0) for k in ("sent", "pending", "failed", "cancelled")},
        "ai_fallbacks": sum(1 for r in latest_ai.values() if r.engine == "rules"),
    }


def as_text(s: dict) -> str:
    """Short plain-text version for Telegram or email."""
    if not s["total_leads"]:
        return f"LeadFlow — last {s['period_days']} days: no new leads."
    pct = f"{s['booked_rate']*100:.0f}%" if s["booked_rate"] is not None else "n/a"
    pri = ", ".join(f"{k} {v}" for k, v in s["by_priority"].items()) or "none scored"
    svc = ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in list(s["by_service"].items())[:3])
    e = s["emails"]
    lines = [
        f"LeadFlow report — last {s['period_days']} days",
        f"New leads: {s['total_leads']} (avg score {s['avg_score']})",
        f"Priority: {pri}",
        f"Top services: {svc}",
        f"Booked or won: {pct}",
        f"Emails: {e['sent']} sent, {e['pending']} pending, {e['failed']} failed",
    ]
    if e["failed"] or s["ai_fallbacks"]:
        lines.append(f"⚠️ Attention: {e['failed']} failed emails, {s['ai_fallbacks']} leads scored without AI")
    return "\n".join(lines)
