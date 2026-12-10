"""One-time acknowledgement gate for the amplified (high-risk) profit profile.

The adaptive profit engine scales per-trade risk by a multiplier that can reach
the x100 ceiling. Before any entry whose multiplier exceeds 1.0 is queued, the
user must have explicitly acknowledged that profile once. Storage failures and
missing state block the entry (fail closed); the acknowledgement never changes
the multiplier values themselves.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict

from .auth import current_user
from .db import connection

# Multipliers above 1.0 amplify the configured base risk (the adaptive band is
# 0.25–100). Everything at or below 1.0 is de-risked and never gated.
ACK_THRESHOLD = 1.0
EVENT_TYPE = "risk_profile_ack"


class RiskAcknowledgement(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    acknowledged: bool


def load_risk_ack(user_id, *, connect=None):
    with (connect or connection)() as conn:
        row = conn.execute(
            """SELECT payload FROM audit_events
               WHERE user_id=%s AND event_type=%s
               ORDER BY created_at DESC, id DESC LIMIT 1""",
            (user_id, EVENT_TYPE),
        ).fetchone()
    if not row:
        return False
    payload = row[0] or {}
    return payload.get("acknowledged") is True


def risk_profile_block_reason(user_id, risk_multiplier, *, connect=None):
    """None when the entry may proceed, otherwise an actionable block reason.

    Unknown storage state must not authorize an amplified entry, so storage
    errors propagate and the caller's fail-closed handling skips the entry.
    """
    from math import isfinite
    try:
        multiplier = float(risk_multiplier)
    except (TypeError, ValueError):
        return "Risk profile: entry risk multiplier is invalid; entry blocked."
    if not isfinite(multiplier):
        return "Risk profile: entry risk multiplier is invalid; entry blocked."
    if multiplier <= ACK_THRESHOLD:
        return None
    if load_risk_ack(user_id, connect=connect):
        return None
    return (
        f"High-risk profile not acknowledged: this entry scales risk "
        f"x{multiplier:g} (above the 1.0 base). Review the risk warning in "
        f"Autopilot and confirm once to allow amplified entries."
    )


router = APIRouter(prefix="/v1/bot/risk-acknowledgement", tags=["bot"])


@router.get("")
def get_risk_ack(user=Depends(current_user)):
    return {"acknowledged": load_risk_ack(str(user["id"]))}


@router.put("")
def set_risk_ack(body: RiskAcknowledgement, user=Depends(current_user)):
    if not body.acknowledged:
        # Only an affirmative acknowledgement is stored; there is no "un-ack"
        # that would silently re-arm the gate mid-session.
        raise HTTPException(400, "acknowledged must be true")
    with connection() as conn:
        conn.execute(
            "INSERT INTO audit_events (user_id, event_type, payload) VALUES (%s, %s, %s::jsonb)",
            (str(user["id"]), EVENT_TYPE, body.model_dump_json()),
        )
    return {"acknowledged": True}
