"""Tests for status.py (roadmap item 17d): nothing private reaches the public files.

Run: python -m unittest discover tests
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import status  # noqa: E402

SECRETS = ["/mnt/disk2/scratch", "/home/someone", "my-machine.local", "Rowan-PC",
           "https://user:pw@github.com/x/y.git", "someone@example.com", "Traceback"]
LEAKY = {"ok": False, "error_type": "URLError",
         "error_text": "fatal: unable to access 'https://user:pw@github.com/x/y.git' from "
                       "/mnt/disk2/scratch on my-machine.local (Rowan-PC, /home/someone, "
                       "someone@example.com) Traceback"}


def public_text(record):
    return json.dumps(record)


class Allowlist(unittest.TestCase):
    def test_classify_by_type_only(self):
        self.assertEqual(status.classify("URLError"), "network")
        self.assertEqual(status.classify("TimeoutError"), "timeout")
        self.assertEqual(status.classify("ValueError"), "source_format")
        self.assertEqual(status.classify("SomethingNew"), "other")
        self.assertEqual(status.classify(None), "other")

    def test_error_text_never_public(self):
        rec, _ = status.build_public("local_timer", "collect-bom", "2026-11-29 11:00",
                                     {"bom": LEAKY}, [("pull", "failed", "git_pull")])
        text = public_text(rec)
        for secret in SECRETS:
            self.assertNotIn(secret, text)
        self.assertNotIn("error_text", text)
        self.assertEqual(rec["sources"][0], {"source": "bom", "result": "failed", "error_class": "network"})

    def test_bad_values_degrade(self):
        rec, problems = status.build_public("local_timer", "collect-bom", "2026-11-29 11:00", {
            "bom": {"ok": True, "fetched": -1, "new_or_changed": 2},
            "msq_bar": {"ok": True, "fetched": 5, "new_or_changed": 1, "newest_reading": "29/11/2026 10:00"},
            "cds": {"ok": True, "fetched": True, "new_or_changed": 0},
            "/etc/passwd": {"ok": True, "fetched": 1, "new_or_changed": 1},
        }, [("pull", "maybe", None), ("rm -rf", "ok", None), ("fetch:nowhere", "ok", None),
            ("deliver_fill", "failed", "disk full on /mnt/disk2")])
        by = {s["source"]: s for s in rec["sources"]}
        for sid in ("bom", "msq_bar", "cds"):
            self.assertEqual(by[sid], {"source": sid, "result": "failed", "error_class": "other"})
        self.assertNotIn("/etc/passwd", public_text(rec))
        self.assertNotIn("rm -rf", public_text(rec))
        self.assertNotIn("nowhere", public_text(rec))
        self.assertNotIn("/mnt/disk2", public_text(rec))
        steps = {s["step"]: s for s in rec["steps"]}
        self.assertEqual(steps["pull"], {"step": "pull", "result": "failed", "error_class": "other"})
        self.assertEqual(steps["deliver_fill"]["error_class"], "other")
        self.assertTrue(problems)

    def test_ok_and_no_new(self):
        rec, problems = status.build_public("github_actions", "collect-gauges", "2026-11-29 08:42", {
            "bcc": {"ok": True, "fetched": 900, "new_or_changed": 300, "newest_reading": "2026-11-29 08:25",
                    "extra": "/home/someone"},
            "cds": {"ok": True, "fetched": 1063, "new_or_changed": 0, "newest_reading": "2026-11-29 08:00"},
        }, [])
        self.assertEqual(problems, [])
        by = {s["source"]: s for s in rec["sources"]}
        self.assertEqual(by["bcc"]["result"], "ok")
        self.assertEqual(by["cds"]["result"], "no_new")
        self.assertNotIn("extra", public_text(rec))
        self.assertNotIn("/home/someone", public_text(rec))

    def test_unknown_collector_or_job_writes_nothing(self):
        with self.assertRaises(status.Invalid):
            status.build_public("my-machine.local", "collect-bom", "2026-11-29 11:00", {}, [])
        with self.assertRaises(status.Invalid):
            status.build_public("local_timer", "../../etc", "2026-11-29 11:00", {}, [])

    def test_check_public_rejects_extra_keys(self):
        rec, _ = status.build_public("local_timer", "collect-bom", "2026-11-29 11:00", {}, [])
        rec["host"] = "my-machine.local"
        with self.assertRaises(status.Invalid):
            status.check_public(rec)
        rec.pop("host")
        rec["steps"].append({"step": "pull", "result": "ok", "detail": "x"})
        with self.assertRaises(status.Invalid):
            status.check_public(rec)


class CommandLine(unittest.TestCase):
    def run_status(self, *args):
        return subprocess.run([sys.executable, str(ROOT / "status.py"), *args],
                              capture_output=True, text=True, check=True)

    def test_write_push_heartbeat_daily(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            out, priv, res = d / "status", d / "private", d / "results.json"
            res.write_text(json.dumps({"sources": {"bom": LEAKY, "msq_bar": {
                "ok": True, "fetched": 30, "new_or_changed": 3, "newest_reading": "2026-11-29 10:58"}}}))
            common = ["--collector", "local_timer", "--job", "collect-bom", "--private-dir", str(priv)]
            self.run_status("write", *common, "--out", str(out), "--results", str(res),
                            "--step", "pull=ok", "--run-time", "2026-11-29 11:02")
            self.run_status("push", *common, "--result", "failed")
            self.run_status("write", *common, "--step", "pull=failed:git_pull",
                            "--run-time", "2026-11-29 11:17")           # private only
            self.run_status("write", *common, "--out", str(out), "--results", str(res),
                            "--step", "pull=ok", "--run-time", "2026-11-29 11:32", "--heartbeat", "60")
            pub = json.loads((out / "local_timer-collect-bom.json").read_text())
            self.assertEqual(pub["run_time"], "2026-11-29 11:32")       # bom failing: no heartbeat skip
            self.run_status("write", *common, "--out", str(out), "--results", str(res),
                            "--step", "pull=ok", "--run-time", "2026-11-29 12:05", "--heartbeat", "60")
            pub = json.loads((out / "local_timer-collect-bom.json").read_text())
            self.assertEqual(pub["run_time"], "2026-11-29 12:05")
            steps = {s["step"]: s for s in pub["steps"]}
            self.assertEqual(steps["previous_push"], {"step": "previous_push", "result": "failed",
                                                      "error_class": "git_push"})
            daily = (out / "daily" / "local_timer-collect-bom-2026-11.csv").read_text().splitlines()
            self.assertEqual(daily[0], "date,source,runs,ok,no_new,failed")
            row = {line.split(",")[1]: line.split(",")[2:] for line in daily[1:]}
            self.assertEqual(row["run"], ["4", "0", "0", "4"])   # every run had bom failing; 11:17 counted too
            self.assertEqual(row["msq_bar"], ["3", "3", "0", "0"])
            everything = "".join(p.read_text() for p in out.rglob("*") if p.is_file())
            for secret in SECRETS:
                self.assertNotIn(secret, everything)
            self.assertIn("my-machine.local", (priv / "runs-2026-11.jsonl").read_text())

    def test_heartbeat_never_hides_a_failure(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            out, priv, res = d / "status", d / "private", d / "results.json"
            res.write_text(json.dumps({"sources": {"msq_bar": {
                "ok": True, "fetched": 30, "new_or_changed": 0, "newest_reading": "2026-11-29 10:58"}}}))
            common = ["--collector", "local_timer", "--job", "collect-bom", "--private-dir", str(priv),
                      "--out", str(out), "--results", str(res), "--step", "pull=ok"]
            self.run_status("write", *common, "--run-time", "2026-11-29 11:02")
            self.run_status("push", "--collector", "local_timer", "--job", "collect-bom",
                            "--private-dir", str(priv), "--result", "failed")
            self.run_status("write", *common, "--run-time", "2026-11-29 11:17", "--heartbeat", "60")
            pub = json.loads((out / "local_timer-collect-bom.json").read_text())
            self.assertEqual(pub["run_time"], "2026-11-29 11:17")   # written despite the heartbeat

    def test_fill_delivery_kept_until_the_next(self):
        """A source a job touches only sometimes (the timer delivering a 540063 fill) keeps
        its last entry, with its own time, through the job's ordinary runs."""
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            out, priv, plain, fill = d / "status", d / "private", d / "plain.json", d / "fill.json"
            ok = {"ok": True, "fetched": 30, "new_or_changed": 3, "newest_reading": "2026-12-05 06:59"}
            plain.write_text(json.dumps({"sources": {"bom": ok, "msq_bar": ok}}))
            fill.write_text(json.dumps({"sources": {"bom_filled": {
                "ok": True, "fetched": 40, "new_or_changed": 40, "newest_reading": "2026-12-05 02:05"}}}))
            common = ["--collector", "local_timer", "--job", "collect-bom", "--private-dir", str(priv),
                      "--out", str(out), "--step", "pull=ok", "--heartbeat", "60"]
            pub_path = out / "local_timer-collect-bom.json"
            pub = lambda: json.loads(pub_path.read_text())
            by = lambda: {s["source"]: s for s in pub()["sources"]}
            self.run_status("write", *common, "--results", str(plain), "--run-time", "2026-12-05 07:02")
            # The delivery run: quiet, but it touched a new source, so the heartbeat can't skip it.
            self.run_status("write", *common, "--results", str(plain), "--results", str(fill),
                            "--step", "deliver_fill=ok", "--run-time", "2026-12-05 07:17")
            self.assertEqual(pub()["run_time"], "2026-12-05 07:17")
            self.assertNotIn("run_time", by()["bom_filled"])
            # The next ordinary run: written (its sources differ), the fill carried with its own time.
            self.run_status("write", *common, "--results", str(plain), "--run-time", "2026-12-05 07:32")
            self.assertEqual(pub()["run_time"], "2026-12-05 07:32")
            self.assertEqual(by()["bom_filled"], {"source": "bom_filled", "fetched": 40, "new_or_changed": 40,
                                                  "result": "ok", "newest_reading": "2026-12-05 02:05",
                                                  "run_time": "2026-12-05 07:17"})
            self.assertNotIn("run_time", by()["bom"])
            # Quiet runs after it: heartbeat as before; the carried entry keeps its time.
            self.run_status("write", *common, "--results", str(plain), "--run-time", "2026-12-05 07:47")
            self.assertEqual(pub()["run_time"], "2026-12-05 07:32")
            self.run_status("write", *common, "--results", str(plain), "--run-time", "2026-12-05 08:47")
            self.assertEqual(pub()["run_time"], "2026-12-05 08:47")
            self.assertEqual(by()["bom_filled"]["run_time"], "2026-12-05 07:17")
            status.check_public(pub())
            # Counted once, on the run that delivered it.
            daily = (out / "daily" / "local_timer-collect-bom-2026-12.csv").read_text()
            self.assertIn("2026-12-05,bom_filled,1,1,0,0", daily)
            # The next delivery replaces the carried entry.
            self.run_status("write", *common, "--results", str(plain), "--results", str(fill),
                            "--step", "deliver_fill=ok", "--run-time", "2026-12-06 07:17")
            self.assertNotIn("run_time", by()["bom_filled"])

    def test_carry_forward_drops_what_doesnt_pass(self):
        rec, _ = status.build_public("local_timer", "collect-bom", "2026-12-05 08:02",
                                     {"bom": {"ok": True, "fetched": 1, "new_or_changed": 1}}, [])
        prev = {"version": 1, "collector": "local_timer", "job": "collect-bom", "run_time": "2026-12-05 07:47",
                "sources": [{"source": "bom_filled", "result": "ok", "fetched": 1, "new_or_changed": 1}],
                "steps": []}
        self.assertEqual(status.carry_forward(rec, prev)["sources"][1]["run_time"], "2026-12-05 07:47")
        for bad in ({**prev, "sources": [{"source": "retired_source", "result": "ok"}]},
                    {**prev, "sources": [{"source": "bom_filled", "result": "ok", "note": "/mnt/disk2"}]},
                    {**prev, "sources": [{"source": "bom_filled", "result": "ok", "run_time": "yesterday"}]},
                    {"garbage": True}):
            self.assertEqual(status.carry_forward(rec, bad), rec)

    def test_actions_daily_without_private(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            res = d / "r.json"
            res.write_text(json.dumps({"sources": {"cds": {"ok": True, "fetched": 1, "new_or_changed": 1,
                                                           "newest_reading": "2026-11-29 08:00"}}}))
            for t in ("2026-11-29 08:42", "2026-11-30 09:10"):
                self.run_status("write", "--collector", "github_actions", "--job", "collect-gauges",
                                "--out", str(d / "s"), "--results", str(res), "--run-time", t)
            daily = (d / "s" / "daily" / "github_actions-collect-gauges-2026-11.csv").read_text()
            self.assertIn("2026-11-29,cds,1,1,0,0", daily)
            self.assertIn("2026-11-30,run,1,1,0,0", daily)

    def test_missing_results_file(self):
        with tempfile.TemporaryDirectory() as d:
            self.run_status("write", "--collector", "github_actions", "--job", "collect-reports",
                            "--out", d, "--results", str(Path(d) / "none.json"), "--run-time", "2026-11-29 08:42")
            pub = json.loads((Path(d) / "github_actions-collect-reports.json").read_text())
            self.assertEqual(pub["steps"], [{"step": "collect", "result": "failed", "error_class": "other"}])


if __name__ == "__main__":
    unittest.main()
