import os
import unittest
from unittest.mock import patch

os.environ.setdefault("JWT_SECRET", "unit-test-only-not-a-real-secret")

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app import auth as auth_module
from app import auth_api as auth_api_module
from app.auth import create_token, current_user
from app.auth_api import router as auth_router


class _SeqConn:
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
            def fetchall(inner): return []
        return Result()


class CurrentSessionChecks(unittest.TestCase):
    def _auth(self, token, *rows):
        store = _SeqConn(*rows)
        with patch.object(auth_module, "connection", return_value=store):
            return current_user(authorization=f"Bearer {token}"), store

    def test_valid_tracked_session_passes_and_touches_last_seen(self):
        token = create_token("user-1", 0, "jti-valid")
        user, store = self._auth(token, ("user-1", "a@b.c", "A", 0, "jti-valid", None))
        self.assertEqual(user["id"], "user-1")
        self.assertEqual(user["session_id"], "jti-valid")
        self.assertIn("LEFT JOIN user_sessions", store.queries[0][0])
        self.assertIn("last_seen_at", store.queries[1][0])
        self.assertEqual(store.queries[1][1], ("jti-valid",))

    def test_revoked_session_is_rejected(self):
        token = create_token("user-1", 0, "jti-dead")
        with self.assertRaises(HTTPException) as ctx:
            self._auth(token, ("user-1", "a@b.c", "A", 0, "jti-dead", "2026-12-10T00:00:00Z"))[0]
        self.assertEqual(ctx.exception.status_code, 401)
        self.assertIn("revoked", ctx.exception.detail.lower())

    def test_missing_session_row_is_rejected(self):
        token = create_token("user-1", 0, "jti-gone")
        with self.assertRaises(HTTPException) as ctx:
            self._auth(token, ("user-1", "a@b.c", "A", 0, None, None))[0]
        self.assertEqual(ctx.exception.status_code, 401)

    def test_legacy_token_without_jti_skips_session_table(self):
        token = create_token("user-1", 0)
        user, store = self._auth(token, ("user-1", "a@b.c", "A", 0))
        self.assertIsNone(user["session_id"])
        self.assertNotIn("user_sessions", store.queries[0][0])


class SessionEndpointTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(auth_router)
        self.app = app
        self.client = TestClient(app)
        app.dependency_overrides[auth_module.current_user] = lambda: {
            "id": "user-1", "email": "a@b.c", "display_name": "A", "session_id": "jti-current",
        }

    def test_requires_authentication(self):
        app = FastAPI()
        app.include_router(auth_router)
        client = TestClient(app)
        self.assertEqual(client.get("/v1/auth/sessions").status_code, 401)
        self.assertEqual(client.delete("/v1/auth/sessions/abc").status_code, 401)

    def test_list_marks_current_session_and_is_user_scoped(self):
        class ListConn(_SeqConn):
            def execute(self, query, params=None):
                result = super().execute(query, params)
                if "SELECT id, user_agent" in " ".join(query.split()):
                    result.fetchall = lambda: [
                        ("jti-current", "iPhone", "2026-12-10T10:00:00Z", "2026-12-10T10:05:00Z"),
                        ("jti-other", "Android", "2026-12-09T08:00:00Z", "2026-12-09T09:00:00Z"),
                    ]
                return result
        store = ListConn()
        with patch.object(auth_api_module, "connection", return_value=store):
            body = self.client.get("/v1/auth/sessions").json()
        ids = {s["id"]: s for s in body["sessions"]}
        self.assertTrue(ids["jti-current"]["current"])
        self.assertFalse(ids["jti-other"]["current"])
        self.assertEqual(store.queries[0][1], ("user-1",))

    def test_revoke_scopes_to_current_user_and_returns_404_otherwise(self):
        store = _SeqConn(("jti-target",))
        with patch.object(auth_api_module, "connection", return_value=store):
            response = self.client.delete("/v1/auth/sessions/jti-target")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(store.queries[0][1], ("jti-target", "user-1"))
        self.assertIn("revoked_at = NOW()", store.queries[0][0])

        empty = _SeqConn(None)
        with patch.object(auth_api_module, "connection", return_value=empty):
            self.assertEqual(self.client.delete("/v1/auth/sessions/unknown").status_code, 404)
        self.assertEqual(self.client.delete("/v1/auth/sessions/" + "x" * 65).status_code, 404)

    def test_login_persists_session_row_with_user_agent(self):
        from app.auth import hash_password
        class LoginConn(_SeqConn):
            pass
        row = ("user-9", "x@y.z", "X", hash_password("password-123"), 0)
        store = LoginConn(row, None)
        with patch.object(auth_api_module, "connection", return_value=store):
            response = self.client.post("/v1/auth/login",
                json={"email": "x@y.z", "password": "password-123"},
                headers={"user-agent": "TradeGuardMobile/1.0"})
        self.assertEqual(response.status_code, 200)
        insert_query, insert_params = store.queries[1]
        self.assertIn("INSERT INTO user_sessions", insert_query)
        self.assertEqual(insert_params[1], "user-9")
        self.assertEqual(insert_params[2], "TradeGuardMobile/1.0")

    def test_logout_all_revokes_session_rows(self):
        store = _SeqConn((3,))
        with patch.object(auth_api_module, "connection", return_value=store):
            response = self.client.post("/v1/auth/logout-all")
        self.assertEqual(response.status_code, 200)
        joined = " ".join(q for q, _ in store.queries)
        self.assertIn("UPDATE user_sessions SET revoked_at = NOW()", joined)
