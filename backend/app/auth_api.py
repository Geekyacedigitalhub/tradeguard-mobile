import logging
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from .auth import (REFRESH_TTL, STREAM_TICKET_TTL, create_refresh_token,
                    create_stream_ticket, create_token, current_user,
                    hash_password, hash_refresh_token, verify_password)
from .db import connection
from .rate_limit import clear_login_failure, record_login_failure, throttle_wait

router = APIRouter(prefix="/v1/auth", tags=["auth"])

class RegisterRequest(BaseModel):
    email: str
    password: str = Field(min_length=8, max_length=128)
    display_name: str | None = None

class LoginRequest(BaseModel):
    email: str
    password: str

class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)

class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=16, max_length=512)

def _user_agent(request: Request) -> str | None:
    value = (request.headers.get("user-agent") or "").strip()
    return value[:200] or None

def _new_session_credentials(request: Request) -> tuple[str, str, str]:
    """Fresh (session_id, refresh_plaintext, refresh_hash) for a new session row."""
    jti = secrets.token_hex(12)
    refresh = create_refresh_token()
    return jti, refresh, hash_refresh_token(refresh)

def _session_insert_sql() -> str:
    return """INSERT INTO user_sessions
              (id, user_id, user_agent, refresh_token_hash, refresh_expires_at)
              VALUES (%s,%s,%s,%s, NOW() + make_interval(secs => %s))"""

@router.post("/register")
def register(body: RegisterRequest, request: Request):
    email = body.email.strip().lower()
    if "@" not in email:
        raise HTTPException(400, "Enter a valid email")
    try:
        with connection() as conn:
            row = conn.execute("INSERT INTO users (email, password_hash, display_name) VALUES (%s,%s,%s) RETURNING id, email, display_name",(email, hash_password(body.password), body.display_name)).fetchone()
            token_version = 0
            user_id = str(row[0])
            jti, refresh, refresh_hash = _new_session_credentials(request)
            conn.execute(
                _session_insert_sql(),
                (jti, user_id, _user_agent(request), refresh_hash, REFRESH_TTL),
            )
            conn.execute("INSERT INTO account_state (user_id) VALUES (%s)", (user_id,))
            conn.execute("INSERT INTO bot_state (user_id) VALUES (%s)", (user_id,))
    except Exception as exc:
        if "duplicate key" in str(exc).lower():
            raise HTTPException(409, "An account with this email already exists")
        raise
    return {
        "token": create_token(user_id, token_version, jti),
        "refresh_token": refresh,
        "refresh_expires_in": REFRESH_TTL,
        "user": {"id": user_id, "email": row[1], "display_name": row[2]},
    }

@router.post("/login")
def login(body: LoginRequest, request: Request):
    email = body.email.strip().lower()
    client_ip = (request.client.host if request.client else "unknown") or "unknown"
    throttle_key = f"{email}|{client_ip}"
    wait = throttle_wait(throttle_key)
    if wait:
        raise HTTPException(
            429,
            f"Too many failed sign-in attempts. Try again in {wait} seconds.",
            headers={"Retry-After": str(wait)},
        )
    with connection() as conn:
        row = conn.execute("SELECT id, email, display_name, password_hash, token_version FROM users WHERE email=%s", (email,)).fetchone()
    if not row or not verify_password(body.password, row[3]):
        record_login_failure(throttle_key)
        raise HTTPException(401, "Invalid email or password")
    clear_login_failure(throttle_key)
    user_id = str(row[0])
    jti, refresh, refresh_hash = _new_session_credentials(request)
    with connection() as conn:
        conn.execute(
            _session_insert_sql(),
            (jti, user_id, _user_agent(request), refresh_hash, REFRESH_TTL),
        )
    return {
        "token": create_token(user_id, int(row[4] or 0), jti),
        "refresh_token": refresh,
        "refresh_expires_in": REFRESH_TTL,
        "user": {"id": user_id, "email": row[1], "display_name": row[2]},
    }

@router.post("/logout-all")
def logout_all(user=Depends(current_user)):
    """Revoke every issued session token for this user.

    Existing mobile WebSocket market streams may persist until they disconnect;
    new API requests and new stream connections fail immediately after this."""
    with connection() as conn:
        row = conn.execute(
            "UPDATE users SET token_version = token_version + 1 WHERE id = %s RETURNING token_version",
            (user["id"],),
        ).fetchone()
        conn.execute(
            "UPDATE user_sessions SET revoked_at = NOW() WHERE user_id = %s AND revoked_at IS NULL",
            (user["id"],),
        )
        conn.execute(
            "INSERT INTO audit_events (user_id, event_type, payload) VALUES (%s, 'auth_logout_all', %s::jsonb)",
            (user["id"], '{"action":"logout_all"}'),
        )
    return {"ok": True, "token_version": int(row[0]), "message": "All sessions revoked. Sign in again on each device."}

