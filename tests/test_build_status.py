"""Tests for build_status.py (roadmap item 17e): expected rates, coverage and unit states.

Run: python -m unittest discover tests
"""
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import build_status as bs  # noqa: E402

NOW = datetime(2026, 11, 29, 12, 0)
TODAY = datetime(2026, 11, 29)
START = TODAY - timedelta(days=14)
DEFAULTS = {"expected_window_days": 14, "learning_days": 3, "gap_flag_after": "1h"}


def every(minutes, days, skip=None):
    """Readings every `minutes` for `days` days before NOW; skip(t) drops some."""
    t, out = NOW - timedelta(days=days), []
    while t <= NOW:
        if not (skip and skip(t)):
            out.append(t)
        t += timedelta(minutes=minutes)
    return out


class Expected(unittest.TestCase):
    def test_fixed_rate(self):
        self.assertEqual(bs.expected_per_day(144, [], START, TODAY, "x", set()), 144.0)

    def test_median_interval_ignores_overnight_gaps(self):
        # every 15 min, but nothing 23:00-11:00 on 4 nights: the median gap stays 15 min
        night = lambda t: t.date() in {(TODAY - timedelta(days=d)).date() for d in (1, 2, 3, 4)} \
            and (t.hour >= 23 or t.hour < 11)
        ts = every(15, 14, skip=night)
        self.assertEqual(bs.expected_per_day("median_interval", ts, START, TODAY, "x", set()), 96.0)

    def test_median_count(self):
        ts = every(10, 14)            # 144 a day
        self.assertEqual(bs.expected_per_day("median_count", ts, START, TODAY, "x", set()), 144.0)

    def test_median_count_leaves_out_a_partly_collected_day(self):
        # one full day (144) and yesterday collected only to 08:00 (48): the partial day
        # would pull the median to 96
        cut = TODAY - timedelta(days=1) + timedelta(hours=8)
        ts = [t for t in every(10, 14) if TODAY - timedelta(days=2) <= t <= cut]
        self.assertEqual(bs.expected_per_day("median_count", ts, START, TODAY, "x", set(), cut), 144.0)
        self.assertEqual(bs.expected_per_day("median_count", ts, START, TODAY, "x", set()), 96.5)

    def test_count_only_and_event_units(self):
        ts = every(15, 14)
        self.assertIsNone(bs.expected_per_day("count_only", ts, START, TODAY, "x", set()))
        self.assertIsNone(bs.expected_per_day("median_interval", ts, START, TODAY, "540063", {"540063"}))


