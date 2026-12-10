import base64
import json
import os
import time
import unittest

os.environ.setdefault("JWT_SECRET", "unit-test-only-not-a-real-secret")

from app.auth import (
    SESSION_TTL_DEFAULT,
    SESSION_TTL_MAX,
    SESSION_TTL_MIN,
    STREAM_TICKET_TTL,
    TOKEN_TTL,
    _parse_session_ttl,
    create_stream_ticket,
    create_token,
    decode_session_token,
)


def _claims(token: str) -> dict:
    payload = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))


class SessionTTLTests(unittest.TestCase):
    def test_default_is_seven_days_and_env_is_clamped(self):
        self.assertEqual(SESSION_TTL_DEFAULT, 7 * 24 * 60 * 60)
        self.assertEqual(_parse_session_ttl(None), SESSION_TTL_DEFAULT)
        self.assertEqual(_parse_session_ttl(""), SESSION_TTL_DEFAULT)
        self.assertEqual(_parse_session_ttl("not-a-number"), SESSION_TTL_DEFAULT)
        self.assertEqual(_parse_session_ttl("1209600"), 1209600)
        # Never longer than the legacy 30 days, never shorter than 10 minutes.
        self.assertEqual(_parse_session_ttl("999999999"), SESSION_TTL_MAX)
        self.assertEqual(_parse_session_ttl("5"), SESSION_TTL_MIN)

    def test_configured_ttl_matches_module_value(self):
        self.assertEqual(TOKEN_TTL, _parse_session_ttl(os.getenv("SESSION_TTL_SECONDS")))

    def test_new_token_expires_within_configured_ttl(self):
        before = int(time.time())
        claims = _claims(create_token("user-1", 0, "jti-1"))
        after = int(time.time())
        self.assertGreaterEqual(claims["exp"], before + TOKEN_TTL)
        self.assertLessEqual(claims["exp"], after + TOKEN_TTL)
        user_id, _, jti = decode_session_token(create_token("user-1", 0, "jti-1"))
        self.assertEqual((user_id, jti), ("user-1", "jti-1"))

    def test_stream_ticket_ttl_unchanged(self):
        self.assertEqual(STREAM_TICKET_TTL, 120)
        claims = _claims(create_stream_ticket("user-1"))
        self.assertEqual(claims["purpose"], "market_stream")
        self.assertLessEqual(claims["exp"], int(time.time()) + STREAM_TICKET_TTL + 5)