@router.post("/password")
def change_password(body: PasswordChangeRequest, request: Request, user=Depends(current_user)):
    """Change the signed-in user's password.

    A successful change bumps token_version so every other outstanding session
    is revoked, then returns a fresh token minted at the new version so this
    device stays signed in."""
    client_ip = (request.client.host if request.client else "unknown") or "unknown"
    throttle_key = f"{user['email']}|{client_ip}"
    wait = throttle_wait(throttle_key)
    if wait:
        raise HTTPException(
            429,
            f"Too many failed attempts. Try again in {wait} seconds.",
            headers={"Retry-After": str(wait)},
        )
    with connection() as conn:
        row = conn.execute(
            "SELECT password_hash, token_version FROM users WHERE id=%s",
            (user["id"],),
        ).fetchone()
    if not row or not verify_password(body.current_password, row[0]):
        record_login_failure(throttle_key)
        raise HTTPException(401, "Current password is incorrect")
    if body.new_password == body.current_password:
        raise HTTPException(400, "New password must differ from the current password")
    clear_login_failure(throttle_key)
    new_hash = hash_password(body.new_password)
    new_jti, refresh, refresh_hash = _new_session_credentials(request)
    with connection() as conn:
        updated = conn.execute(
            "UPDATE users SET password_hash=%s, token_version=token_version+1 WHERE id=%s RETURNING token_version",
            (new_hash, user["id"]),
        ).fetchone()
        conn.execute(
            "UPDATE user_sessions SET revoked_at = NOW() WHERE user_id = %s AND revoked_at IS NULL",
            (user["id"],),
        )
        conn.execute(
            _session_insert_sql(),
            (new_jti, user["id"], _user_agent(request), refresh_hash, REFRESH_TTL),
        )
        conn.execute(
            "INSERT INTO audit_events (user_id, event_type, payload) VALUES (%s, 'auth_password_changed', %s::jsonb)",
            (user["id"], '{"action":"password_changed"}'),
        )
    token_version = int(updated[0])
    return {
        "ok": True,
        "token": create_token(user["id"], token_version, new_jti),
        "refresh_token": refresh,
        "refresh_expires_in": REFRESH_TTL,
        "token_version": token_version,
        "message": "Password updated. Other sessions were signed out.",
    }

class AccountDeleteRequest(BaseModel):
    password: str = Field(min_length=1, max_length=128)


@router.delete("/account")
def delete_account(body: AccountDeleteRequest, request: Request, user=Depends(current_user)):
    """Permanently delete the signed-in account and all of its data.

    Required for Play Store compliance (apps with sign-in must offer account
    deletion). The user must confirm with their password. Everything keyed to
    the user cascades from `users` (sessions, refresh tokens, settings,
    journal, trades, bot state, cTrader connections/accounts, audit events);
    legacy bridge columns added by ALTER TABLE without foreign keys are
    cleaned explicitly."""
    client_ip = (request.client.host if request.client else "unknown") or "unknown"
    throttle_key = f"{user['email']}|{client_ip}"
    wait = throttle_wait(throttle_key)
    if wait:
        raise HTTPException(
            429,
            f"Too many failed attempts. Try again in {wait} seconds.",
            headers={"Retry-After": str(wait)},
        )
    with connection() as conn:
        row = conn.execute(
            "SELECT password_hash FROM users WHERE id=%s",
            (user["id"],),
        ).fetchone()
    if not row or not verify_password(body.password, row[0]):
        record_login_failure(throttle_key)
        raise HTTPException(401, "Password is incorrect")
    clear_login_failure(throttle_key)
    with connection() as conn:
        with conn.transaction():
            # Columns added later via ALTER TABLE carry no foreign key on
            # older deployments; remove their rows explicitly.
            conn.execute(
                "DELETE FROM bridge_pairing_codes WHERE user_id=%s",
                (user["id"],),
            )
            conn.execute(
                "DELETE FROM bridge_credentials WHERE user_id=%s",
                (user["id"],),
            )
            deleted = conn.execute(
                "DELETE FROM users WHERE id=%s RETURNING id",
                (user["id"],),
            ).fetchone()
            if not deleted:
                raise HTTPException(404, "Account not found")
    # The user's audit rows cascade away with the account, so log outside DB.
    logging.getLogger("tradeguard.auth").warning(
        "account deleted email=%s", user["email"]
    )
    return {
        "deleted": True,
        "message": "Account and all associated data deleted.",
    }


