"""Unit tests for the calendar / DST / anchor logic of weekend.py.

All candles here are SYNTHETIC (made-up prices like 100, 101, 102) built only to
check that the right candle is picked for each anchor. They are not market data
and no result in this file says anything about trade.xyz. No network is used.

Run: python -m unittest -v test_weekend.py
"""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import weekend as w  # noqa: E402

D = dt.date
H = 3_600_000


def utc_ms(y, mo, d, h, mi=0):
    return int(dt.datetime(y, mo, d, h, mi, tzinfo=dt.timezone.utc).timestamp() * 1000)


class CalendarTests(unittest.TestCase):
    def test_holidays_and_sessions(self):
        self.assertFalse(w.is_session(D(2026, 12, 25)))   # Christmas, Friday
        self.assertFalse(w.is_session(D(2026, 7, 3)))     # Independence Day observed
        self.assertTrue(w.is_session(D(2026, 11, 27)))    # early close, still a session
        self.assertEqual(w.session_close(D(2026, 11, 27)), dt.time(13, 0))
        self.assertEqual(w.session_close(D(2026, 12, 24)), dt.time(13, 0))
        self.assertEqual(w.session_close(D(2026, 12, 23)), dt.time(16, 0))

    def test_weekend_gaps_2026_h2(self):
        gaps = list(w.weekend_gaps(D(2026, 6, 15), D(2026, 12, 29)))
        as_dict = {s0: (s1, lg) for s0, s1, lg in gaps}
        self.assertEqual(as_dict[D(2026, 6, 18)], (D(2026, 6, 22), True))    # Juneteenth Fri
        self.assertEqual(as_dict[D(2026, 7, 2)], (D(2026, 7, 6), True))      # Jul 3 observed
        self.assertEqual(as_dict[D(2026, 9, 4)], (D(2026, 9, 8), True))      # Labor Day
        self.assertEqual(as_dict[D(2026, 11, 27)], (D(2026, 11, 30), False))  # early-close Fri
        self.assertEqual(as_dict[D(2026, 12, 24)], (D(2026, 12, 28), True))  # Christmas
        self.assertNotIn(D(2026, 11, 25), as_dict)  # Thanksgiving Thu is mid-week, not a weekend
        self.assertEqual(len(gaps), 28)  # every weekend 19/20 Jun .. 26/27 Dec

    def test_midweek_holiday_excluded(self):
        gaps = list(w.weekend_gaps(D(2025, 12, 29), D(2026, 1, 6)))
        self.assertEqual(gaps, [(D(2026, 1, 2), D(2026, 1, 5), False)])


class DstAnchorTests(unittest.TestCase):
    def test_edt_weekend(self):  # Fri 30 Oct 2026 -> Mon 2 Nov 2026 (DST ends Sun 1 Nov 02:00)
        a = w.anchors(D(2026, 10, 30), D(2026, 11, 2), "index")
        self.assertEqual(a["fri_close"], utc_ms(2026, 10, 30, 20))   # 16:00 EDT
        self.assertEqual(a["int_start"], utc_ms(2026, 10, 30, 21))   # 17:00 EDT
        self.assertEqual(a["pre_reopen"], utc_ms(2026, 11, 1, 23))   # Sun 18:00 EST (after DST end)
        self.assertEqual(a["mon_open"], utc_ms(2026, 11, 2, 14, 30))  # 09:30 EST
        self.assertEqual(a["mon_ref"], utc_ms(2026, 11, 2, 16))      # 11:00 EST
        self.assertEqual(a["reopen_1h"], utc_ms(2026, 11, 2, 0))     # Sun 19:00 EST

    def test_stock_reopen_hour(self):
        a = w.anchors(D(2026, 11, 6), D(2026, 11, 9), "stock24")
        self.assertEqual(a["reopen_1h"], utc_ms(2026, 11, 9, 2))     # Sun 21:00 EST

    def test_est_weekend_stock(self):
        a = w.anchors(D(2026, 11, 6), D(2026, 11, 9), "stock24")
        self.assertEqual(a["fri_close"], utc_ms(2026, 11, 6, 21))    # 16:00 EST
        self.assertEqual(a["int_start"], utc_ms(2026, 11, 7, 1))     # 20:00 EST
        self.assertEqual(a["pre_reopen"], utc_ms(2026, 11, 9, 1, 5))  # Sun 20:05 EST

    def test_long_weekend_reopens_evening_before_next_session(self):
        a = w.anchors(D(2026, 9, 4), D(2026, 9, 8), "stock24")
        self.assertEqual(a["pre_reopen"], utc_ms(2026, 9, 8, 0, 5))  # Mon 7 Sep 20:05 EDT

    def test_early_close(self):
        a = w.anchors(D(2026, 11, 27), D(2026, 11, 30), "stock24")
        self.assertEqual(a["fri_close"], utc_ms(2026, 11, 27, 18))   # 13:00 EST
        self.assertEqual(a["int_start"], utc_ms(2026, 11, 27, 22))   # capped at 17:00 EST


