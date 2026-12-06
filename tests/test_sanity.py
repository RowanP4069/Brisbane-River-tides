"""Roadmap item 39b: the rule checks (sanity.py), data/rules.toml against docs/rules.md, and
the Sanity Check page's helpers (build_sanity.py)."""
import re
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import build_sanity as bs  # noqa: E402
import river_tides as rt  # noqa: E402
import sanity as S  # noqa: E402

CFG = S.load_rules()
T = pd.date_range("2026-11-20", periods=4, freq="10min")


def flat(km, slope_cm_per_km=0.0, n=4):
    """A surface rising steadily upstream: [time, point]."""
    return np.tile(np.asarray(km, float) * slope_cm_per_km / 100, (n, 1))


class RulesFile(unittest.TestCase):
    def test_every_number_is_in_rules_md(self):
        """Each 'text' in data/rules.toml appears word for word in docs/rules.md (bold and
        italics ignored), so a threshold can't change in one without the other."""
        md = re.sub(r"[*_]", "", (ROOT / "docs" / "rules.md").read_text(encoding="utf-8"))
        md = re.sub(r"\s+", " ", md)
        texts = [CFG["scope"]["text"]] + [v[k] for v in CFG["rules"].values() for k in ("text", "level_text", "match_text") if k in v]
        for t in texts:
            self.assertIn(t, md, f"'{t}' (data/rules.toml) is not in docs/rules.md")

    def test_every_rule_listed(self):
        self.assertEqual(sorted(CFG["rules"]), S.RULE_IDS)

    def test_known_entries_well_formed(self):
        for k in CFG["known"]:
            self.assertIn(k["rule"], S.RULE_IDS)
            self.assertIn(k["model"], ("msq", "guesses", "both"))
            self.assertEqual(sum(x in k for x in ("km", "at", "gauge")), 1, k)


class Checks(unittest.TestCase):
    km = np.arange(0, 10.01, 0.5)

    def test_runs(self):
        self.assertEqual(S.runs([0, 1, 1, 0, 1]), [(1, 2), (4, 4)])
        self.assertEqual(S.runs([0, 0]), [])

    def test_r1_finds_a_corner_and_nothing_on_a_plane(self):
        self.assertEqual(S.r1_kinks(flat(self.km, 2), self.km, T, 1.0, "msq"), [])
        h = flat(self.km, 0.5)
        h[:, self.km > 5] += (self.km[self.km > 5] - 5) * 0.03      # slope +3 cm/km above km 5
        b = S.r1_kinks(h, self.km, T, 1.0, "msq")
        self.assertEqual(len(b), 1)
        self.assertEqual((b[0]["km_from"], b[0]["km_to"]), (5.0, 5.0))
        self.assertAlmostEqual(b[0]["worst"], 3.0, places=2)

    def test_r2_limit(self):
        self.assertEqual(S.r2_steep(flat(self.km, 2.9), self.km, T, 3.0, "msq"), [])
        b = S.r2_steep(flat(self.km, -3.5), self.km, T, 3.0, "msq")
        self.assertEqual((b[0]["km_from"], b[0]["km_to"]), (0.0, 10.0))

    def wave(self, lag_per_km, steady=None, km=None):
        """A tide wave travelling up the river at lag_per_km(km) minutes per km, 12 h period,
        over 3 days at 10-minute steps, plus a steady surface (m) if given. Returns
        h, pts, times, turns."""
        km = self.km if km is None else km
        lag = np.cumsum(np.r_[0, np.diff(km) * lag_per_km(km[1:])])
        times = pd.date_range("2026-11-20", periods=3 * 144, freq="10min")
        tm = np.arange(len(times)) * 10.0
        h = 0.8 * np.cos(2 * np.pi * (tm[:, None] - lag[None, :]) / 720)
        if steady is not None:
            h = h + steady[None, :]
        tt = pd.DatetimeIndex([times[0] + pd.Timedelta(minutes=360 * k) for k in range(13)])
        pts = pd.DataFrame({"chainage_km": km, "lag_hw_min": lag, "lag_lw_min": lag})
        return h, pts, times, (tt, None, None)

    def test_r3_clean_wave_passes(self):
        h, p, t, turns = self.wave(lambda k: np.full_like(k, 2.0))
        self.assertEqual(S.r3_band(h, p, t, turns, 1.0, 150, 90, "msq"), [])

    def test_r3_blocked_by_a_steady_slope(self):
        km = np.arange(0, 20.01, 0.5)
        steady = np.where(km > 10, (km - 10) * 0.05, 0.0)               # +5 cm per km above km 10
        h, p, t, turns = self.wave(lambda k: np.full_like(k, 2.0), steady, km)
        b = S.r3_band(h, p, t, turns, 1.0, 150, 90, "msq")
        bl = [x for x in b if "blocked" in x["what"]]
        self.assertEqual(len(bl), 1)
        self.assertGreaterEqual(bl[0]["km_from"], 10.0)

    def test_r3_steps_back(self):
        h, p, t, turns = self.wave(lambda k: np.where((k > 5) & (k <= 5.5), -10.0, 2.0))  # lag falls 5 min
        b = S.r3_band(h, p, t, turns, 1.0, 150, 90, "msq")
        self.assertTrue(any("steps back" in x["what"] and x["km_from"] <= 5.5 <= x["km_to"] for x in b), b)

    def test_r4_a_fall_in_a_lag(self):
        p = pd.DataFrame({"chainage_km": [0, 1, 2, 3], "lag_hw_min": [0, 10, 8, 12], "lag_lw_min": [0, 10, 20, 30]})
        b = S.r4_lags(p, 0.0, "msq")
        self.assertEqual(len(b), 1)
        self.assertEqual((b[0]["km_from"], b[0]["km_to"], b[0]["worst"]), (1, 2, 2.0))
        self.assertIn("high water", b[0]["what"])

    def test_r5_tolerance(self):
        km = np.array([0.0, 1.0, 2.0])
        h = np.array([[0.100, 0.0985, 0.090]])                      # falls 0.15 then 0.85 cm per km
        b = S.r5_mean(h, km, 0.2, "msq")
        self.assertEqual(len(b), 1)
        self.assertEqual((b[0]["km_from"], b[0]["km_to"]), (1.0, 2.0))

    def test_r7_range_corner(self):
        t = np.arange(0, 48) * np.pi / 6                            # sine, 12-step period
        amp = np.where(self.km <= 5, 0.5, 0.5 + (self.km - 5) * 0.05)  # range +10 cm/km above km 5
        h = np.sin(t)[:, None] * amp[None, :]
        b = S.r7_size(h, self.km, 2.0, "msq")
        self.assertEqual(len(b), 1)
        self.assertEqual(b[0]["km_from"], 5.0)

    def test_label(self):
        near = {"rule": "R1", "model": "msq", "km_from": 9.0, "km_to": 9.5}
        self.assertEqual(S.label(near, CFG, [9.3], [])[0], "known")             # at a station
        self.assertEqual(S.label(near, CFG, [20.0], [])[0], "new")
        r4 = {"rule": "R4", "model": "msq", "km_from": 38.0, "km_to": 44.5}
        self.assertEqual(S.label(r4, CFG, [], [])[0], "known")
        self.assertEqual(S.label(dict(r4, model="guesses"), CFG, [], [])[0], "new")
        r8 = {"rule": "R8", "model": "guesses", "km_from": 66.8, "km_to": 66.8, "gauge": "E1764"}
        self.assertEqual(S.label(r8, CFG, [], [])[0], "known")
        self.assertEqual(S.label(dict(r8, gauge="E1857"), CFG, [], [])[0], "new")

    def test_r8_level_surge_taken_off(self):
        times = pd.date_range("2026-11-20", periods=13 * 12 * 6, freq="5min")
        surge = pd.Series(0.05, index=pd.date_range("2026-11-19", "2026-11-28", freq="5min"))
        vals = np.full(len(times), 1.13)                           # model 1.00, surge 0.05: 8 cm left
        lev, n = S.r8_level(times, vals, np.full(len(times), 1.0), 60, surge, 6)
        self.assertAlmostEqual(lev, 8.0, places=6)
        self.assertGreaterEqual(n, 6)
        self.assertIsNone(S.r8_level(times[:20], vals[:20], np.ones(20), 60, surge, 6)[0])


