import os
import unittest
from types import SimpleNamespace

os.environ.setdefault("JWT_SECRET", "unit-test-only-not-a-real-secret")

from app.technical_engine import adx, analyze, deep_market_analysis, rsi


def candles(closes, spread=1.0):
    out = []
    for i, close in enumerate(closes):
        out.append(SimpleNamespace(
            open=close, close=close,
            high=close + spread, low=close - spread,
            time=1_700_000_000 + i * 300,
            volume=100,
        ))
    return out


def reference_wilder_adx(closes, n=14):
    """Independent reference used to catch smoothing regressions."""
    trs, plus, minus = [], [], []
    for i in range(1, len(closes)):
        h, l = closes[i] + 1.0, closes[i] - 1.0
        ph, pl, pc = closes[i - 1] + 1.0, closes[i - 1] - 1.0, closes[i - 1]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
        up, down = h - ph, pl - l
        plus.append(up if up > down and up > 0 else 0.0)
        minus.append(down if down > up and down > 0 else 0.0)

    def rma(values):
        result = [sum(values[:n]) / n]
        for value in values[n:]:
            result.append(result[-1] - result[-1] / n + value / n)
        return result

    str_, sp, sm = rma(trs), rma(plus), rma(minus)
    dxs = []
    for tr, p, m in zip(str_, sp, sm):
        pdi = 100 * p / tr if tr > 0 else 0.0
        mdi = 100 * m / tr if tr > 0 else 0.0
        dxs.append(100 * abs(pdi - mdi) / (pdi + mdi) if pdi + mdi > 0 else 0.0)
    value = sum(dxs[:n]) / n
    for dx in dxs[n:]:
        value = value - value / n + dx / n
    return value


class WilderADXTests(unittest.TestCase):
    def test_matches_independent_reference(self):
        closes = [100 + 0.4 * i + (2.0 if i % 7 == 0 else -1.0 if i % 5 == 0 else 0.0)
                  for i in range(120)]
        result = adx(candles(closes))
        self.assertAlmostEqual(result["adx"], reference_wilder_adx(closes), places=6)

    def test_strong_uptrend_reports_directional_strength(self):
        closes = [100 + i for i in range(120)]
        result = adx(candles(closes))
        self.assertGreater(result["adx"], 50.0)
        self.assertGreater(result["plus_di"], result["minus_di"])

    def test_flat_market_is_zero_and_short_history_fails_closed(self):
        self.assertEqual(adx(candles([100.0] * 120))["adx"], 0.0)
        self.assertEqual(adx(candles([100.0] * 27)), {"adx": 0.0, "plus_di": 0.0, "minus_di": 0.0})

    def test_adx_is_smoothed_not_raw_last_window_dx(self):
        closes = [100 + i for i in range(60)] + [160 - i for i in range(30)]
        result = adx(candles(closes))
        # After the trend reverses, Wilder ADX lags below the immediate
        # directional reading instead of jumping to the raw last-window DX.
        self.assertGreater(result["adx"], 0.0)
        self.assertLess(result["adx"], 80.0)


class IndicatorHonestyTests(unittest.TestCase):
    def test_rsi_flat_series_is_neutral(self):
        self.assertEqual(rsi([1.0] * 60), 50.0)

    def test_ema200_is_null_below_200_candles(self):
        report = analyze(candles([100 + 0.2 * i for i in range(80)]))
        self.assertEqual(report["status"], "OK")
        self.assertIsNone(report["indicators"]["ema200"])
        self.assertFalse(report["indicators"]["ema200_available"])

    def test_ema200_reported_only_with_full_history(self):
        report = analyze(candles([100 + 0.1 * i for i in range(240)]))
        self.assertTrue(report["indicators"]["ema200_available"])
        self.assertIsInstance(report["indicators"]["ema200"], float)

    def test_insufficient_history_stays_blocked(self):
        self.assertEqual(analyze(candles([100.0] * 40))["status"], "INSUFFICIENT")

    def test_deep_analysis_runs_on_minimum_history_without_ema200_claim(self):
        closes = [100 + (0.3 * i if i % 3 else -0.2 * i % 5) for i in range(70)]
        c = candles(closes)
        result = deep_market_analysis(c, c, c)
        self.assertIn(result["decision"], ("TRADE CANDIDATE", "WAIT", "NO TRADE"))
        self.assertTrue(all("ema200" not in reason for reason in result["reasons"]))
