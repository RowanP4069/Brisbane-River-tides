"""Roadmap item 4: HW and LW lags (river_tides.hw_weight, bar_times, heights)."""
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import river_tides as rt  # noqa: E402


def made_up_bar(days=4):
    """A 10-min Bar series: an M2-like sine plus a smaller quarter-diurnal part, so its
    rises and falls differ in length."""
    t = pd.date_range("2026-06-01", periods=days * 144, freq="10min")
    h = (t - t[0]) / pd.Timedelta(hours=1)
    v = 1.32 + 0.9 * np.sin(2 * np.pi * h / 12.42) + 0.12 * np.sin(4 * np.pi * h / 12.42 + 1.0)
    return pd.Series(np.round(v, 3), index=t)


class Lags(unittest.TestCase):
    def setUp(self):
        self.bar = made_up_bar()
        self.turns = rt.bar_turns(self.bar)
        self.sec = ((self.turns[0] - self.bar.index[0]) / pd.Timedelta(seconds=1)).to_numpy(float)

    def test_weight_is_one_at_high_and_zero_at_low_water(self):
        w = rt.hw_weight(self.sec, self.sec, self.turns[2])
        np.testing.assert_array_equal(w, self.turns[2].astype(float))
        mid = (self.sec[:-1] + self.sec[1:]) / 2
        np.testing.assert_allclose(rt.hw_weight(mid, self.sec, self.turns[2]), 0.5)

    def test_equal_lags_are_the_old_model(self):
        t = np.arange(20000, 300000, 600.0)
        tau = rt.bar_times(t, [70.0], [70.0], self.sec, self.turns[2])
        np.testing.assert_array_equal(tau[:, 0], t - 4200)

    def test_turning_points_at_the_published_times(self):
        hw, lw = 60.0, 80.0
        t = self.sec[2:-2, None] + np.where(self.turns[2][2:-2], hw, lw)[:, None] * 60
        tau = rt.bar_times(t[:, 0], [hw], [lw], self.sec, self.turns[2])
        np.testing.assert_allclose(tau[:, 0], self.sec[2:-2], atol=1e-3)

    def test_heights_peak_at_the_hw_lag(self):
        pts = pd.DataFrame({"lag_min": [70.0], "lag_hw_min": [60.0], "lag_lw_min": [80.0],
                            "ratio": [1.0], "msl_m": [1.32]})
        frames = pd.date_range("2026-06-02", "2026-06-03", freq="1min")
        h = rt.heights(self.bar, frames, pts, 1.32)[:, 0]
        t, _, is_hw = self.turns
        for tp, k in zip(t, is_hw):
            want = tp + pd.Timedelta(minutes=60 if k else 80)
            w = np.abs(frames - want) <= pd.Timedelta(minutes=30)
            if w.sum() < 61:
                continue
            got = frames[w][np.argmax(h[w]) if k else np.argmin(h[w])]
            self.assertLessEqual(abs((got - want) / pd.Timedelta(minutes=1)), 10)

    def test_too_big_a_difference_is_refused(self):
        with self.assertRaises(SystemExit):
            rt.bar_times(np.array([30000.0]), [0.0], [600.0], self.sec, self.turns[2])


class Chord(unittest.TestCase):
    """compare_gauges.chord_turn (F8): model-free high and low water times."""

    def setUp(self):
        import compare_gauges
        self.cg = compare_gauges

    def test_symmetric_peak_fixed_interval(self):
        x = np.arange(0, 300, 5.0)
        v = 2.0 - 0.0002 * (x - 151.0) ** 2
        # The level is set from the highest reading, not the true peak: within 0.05 min here.
        self.assertAlmostEqual(self.cg.chord_turn(x, v, 150, "HW"), 151.0, delta=0.05)

    def test_on_change_readings_both_sides_alike(self):
        # Report-on-change at 5 cm: each reading when the rounded level changes, at 5-min slots.
        t = np.arange(0, 400, 5.0)
        h = 1.0 + 1.0 * np.cos((t - 200.0) / 120.0)
        q = np.round(h / 0.05) * 0.05
        keep = np.r_[True, q[1:] != q[:-1]]
        got = self.cg.chord_turn(t[keep], q[keep], 200, "HW", on_change=True)
        self.assertLess(abs(got - 200.0), 5.0)
        low = 1.0 - 1.0 * np.cos((t - 200.0) / 120.0)
        ql = np.round(low / 0.05) * 0.05
        keep = np.r_[True, ql[1:] != ql[:-1]]
        got_lw = self.cg.chord_turn(t[keep], ql[keep], 200, "LW", on_change=True)
        self.assertAlmostEqual(got, got_lw, places=6)            # same bias at HW and LW

    def test_edge_and_floor(self):
        x = np.arange(0, 300, 5.0)
        self.assertIsNone(self.cg.chord_turn(x, x * 0.01, 150, "HW"))     # still rising: no turn
        v = np.maximum(0.3, 1.0 - 0.0001 * (300 - (x - 150) ** 2 / 10))
        self.assertIsNone(self.cg.chord_turn(x, np.minimum(v, 1.0), 150, "LW", floor=0.3))


if __name__ == "__main__":
    unittest.main()
