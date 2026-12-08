"""Request/response shapes. Pydantic rejects bad input before it reaches the database."""
import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

Service = Literal["ac_repair", "furnace_repair", "install", "maintenance", "other"]


class LeadIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=32)
    service: Service
    message: str = Field(default="", max_length=2000)
    source: str = Field(default="web_form", max_length=40)

    @field_validator("name", "message")
    @classmethod
    def strip(cls, v: str) -> str:
        return v.strip()

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        digits = re.sub(r"\D", "", v)
        if len(digits) == 11 and digits.startswith("1"):
            digits = digits[1:]
        if len(digits) != 10:
            raise ValueError("phone must be a 10-digit US number")
        return f"{digits[:3]}-{digits[3:6]}-{digits[6:]}"


class ActivityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    kind: str
    detail: str
    created_at: datetime


class LeadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    email: str
    phone: str | None
    service: str
    message: str
    source: str
    status: str
    score: int | None
    created_at: datetime


class AIResultOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    score: int
    priority: str
    reason: str
    reply_subject: str
    reply_body: str
    engine: str
    created_at: datetime


class LeadDetail(LeadOut):
    activities: list[ActivityOut]
    ai: AIResultOut | None = None


class StatusIn(BaseModel):
    status: Literal["new", "scored", "contacted", "booked", "won", "lost"]


class LeadCreated(BaseModel):
    lead: LeadOut
    duplicate: bool
