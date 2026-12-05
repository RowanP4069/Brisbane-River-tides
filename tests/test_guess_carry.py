"""Roadmap item 26: ratios carried up from Goodna, the mean-level rise above Kholo Creek
(river_tides.guess_carry, apply_guess_carry, msl_anchors, msl_delta) and the Interpretation
page's level stat (build_interpretation.Data.hw_level)."""
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import build_interpretation as bi  # noqa: E402
import river_tides as rt  # noqa: E402

ST = rt.load_stations(rt.DATA / "stations.csv")
KHOLO = float(ST.chainage_km.max())


def guesses(**change):
    """data/guesses.csv with some values changed (id=value)."""
    g = rt.load_guesses(rt.DATA / "guesses.csv").copy()
    for gid, v in change.items():
        g.loc[gid.replace("_", "-"), "value"] = v
    return g


def model(g, kms):
    p = rt.add_corrections(pd.DataFrame({"chainage_km": kms}), ST)
    p = rt.apply_guess_lag_ratio(p, g, KHOLO)
    p, _ = rt.apply_guess_ratios(p, g, ST)
    p, reach = rt.apply_guess_carry(p, g, ST, KHOLO)
    p = rt.apply_guess_msl(p, g, ST, KHOLO)
    return p, reach


class Carry(unittest.TestCase):
    def test_reach_starts_at_wacol(self):
        lo, at, _ = rt.guess_carry(guesses(), ST)
        self.assertEqual(lo, float(ST.loc[ST.name.str.startswith("Wacol"), "chainage_km"].iloc[0]))
        self.assertAlmostEqual(at, 62.30)

    def test_anchor_reproduces_the_fit_and_msq_stands_below(self):
        g = guesses()
        p, reach = model(g, [56.5, 62.30])
        msq = rt.add_corrections(pd.DataFrame({"chainage_km": [56.5]}), ST)
        self.assertAlmostEqual(p.ratio_spring[0], msq.ratio_spring[0], places=12)
        self.assertAlmostEqual(p.ratio_spring[1], float(g.loc["G-carry-spring", "value"]), places=9)
        self.assertAlmostEqual(p.ratio_neap[1], float(g.loc["G-carry-neap", "value"]), places=9)
        self.assertEqual(reach, [56.5, KHOLO])

    def test_no_step_at_kholo(self):
        p, _ = model(guesses(), [KHOLO - 0.01, KHOLO, KHOLO + 0.01])
        for k in ("ratio_spring", "ratio_neap"):
            self.assertLess(np.ptp(p[k]), 0.001)

    def test_g_ratio_must_match_the_carried_factor(self):
        with self.assertRaises(SystemExit):
            rt.guess_carry(guesses(**{"G_ratio_spring": 1.100}), ST)


class Level(unittest.TestCase):
    def test_anchors_start_at_wacol_for_a_row_at_the_moggill_gauge(self):
        g = guesses()
        a = rt.msl_anchors(g, ST, KHOLO)
        self.assertEqual(a[0], (56.5, 0.0))
        self.assertEqual([k for k, _ in a[1:]], [66.8, 83.81])

    def test_correction_linear_and_extended(self):
        g = guesses()
        (k0, _), (k1, v1), (k2, v2) = rt.msl_anchors(g, ST, KHOLO)
        r = rt.msl_delta(g, ST, [50.0, k0, (k0 + k1) / 2, k1, (k1 + k2) / 2, k2, k2 + 2], KHOLO)
        rate = (v2 - v1) / (k2 - k1)
        np.testing.assert_allclose(r, [0, 0, v1 / 2, v1, (v1 + v2) / 2, v2, v2 + 2 * rate], atol=1e-12)

    def test_rows_only_above_kholo_start_at_kholo(self):
        g = guesses().drop(index="G-msl-moggill")
        cc, v = float(g.loc["G-msl-colleges-crossing", "km"]), float(g.loc["G-msl-colleges-crossing", "value"])
        r = rt.msl_delta(g, ST, [KHOLO, (KHOLO + cc) / 2, cc], KHOLO)
        np.testing.assert_allclose(r, [0, v / 2, v], atol=1e-12)

    def test_model_msl(self):
        g = guesses()
        p, _ = model(g, [66.8, 83.81])
        msq = rt.add_corrections(pd.DataFrame({"chainage_km": [66.8, 83.81]}), ST)
        np.testing.assert_allclose(p.msl_m - msq.msl_m, [0.086, 0.250], atol=1e-9)

    def test_mean_level_in_ahd_rises_from_goodna_to_the_ruin(self):
        kms = np.arange(61.7, 87.5, 0.5)
        p, _ = model(guesses(), kms)
        ahd = p.msl_m + rt.lat_in_ahd(p, ST, guesses(), KHOLO)
        self.assertTrue((np.diff(ahd) > -1e-9).all())

    def test_without_msl_rows_the_level_is_held(self):
        g = guesses().drop(index=["G-msl-colleges-crossing", "G-msl-moggill"])
        np.testing.assert_array_equal(rt.msl_delta(g, ST, [60.0, 80.0, 87.0], KHOLO), [0.0, 0.0, 0.0])


class HwLevel(unittest.TestCase):
    """hw_level: dh on the fitted datum, moved to the guess's datum, less the Bar's surge."""
    def setUp(self):
        d = bi.Data.__new__(bi.Data)
        d.summary = {"mg": {"540063": {"guess_lat_below_ahd_m": "0.944", "lat_below_ahd_m": "0.904",
                                       "meas_hw_lag_min": "172", "hw_dt_min": "0"}}}
        ev = lambda g, t, dh, rng="": {"gauge": g, "kind": "HW", "pred_time": t, "meas_time": t,
                                       "dh_m": str(dh), "pred_range": str(rng)}
        d.events = {"mg": [ev(bi.BAR, "2026-12-05 09:00", 0.10, 1.0), ev(bi.BAR, "2026-12-05 21:00", -0.05, 2.0),
                           ev("540063", "2026-12-05 11:52", 0.07), ev("540063", "2026-12-05 23:52", 0.00),
                           ev("540063", "2026-12-04 23:52", 0.50)]}
        self.d = d

    def test_level(self):
        v, n = self.d.stat("mg", "540063", "new_hw_level_cm", "2026-12-05")
        # (0.07 + 0.04 - 0.10) and (0.00 + 0.04 + 0.05), in cm; the 4 Dec tide is before since.
        self.assertEqual(n, 2)
        self.assertAlmostEqual(v, (1 + 9) / 2)

    def test_trend_needs_three_tides(self):
        self.assertEqual(self.d.stat("mg", "540063", "new_hw_level_trend", "2026-12-05"), (None, 2))


if __name__ == "__main__":
    unittest.main()
