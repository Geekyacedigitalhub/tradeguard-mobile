"""Process-local sliding-window throttling for authentication endpoints.

This is an in-memory guard for a single backend instance. Multi-instance
deployments need a shared store (e.g. Redis/Postgres) before it can be
considered a complete brute-force defence; it still raises the cost of
credential stuffing against one process immediately.
"""
import threading
import time
from collections import deque

from .db import connection


class SlidingWindowLimiter:
    def __init__(self, max_failures: int, window_seconds: float, *, clock=time.monotonic):
        if max_failures < 1 or window_seconds <= 0:
            raise ValueError("limiter requires a positive failure count and window")
        self.max_failures = int(max_failures)
        self.window_seconds = float(window_seconds)
        self._clock = clock
        self._lock = threading.Lock()
        self._failures: dict[str, deque[float]] = {}

    def _live(self, key: str, now: float) -> deque[float]:
        hits = self._failures.get(key)
        if not hits:
            return deque()
        while hits and now - hits[0] >= self.window_seconds:
            hits.popleft()
        if not hits:
            self._failures.pop(key, None)
            return deque()
        return hits

    def retry_after(self, key: str) -> int:
        """Seconds until this key may attempt again; 0 means allowed."""
        now = self._clock()
        with self._lock:
            hits = self._live(key, now)
            if len(hits) < self.max_failures:
                return 0
            return max(1, int(self.window_seconds - (now - hits[0])) + 1)

    def record_failure(self, key: str) -> None:
        now = self._clock()
        with self._lock:
            hits = self._live(key, now)
            hits.append(now)
            self._failures[key] = hits

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)


# 5 failed sign-in attempts per email+IP within 5 minutes.
LOGIN_MAX_FAILURES = 5
LOGIN_WINDOW_SECONDS = 300
login_failures = SlidingWindowLimiter(LOGIN_MAX_FAILURES, LOGIN_WINDOW_SECONDS)


# --- Durable (Postgres-backed) layer -------------------------------------
# The in-memory limiter is only a per-process fast path. The same failures are
# persisted to `auth_throttle` so multiple backend instances share one budget.
# Database errors fail OPEN on purpose: when Postgres is unreachable the login
# query itself cannot succeed either, so no credential check can pass.

def _db_retry_after(key: str) -> int:
    with connection() as conn:
        row = conn.execute(
            """SELECT COUNT(*), COALESCE(EXTRACT(EPOCH FROM (NOW() - MIN(failed_at))), 0)
               FROM auth_throttle
               WHERE throttle_key=%s AND failed_at > NOW() - (%s * INTERVAL '1 second')""",
            (key, LOGIN_WINDOW_SECONDS),
        ).fetchone()
    count = int(row[0] or 0)
    if count < LOGIN_MAX_FAILURES:
        return 0
    age = float(row[1] or 0.0)
    return max(1, int(LOGIN_WINDOW_SECONDS - age) + 1)


def _db_record_failure(key: str) -> None:
    with connection() as conn:
        conn.execute(
            "INSERT INTO auth_throttle (throttle_key) VALUES (%s)",
            (key,),
        )
        conn.execute(
            """DELETE FROM auth_throttle
               WHERE throttle_key=%s AND failed_at < NOW() - (%s * INTERVAL '1 second')""",
            (key, LOGIN_WINDOW_SECONDS),
        )


def _db_reset(key: str) -> None:
    with connection() as conn:
        conn.execute("DELETE FROM auth_throttle WHERE throttle_key=%s", (key,))


def throttle_wait(key: str) -> int:
    """Seconds until this key may attempt again; 0 means allowed."""
    wait = login_failures.retry_after(key)
    if wait:
        return wait
    try:
        return _db_retry_after(key)
    except Exception:
        return 0


def record_login_failure(key: str) -> None:
    login_failures.record_failure(key)
    try:
        _db_record_failure(key)
    except Exception:
        pass


def clear_login_failure(key: str) -> None:
    login_failures.reset(key)
    try:
        _db_reset(key)
    except Exception:
        pass
