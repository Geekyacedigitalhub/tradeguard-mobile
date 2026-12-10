import os
import unittest
from unittest.mock import patch

os.environ.setdefault("JWT_SECRET", "unit-test-only-not-a-real-secret")

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import auth as auth_module
from app import risk_ack as risk_ack_module
from app.risk_ack import load_risk_ack, risk_profile_block_reason, router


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
        return Result()


class RiskAckGateTests(unittest.TestCase):
    def test_base_or_lower_multiplier_is_never_gated(self):
        with patch.object(risk_ack_module, "connection",
                          side_effect=AssertionError("must not query")):
            self.assertIsNone(risk_profile_block_reason("u", 1.0))
            self.assertIsNone(risk_profile_block_reason("u", 0.25))
            self.assertIsNone(risk_profile_block_reason("u", 0.0))

    def test_amplified_multiplier_blocked_without_acknowledgement(self):
        store = _SeqConn(None)  # no acknowledgement event
        reason = risk_profile_block_reason("u", 40.0, connect=lambda: store)
        self.assertIn("not acknowledged", reason)
        self.assertIn("x40", reason)
        self.assertIn("event_type=%s", store.queries[0][0])
        self.assertEqual(store.queries[0][1], ("u", "risk_profile_ack"))

    def test_acknowledgement_unblocks_amplified_entries(self):
        store = _SeqConn(({"acknowledged": True},))
        self.assertIsNone(risk_profile_block_reason("u", 100.0, connect=lambda: store))
        # A stored negative/odd payload still fails closed.
        store2 = _SeqConn(({"acknowledged": False},))
        self.assertIsNotNone(risk_profile_block_reason("u", 100.0, connect=lambda: store2))
        store3 = _SeqConn(({},))
        self.assertIsNotNone(risk_profile_block_reason("u", 100.0, connect=lambda: store3))

    def test_storage_failure_propagates_instead_of_authorising(self):
        def broken():
            raise RuntimeError("database unavailable")
        with self.assertRaises(RuntimeError):
            risk_profile_block_reason("u", 50.0, connect=broken)

    def test_invalid_multiplier_fails_closed(self):
        for bad in (None, "abc", float("nan")):
            with self.subTest(bad=bad):
                self.assertIsNotNone(risk_profile_block_reason("u", bad))

    def test_load_defaults_to_unacknowledged(self):
        store = _SeqConn(None)
        self.assertFalse(load_risk_ack("u", connect=lambda: store))


class RiskAckEndpointTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(router)
        self.app = app
        self.client = TestClient(app)

    def test_requires_authentication(self):
        self.assertEqual(self.client.get("/v1/bot/risk-acknowledgement").status_code, 401)
        self.assertEqual(self.client.put("/v1/bot/risk-acknowledgement",
                                         json={"acknowledged": True}).status_code, 401)

    def test_get_defaults_false_and_put_is_user_scoped_and_audited(self):
        self.app.dependency_overrides[auth_module.current_user] = lambda: {
            "id": "user-1", "email": "a@b.c", "display_name": "A",
        }
        store = _SeqConn(None, None)
        with patch.object(risk_ack_module, "connection", return_value=store):
            self.assertFalse(self.client.get("/v1/bot/risk-acknowledgement").json()["acknowledged"])
            response = self.client.put("/v1/bot/risk-acknowledgement", json={"acknowledged": True})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["acknowledged"])
        insert_query, insert_params = store.queries[1]
        self.assertIn("INSERT INTO audit_events", insert_query)
        self.assertEqual(insert_params[0], "user-1")
        self.assertEqual(insert_params[1], "risk_profile_ack")

    def test_negative_acknowledgement_is_rejected(self):
        self.app.dependency_overrides[auth_module.current_user] = lambda: {
            "id": "user-1", "email": "a@b.c", "display_name": "A",
        }
        response = self.client.put("/v1/bot/risk-acknowledgement", json={"acknowledged": False})
        self.assertEqual(response.status_code, 400)

    def test_payload_schema_is_strict(self):
        self.app.dependency_overrides[auth_module.current_user] = lambda: {
            "id": "user-1", "email": "a@b.c", "display_name": "A",
        }
        self.assertEqual(self.client.put("/v1/bot/risk-acknowledgement",
                                         json={"acknowledged": "yes"}).status_code, 422)
        self.assertEqual(self.client.put("/v1/bot/risk-acknowledgement",
                                         json={"acknowledged": True, "extra": 1}).status_code, 422)
