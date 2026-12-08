"""Business rules for leads, kept separate from the web layer so they are easy to test."""
import logging
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.logging_setup import log_event
from app.models import Activity, Lead, utcnow
from app.schemas import LeadIn

log = logging.getLogger("leadflow.leads")
DUPLICATE_WINDOW = timedelta(days=30)


def find_recent_duplicate(db: Session, email: str) -> Lead | None:
    cutoff = utcnow() - DUPLICATE_WINDOW
    stmt = (select(Lead)
            .where(func.lower(Lead.email) == email.lower(), Lead.created_at >= cutoff)
            .order_by(Lead.id.desc()))
    return db.scalars(stmt).first()


def create_lead(db: Session, data: LeadIn) -> tuple[Lead, bool]:
    """Save a new lead, or return the existing one if the same email
    submitted in the last 30 days. Returns (lead, is_duplicate)."""
    existing = find_recent_duplicate(db, data.email)
    if existing:
        db.add(Activity(lead_id=existing.id, kind="duplicate_attempt",
                        detail=f"service={data.service} source={data.source}"))
        db.commit()
        log_event(log, "duplicate lead", lead_id=existing.id, source=data.source)
        return existing, True

    lead = Lead(**data.model_dump() | {"email": data.email.lower()})
    db.add(lead)
    db.flush()  # assigns lead.id
    db.add(Activity(lead_id=lead.id, kind="created", detail=f"source={data.source}"))
    db.commit()
    log_event(log, "lead created", lead_id=lead.id, service=lead.service, source=lead.source)
    return lead, False


def score_lead(db: Session, lead: Lead, assess_fn=None) -> "AIResult":
    """Run AI (or fallback) scoring, store the result, move lead to 'scored'."""
    from app import ai
    from app.models import AIResult

    a = (assess_fn or ai.assess)(lead)
    result = AIResult(lead_id=lead.id, score=a.score, priority=a.priority, reason=a.reason,
                      reply_subject=a.reply_subject, reply_body=a.reply_body, engine=a.engine)
    db.add(result)
    lead.score = a.score
    if lead.status == "new":
        lead.status = "scored"
    db.add(Activity(lead_id=lead.id, kind="scored",
                    detail=f"score={a.score} priority={a.priority} engine={a.engine}"))
    db.flush()
    from app.followups import schedule_sequence
    schedule_sequence(db, lead, result)
    db.commit()
    log_event(log, "lead scored", lead_id=lead.id, score=a.score,
              priority=a.priority, engine=a.engine)
    return result


def set_status(db: Session, lead: Lead, new_status: str) -> Lead:
    from app.followups import STOP_STATUSES, cancel_pending
    old = lead.status
    lead.status = new_status
    db.add(Activity(lead_id=lead.id, kind="status_changed", detail=f"{old} -> {new_status}"))
    if new_status in STOP_STATUSES:
        cancel_pending(db, lead, f"status {new_status}")
    db.commit()
    log_event(log, "status changed", lead_id=lead.id, old=old, new=new_status)
    return lead