class Units(unittest.TestCase):
    src = {"expected": "median_interval", "unit_silent_after": "8h", "event_units": ["540063"],
           "wanted_interval": "15min"}

    def entry(self, ts, unit="x", src=None, newest=None):
        return bs.unit_entry(unit, "name", ts, src or self.src, DEFAULTS, NOW, newest or NOW)

    def test_full_coverage(self):
        e = self.entry(every(15, 14))
        self.assertEqual(e["state"], "ok")
        self.assertEqual(e["expected_per_day"], 96.0)
        self.assertTrue(all(0.95 <= d["coverage"] <= 1.05 for d in e["strip"]), e["strip"])

    def test_lost_night_shows_as_low_coverage(self):
        gap = lambda t: t.date() == (TODAY - timedelta(days=2)).date() and t.hour < 12
        e = self.entry(every(15, 14, skip=gap))
        day = [d for d in e["strip"] if d["date"] == (TODAY - timedelta(days=2)).strftime("%Y-%m-%d")][0]
        self.assertAlmostEqual(day["coverage"], 0.5, delta=0.02)

    def test_learning(self):
        e = self.entry(every(15, 1.5))
        self.assertEqual(e["state"], "learning")
        self.assertIsNone(e["expected_per_day"])

    def test_silent(self):
        ts = [t for t in every(15, 14) if t < NOW - timedelta(hours=9)]
        self.assertEqual(self.entry(ts)["state"], "silent")
        ts = [t for t in every(15, 14) if t < NOW - timedelta(hours=7)]
        self.assertEqual(self.entry(ts)["state"], "ok")

    def test_not_reporting(self):
        self.assertEqual(self.entry([])["state"], "not reporting")
        self.assertEqual(self.entry([NOW - timedelta(days=20)])["state"], "not reporting")

    def test_event_unit_counted_not_judged(self):
        e = self.entry(every(40, 14), unit="540063")
        self.assertEqual(e["state"], "ok")
        self.assertTrue(all(d["coverage"] is None and d["n"] > 0 for d in e["strip"]))

    def test_today_measured_to_the_sources_newest_reading(self):
        # a daily collector that ran at 06:00: today's 6 hours are complete
        ts = [t for t in every(10, 14) if t <= TODAY + timedelta(hours=6)]
        e = bs.unit_entry("x", "n", ts, {"expected": 144, "unit_silent_after": "12h", "wanted_interval": "10min"}, DEFAULTS,
                          NOW, TODAY + timedelta(hours=6))
        self.assertAlmostEqual(e["strip"][-1]["coverage"], 1.0, delta=0.05)

    def test_daily_collector_the_morning_after_its_run(self):
        # collected once a day, last run reached yesterday 08:25: yesterday is judged to
        # 08:25 (not marked down), today is not collected yet (no percentage)
        cut = TODAY - timedelta(days=1) + timedelta(hours=8, minutes=25)
        ts = [t for t in every(10, 14) if t <= cut]
        e = bs.unit_entry("x", "n", ts, {"expected": "median_count", "unit_silent_after": "12h",
                                   "wanted_interval": "10min"},
                          DEFAULTS, NOW, cut)
        self.assertAlmostEqual(e["expected_per_day"], 144.0, delta=1)
        self.assertAlmostEqual(e["strip"][-2]["coverage"], 1.0, delta=0.05)
        self.assertIsNone(e["strip"][-1]["coverage"])
        self.assertTrue(e["strip"][-1]["pending"])
        self.assertEqual(e["strip"][-1]["n"], 0)
        self.assertTrue(all("pending" not in d for d in e["strip"][:-1]))

    def test_real_loss_before_the_cut_still_shows(self):
        # half of yesterday morning missing, before the last run's cut-off: still low
        cut = TODAY - timedelta(days=1) + timedelta(hours=8)
        gap = lambda t: TODAY - timedelta(days=1) <= t < TODAY - timedelta(days=1) + timedelta(hours=4)
        ts = [t for t in every(10, 14, skip=gap) if t <= cut]
        e = bs.unit_entry("x", "n", ts, {"expected": 144, "wanted_interval": "10min"}, DEFAULTS, NOW, cut)
        self.assertAlmostEqual(e["strip"][-2]["coverage"], 0.5, delta=0.03)

    def test_counted_units_are_never_pending(self):
        # reports: last one 10 days ago; quiet days are real zeros, not "not collected yet"
        last = NOW - timedelta(days=10)
        e = bs.unit_entry("reports", "n", [last], {"expected": "count_only"}, DEFAULTS, NOW, last)
        self.assertTrue(all("pending" not in d and d["coverage"] is None for d in e["strip"]))
        e = self.entry(every(40, 14), unit="540063", newest=NOW - timedelta(days=2))
        self.assertTrue(all("pending" not in d for d in e["strip"]))

    def test_collected_to_now_has_nothing_pending(self):
        e = self.entry(every(15, 14))
        self.assertTrue(all("pending" not in d for d in e["strip"]))


class Coverage(unittest.TestCase):
    """Coverage is judged against the wanted interval, not the unit's usual rate."""
    D = TODAY - timedelta(days=3)

    def cov(self, ts, minutes=10):
        return bs.day_coverage(sorted(ts), self.D, self.D + timedelta(days=1), timedelta(minutes=minutes))

    def test_every_interval_is_full(self):
        ts = [self.D + timedelta(minutes=m) for m in range(-10, 1450, 10)]
        self.assertEqual(self.cov(ts), (1.0, 10))

    def test_bunched_readings_are_not_full(self):
        # 144 readings (a full day's count at 10 min), all in the morning: half covered
        ts = [self.D + timedelta(minutes=5 * k) for k in range(144)] + [self.D + timedelta(days=1)]
        cov, gap = self.cov(ts)
        self.assertAlmostEqual(cov, 1 - 715 / 1440, places=6)   # last at 11:55, covers to 12:05
        self.assertEqual(gap, 725)

    def test_one_missed_reading_loses_one_interval(self):
        ts = [self.D + timedelta(minutes=m) for m in range(-15, 1455, 15) if m != 600]
        cov, gap = self.cov(ts, 15)
        self.assertAlmostEqual(cov, 1 - 15 / 1440, places=6)
        self.assertEqual(gap, 30)

    def test_jitter_inside_tolerance_loses_nothing(self):
        # a gauge sending every 17-22 min, wanted every 15: gaps up to 22.5 min are fine
        ts, t = [], self.D - timedelta(minutes=20)
        while t < self.D + timedelta(days=1, minutes=30):
            ts.append(t)
            t += timedelta(minutes=17 if len(ts) % 2 else 22)
        self.assertEqual(self.cov(ts, 15)[0], 1.0)

    def test_no_readings_at_all_is_zero(self):
        self.assertEqual(self.cov([])[0], 0.0)

    def test_gap_flag_and_never_green(self):
        gap = lambda t: TODAY - timedelta(days=2) + timedelta(hours=6) <= t < TODAY - timedelta(days=2) + timedelta(hours=7, minutes=30)
        e = bs.unit_entry("x", "n", every(10, 14, skip=gap), {"expected": 144, "wanted_interval": "10min"},
                          DEFAULTS, NOW, NOW)
        day = e["strip"][-3]
        self.assertGreater(day["coverage"], 0.9)
        self.assertTrue(day["gap_flag"])
        self.assertTrue(all("gap_flag" not in d for d in e["strip"][:-3] + e["strip"][-2:]))

    def test_wanted_by_unit_and_usual_rate_not_judged(self):
        # a 3-hourly gauge: red at 15 min, full at its own wanted 3 h; usual rate shown only
        src = {"expected": "median_interval", "wanted_interval": "15min", "wanted_by_unit": {"u3": "3h"}}
        ts = every(180, 14)
        self.assertLess(bs.unit_entry("x", "n", ts, src, DEFAULTS, NOW, NOW)["strip"][-2]["coverage"], 0.2)
        e = bs.unit_entry("u3", "n", ts, src, DEFAULTS, NOW, NOW)
        self.assertEqual(e["wanted"], "3h")
        self.assertEqual(e["expected_per_day"], 8.0)
        self.assertEqual(e["strip"][-2]["coverage"], 1.0)
        self.assertNotIn("gap_flag", e["strip"][-2])     # 3 h gaps are within 1.5 x 3 h


