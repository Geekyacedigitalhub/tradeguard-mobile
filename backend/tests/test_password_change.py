import os
import unittest
from unittest.mock import patch

os.environ.setdefault("JWT_SECRET", "unit-test-only-not-a-real-secret")

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import auth as auth_module
from app import auth_api as auth_api_module
from app import rate_limit as rate_limit_module
from app.auth import decode_session_token, hash_password, verify_password
from app.auth_api import PasswordChangeRequest, router as auth_router
from app.rate_limit import SlidingWindowLimiter


class _SeqConn:
    """Connection stub returning queued rows, recording every query."""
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


class _NoUser:
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def execute(self, query, params=None):
        class Result:
            def fetchone(inner): return None
        return Result()


class FakeClock:
    def __init__(self): self.now = 5000.0
    def __call__(self): return self.now


OLD_PASSWORD = "old-password-1"
NEW_PASSWORD = "new-password-22"


class PasswordChangeTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(auth_router)
        self.app = app
        self.client = TestClient(app)
        self.user = {"id": "user-1", "email": "pw@example.com", "display_name": "P"}
        app.dependency_overrides[auth_module.current_user] = lambda: self.user

    def _post(self, current=OLD_PASSWORD, new=NEW_PASSWORD):
        return self.client.post("/v1/auth/password",
                                json={"current_password": current, "new_password": new})

    def test_requires_authentication(self):
        app = FastAPI()
        app.include_router(auth_router)
        self.assertEqual(TestClient(app).post("/v1/auth/password",
            json={"current_password": "x", "new_password": "yyyyyyyy"}).status_code, 401)

    def test_wrong_current_password_records_failure(self):
        limiter = SlidingWindowLimiter(5, 300, clock=FakeClock())
        store = _SeqConn((hash_password(OLD_PASSWORD), 0))
        with patch.object(auth_api_module, "connection", return_value=store), \
             patch.object(rate_limit_module, "login_failures", limiter):
            response = self._post(current="wrong-password")
        self.assertEqual(response.status_code, 401)
        self.assertTrue(limiter._failures)

    def test_throttled_after_five_wrong_current_passwords(self):
        limiter = SlidingWindowLimiter(5, 300, clock=FakeClock())
        with patch.object(rate_limit_module, "login_failures", limiter):
            for _ in range(5):
                with patch.object(auth_api_module, "connection",
                                  return_value=_SeqConn((hash_password(OLD_PASSWORD), 0))):
                    self.assertEqual(self._post(current="wrong").status_code, 401)
            with patch.object(auth_api_module, "connection",
                              side_effect=AssertionError("must not query")):
                response = self._post(current=OLD_PASSWORD)
        self.assertEqual(response.status_code, 429)

    def test_success_updates_hash_bumps_version_and_returns_fresh_token(self):
        store = _SeqConn((hash_password(OLD_PASSWORD), 4), (5,))
        with patch.object(auth_api_module, "connection", return_value=store):
            response = self._post()
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["token_version"], 5)
        token_user, token_version_claim, token_jti = decode_session_token(body["token"])
        self.assertEqual((token_user, token_version_claim), ("user-1", 5))
        self.assertTrue(token_jti, "password change must mint a fresh session")
        update_query, update_params = store.queries[1]
        self.assertIn("UPDATE users SET password_hash=%s, token_version=token_version+1", update_query)
        self.assertTrue(verify_password(NEW_PASSWORD, update_params[0]))
        self.assertFalse(verify_password(OLD_PASSWORD, update_params[0]))
        self.assertEqual(update_params[1], "user-1")
        # queries: SELECT, UPDATE users, UPDATE user_sessions, INSERT session, audit
        self.assertEqual(len(store.queries), 5)
        self.assertIn("UPDATE user_sessions SET revoked_at", store.queries[2][0])
        audit_query, audit_params = store.queries[4]
        self.assertIn("auth_password_changed", audit_query)
        self.assertEqual(audit_params[0], "user-1")

    def test_new_password_must_differ_and_be_long_enough(self):
        with self.assertRaises(ValidationError):
            PasswordChangeRequest(current_password=OLD_PASSWORD, new_password="short")
        store = _SeqConn((hash_password(OLD_PASSWORD), 0))
        with patch.object(auth_api_module, "connection", return_value=store):
            response = self._post(new=OLD_PASSWORD)
        self.assertEqual(response.status_code, 400)
        # Only the verification SELECT ran; nothing was written.
        self.assertEqual(len(store.queries), 1)
