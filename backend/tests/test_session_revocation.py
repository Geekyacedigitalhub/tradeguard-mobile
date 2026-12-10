import json
import os
import unittest
from unittest.mock import patch

os.environ.setdefault("JWT_SECRET", "unit-test-only-not-a-real-secret")

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app import auth as auth_module
from app import auth_api as auth_api_module
from app.auth import create_token, decode_session_token, hash_password
from app.auth_api import router as auth_router


class _Rows:
    def __init__(self, *rows):
        self.rows = list(rows)
        self.queries = []
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def execute(self, query, params=None):
        self.queries.append((" ".join(query.split()), params))
        row = self.rows.pop(0) if self.rows else None
        class Result:
            def fetchone(inner): return row
        return Result()


class TokenVersionTests(unittest.TestCase):
    def test_new_tokens_carry_version(self):
        user_id, version, jti = decode_session_token(create_token("user-1", 3))
        self.assertEqual((user_id, version), ("user-1", 3))
        self.assertIsNone(jti)
        self.assertEqual(decode_session_token(create_token("user-1"))[1], 0)

    def test_legacy_tokens_without_ver_treated_as_version_zero(self):
        import base64, hashlib, hmac, time
        b64 = lambda d: base64.urlsafe_b64encode(d).rstrip(b"=").decode()
        header = b64(b'{"alg":"HS256","typ":"JWT"}')
        payload = b64(json.dumps({"sub": "user-1", "exp": int(time.time()) + 60}).encode())
        signing = f"{header}.{payload}".encode()
        sig = b64(hmac.new(auth_module.JWT_SECRET.encode(), signing, hashlib.sha256).digest())
        self.assertEqual(decode_session_token(f"{header}.{payload}.{sig}"), ("user-1", 0, None))

    def test_current_user_rejects_revoked_version(self):
        token = create_token("user-1", 0)
        with patch.object(auth_module, "connection", return_value=_Rows(("user-1", "a@b.c", "A", 0))):
            user = auth_module.current_user(authorization=f"Bearer {token}")
        self.assertEqual(user["id"], "user-1")
        with patch.object(auth_module, "connection", return_value=_Rows(("user-1", "a@b.c", "A", 1))):
            with self.assertRaises(HTTPException) as ctx:
                auth_module.current_user(authorization=f"Bearer {token}")
        self.assertEqual(ctx.exception.status_code, 401)
        self.assertIn("revoked", ctx.exception.detail)

    def test_stream_ticket_still_rejected_as_session_token(self):
        from app.auth import create_stream_ticket
        with self.assertRaises(HTTPException):
            decode_session_token(create_stream_ticket("user-1"))


class LogoutAllEndpointTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(auth_router)
        self.app = app

    def test_requires_authentication(self):
        app = FastAPI()
        app.include_router(auth_router)
        self.assertEqual(TestClient(app).post("/v1/auth/logout-all").status_code, 401)

    def test_bumps_version_and_audits(self):
        self.app.dependency_overrides[auth_module.current_user] = lambda: {"id": "user-1", "email": "a@b.c", "display_name": "A"}
        store = _Rows((7,))
        with patch.object(auth_api_module, "connection", return_value=store):
            response = TestClient(self.app).post("/v1/auth/logout-all")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["token_version"], 7)
        joined = " ".join(q for q, _ in store.queries)
        self.assertIn("UPDATE users SET token_version = token_version + 1", joined)
        self.assertIn("auth_logout_all", joined)
        self.assertEqual(store.queries[0][1], ("user-1",))


class LoginVersionTests(unittest.TestCase):
    def test_login_issues_token_at_current_version(self):
        app = FastAPI()
        app.include_router(auth_router)
        password = "correct-horse-1"
        store = _Rows(("user-9", "x@y.z", "X", hash_password(password), 5))
        with patch.object(auth_api_module, "connection", return_value=store):
            response = TestClient(app).post("/v1/auth/login", json={"email": "x@y.z", "password": password})
        self.assertEqual(response.status_code, 200)
        user_id, version, jti = decode_session_token(response.json()["token"])
        self.assertEqual((user_id, version), ("user-9", 5))
        self.assertTrue(jti, "login must mint a session-tracked token")

    def test_register_issues_version_zero(self):
        app = FastAPI()
        app.include_router(auth_router)
        store = _Rows(("user-1", "x@y.z", "X"), ("user-1",), ("user-1",))
        with patch.object(auth_api_module, "connection", return_value=store):
            response = TestClient(app).post("/v1/auth/register",
                json={"email": "x@y.z", "password": "password-123", "display_name": "X"})
        self.assertEqual(response.status_code, 200)
        user_id, version, jti = decode_session_token(response.json()["token"])
        self.assertEqual((user_id, version), ("user-1", 0))
        self.assertTrue(jti, "register must mint a session-tracked token")