class StatusCheck(unittest.TestCase):
    def test_bad_status_file_left_out(self):
        good = ('{"version": 1, "collector": "local_timer", "job": "collect-bom", "run_time": '
                '"2026-11-29 11:47", "sources": [], "steps": []}')
        bad = good.replace('"steps": []', '"steps": [], "host": "my-machine.local"')
        files = {"status/local_timer-collect-bom.json": good,
                 "status/github_actions-collect-bom.json": bad,           # extra key
                 "status/github_actions-collect-gauges.json": good}       # name doesn't match
        orig = (bs.branch_files, bs.git)
        bs.branch_files = lambda ref, folder: [k.split("/")[1] for k in files] if ref == "g" else []
        bs.git = lambda *a: files[a[1].split(":", 1)[1]]
        try:
            snap, bad_list = bs.status_snapshot({"gauge-data": "g", "reports": "r"})
        finally:
            bs.branch_files, bs.git = orig
        self.assertEqual(list(snap["gauge-data"]), ["local_timer-collect-bom.json"])
        self.assertEqual(len(bad_list), 2)
        self.assertNotIn("my-machine", str(snap))


class Drilldown(unittest.TestCase):
    """Item 17g: collected since, and the runs-per-day rows from the public daily files."""
    COLLECTORS = ["github_actions", "local_timer", "hand"]
    ACTIVE = {"bom", "msq_bar", "bcc"}
    DATES = {"2026-11-28", "2026-11-29"}
    TEXT = ("date,source,runs,ok,no_new,failed\n"
            "2026-11-20,bom,3,3,0,0\n"                         # outside the days shown
            "2026-11-29,bom,14,13,0,1\n"
            "2026-11-29,run,14,13,0,1\n"                       # the whole-run row: not a source
            "2026-11-29,msq_bar,x,1,0,0\n"                     # not a number
            "2026-11-29,bcc,1,-1,0,0\n"                        # negative
            "2026-11-29,<script>,1,1,0,0\n")                   # unknown source

    def test_daily_rows_are_checked(self):
        rows = bs.parse_daily("local_timer-collect-bom-2026-11.csv", self.TEXT,
                              self.COLLECTORS, self.ACTIVE, self.DATES)
        self.assertEqual(rows, [{"date": "2026-11-29", "source": "bom", "collector": "local_timer",
                                 "runs": 14, "ok": 13, "no_new": 0, "failed": 1}])

    def test_daily_file_names_are_checked(self):
        for name in ("someone-collect-bom-2026-11.csv", "local_timer-made-up-job-2026-11.csv",
                     "local_timer-collect-bom.csv"):
            self.assertEqual(bs.parse_daily(name, self.TEXT, self.COLLECTORS, self.ACTIVE, self.DATES), [], name)

    def test_first_time(self):
        self.assertEqual(bs.first_time("time_aest,gauge,value\n2026-11-05 15:10,a,1\n2026-11-05 15:00,b,2\n"),
                         "2026-11-05 15:00")
        self.assertEqual(bs.first_time("submitted_aest,x\n2026-11-13 11:55:21,y\n"), "2026-11-13 11:55")
        self.assertIsNone(bs.first_time("time_aest,gauge\n"))


if __name__ == "__main__":
    unittest.main()
