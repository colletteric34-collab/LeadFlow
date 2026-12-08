"""LeadFlow API: receives leads from web forms or webhooks."""
import logging

from fastapi import Depends, FastAPI, HTTPException, Query, Response, status
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import services
from app.config import settings
from app.db import Base, engine, get_session
from app.logging_setup import setup_logging
from app.models import LEAD_STATUSES, Lead
from app.schemas import LeadCreated, LeadDetail, LeadIn, LeadOut

setup_logging(settings.log_level)
log = logging.getLogger("leadflow")

app = FastAPI(title="LeadFlow", version="0.1.0",
              description="AI lead intake and follow-up for a simulated HVAC company")


@app.on_event("startup")
def create_tables() -> None:
    Base.metadata.create_all(engine)


@app.get("/health")
def health(db: Session = Depends(get_session)):
    """Used by monitoring (and n8n later) to check the app and database are up."""
    try:
        db.execute(text("SELECT 1"))
        return {"status": "ok", "database": "ok"}
    except Exception:
        log.exception("health check failed")
        raise HTTPException(503, "database unavailable")


@app.post("/leads", response_model=LeadCreated, status_code=status.HTTP_201_CREATED)
def create_lead(data: LeadIn, response: Response, db: Session = Depends(get_session)):
    lead, duplicate = services.create_lead(db, data)
    if duplicate:
        response.status_code = status.HTTP_200_OK
    return {"lead": lead, "duplicate": duplicate}


@app.get("/leads", response_model=list[LeadOut])
def list_leads(status_filter: str | None = Query(None, alias="status"),
               limit: int = Query(50, ge=1, le=200),
               db: Session = Depends(get_session)):
    stmt = select(Lead).order_by(Lead.id.desc()).limit(limit)
    if status_filter:
        if status_filter not in LEAD_STATUSES:
            raise HTTPException(422, f"status must be one of {LEAD_STATUSES}")
        stmt = stmt.where(Lead.status == status_filter)
    return db.scalars(stmt).all()


@app.get("/leads/{lead_id}", response_model=LeadDetail)
def get_lead(lead_id: int, db: Session = Depends(get_session)):
    lead = db.get(Lead, lead_id)
    if not lead:
        raise HTTPException(404, "lead not found")
    return lead
