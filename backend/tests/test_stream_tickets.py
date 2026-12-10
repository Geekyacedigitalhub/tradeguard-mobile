import json
import os
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("JWT_SECRET", "unit-test-only-not-a-real-secret")

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.auth import (
    STREAM_TICKET_TTL,
    _b64,
    _decode_token,
    create_stream_ticket,
    create_token,
    decode_stream_ticket,
    resolve_stream_user,
)
from app.auth_api import router as auth_router
from app import auth as auth_module


class StreamTicketCryptoTests(unittest.TestCase):
    def test_ticket_round_trip(self):
        ticket = create_stream_ticket("user-1")
        self.assertEqual(decode_stream_ticket(ticket), "user-1")

    def test_api_token_cannot_be_used_as_stream_ticket(self):
        with self.assertRaises(ValueError):
            decode_stream_ticket(create_token("user-1"))

    def test_stream_ticket_cannot_authenticate_api_requests(self):
        with self.assertRaises(HTTPException) as ctx:
            _decode_token(create_stream_ticket("user-1"))
        self.assertEqual(ctx.exception.status_code, 401)

    def test_tampered_ticket_rejected(self):
        ticket = create_stream_ticket("user-1")
        header, payload, signature = ticket.split(".")
        forged = _b64(json.dumps({"sub": "attacker", "purpose": "market_stream",
                                  "exp": int(time.time()) + 60}).encode())
        with self.assertRaises(ValueError):
            decode_stream_ticket(f"{header}.{forged}.{signature}")

    def test_expired_ticket_rejected(self):
        header = _b64(b'{"alg":"HS256","typ":"JWT"}')
        payload = _b64(json.dumps({"sub": "user-1", "purpose": "market_stream",
                                   "exp": int(time.time()) - 1}).encode())
        import hashlib, hmac as hmaclib
        signing = f"{header}.{payload}".encode()
        signature = _b64(hmaclib.new(auth_module.JWT_SECRET.encode(), signing, hashlib.sha256).digest())
        with self.assertRaisesRegex(ValueError, "expired"):
            decode_stream_ticket(f"{header}.{payload}.{signature}")

    def test_resolve_stream_user_prefers_ticket_and_keeps_legacy_transition(self):
        ticket = create_stream_ticket("user-1")
        self.assertEqual(resolve_stream_user({"ticket": ticket, "token": create_token("other")}), "user-1")
        self.assertEqual(resolve_stream_user({"token": create_token("user-2")}), "user-2")
        with self.assertRaisesRegex(ValueError, "missing"):
            resolve_stream_user({})
        with self.assertRaises(ValueError):
            resolve_stream_user({"ticket": "garbage"})
        with self.assertRaises(ValueError):
            resolve_stream_user({"token": "garbage"})

    def test_ticket_ttl_is_short(self):
        self.assertLessEqual(STREAM_TICKET_TTL, 300)


class StreamTicketEndpointTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(auth_router)
        app.dependency_overrides[auth_module.current_user] = lambda: {"id": "user-1", "email": "a@b.c", "display_name": "A"}
        self.client = TestClient(app)

    def test_requires_authentication(self):
        app = FastAPI()
        app.include_router(auth_router)
        with TestClient(app) as client:
            self.assertEqual(client.get("/v1/auth/stream-ticket").status_code, 401)

    def test_issues_decodable_short_lived_ticket(self):
        response = self.client.get("/v1/auth/stream-ticket")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(decode_stream_ticket(body["ticket"]), "user-1")
        self.assertEqual(body["expires_in"], STREAM_TICKET_TTL)
        self.assertLessEqual(body["expires_in"], 300)


class MarketStreamWebSocketAuthTests(unittest.TestCase):
    def test_websocket_accepts_ticket_and_rejects_bad_credentials(self):
        from app.main import app as main_app
        # No client context manager: the app lifespan would require PostgreSQL,
        # while this endpoint only validates credentials in-process.
        client = TestClient(main_app)
        with client.websocket_connect(f"/v1/market-stream?ticket={create_stream_ticket('user-1')}") as ws:
            first = ws.receive_json()
            self.assertEqual(first.get("type"), "connected")
        with self.assertRaises(Exception):
            with client.websocket_connect("/v1/market-stream?ticket=bogus") as ws:
                ws.receive_json()
        with self.assertRaises(Exception):
            with client.websocket_connect(f"/v1/market-stream?token={create_stream_ticket('user-1')}") as ws:
                ws.receive_json()
