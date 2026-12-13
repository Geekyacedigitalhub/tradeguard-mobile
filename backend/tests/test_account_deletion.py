import os
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault("JWT_SECRET", "unit-test-only-not-a-real-secret")

from fastapi import HTTPException
from pydantic import ValidationError

from app import auth_api
from app.auth import hash_password


def _user():
    return {"id": "00000000-0000-0000-0000-000000000001",
            "email": "delete-user@example.com"}


def _request():
    req = MagicMock()
    req.client.host = "127.0.0.1"
    return req


def _db(password_hash, users_deleted=True):
    """Connection double: SELECT hash, then the delete transaction."""
    conn = MagicMock()
    # the code uses `with connection() as ctx:` — make the context manager
    # hand back the same mock so the configured execute() is the one called
    conn.__enter__.return_value = conn
    select_row = MagicMock()
    select_row.fetchone.return_value = (password_hash,) if password_hash else None
    users_row = MagicMock()
    users_row.fetchone.return_value = (
        (_user()["id"],) if users_deleted else None
    )
    # call order: SELECT password_hash, bridge_pairing_codes, bridge_credentials,
    # DELETE users RETURNING
    conn.execute.side_effect = [
        select_row,
        MagicMock(),
        MagicMock(),
        users_row,
    ]
    return conn


class AccountDeleteTests(unittest.TestCase):
    def test_password_confirmation_is_required(self):
        with self.assertRaises(ValidationError):
            auth_api.AccountDeleteRequest(password="")

    def test_wrong_password_rejects_and_keeps_data(self):
        conn = _db(hash_password("the-real-password"))
        with patch.object(auth_api, "connection", return_value=conn), \
             patch.object(auth_api, "throttle_wait", return_value=0):
            with self.assertRaises(HTTPException) as caught:
                auth_api.delete_account(
                    auth_api.AccountDeleteRequest(password="wrong"),
                    _request(),
                    user=_user(),
                )
        self.assertEqual(caught.exception.status_code, 401)
        # only the hash lookup ran — no DELETE statements
        self.assertEqual(conn.execute.call_count, 1)

    def test_correct_password_deletes_account(self):
        conn = _db(hash_password("the-real-password"))
        with patch.object(auth_api, "connection", return_value=conn), \
             patch.object(auth_api, "throttle_wait", return_value=0):
            result = auth_api.delete_account(
                auth_api.AccountDeleteRequest(password="the-real-password"),
                _request(),
                user=_user(),
            )
        self.assertTrue(result["deleted"])
        sql = " ".join(
            str(call.args[0]) for call in conn.execute.call_args_list
        )
        # legacy no-FK bridge rows cleaned explicitly...
        self.assertIn("DELETE FROM bridge_pairing_codes", sql)
        self.assertIn("DELETE FROM bridge_credentials", sql)
        # ...and the user row itself (cascades everything else)
        self.assertIn("DELETE FROM users", sql)

    def test_missing_user_row_is_not_a_success(self):
        conn = _db(hash_password("the-real-password"), users_deleted=False)
        with patch.object(auth_api, "connection", return_value=conn), \
             patch.object(auth_api, "throttle_wait", return_value=0):
            with self.assertRaises(HTTPException) as caught:
                auth_api.delete_account(
                    auth_api.AccountDeleteRequest(password="the-real-password"),
                    _request(),
                    user=_user(),
                )
        self.assertEqual(caught.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
