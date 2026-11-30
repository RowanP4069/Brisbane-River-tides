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


if __name__ == "__main__":
    unittest.main()
