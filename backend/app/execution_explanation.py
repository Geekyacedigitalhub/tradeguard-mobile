"""Explainable, advisory assessment of bot readiness.

These notes do not predict profit, alter execution decisions, or substitute for
the broker-verified cTrader submission guard.
"""
from .ctrader_execution_guard import bot_entry_block_reason
from .db import connection
from .trading_sessions import load_session, session_block_reason

SUPPORTED_ENVIRONMENTS = ("demo", "live")


def _format_time(hour: int) -> str:
    return f"{hour:02}:00 UTC"


def _session_explanation(settings, environment: str):
    if not settings.enabled:
        return "Advisory: entry scheduling is unrestricted because the trading window is disabled."
    if environment not in settings.environments:
        return f"Advisory: new {environment.upper()} entries are not selected in the trading-session allowlist."
    days = ", ".join(["Mon","Tue","Wed","Thu","Fri","Sat","Sun"][i] for i in settings.weekdays)
    return (
        f"Advisory: new {environment.upper()} entries are limited to "
        f"{_format_time(settings.start_hour_utc)}–{_format_time(settings.end_hour_utc)} "
        f"on {days}. Overnight windows carry through the next day."
    )


def build_execution_assessment(signal: dict, *, user_id: str, connection_factory) -> dict:
    with connection_factory() as conn:
        selected = conn.execute(
            "SELECT account_id,environment FROM ctrader_connections WHERE user_id=%s",
            (user_id,),
        ).fetchone()
    environment = str(selected[1]).strip().lower() if selected and selected[0] else None
    valid_environment = environment in SUPPORTED_ENVIRONMENTS
    state = signal.get("bot_state") or {}
    running = state.get("running") is True
    emergency = state.get("emergency_stopped") is True
    if state.get("running") is None:
        with connection_factory() as conn:
            row = conn.execute(
                "SELECT running,emergency_stopped FROM bot_state WHERE user_id=%s",
                (user_id,),
            ).fetchone()
        running = bool(row[0]) if row else False
        emergency = bool(row[1]) if row else False

    execution_block = bot_entry_block_reason(running, emergency)
    policy_error = None
    policy_block = None
    if valid_environment:
        try:
            settings = load_session(user_id, connect=connection_factory)
            policy_block = session_block_reason(settings, environment)
        except Exception as exc:
            policy_error = "Trading-session policy is unavailable; new entries remain blocked."
    else:
        policy_error = "Select and connect a verified Demo or Live account to inspect trading-session admission."

    notes = ([execution_block] if execution_block else [])
    if policy_block or policy_error:
        notes.append(policy_block or policy_error)
    elif valid_environment:
        notes.append(_session_explanation(load_session(user_id, connect=connection_factory), environment))
    if execution_block:
        execution = "BLOCKED"
    elif policy_error or policy_block:
        execution = "BLOCKED" if execution_block or policy_block or not valid_environment else "POLICY_REVIEW"
    else:
        execution = "ADMITTED"
    if not signal.get("trade_candidate"):
        notes.append("Technical gates have not approved a trade candidate; market-analysis results never authorize an entry.")
    if not running and not emergency and execution_block:
        notes.append("Start the bot from Autopilot if desired; analysis alone does not place orders.")

    return {
        "execution": execution,
        "notes": notes[:6],
        "policy_status": "UNAVAILABLE" if policy_error else ("BLOCKED" if policy_block else "OPEN"),
        "disclaimer": (
            "Rules-based readiness explanation, not an AI prediction or profit probability. "
            "The cTrader worker independently rechecks bot state, account binding, sizing, "
            "protection, risk, and trading session immediately before submission."
        ),
    }
