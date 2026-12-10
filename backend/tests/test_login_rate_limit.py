import os
import unittest
from unittest.mock import patch

os.environ.setdefault("JWT_SECRET", "unit-test-only-not-a-real-secret")

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import auth_api as auth_api_module
from app import rate_limit as rate_limit_module
from app.auth import hash_password
from app.auth_api import router as auth_router
from app.rate_limit import SlidingWindowLimiter


class _RowConn:
    """Connection stub that returns one fixed row for every SELECT."""
    def __init__(self, row): self.row = row
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def execute(self, query, params=None):
        row = self.row
        class Result:
            def fetchone(inner): return row
        return Result()


class _NoUser:
    """Connection stub whose SELECT returns no row (unknown account)."""
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def execute(self, query, params=None):
        class Result:
            def fetchone(inner): return None
        return Result()


class FakeClock:
    def __init__(self): self.now = 1000.0
    def __call__(self): return self.now


class LimiterUnitTests(unittest.TestCase):
    def test_blocks_after_max_failures_then_expires(self):
        clock = FakeClock()
        limiter = SlidingWindowLimiter(3, 60, clock=clock)
        for _ in range(3):
            self.assertEqual(limiter.retry_after("k"), 0)
            limiter.record_failure("k")
        self.assertGreater(limiter.retry_after("k"), 0)
        clock.now += 61
        self.assertEqual(limiter.retry_after("k"), 0)

    def test_reset_clears_history(self):
        limiter = SlidingWindowLimiter(2, 60, clock=FakeClock())
        limiter.record_failure("k"); limiter.record_failure("k")
        self.assertGreater(limiter.retry_after("k"), 0)
        limiter.reset("k")
        self.assertEqual(limiter.retry_after("k"), 0)

    def test_keys_are_independent(self):
        limiter = SlidingWindowLimiter(1, 60, clock=FakeClock())
        limiter.record_failure("a")
        self.assertGreater(limiter.retry_after("a"), 0)
        self.assertEqual(limiter.retry_after("b"), 0)

    def test_rejects_invalid_configuration(self):
        with self.assertRaises(ValueError):
            SlidingWindowLimiter(0, 60)
        with self.assertRaises(ValueError):
            SlidingWindowLimiter(3, 0)


class LoginThrottleEndpointTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(auth_router)
        self.client = TestClient(app)
        self.limiter = SlidingWindowLimiter(5, 300, clock=FakeClock())
        patcher = patch.object(rate_limit_module, "login_failures", self.limiter)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _post(self, email, password="wrong-password-1"):
        return self.client.post("/v1/auth/login", json={"email": email, "password": password})

    def test_sixth_failed_attempt_is_throttled(self):
        email = "throttle-a@example.com"
        with patch.object(auth_api_module, "connection", side_effect=AssertionError("must not query")):
            for i in range(5):
                # Wrong credentials path records a failure before any throttle hit.
                with patch.object(auth_api_module, "connection", return_value=_NoUser()):
                    self.assertEqual(self._post(email).status_code, 401)
            response = self._post(email)
        self.assertEqual(response.status_code, 429)
        self.assertIn("Try again", response.json()["detail"])
        self.assertTrue(response.headers.get("Retry-After"))

    def test_successful_login_resets_failures(self):
        email = "throttle-b@example.com"
        password = "correct-password-1"
        row = ("user-1", email, "B", hash_password(password), 0)
        for _ in range(4):
            with patch.object(auth_api_module, "connection", return_value=_NoUser()):
                self.assertEqual(self._post(email).status_code, 401)
        with patch.object(auth_api_module, "connection", return_value=_RowConn(row)):
            self.assertEqual(self._post(email, password).status_code, 200)
        # History was cleared: four more failures are still below the limit.
        for _ in range(4):
            with patch.object(auth_api_module, "connection", return_value=_NoUser()):
                self.assertEqual(self._post(email).status_code, 401)

    def test_throttled_account_stays_blocked_even_with_correct_password(self):
        email = "throttle-c@example.com"
        password = "correct-password-2"
        row = ("user-2", email, "C", hash_password(password), 0)
        for _ in range(5):
            with patch.object(auth_api_module, "connection", return_value=_NoUser()):
                self.assertEqual(self._post(email).status_code, 401)
        with patch.object(auth_api_module, "connection", return_value=_RowConn(row)):
            response = self._post(email, password)
        self.assertEqual(response.status_code, 429)

    def test_window_expiry_allows_attempts_again(self):
        email = "throttle-d@example.com"
        for _ in range(5):
            with patch.object(auth_api_module, "connection", return_value=_NoUser()):
                self.assertEqual(self._post(email).status_code, 401)
        self.assertEqual(self._post(email).status_code, 429)
        self.limiter._clock.now += 301
        with patch.object(auth_api_module, "connection", return_value=_NoUser()):
            self.assertEqual(self._post(email).status_code, 401)
