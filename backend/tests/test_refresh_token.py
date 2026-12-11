import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

os.environ.setdefault("JWT_SECRET", "unit-test-only-not-a-real-secret")

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import auth as auth_module
from app import auth_api as auth_api_module
from app.auth import (REFRESH_TTL, create_refresh_token, create_token,
                      decode_session_token, hash_password, hash_refresh_token)
from app.auth_api import router as auth_router


class _SeqConn:
    """Connection stub returning queued rows, recording every query."""

    def __init__(self, *rows):
        self.rows = list(rows)
        self.queries = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, query, params=None):
        self.queries.append((" ".join(query.split()), params))
        row = self.rows.pop(0) if self.rows else None

        class Result:
            def fetchone(inner):
                return row

        return Result()


def _future(days=5):
    return datetime.now(timezone.utc) + timedelta(days=days)


def _past(days=1):
    return datetime.now(timezone.utc) - timedelta(days=days)


class RefreshTokenTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(auth_router)
        app.dependency_overrides[auth_module.current_user] = lambda: {
            "id": "user-1", "email": "a@b.c", "display_name": "A",
            "session_id": "sess-1",
        }
        self.client = TestClient(app)

    def test_refresh_constants(self):
        self.assertEqual(REFRESH_TTL, 30 * 24 * 60 * 60)
        first, second = create_refresh_token(), create_refresh_token()
        self.assertNotEqual(first, second)
        self.assertGreaterEqual(len(first), 32)
        self.assertEqual(hash_refresh_token(first), hash_refresh_token(first))
        self.assertNotEqual(hash_refresh_token(first), hash_refresh_token(second))

    def test_refresh_rotates_pair_for_same_session(self):
        presented = "old-refresh-token-abcdef123456"
        presented_hash = hash_refresh_token(presented)
        store = _SeqConn(
            ("sess-1", "user-1", None, _future()),   # session lookup
            (0,),                                     # user token_version
            ("sess-1",),                              # rotation RETURNING
            None,                                     # audit insert
        )
        with patch.object(auth_api_module, "connection", return_value=store):
            response = self.client.post(
                "/v1/auth/refresh", json={"refresh_token": presented}
            )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertNotEqual(data["refresh_token"], presented)
        self.assertEqual(data["refresh_expires_in"], REFRESH_TTL)
        user_id, version, jti = decode_session_token(data["token"])
        self.assertEqual((user_id, jti), ("user-1", "sess-1"))
        self.assertEqual(version, 0)
        rotation = next(
            (q for q in store.queries if "SET refresh_token_hash" in q[0]), None
        )
        self.assertIsNotNone(rotation)
        new_hash, prev_hash, ttl, session_id, match_hash = rotation[1]
        self.assertEqual(new_hash, hash_refresh_token(data["refresh_token"]))
        self.assertEqual(prev_hash, presented_hash)
        self.assertEqual(ttl, REFRESH_TTL)
        self.assertEqual((session_id, match_hash), ("sess-1", presented_hash))
        self.assertTrue(any("auth_refresh" in q[0] for q in store.queries))

    def test_replaying_previous_token_revokes_session(self):
        presented = "already-rotated-token-abcdef123456"
        presented_hash = hash_refresh_token(presented)
        store = _SeqConn(
            None,                          # current-hash lookup: no match
            ("sess-1", "user-1"),          # previous-hash lookup: match
            None,                          # revoke UPDATE
            None,                          # audit insert
        )
        with patch.object(auth_api_module, "connection", return_value=store):
            response = self.client.post(
                "/v1/auth/refresh", json={"refresh_token": presented}
            )
        self.assertEqual(response.status_code, 401)
        revoke = next(
            (q for q in store.queries if "SET revoked_at = NOW()" in q[0]), None
        )
        self.assertIsNotNone(revoke)
        self.assertEqual(revoke[1], ("sess-1",))
        self.assertTrue(any("auth_refresh_reused" in q[0] for q in store.queries))

    def test_revoked_session_is_rejected(self):
        store = _SeqConn(("sess-1", "user-1", _past(), _future()))
        with patch.object(auth_api_module, "connection", return_value=store):
            response = self.client.post(
                "/v1/auth/refresh",
                json={"refresh_token": "some-refresh-token-abcdef123456"},
            )
        self.assertEqual(response.status_code, 401)
        self.assertFalse(any("SET refresh_token_hash" in q[0] for q in store.queries))

    def test_expired_refresh_window_is_rejected(self):
        store = _SeqConn(("sess-1", "user-1", None, _past()))
        with patch.object(auth_api_module, "connection", return_value=store):
            response = self.client.post(
                "/v1/auth/refresh",
                json={"refresh_token": "some-refresh-token-abcdef123456"},
            )
        self.assertEqual(response.status_code, 401)
        self.assertFalse(any("SET refresh_token_hash" in q[0] for q in store.queries))

    def test_unknown_token_is_plain_401_without_side_effects(self):
        store = _SeqConn(None, None)  # current lookup miss, previous lookup miss
        with patch.object(auth_api_module, "connection", return_value=store):
            response = self.client.post(
                "/v1/auth/refresh",
                json={"refresh_token": "totally-made-up-token-abcdef123456"},
            )
        self.assertEqual(response.status_code, 401)
        self.assertFalse(any("SET revoked_at" in q[0] for q in store.queries))
        self.assertFalse(any("audit_events" in q[0] for q in store.queries))

    def test_rotation_race_is_rejected(self):
        store = _SeqConn(
            ("sess-1", "user-1", None, _future()),  # session lookup
            (0,),                                   # user lookup
            None,                                   # rotation lost the race
        )
        with patch.object(auth_api_module, "connection", return_value=store):
            response = self.client.post(
                "/v1/auth/refresh",
                json={"refresh_token": "some-refresh-token-abcdef123456"},
            )
        self.assertEqual(response.status_code, 401)

    def test_missing_or_short_token_rejected(self):
        self.assertEqual(
            self.client.post("/v1/auth/refresh", json={}).status_code, 422
        )
        self.assertEqual(
            self.client.post("/v1/auth/refresh", json={"refresh_token": "x"}).status_code,
            422,
        )

    def test_login_returns_refresh_token(self):
        store = _SeqConn(
            ("user-1", "a@b.c", "A", hash_password("password123"), 0),  # user lookup
            None,                                                       # session insert
        )
        with patch.object(auth_api_module, "connection", return_value=store):
            response = self.client.post(
                "/v1/auth/login", json={"email": "a@b.c", "password": "password123"}
            )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["refresh_token"])
        self.assertEqual(data["refresh_expires_in"], REFRESH_TTL)
        insert = next(
            (q for q in store.queries if "INSERT INTO user_sessions" in q[0]), None
        )
        self.assertIsNotNone(insert)
        self.assertEqual(insert[1][3], hash_refresh_token(data["refresh_token"]))
        self.assertEqual(insert[1][4], REFRESH_TTL)

    def test_register_returns_refresh_token(self):
        store = _SeqConn(
            ("user-1", "a@b.c", "A"),  # user INSERT RETURNING
            None,                       # session insert
            None,                       # account_state
            None,                       # bot_state
        )
        with patch.object(auth_api_module, "connection", return_value=store):
            response = self.client.post(
                "/v1/auth/register",
                json={"email": "a@b.c", "password": "password123"},
            )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["refresh_token"])
        self.assertEqual(data["refresh_expires_in"], REFRESH_TTL)

    def test_password_change_returns_refresh_token(self):
        store = _SeqConn(
            (hash_password("old-password-1"), 0),  # password lookup
            (1,),                                  # token_version bump
            None,                                  # revoke other sessions
            None,                                  # new session insert
            None,                                  # audit insert
        )
        with patch.object(auth_api_module, "connection", return_value=store):
            response = self.client.post(
                "/v1/auth/password",
                json={"current_password": "old-password-1", "new_password": "new-password-22"},
            )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["refresh_token"])
        self.assertEqual(data["token_version"], 1)
        insert = next(
            (q for q in store.queries if "INSERT INTO user_sessions" in q[0]), None
        )
        self.assertIsNotNone(insert)
        self.assertEqual(insert[1][3], hash_refresh_token(data["refresh_token"]))


if __name__ == "__main__":
    unittest.main()
