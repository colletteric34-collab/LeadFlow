"""Database tables."""
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

LEAD_STATUSES = ("new", "scored", "contacted", "booked", "won", "lost")


def utcnow():
    return datetime.now(timezone.utc)


class Lead(Base):
    __tablename__ = "leads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254), index=True)
    phone: Mapped[str | None] = mapped_column(String(32))
    service: Mapped[str] = mapped_column(String(40))        # e.g. ac_repair
    message: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(40), default="web_form")
    status: Mapped[str] = mapped_column(String(20), default="new", index=True)
    score: Mapped[int | None] = mapped_column(Integer)        # 0-100, set by AI (Stage 2)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    activities: Mapped[list["Activity"]] = relationship(back_populates="lead", order_by="Activity.id")


class AIResult(Base):
    """What the AI decided about a lead, kept separately so every run is auditable."""
    __tablename__ = "ai_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id"), index=True)
    score: Mapped[int] = mapped_column(Integer)
    priority: Mapped[str] = mapped_column(String(10))     # hot / warm / cold
    reason: Mapped[str] = mapped_column(Text)
    reply_subject: Mapped[str] = mapped_column(String(200))
    reply_body: Mapped[str] = mapped_column(Text)
    engine: Mapped[str] = mapped_column(String(60))       # model name, or "rules" fallback
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Activity(Base):
    """Audit trail: every change to a lead is recorded here."""
    __tablename__ = "activities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id"), index=True)
    kind: Mapped[str] = mapped_column(String(40))            # created, duplicate_attempt, ...
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    lead: Mapped[Lead] = relationship(back_populates="activities")