@router.post("/refresh")
def refresh(body: RefreshRequest):
    """Rotate a refresh token into a new access/refresh pair for the same session.

    The session's30-day refresh window slides forward on every rotation.
    Presenting a rotated (previous) refresh token revokes the whole session —
    a token that already rotated being seen again means it leaked. Legacy
    sessions issued before refresh tokens existed have no stored hash, fail
    closed, and require signing in once.
    """
    presented_hash = hash_refresh_token(body.refresh_token)
    with connection() as conn:
        row = conn.execute(
            """SELECT id, user_id, revoked_at, refresh_expires_at
               FROM user_sessions WHERE refresh_token_hash = %s""",
            (presented_hash,),
        ).fetchone()
        if row is None:
            # Garbage, or the previous token of an already-rotated session —
            # the latter is a reuse signal and kills the session family.
            prev = conn.execute(
                """SELECT id, user_id FROM user_sessions
                   WHERE refresh_prev_hash = %s AND revoked_at IS NULL""",
                (presented_hash,),
            ).fetchone()
            if prev:
                conn.execute(
                    "UPDATE user_sessions SET revoked_at = NOW() WHERE id = %s",
                    (prev[0],),
                )
                conn.execute(
                    "INSERT INTO audit_events (user_id, event_type, payload) VALUES (%s, 'auth_refresh_reused', %s::jsonb)",
                    (prev[1], '{"action":"refresh_token_reuse"}'),
                )
            raise HTTPException(401, "Invalid or expired refresh token")
        session_id, user_id, revoked_at, expires_at = row
        if revoked_at is not None:
            raise HTTPException(401, "Session has been revoked; sign in again")
        if expires_at is None or expires_at <= datetime.now(timezone.utc):
            raise HTTPException(401, "Refresh token expired; sign in again")
        user = conn.execute(
            "SELECT token_version FROM users WHERE id = %s", (user_id,),
        ).fetchone()
        if not user:
            raise HTTPException(401, "User not found")
        token_version = int(user[0] or 0)
        new_refresh = create_refresh_token()
        new_hash = hash_refresh_token(new_refresh)
        rotated = conn.execute(
            """UPDATE user_sessions
               SET refresh_token_hash = %s, refresh_prev_hash = %s,
                   refresh_expires_at = NOW() + make_interval(secs => %s),
                   last_seen_at = NOW()
               WHERE id = %s AND refresh_token_hash = %s AND revoked_at IS NULL
               RETURNING id""",
            (new_hash, presented_hash, REFRESH_TTL, session_id, presented_hash),
        ).fetchone()
        if not rotated:
            # Lost a rotation race against a concurrent refresh.
            raise HTTPException(401, "Invalid or expired refresh token")
        conn.execute(
            "INSERT INTO audit_events (user_id, event_type, payload) VALUES (%s, 'auth_refresh', %s::jsonb)",
            (user_id, '{"action":"refresh_rotated"}'),
        )
    return {
        "token": create_token(user_id, token_version, session_id),
        "refresh_token": new_refresh,
        "refresh_expires_in": REFRESH_TTL,
    }

@router.get("/sessions")
def list_sessions(user=Depends(current_user)):
    """Active (non-revoked) sessions for the signed-in user."""
    with connection() as conn:
        rows = conn.execute(
            """SELECT id, user_agent, created_at, last_seen_at
               FROM user_sessions
               WHERE user_id = %s AND revoked_at IS NULL
                 AND created_at > NOW() - INTERVAL '30 days'
               ORDER BY created_at DESC""",
            (user["id"],),
        ).fetchall()
    current = user.get("session_id")
    return {
        "sessions": [
            {
                "id": r[0],
                "user_agent": r[1],
                "created_at": r[2],
                "last_seen_at": r[3],
                "current": bool(current and str(r[0]) == str(current)),
            }
            for r in rows
        ]
    }

@router.delete("/sessions/{session_id}")
def revoke_session(session_id: str, user=Depends(current_user)):
    if not session_id or len(session_id) > 64:
        raise HTTPException(404, "Session not found")
    with connection() as conn:
        row = conn.execute(
            """UPDATE user_sessions SET revoked_at = NOW()
               WHERE id = %s AND user_id = %s AND revoked_at IS NULL
               RETURNING id""",
            (session_id, user["id"]),
        ).fetchone()
    if not row:
        raise HTTPException(404, "Session not found")
    return {"ok": True, "id": row[0]}

@router.get("/stream-ticket")
def stream_ticket(user=Depends(current_user)):
    """Issue a short-lived market-stream ticket so WebSocket URLs never carry
    the long-lived API token in query strings or proxy logs."""
    return {"ticket": create_stream_ticket(user["id"]), "expires_in": STREAM_TICKET_TTL}

@router.get("/me")
def me(user=Depends(current_user)):
    return {"user": user}