class RealModels(unittest.TestCase):
    """The reference cycle with the real models: the breaks docs/rules.md names are found."""
    @classmethod
    def setUpClass(cls):
        st = rt.load_stations(rt.DATA / "stations.csv")
        g = rt.load_guesses(rt.DATA / "guesses.csv")
        cls.models = S.build_models(CFG, st, g)
        cls.bar = S.Bar(st=st)
        cls.res, _, _, _ = bs.run_cycle(CFG, cls.models, cls.bar, CFG["reference"]["start"], CFG["reference"]["end"],
                                        st.chainage_km.tolist(), g.km.dropna().astype(float).tolist())

    def test_scope(self):
        self.assertAlmostEqual(self.models["guesses"].chainage_km.max(), CFG["scope"]["end_km"])
        self.assertAlmostEqual(self.models["msq"].chainage_km.max(), 75.8)

    def test_msq_lag_reversal_is_known(self):
        b = self.res["R4"]["msq"]
        self.assertTrue(any(x["km_from"] < 45 and x["km_to"] > 38 and x["label"] == "known" for x in b))

    def test_lag_join(self):
        """MSQ's worst kink is its lag join at km 36 to 37 (known); the guesses' join was
        fixed by G-lag-st-lucia (item 39c), so they keep no kink over 2 cm per km there and
        no lag falling at Oxley Creek."""
        w = max(self.res["R1"]["msq"], key=lambda x: x["worst"])
        self.assertTrue(35 <= w["km_from"] <= 38, w)
        self.assertEqual(w["label"], "known")
        near = [x for x in self.res["R1"]["guesses"] if x["km_to"] >= 35 and x["km_from"] <= 38]
        self.assertTrue(all(x["worst"] <= 2 for x in near), near)
        self.assertEqual([x for x in self.res["R4"]["guesses"] if x["km_to"] >= 35 and x["km_from"] <= 38], [])

    def test_cycles(self):
        c = S.cycles(self.bar)
        d = [(b - a).days for a, b in c]
        self.assertGreater(len(c), 40)
        self.assertTrue(all(13 <= x <= 17 for x in d), d)


class Png(unittest.TestCase):
    def test_png(self):
        p = bs.png(np.zeros((3, 4, 3), np.uint8))
        self.assertTrue(p.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(p[16:24], b"\x00\x00\x00\x04\x00\x00\x00\x03")    # width 4, height 3


if __name__ == "__main__":
    unittest.main()
