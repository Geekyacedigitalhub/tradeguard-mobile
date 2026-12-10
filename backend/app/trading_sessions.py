"""UTC entry windows. These never restrict exits or protective actions."""
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .auth import current_user
from .db import connection


class TradingSession(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    enabled: bool = False
    start_hour_utc: int = Field(default=7, ge=0, le=23)
    end_hour_utc: int = Field(default=20, ge=0, le=23)
    weekdays: list[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4], min_length=1, max_length=7)
    environments: list[Literal["demo", "live"]] = Field(default_factory=lambda: ["demo", "live"], min_length=1, max_length=2)

    @model_validator(mode="after")
    def validate_window(self):
        if self.start_hour_utc == self.end_hour_utc:
            raise ValueError("Start and end must differ; disable the window for unrestricted hours")
        if any(type(day) is not int or not 0 <= day <= 6 for day in self.weekdays):
            raise ValueError("Weekdays must be integers from Monday=0 to Sunday=6")
        if len(set(self.weekdays)) != len(self.weekdays) or len(set(self.environments)) != len(self.environments):
            raise ValueError("Duplicate weekdays or environments are not allowed")
        return self


def session_block_reason(settings: TradingSession, environment: str, now=None):
    if environment not in ("demo", "live"):
        return "Trading session: selected account environment is unknown"
    if not settings.enabled:
        return None
    if environment not in settings.environments:
        return "Trading session: entries disabled for this account environment"
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("Session clock must be timezone-aware")
    now = now.astimezone(timezone.utc)
    start, end = settings.start_hour_utc, settings.end_hour_utc
    hour = now.hour
    # For overnight sessions the weekday belongs to the window's starting day.
    day = now.weekday()
    if start > end and hour < end:
        day = (day - 1) % 7
    in_hours = start <= hour < end if start < end else hour >= start or hour < end
    if day not in settings.weekdays or not in_hours:
        return "Trading session: outside the configured UTC entry window"
    return None


def load_session(user_id, *, connect=None):
    with (connect or connection)() as conn:
        row = conn.execute(
            "SELECT payload FROM audit_events WHERE user_id=%s AND event_type='trading_session' ORDER BY created_at DESC,id DESC LIMIT 1",
            (user_id,),
        ).fetchone()
    return TradingSession.model_validate(row[0]) if row else TradingSession()


def entry_session_block_reason(user_id, environment, *, connect=None):
    # Storage errors propagate: unknown policy must not authorize an entry.
    return session_block_reason(load_session(user_id, connect=connect), environment)


router = APIRouter(prefix="/v1/bot/trading-session", tags=["bot"])


@router.get("")
def get_session(user=Depends(current_user)):
    settings = load_session(user["id"])
    return settings.model_dump()


@router.put("")
def update_session(settings: TradingSession, user=Depends(current_user)):
    with connection() as conn:
        conn.execute(
            "INSERT INTO audit_events (user_id,event_type,payload) VALUES (%s,'trading_session',%s::jsonb)",
            (user["id"], settings.model_dump_json()),
        )
    return settings.model_dump()
