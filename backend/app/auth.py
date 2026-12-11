import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from fastapi import Header, HTTPException
from .db import connection

JWT_SECRET = os.getenv("JWT_SECRET")
if not JWT_SECRET:
    raise RuntimeError("JWT_SECRET environment variable is required")

SESSION_TTL_DEFAULT = 60 * 60             # 1 hour for newly minted access tokens
SESSION_TTL_MIN = 10 * 60                # never shorter than 10 minutes
SESSION_TTL_MAX = 30 * 24 * 60 * 60      # never longer than the legacy 30 days

# Refresh tokens outlive access tokens and slide forward on every rotation.
REFRESH_TTL = 30 * 24 * 60 * 60          # 30 days from last rotation

def _parse_session_ttl(raw: str | None) -> int:
    """SESSION_TTL_SECONDS env override, clamped to [10 min, 30 days]."""
    if raw is None or not str(raw).strip():
        return SESSION_TTL_DEFAULT
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return SESSION_TTL_DEFAULT
    return max(SESSION_TTL_MIN, min(SESSION_TTL_MAX, value))

# Access tokens last 1 hour by default (was 7 days, originally 30). The app
# exchanges the session's rotating refresh token for a new pair via
# POST /v1/auth/refresh, so active users never notice; a stolen access token
# is only good for an hour. Tokens already issued keep the expiry baked into
# their `exp` claim until they lapse or are revoked.
TOKEN_TTL = _parse_session_ttl(os.getenv("SESSION_TTL_SECONDS"))

def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))

def create_refresh_token() -> str:
    """Opaque256-bit refresh credential; only its SHA-256 is stored server-side."""
    return secrets.token_urlsafe(32)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1)
    return "scrypt$" + _b64(salt) + "$" + _b64(digest)

def verify_password(password: str, encoded: str) -> bool:
    try:
        _, salt_b64, digest_b64 = encoded.split("$", 2)
        salt = _unb64(salt_b64)
        expected = _unb64(digest_b64)
        actual = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False

def create_token(user_id: str, token_version: int = 0, jti: str | None = None) -> str:
    header = _b64(b'{"alg":"HS256","typ":"JWT"}')
    claims = {
        "sub": user_id,
        "exp": int(time.time()) + TOKEN_TTL,
        "ver": int(token_version),
    }
    if jti:
        claims["jti"] = str(jti)
    payload = _b64(json.dumps(claims, separators=(",", ":")).encode())
    signing = f"{header}.{payload}".encode()
    signature = _b64(hmac.new(JWT_SECRET.encode(), signing, hashlib.sha256).digest())
    return f"{header}.{payload}.{signature}"

def decode_session_token(token: str) -> tuple[str, int, str | None]:
    """Verify an API session token and return (user_id, token_version, jti).

    ``ver`` defaults to 0 so tokens issued before revocation support keep
    working until the user's first logout-all. ``jti`` is None for legacy
    tokens issued before per-device session tracking existed; those remain
    valid until expiry or a version bump.
    """
    try:
        header, payload, signature = token.split(".")
        signing = f"{header}.{payload}".encode()
        expected = _b64(hmac.new(JWT_SECRET.encode(), signing, hashlib.sha256).digest())
        if not hmac.compare_digest(signature, expected):
            raise ValueError()
        data = json.loads(_unb64(payload))
        if int(data["exp"]) < int(time.time()):
            raise ValueError()
        # Short-lived stream tickets are single-purpose credentials and must
        # never authenticate API requests.
        if data.get("purpose"):
            raise ValueError()
        jti = data.get("jti")
        return str(data["sub"]), int(data.get("ver") or 0), (str(jti) if jti else None)
    except Exception:
        raise HTTPException(401, "Invalid or expired authentication token")

def _decode_token(token: str) -> str:
    return decode_session_token(token)[0]

STREAM_TICKET_TTL = 120

def create_stream_ticket(user_id: str) -> str:
    """Short-lived, single-purpose credential for WebSocket market streams."""
    header = _b64(b'{"alg":"HS256","typ":"JWT"}')
    payload = _b64(json.dumps({
        "sub": user_id,
        "purpose": "market_stream",
        "exp": int(time.time()) + STREAM_TICKET_TTL,
        "jti": secrets.token_hex(8),
    }, separators=(",", ":")).encode())
    signing = f"{header}.{payload}".encode()
    signature = _b64(hmac.new(JWT_SECRET.encode(), signing, hashlib.sha256).digest())
    return f"{header}.{payload}.{signature}"

def decode_stream_ticket(ticket: str) -> str:
    try:
        header, payload, signature = ticket.split(".")
        signing = f"{header}.{payload}".encode()
        expected = _b64(hmac.new(JWT_SECRET.encode(), signing, hashlib.sha256).digest())
        if not hmac.compare_digest(signature, expected):
            raise ValueError("invalid signature")
        data = json.loads(_unb64(payload))
        if data.get("purpose") != "market_stream":
            raise ValueError("wrong purpose")
        if int(data["exp"]) < int(time.time()):
            raise ValueError("expired")
        return str(data["sub"])
    except ValueError:
        raise
    except Exception:
        raise ValueError("invalid stream ticket")

def resolve_stream_user(query) -> str:
    """Resolve a WebSocket query map to a user id, preferring short-lived tickets.

    Legacy long-lived ``token`` queries remain accepted during the mobile
    release transition; remove them once updated clients are widespread.
    """
    ticket = query.get("ticket")
    if ticket:
        return decode_stream_ticket(ticket)
    token = query.get("token")
    if not token:
        raise ValueError("missing stream credentials")
    try:
        return _decode_token(token)
    except HTTPException as exc:
        raise ValueError(str(exc.detail)) from exc

def current_user(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Authentication required")
    user_id, token_version, jti = decode_session_token(authorization.split(" ", 1)[1].strip())
    with connection() as conn:
        if jti:
            row = conn.execute(
                """SELECT u.id, u.email, u.display_name, u.token_version, s.id, s.revoked_at
                   FROM users u
                   LEFT JOIN user_sessions s ON s.id = %s AND s.user_id = u.id
                   WHERE u.id = %s""",
                (jti, user_id),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT id, email, display_name, token_version FROM users WHERE id = %s",
                (user_id,),
            ).fetchone()
    if not row:
        raise HTTPException(401, "User not found")
    if int(row[3] or 0) != token_version:
        raise HTTPException(401, "Session has been revoked; sign in again")
    if jti and (row[4] is None or row[5] is not None):
        raise HTTPException(401, "This session was revoked; sign in again")
    if jti:
        # Cheap recency marker: the UPDATE is a no-op until5 minutes pass.
        try:
            with connection() as conn:
                conn.execute(
                    """UPDATE user_sessions SET last_seen_at = NOW()
                       WHERE id = %s AND last_seen_at < NOW() - INTERVAL '5 minutes'""",
                    (jti,),
                )
        except Exception:
            pass
    return {"id": str(row[0]), "email": row[1], "display_name": row[2], "session_id": jti}
