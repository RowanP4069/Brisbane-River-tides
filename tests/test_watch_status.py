"""Tests for watch_status.py: when a source needs attention, and what the issue does.

Run: python -m unittest discover tests
"""
import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import sources  # noqa: E402
import watch_status as ws  # noqa: E402

NOW = datetime(2026, 12, 13, 11, 0)
FILL = {"id": "bom_filled", "name": "540063 fill", "warn_after": "2d", "alert_after": "10d",
        "retention_at_source": "14d"}
BOM = {"id": "bom", "name": "BoM", "warn_after": "1h", "alert_after": "24h",
       "notify_after": "12h", "retention_at_source": "0min"}


def rec(run_time, *srcs):
    return {"collector": "local_timer", "job": "collect-bom", "run_time": run_time,
            "sources": list(srcs), "steps": []}


class Judge(unittest.TestCase):
    def test_carried_entry_uses_its_own_time(self):
        # 13 Dec: the fill entry carried forward from 7 Dec inside a fresh timer record
        r = rec("2026-12-13 10:47", {"source": "bom", "result": "ok"},
                {"source": "bom_filled", "result": "ok", "run_time": "2026-12-07 15:17"})
        p = ws.judge(FILL, [r], NOW)
        self.assertEqual(p["level"], "warn")
        self.assertIn("2026-12-07 15:17", p["why"])
        self.assertIn("lost in", p["buffer"])
        self.assertIsNone(ws.judge(BOM, [r], NOW))

    def test_within_limit_is_fine(self):
        r = rec("2026-12-12 07:20", {"source": "bom_filled", "result": "ok"})
        self.assertIsNone(ws.judge(FILL, [r], NOW))

    def test_alert_level(self):
        r = rec("2026-12-01 07:20", {"source": "bom_filled", "result": "ok"})
        self.assertEqual(ws.judge(FILL, [r], NOW)["level"], "alert")

    def test_notify_after_overrides_warn_after(self):
        # BoM warns after 1 h on the page, but the issue waits for 12 h
        r = rec("2026-12-13 08:00", {"source": "bom", "result": "ok"})
        self.assertIsNone(ws.judge(BOM, [r], NOW))
        r = rec("2026-12-12 22:00", {"source": "bom", "result": "ok"})
        p = ws.judge(BOM, [r], NOW)
        self.assertEqual(p["level"], "warn")
        self.assertNotIn("buffer", p)          # the bulletin keeps only its latest reading

    def test_failed_runs_dont_count(self):
        r1 = rec("2026-12-13 10:00", {"source": "bom_filled", "result": "failed"})
        self.assertEqual(ws.judge(FILL, [r1], NOW)["why"], "no successful run on record")
        self.assertEqual(ws.judge(FILL, [], NOW)["why"], "no status yet")

    def test_newest_successful_run_across_collectors(self):
        old = rec("2026-12-12 20:00", {"source": "bom", "result": "ok"})
        new = dict(rec("2026-12-13 10:30", {"source": "bom", "result": "ok"}), collector="github_actions")
        self.assertIsNone(ws.judge(BOM, [old, new], NOW))


class Decide(unittest.TestCase):
    P1 = [{"id": "bom_filled", "name": "540063 fill", "level": "warn", "why": "x"}]
    P2 = P1 + [{"id": "bcc", "name": "BCC", "level": "warn", "why": "y"}]

    def test_actions(self):
        body = ws.issue_body(self.P1, NOW, [])
        self.assertEqual(ws.decide(self.P1, None), "open")
        self.assertEqual(ws.decide(self.P1, body), "refresh")
        self.assertEqual(ws.decide(self.P2, body), "change")
        self.assertEqual(ws.decide([], body), "close")
        self.assertEqual(ws.decide([], None), "none")
        escalated = [dict(self.P1[0], level="alert")]
        self.assertEqual(ws.decide(escalated, body), "change")

    def test_issue_without_key_counts_as_change(self):
        self.assertEqual(ws.decide(self.P1, "edited by hand"), "change")


class SourcesFile(unittest.TestCase):
    def test_real_file_loads(self):
        data = sources.load()
        bom = next(s for s in data["source"] if s["id"] == "bom")
        self.assertEqual(bom["notify_after"], "12h")

    def test_notify_after_shorter_than_warn_is_rejected(self):
        data = sources.load()
        src = next(s for s in data["source"] if s["id"] == "bom_filled")
        src["notify_after"] = "1h"
        self.assertTrue(any("notify_after" in e for e in sources.check(data)))


if __name__ == "__main__":
    unittest.main()
