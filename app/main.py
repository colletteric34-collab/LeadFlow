"""LeadFlow API: receives leads from web forms or webhooks."""
import logging
from contextlib import asynccontextmanager

from fastapi.responses import PlainTextResponse
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Response, status
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import followups, reports, services
from app.config import settings
from app import db as dbmod
from app.db import Base, engine, get_session
from app.logging_setup import setup_logging
from app.models import LEAD_STATUSES, AIResult, Lead
from app.schemas import AIResultOut, StatusIn, LeadCreated, LeadDetail, LeadIn, LeadOut

setup_logging(settings.log_level)
log = logging.getLogger("leadflow")

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)  # creates any missing tables
    yield


app = FastAPI(title="LeadFlow", version="0.2.0", lifespan=lifespan,
              description="AI lead intake and follow-up for a simulated HVAC company")


def score_in_background(lead_id: int) -> None:
    """Runs after the response is sent, so the web form gets an instant reply."""
    with dbmod.SessionLocal() as db:
        lead = db.get(Lead, lead_id)
        if lead:
            try:
                services.score_lead(db, lead)
            except Exception:
                log.exception("background scoring failed")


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
def create_lead(data: LeadIn, response: Response, background: BackgroundTasks,
                db: Session = Depends(get_session)):
    lead, duplicate = services.create_lead(db, data)
    if duplicate:
        response.status_code = status.HTTP_200_OK
    else:
        background.add_task(score_in_background, lead.id)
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
    latest = db.scalars(select(AIResult).where(AIResult.lead_id == lead_id)
                        .order_by(AIResult.id.desc())).first()
    return LeadDetail.model_validate(lead).model_copy(
        update={"ai": AIResultOut.model_validate(latest) if latest else None})


@app.post("/leads/{lead_id}/score", response_model=AIResultOut)
def rescore_lead(lead_id: int, db: Session = Depends(get_session)):
    """Score (or re-score) a lead on demand."""
    lead = db.get(Lead, lead_id)
    if not lead:
        raise HTTPException(404, "lead not found")
    return services.score_lead(db, lead)


@app.patch("/leads/{lead_id}/status", response_model=LeadOut)
def update_status(lead_id: int, body: StatusIn, db: Session = Depends(get_session)):
    """Booked/won/lost stops the follow-up emails."""
    lead = db.get(Lead, lead_id)
    if not lead:
        raise HTTPException(404, "lead not found")
    return services.set_status(db, lead, body.status)


@app.post("/followups/run")
def run_followups(db: Session = Depends(get_session)):
    """Called by n8n on a schedule. Sends every follow-up that is due."""
    return followups.run_due(db)


@app.get("/reports/summary")
def report_summary(days: int = Query(7, ge=1, le=365), db: Session = Depends(get_session)):
    return reports.summary(db, days)


@app.get("/reports/summary.txt", response_class=PlainTextResponse)
def report_text(days: int = Query(7, ge=1, le=365), db: Session = Depends(get_session)):
    """Plain-text report; n8n sends this to Telegram every morning."""
    return reports.as_text(reports.summary(db, days))
