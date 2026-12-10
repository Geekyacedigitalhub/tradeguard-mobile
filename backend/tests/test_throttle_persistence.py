import os
import unittest
from unittest.mock import patch

os.environ.setdefault("JWT_SECRET", "unit-test-only-not-a-real-secret")

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import auth_api as auth_api_module
from app import rate_limit as rate_limit_module
from app.auth_api import router as auth_router
from app.rate_limit import (
    LOGIN_MAX_FAILURES,
    LOGIN_WINDOW_SECONDS,
    SlidingWindowLimiter,
    clear_login_failure,
    record_login_failure,
    throttle_wait,
)


class _StubConn:
    def __init__(self, rows=None, fail=False):
        self.rows = list(rows or [])
        self.fail = fail
        self.queries = []
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def execute(self, query, params=None):
        if self.fail:
            raise RuntimeError("database unavailable")
        self.queries.append((" ".join(query.split()), params))
        row = self.rows.pop(0) if self.rows else None
        class Result:
            def fetchone(inner): return row
        return Result()


class FakeClock:
    def __init__(self): self.now = 9000.0
    def __call__(self): return self.now


class PersistenceLayerTests(unittest.TestCase):
    def setUp(self):
        # Start every test from a clean in-memory state, and restore the
        # shared limiter afterwards so other test modules are unaffected.
        original = rate_limit_module.login_failures
        self.addCleanup(setattr, rate_limit_module, "login_failures", original)
        rate_limit_module.login_failures = SlidingWindowLimiter(
            LOGIN_MAX_FAILURES, LOGIN_WINDOW_SECONDS, clock=FakeClock()
        )

    def test_database_budget_blocks_even_with_empty_memory(self):
        stub = _StubConn(rows=[(LOGIN_MAX_FAILURES, 10.0)])
        with patch.object(rate_limit_module, "connection", return_value=stub):
            wait = throttle_wait("someone|1.2.3.4")
        self.assertGreater(wait, 0)
        self.assertIn("auth_throttle", stub.queries[0][0])

    def test_database_budget_below_threshold_allows(self):
        stub = _StubConn(rows=[(2, 5.0)])
        with patch.object(rate_limit_module, "connection", return_value=stub):
            self.assertEqual(throttle_wait("someone|1.2.3.4"), 0)

    def test_database_errors_fail_open(self):
        with patch.object(rate_limit_module, "connection", return_value=_StubConn(fail=True)):
            self.assertEqual(throttle_wait("someone|1.2.3.4"), 0)

    def test_memory_budget_short_circuits_before_database(self):
        rate_limit_module.login_failures.record_failure("k")
        rate_limit_module.login_failures.record_failure("k")
        rate_limit_module.login_failures.record_failure("k")
        rate_limit_module.login_failures.record_failure("k")
        rate_limit_module.login_failures.record_failure("k")
        with patch.object(rate_limit_module, "connection",
                          side_effect=AssertionError("database must not be queried")):
            self.assertGreater(throttle_wait("k"), 0)

    def test_record_persists_and_prunes_old_rows(self):
        stub = _StubConn()
        with patch.object(rate_limit_module, "connection", return_value=stub):
            record_login_failure("k|9.9.9.9")
        self.assertEqual(len(stub.queries), 2)
        self.assertIn("INSERT INTO auth_throttle", stub.queries[0][0])
        self.assertIn("DELETE FROM auth_throttle", stub.queries[1][0])
        self.assertEqual(stub.queries[1][1][0], "k|9.9.9.9")
        # The in-memory half still counted the failure.
        self.assertTrue(rate_limit_module.login_failures._failures)

    def test_record_survives_database_outage(self):
        with patch.object(rate_limit_module, "connection", return_value=_StubConn(fail=True)):
            record_login_failure("k2")
        self.assertTrue(rate_limit_module.login_failures._failures)

    def test_clear_resets_both_layers_and_survives_outage(self):
        record_login_failure("k3")
        with patch.object(rate_limit_module, "connection", return_value=_StubConn(fail=True)):
            clear_login_failure("k3")
        self.assertFalse(rate_limit_module.login_failures._failures)


class DurableThrottleEndpointTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(auth_router)
        self.client = TestClient(app)
        self.limiter = SlidingWindowLimiter(LOGIN_MAX_FAILURES, LOGIN_WINDOW_SECONDS, clock=FakeClock())
        patcher = patch.object(rate_limit_module, "login_failures", self.limiter)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_login_429_from_database_budget_alone(self):
        stub = _StubConn(rows=[(LOGIN_MAX_FAILURES, 0.0)])
        with patch.object(rate_limit_module, "connection", return_value=stub), \
             patch.object(auth_api_module, "connection",
                          side_effect=AssertionError("credential query must not run")):
            response = self.client.post("/v1/auth/login",
                                        json={"email": "durable@example.com", "password": "whatever-1"})
        self.assertEqual(response.status_code, 429)
        self.assertTrue(response.headers.get("Retry-After"))
