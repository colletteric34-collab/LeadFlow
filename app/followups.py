"""Follow-up sequences.

When a lead is scored, three emails are scheduled:
  step 1: the AI-drafted reply (right away for hot leads, within 1 hour otherwise)
  step 2: a check-in 2 days later
  step 3: a last nudge 5 days later
Any pending emails are cancelled once the lead is booked, won or lost.
n8n calls POST /followups/run on a schedule to send whatever is due.
"""
import logging
import smtplib
from datetime import timedelta
from email.message import EmailMessage

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.logging_setup import log_event
from app.models import Activity, AIResult, FollowUp, Lead, utcnow

log = logging.getLogger("leadflow.followups")
STOP_STATUSES = {"booked", "won", "lost"}
SAFE_SMTP_HOSTS = {"localhost", "127.0.0.1", "mailpit"}


def schedule_sequence(db: Session, lead: Lead, ai: AIResult) -> list[FollowUp]:
    if db.scalars(select(FollowUp).where(FollowUp.lead_id == lead.id)).first():
        return []  # already scheduled (e.g. on a re-score)
    now = utcnow()
    first = lead.name.split()[0]
    co = settings.company_name
    steps = [
        (1, now if ai.priority == "hot" else now + timedelta(hours=1), ai.reply_subject, ai.reply_body),
        (2, now + timedelta(days=2), f"Still need help with your HVAC, {first}?",
         f"Hi {first},\n\nJust checking in on your request. We have openings this week — "
         f"reply with a time that works and we'll lock it in.\n\n— {co}"),
        (3, now + timedelta(days=5), "Last check-in from " + co,
         f"Hi {first},\n\nWe don't want you left without heat or cooling. If you still need "
         f"service, just reply to this email. Otherwise, no further messages from us.\n\n— {co}"),
    ]
    items = [FollowUp(lead_id=lead.id, step=s, due_at=d, subject=subj, body=body)
             for s, d, subj, body in steps]
    db.add_all(items)
    db.add(Activity(lead_id=lead.id, kind="sequence_scheduled", detail="3 follow-ups"))
    return items


def cancel_pending(db: Session, lead: Lead, reason: str) -> int:
    pending = db.scalars(select(FollowUp).where(FollowUp.lead_id == lead.id,
                                                FollowUp.status == "pending")).all()
    for f in pending:
        f.status = "cancelled"
    if pending:
        db.add(Activity(lead_id=lead.id, kind="sequence_cancelled", detail=reason))
    return len(pending)


def send_email(to: str, subject: str, body: str) -> None:
    if settings.smtp_host not in SAFE_SMTP_HOSTS and not settings.allow_real_email:
        raise RuntimeError(f"refusing to send via {settings.smtp_host}: test inbox only")
    msg = EmailMessage()
    msg["From"] = settings.mail_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as s:
        s.send_message(msg)


def run_due(db: Session, sender=None, limit: int = 100) -> dict:
    """Send every follow-up that is due. Safe to call repeatedly."""
    sender = sender or send_email
    due = db.scalars(select(FollowUp).where(FollowUp.status == "pending",
                                            FollowUp.due_at <= utcnow())
                     .order_by(FollowUp.due_at).limit(limit)).all()
    counts = {"sent": 0, "failed": 0, "cancelled": 0}
    for f in due:
        lead = db.get(Lead, f.lead_id)
        if lead.status in STOP_STATUSES:
            f.status = "cancelled"
            counts["cancelled"] += 1
            continue
        try:
            sender(lead.email, f.subject, f.body)
            f.status, f.sent_at = "sent", utcnow()
            if lead.status in ("new", "scored"):
                lead.status = "contacted"
            db.add(Activity(lead_id=lead.id, kind="email_sent", detail=f"step={f.step}"))
            counts["sent"] += 1
        except Exception as e:
            f.status, f.error = "failed", f"{type(e).__name__}: {e}"[:500]
            db.add(Activity(lead_id=lead.id, kind="email_failed", detail=f"step={f.step}"))
            counts["failed"] += 1
        db.commit()
    log_event(log, "follow-up run", **counts)
    return counts
