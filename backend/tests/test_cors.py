import os
import unittest

os.environ.setdefault("JWT_SECRET", "unit-test-only-not-a-real-secret")

from fastapi.testclient import TestClient

from app.main import app


class CorsTests(unittest.TestCase):
    """The web build and hosted previews call the API cross-origin."""

    def setUp(self):
        # Bare TestClient: no context manager, so the lifespan (DB + workers)
        # never runs — matching the existing suite's pattern for app.main.
        self.client = TestClient(app)

    def test_preflight_allows_any_origin_and_bearer_header(self):
        response = self.client.options(
            "/v1/auth/login",
            headers={
                "Origin": "https://preview.example",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get("access-control-allow-origin"), "*")
        methods = response.headers.get("access-control-allow-methods", "")
        self.assertIn("POST", methods)
        headers = response.headers.get("access-control-allow-headers", "").lower()
        self.assertIn("authorization", headers)
        self.assertIn("content-type", headers)

    def test_simple_get_carries_allow_origin(self):
        response = self.client.get(
            "/health", headers={"Origin": "https://preview.example"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get("access-control-allow-origin"), "*")

    def test_native_request_without_origin_unchanged(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)

    def test_disallowed_method_not_in_allow_list(self):
        response = self.client.options(
            "/v1/auth/login",
            headers={
                "Origin": "https://preview.example",
                "Access-Control-Request-Method": "TRACE",
            },
        )
        # Preflight for a method outside allow_methods must not be granted.
        allowed = response.headers.get("access-control-allow-methods", "")
        self.assertNotIn("TRACE", allowed)


if __name__ == "__main__":
    unittest.main()
