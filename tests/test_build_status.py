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
DEFAULTS = {"expected_window_days": 14, "learning_days": 3}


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

    def test_count_only_and_event_units(self):
        ts = every(15, 14)
        self.assertIsNone(bs.expected_per_day("count_only", ts, START, TODAY, "x", set()))
        self.assertIsNone(bs.expected_per_day("median_interval", ts, START, TODAY, "540063", {"540063"}))


class Units(unittest.TestCase):
    src = {"expected": "median_interval", "unit_silent_after": "8h", "event_units": ["540063"]}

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
        e = bs.unit_entry("x", "n", ts, {"expected": 144, "unit_silent_after": "12h"}, DEFAULTS,
                          NOW, TODAY + timedelta(hours=6))
        self.assertAlmostEqual(e["strip"][-1]["coverage"], 1.0, delta=0.05)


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


if __name__ == "__main__":
    unittest.main()
