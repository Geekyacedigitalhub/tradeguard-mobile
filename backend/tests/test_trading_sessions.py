import os
import unittest
from datetime import datetime, timezone, timedelta
from unittest.mock import patch

os.environ.setdefault("JWT_SECRET", "unit-test-only-not-a-real-secret")
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from app import trading_sessions as sessions
from app.technical_engine import rsi


class SessionPolicyTests(unittest.TestCase):
    def check_at(self, config, day, hour, minute=0, environment="demo"):
        return sessions.session_block_reason(config, environment, datetime(2026, 12, day, hour, minute, tzinfo=timezone.utc))

    def test_disabled_preserves_existing_policy(self):
        self.assertIsNone(self.check_at(sessions.TradingSession(), 12, 23))

    def test_day_window_inclusive_start_exclusive_end(self):
        config = sessions.TradingSession(enabled=True)
        for hour, blocked in [(6, True), (7, False), (19, False), (20, True)]:
            with self.subTest(hour=hour):
                self.assertEqual(bool(self.check_at(config, 10, hour)), blocked)
        self.assertIsNotNone(self.check_at(config, 12, 12))

    def test_overnight_uses_starting_weekday(self):
        config = sessions.TradingSession(enabled=True, start_hour_utc=22, end_hour_utc=2, weekdays=[4])
        self.assertIsNone(self.check_at(config, 11, 22))
        self.assertIsNone(self.check_at(config, 12, 1, 59))
        self.assertIsNotNone(self.check_at(config, 12, 2))
        self.assertIsNotNone(self.check_at(config, 12, 22))

    def test_environment_allowlist(self):
        config = sessions.TradingSession(enabled=True, environments=["demo"])
        self.assertIsNone(self.check_at(config, 10, 12))
        self.assertIsNotNone(self.check_at(config, 10, 12, environment="live"))
        self.assertIsNotNone(self.check_at(sessions.TradingSession(), 10, 12, environment="unknown"))

    def test_invalid_settings_are_rejected(self):
        for data in [{"weekdays":[]}, {"weekdays":[7]}, {"weekdays":[True]}, {"weekdays":[0,0]}, {"start_hour_utc":24}, {"start_hour_utc":20}, {"start_hour_utc":"7"}, {"environments":[]}, {"environments":["unknown"]}, {"enabled":"yes"}, {"extra":True}]:
            with self.subTest(data=data), self.assertRaises(ValidationError):
                sessions.TradingSession(**data)

    def test_timezone_conversion_and_naive_clock_rejection(self):
        config = sessions.TradingSession(enabled=True)
        self.assertIsNone(sessions.session_block_reason(config, "demo", datetime(2026,12,10,8,tzinfo=timezone(timedelta(hours=1)))))
        with self.assertRaises(ValueError):
            sessions.session_block_reason(config, "demo", datetime(2026,12,10,8))

    @patch("app.trading_sessions.connection")
    def test_missing_policy_uses_defaults_and_query_is_user_scoped(self, connect):
        conn = connect.return_value.__enter__.return_value
        conn.execute.return_value.fetchone.return_value = None
        self.assertFalse(sessions.load_session("user-1").enabled)
        self.assertEqual(conn.execute.call_args.args[1], ("user-1",))

    @patch("app.trading_sessions.connection", side_effect=RuntimeError("offline"))
    def test_storage_failure_does_not_allow_entry(self, connect):
        with self.assertRaisesRegex(RuntimeError, "offline"):
            sessions.entry_session_block_reason("user-1", "demo")

    @patch("app.trading_sessions.connection")
    def test_corrupted_stored_policy_does_not_allow_entry(self, connect):
        connect.return_value.__enter__.return_value.execute.return_value.fetchone.return_value = ({"enabled":"no"},)
        with self.assertRaises(ValidationError):
            sessions.entry_session_block_reason("user-1", "demo")

    def test_flat_rsi_is_neutral(self):
        self.assertEqual(rsi([1.0]*60), 50.0)
        self.assertEqual(rsi(list(range(60))), 100.0)
        self.assertEqual(rsi(list(range(60,0,-1))), 0.0)


class SessionAPITests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(sessions.router)
        self.app = app
        self.client = TestClient(app)

    def test_authentication_required(self):
        self.assertEqual(self.client.get("/v1/bot/trading-session").status_code, 401)
        self.assertEqual(self.client.put("/v1/bot/trading-session", json={}).status_code, 401)

    @patch("app.trading_sessions.connection")
    def test_authenticated_save_is_scoped_and_audited(self, connect):
        self.app.dependency_overrides[sessions.current_user] = lambda: {"id":"user-1"}
        response = self.client.put("/v1/bot/trading-session", json={"enabled":True})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["enabled"])
        args = connect.return_value.__enter__.return_value.execute.call_args.args
        self.assertIn("INSERT INTO audit_events", args[0])
        self.assertEqual(args[1][0], "user-1")
        self.assertNotIn("bot_state", args[0])
        self.assertEqual(self.client.put("/v1/bot/trading-session", json={"weekdays":[]}).status_code, 422)
