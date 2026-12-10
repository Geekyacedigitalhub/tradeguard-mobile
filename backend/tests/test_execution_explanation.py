import os
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault("JWT_SECRET", "unit-test-only-not-a-real-secret")

from app.execution_explanation import build_execution_assessment
from app.trading_sessions import TradingSession


class _Connection:
    def __init__(self, selected=None, bot=None):
        self.selected = selected
        self.bot = bot
        self.queries = []
    def __enter__(self): return self
    def __exit__(self,*args): return False
    def execute(self, query, params):
        self.queries.append((query, params))
        if "ctrader_connections" in query:
            return MagicMock(fetchone=lambda: self.selected)
        if "bot_state" in query:
            return MagicMock(fetchone=lambda: self.bot)
        raise AssertionError(query)


class ExecutionExplanationTests(unittest.TestCase):
    def test_running_live_policy_open(self):
        conn=_Connection(selected=(123,"live"),bot=(True,False))
        with patch("app.execution_explanation.load_session",return_value=TradingSession(enabled=True)), \
             patch("app.execution_explanation.session_block_reason",return_value=None):
            result=build_execution_assessment({},user_id="u",connection_factory=lambda:conn)
        self.assertEqual(result["execution"],"ADMITTED")
        self.assertEqual(result["policy_status"],"OPEN")
        self.assertIn("not an AI",result["disclaimer"])

    def test_stopped_and_outside_window_blocks_with_reason(self):
        conn=_Connection(selected=(123,"demo"),bot=(False,True))
        session=TradingSession(enabled=True,start_hour_utc=7,end_hour_utc=8,weekdays=[0],environments=["demo"])
        with patch("app.execution_explanation.load_session",return_value=session), \
             patch("app.execution_explanation.session_block_reason",return_value="outside configured window"):
            result=build_execution_assessment({"trade_candidate":False},user_id="u",connection_factory=lambda:conn)
        self.assertEqual(result["execution"],"BLOCKED")
        self.assertTrue(any("emergency stop" in x for x in result["notes"]))
        self.assertIn("outside configured window",result["notes"])

    def test_missing_selection_or_unavailable_policy_never_admits(self):
        conn=_Connection(selected=None,bot=(True,False))
        with patch("app.execution_explanation.load_session",side_effect=RuntimeError("offline")):
            result=build_execution_assessment({},user_id="u",connection_factory=lambda:conn)
        self.assertEqual(result["execution"],"BLOCKED")
        self.assertTrue(any("Demo or Live account" in x for x in result["notes"]))

        conn2=_Connection(selected=(123,"demo"),bot=(True,False))
        with patch("app.execution_explanation.load_session",side_effect=RuntimeError("offline")):
            result2=build_execution_assessment({},user_id="u",connection_factory=lambda:conn2)
        self.assertEqual(result2["execution"],"POLICY_REVIEW")
        self.assertEqual(result2["policy_status"],"UNAVAILABLE")
        self.assertTrue(any("remain blocked" in x for x in result2["notes"]))

    def test_unknown_bot_state_never_admits(self):
        conn=_Connection(selected=(123,"demo"),bot=None)
        with patch("app.execution_explanation.load_session",return_value=TradingSession()):
            result=build_execution_assessment({},user_id="u",connection_factory=lambda:conn)
        self.assertEqual(result["execution"],"BLOCKED")
