"""Tests for ops/desktop_alert.py: which problems it finds and when it notifies.

Run: python -m unittest discover tests
"""
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ops"))
import desktop_alert as da  # noqa: E402

AEST = timezone(timedelta(hours=10))
NOW = datetime(2026, 12, 13, 11, 0, tzinfo=AEST)
TID = "fill"
# 8 Dec 07:10 AEST onwards, as the desktop app recorded them
SKIPS = [{"at": 1796677800000 + d * 86400000, "reason": "sign_in_required"} for d in range(6)]


def record(last_run, enabled=True, skips=SKIPS):
    return {"scheduledTasks": [{"id": TID, "displayName": "Fill", "enabled": enabled,
                                "lastRunAt": last_run}],
            "recordedSkips": {TID: skips}}


class Tasks(unittest.TestCase):
    def test_skips_since_last_run(self):
        p = da.task_problems([record("2026-12-07T05:09:58.191Z")], [TID])
        self.assertEqual(len(p), 1)
        key, title, body = p[0]
        self.assertEqual(key, "fill:skip:sign_in_required")
        self.assertIn("6 time(s) since 8 Dec 07:10", body)
        self.assertIn("Sign in to Claude Code", body)

    def test_skips_before_last_run_are_old_news(self):
        # 13 Dec 11:04: the catch-up run after signing in
        self.assertEqual(da.task_problems([record("2026-12-13T01:04:56.213Z")], [TID]), [])

    def test_switched_off(self):
        p = da.task_problems([record("2026-12-13T01:04:56Z", enabled=False)], [TID])
        self.assertEqual(p[0][0], "fill:off")

    def test_other_tasks_and_missing_task_ignored(self):
        self.assertEqual(da.task_problems([record("2026-12-07T05:09:58Z")], ["other"]), [])
        self.assertEqual(da.task_problems([], [TID]), [])


class FillLog(unittest.TestCase):
    def log(self, text):
        f = tempfile.NamedTemporaryFile("w", suffix=".log", delete=False)
        f.write(text)
        f.close()
        return f.name

    def test_stale(self):
        path = self.log("2026-12-07 15:11:31 staged 96 rows\n")
        p = da.log_problem(path, timedelta(hours=26), NOW)
        self.assertEqual(p[0][0], "fill-log:stale")
        self.assertIn("140 h ago", p[0][2])

    def test_fresh_and_missing(self):
        path = self.log("2026-12-13 07:12:00 no new readings\n")
        self.assertEqual(da.log_problem(path, timedelta(hours=26), NOW), [])
        self.assertEqual(da.log_problem("/nonexistent/fill.log", timedelta(hours=26), NOW)[0][0],
                         "fill-log:missing")


class Decide(unittest.TestCase):
    P = [("fill:skip:sign_in_required", "Fill skipped", "body")]
    R = timedelta(hours=6)

    def test_first_then_quiet_then_reminder_then_clear(self):
        shown, st = da.decide(self.P, {}, NOW, self.R)
        self.assertEqual([s[0] for s in shown], ["critical"])
        shown, st2 = da.decide(self.P, st, NOW + timedelta(minutes=15), self.R)
        self.assertEqual(shown, [])
        self.assertEqual(st2, st)
        shown, st3 = da.decide(self.P, st2, NOW + timedelta(hours=6), self.R)
        self.assertEqual(len(shown), 1)
        shown, st4 = da.decide([], st3, NOW + timedelta(hours=7), self.R)
        self.assertEqual([s[0] for s in shown], ["normal"])
        self.assertEqual(st4, {"active": {}})
        shown, _ = da.decide([], st4, NOW + timedelta(hours=8), self.R)
        self.assertEqual(shown, [])


if __name__ == "__main__":
    unittest.main()