def synthetic_hourly(start_ms, end_ms, price_fn):
    """SYNTHETIC 1h candles. price_fn(open_ms) -> close price."""
    out, t = [], start_ms
    while t < end_ms:
        p = price_fn(t)
        out.append({"t": t, "end": t + H, "o": p, "h": p, "l": p, "c": p,
                    "v": 1.0, "n": 1, "interval": "1h"})
        t += H
    return out


class PairTests(unittest.TestCase):
    def test_picks_right_candles(self):
        # SYNTHETIC: price 100 up to Fri close, 103 during the weekend, 104 Monday.
        fri_close = utc_ms(2026, 11, 6, 21)
        mon_open = utc_ms(2026, 11, 9, 14, 30)

        def price(t):
            end = t + H
            if end <= fri_close:
                return 100.0
            if end <= mon_open:
                return 103.0
            return 104.0

        candles = synthetic_hourly(utc_ms(2026, 11, 5, 0), utc_ms(2026, 11, 10, 0), price)
        rows = w.build_pairs("xyz:XYZ100", {"1h": candles})
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual(r["c_fri_close"], "2026-11-06 21:00 UTC")
        self.assertEqual(r["c_pre_reopen"], "2026-11-08 23:00 UTC")
        self.assertEqual(r["c_mon_ref"], "2026-11-09 16:00 UTC")
        self.assertAlmostEqual(r["weekend_move"], 0.03)
        self.assertAlmostEqual(r["total_move"], 0.04)

    def test_no_weekend_trade_means_no_pair(self):
        # SYNTHETIC: candles missing for the whole weekend -> pair skipped, not filled in.
        candles = [c for c in synthetic_hourly(utc_ms(2026, 11, 5, 0), utc_ms(2026, 11, 10, 0), lambda t: 100.0)
                   if not (utc_ms(2026, 11, 6, 22) <= c["t"] < utc_ms(2026, 11, 9, 13))]
        self.assertEqual(w.build_pairs("xyz:XYZ100", {"1h": candles}), [])


class StatsTests(unittest.TestCase):
    def test_ols_and_corr(self):
        x = [-0.02, -0.01, 0.0, 0.01, 0.03]
        y = [2 * v + 0.001 for v in x]
        s, i = w.ols(x, y)
        self.assertAlmostEqual(s, 2.0)
        self.assertAlmostEqual(i, 0.001)
        self.assertAlmostEqual(w.corr(x, y), 1.0)

    def test_binomial_p(self):
        self.assertAlmostEqual(w.binom_two_sided_p(5, 10), 1.0)
        self.assertAlmostEqual(w.binom_two_sided_p(10, 10), 2 / 1024)
        self.assertAlmostEqual(w.binom_two_sided_p(0, 10), 2 / 1024)

    def test_reversal_slope_signs(self):
        # synthetic: a later move that fully undoes W gives slope -1; an unrelated one gives ~0
        base = [{"weekend_move_internal": v, "after_reopen_move": -v, "reopen_gap": -v,
                 "last_session": "2026-06-05", "fri_anchor_lag_min": 0} for v in (-0.02, -0.01, 0.005, 0.01, 0.02)]
        self.assertAlmostEqual(w.reversal_tests(base, "weekend_move_internal")["gap"]["slope"], -1.0)
        flat = [dict(r, reopen_gap=0.001) for r in base]
        self.assertAlmostEqual(w.reversal_tests(flat, "weekend_move_internal")["gap"]["slope"], 0.0)


if __name__ == "__main__":
    unittest.main()
