import secrets

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from .auth import (STREAM_TICKET_TTL, create_stream_ticket, create_token,
                    current_user, hash_password, verify_password)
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

def _user_agent(request: Request) -> str | None:
    value = (request.headers.get("user-agent") or "").strip()
    return value[:200] or None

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
            jti = secrets.token_hex(12)
            conn.execute(
                "INSERT INTO user_sessions (id, user_id, user_agent) VALUES (%s,%s,%s)",
                (jti, user_id, _user_agent(request)),
            )
            conn.execute("INSERT INTO account_state (user_id) VALUES (%s)", (user_id,))
            conn.execute("INSERT INTO bot_state (user_id) VALUES (%s)", (user_id,))
    except Exception as exc:
        if "duplicate key" in str(exc).lower():
            raise HTTPException(409, "An account with this email already exists")
        raise
    return {"token": create_token(user_id, token_version, jti), "user": {"id": user_id, "email": row[1], "display_name": row[2]}}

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
    jti = secrets.token_hex(12)
    with connection() as conn:
        conn.execute(
            "INSERT INTO user_sessions (id, user_id, user_agent) VALUES (%s,%s,%s)",
            (jti, user_id, _user_agent(request)),
        )
    return {"token": create_token(user_id, int(row[4] or 0), jti), "user": {"id": user_id, "email": row[1], "display_name": row[2]}}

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
    new_jti = secrets.token_hex(12)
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
            "INSERT INTO user_sessions (id, user_id, user_agent) VALUES (%s,%s,%s)",
            (new_jti, user["id"], _user_agent(request)),
        )
        conn.execute(
            "INSERT INTO audit_events (user_id, event_type, payload) VALUES (%s, 'auth_password_changed', %s::jsonb)",
            (user["id"], '{"action":"password_changed"}'),
        )
    token_version = int(updated[0])
    return {
        "ok": True,
        "token": create_token(user["id"], token_version, new_jti),
        "token_version": token_version,
        "message": "Password updated. Other sessions were signed out.",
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
