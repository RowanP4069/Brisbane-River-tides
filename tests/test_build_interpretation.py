"""Tests for build_interpretation.py (roadmap item 28): findings file, figures, rules, page.

Run: python -m unittest discover tests
"""
import csv
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import build_interpretation as bi  # noqa: E402

SUMMARY_COLS = ["gauge", "short", "chainage_km", "first", "last", "readings", "rms_m", "n_hw", "hw_dt_min",
                "hw_dt_sd", "n_lw", "lw_dt_min", "n_range", "range_ratio", "meas_hw_lag_min", "meas_lw_lag_min"]
EVENT_COLS = ["gauge", "kind", "pred_time", "meas_time", "dt_min", "pred_range", "meas_range"]


def summary_row(g, short, km, hw, lw, ratio, n=30, sd=4.0, hwlag="", lwlag=""):
    return {"gauge": g, "short": short, "chainage_km": km, "first": "2026-11-01 00:00",
            "last": "2026-11-30 09:00", "readings": 1000, "rms_m": 0.07, "n_hw": n, "hw_dt_min": hw,
            "hw_dt_sd": sd, "n_lw": n if lw != "" else 0, "lw_dt_min": lw, "n_range": n if ratio != "" else 0,
            "range_ratio": ratio, "meas_hw_lag_min": hwlag, "meas_lw_lag_min": lwlag}


def write_csv(path, cols, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        w.writerows(rows)


def fixture(d):
    """A small set of Comparisons CSVs: the Bar and two gauges, both pairs."""
    d = Path(d)
    mp = [summary_row(bi.BAR, "Bar", 0, 3.0, 2.0, 1.02),
          summary_row("G1", "Gauge one", 20, -1.0, -5.0, 1.06, hwlag=35.0, lwlag=31.0),
          summary_row("G2", "Gauge two", 50, 9.0, "", "", n=10)]
    mg = [summary_row(bi.BAR, "Bar", 0, 3.0, 2.0, 1.02),
          summary_row("G1", "Gauge one", 20, -1.0, -5.0, 1.01),
          summary_row("G2", "Gauge two", 50, 0.5, "", "", n=10)]
    write_csv(d / "summary.csv", SUMMARY_COLS, mp)
    write_csv(d / "summary_guess.csv", SUMMARY_COLS, mg)
    ev = [{"gauge": "G1", "kind": "HW", "pred_time": "", "meas_time": "2026-11-10 10:00", "dt_min": -1,
           "pred_range": 1.50, "meas_range": 1.60},
          {"gauge": "G1", "kind": "LW", "pred_time": "", "meas_time": "2026-11-10 16:00", "dt_min": -5,
           "pred_range": 1.50, "meas_range": 1.58}]
    write_csv(d / "events.csv", EVENT_COLS, ev)
    evg = [{"gauge": "G2", "kind": "HW", "pred_time": "", "meas_time": t, "dt_min": dt, "pred_range": "",
            "meas_range": ""} for t, dt in [("2026-11-29 10:00", 9), ("2026-11-30 10:00", 7), ("2026-12-01 11:00", 5)]]
    evg += [{"gauge": bi.BAR, "kind": "HW", "pred_time": "", "meas_time": t, "dt_min": 4, "pred_range": "",
             "meas_range": ""} for t in ("2026-11-30 08:00", "2026-12-01 09:00")]
    write_csv(d / "events_guess.csv", EVENT_COLS, evg)
    return bi.Data(d)


FINDING = """
[[finding]]
id = "T1"
kind = "hypothesis"
written = "2026-11-30"
headline = "A test <finding>"
body = ["Fact one & two."]
wrong_if = "it isn't."
[finding.picture]
type = "timing"
gauges = ["046046A", "G1", "G2"]
series = [{pair = "mp", kind = "HW", label = "High water"}, {pair = "mp", kind = "LW", label = "Low water"}]
[[finding.figures]]
label = "G1 high water"
pair = "mp"
gauge = "G1"
stat = "hw_dt"
then = -1.0
holds = "<= 0"
min_n = 20
"""


class Figures(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = fixture(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_summary_stats(self):
        self.assertEqual(self.data.stat("mp", "G1", "hw_dt"), (-1.0, 30))
        self.assertEqual(self.data.stat("mp", "G1", "lw_dt"), (-5.0, 30))
        v, n = self.data.stat("mp", "G1", "range_pct")
        self.assertAlmostEqual(v, 6.0)
        self.assertAlmostEqual(self.data.stat("mp", "G1", "lag_gap")[0], -4.0)
        self.assertEqual(self.data.stat("mp", "G2", "lw_dt"), (None, 0))
        self.assertEqual(self.data.stat("mp", "nowhere", "hw_dt"), (None, 0))

    def test_range_cm_from_events(self):
        v, n = self.data.stat("mp", "G1", "range_cm")
        self.assertAlmostEqual(v, 9.0)
        self.assertEqual(n, 2)

    def test_relative_to_bar(self):
        v, _ = self.data.figure({"pair": "mp", "gauge": "G1", "stat": "hw_dt", "relative_to_bar": True})
        self.assertAlmostEqual(v, -4.0)
        v, _ = self.data.figure({"pair": "mp", "gauge": "G1", "stat": "range_pct", "relative_to_bar": True})
        self.assertAlmostEqual(v, (1.06 / 1.02 - 1) * 100)

    def test_new_tides_since(self):
        f = {"pair": "mg", "gauge": "G2", "stat": "new_hw_dt", "since": "2026-11-30"}
        self.assertEqual(self.data.figure(f), (6.0, 2))
        self.assertEqual(self.data.figure(dict(f, relative_to_bar=True)), (2.0, 2))


class Rules(unittest.TestCase):
    def test_judge(self):
        f = {"holds": "abs<= 3", "min_n": 20}
        self.assertEqual(bi.judge(f, 2.0, 25), "holds")
        self.assertEqual(bi.judge(f, -3.5, 25), "review")
        self.assertEqual(bi.judge(f, 9.0, 5), "waiting")
        self.assertEqual(bi.judge(f, None, 0), "waiting")
        self.assertEqual(bi.judge({}, 1.0, 5), "info")
        self.assertEqual(bi.judge({"holds": ">= 2"}, 1.9, 1), "review")

    def test_finding_state(self):
        self.assertEqual(bi.finding_state(["holds", "waiting", "review"]), "review")
        self.assertEqual(bi.finding_state(["holds", "waiting"]), "waiting")
        self.assertEqual(bi.finding_state(["holds"]), "holds")


class FindingsFile(unittest.TestCase):
    def load(self, text):
        with tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False, encoding="utf-8") as f:
            f.write(text)
        try:
            return bi.load_findings(f.name)
        finally:
            Path(f.name).unlink()

    def test_good(self):
        _, fs = self.load(FINDING)
        self.assertEqual(fs[0]["id"], "T1")

    def test_errors(self):
        bad = [FINDING.replace('kind = "hypothesis"', 'kind = "maybe"'),
               FINDING.replace('wrong_if = "it isn\'t."', ""),
               FINDING.replace('stat = "hw_dt"', 'stat = "nonsense"'),
               FINDING.replace('holds = "<= 0"', 'holds = "~ 0"'),
               FINDING.replace('type = "timing"', 'type = "pie"'),
               FINDING.replace('written = "2026-11-30"', 'written = "30 Nov"'),
               FINDING + FINDING]
        for text in bad:
            with self.assertRaises(ValueError):
                self.load(text)

    def test_project_findings_load(self):
        _, fs = bi.load_findings(ROOT / "data" / "findings.toml")
        self.assertTrue(fs)
        for f in fs:
            for g in f["figures"]:
                if "since" not in g:   # figures on new tides have no value when written
                    self.assertIn("then", g, f"{f['id']}: {g['label']} has no 'then'")


class Page(unittest.TestCase):
    def test_page_escapes_and_marks(self):
        with tempfile.TemporaryDirectory() as d:
            fixture(d)
            fp = Path(d) / "f.toml"
            fp.write_text(FINDING, encoding="utf-8")
            page = bi.build(fp, d, ROOT / "web" / "interpretation_template.html")
        self.assertIn("A test &lt;finding&gt;", page)
        self.assertIn("Fact one &amp; two.", page)
        self.assertIn("Figures still hold", page)
        self.assertNotIn("<!--__", page)
        self.assertEqual(page.count('class="pic wide"'), 1)
        self.assertEqual(page.count('class="pic narrow"'), 1)
        # One link bar entry per page, Interpretation sixth.
        nav = re.search(r'<nav class="pages">(.*?)</nav>', page).group(1)
        self.assertEqual(re.findall(r">([^<]+)</a>", nav)[6], "Interpretation")

    def test_review_marked(self):
        with tempfile.TemporaryDirectory() as d:
            fixture(d)
            fp = Path(d) / "f.toml"
            fp.write_text(FINDING.replace('holds = "<= 0"', 'holds = "<= -3"').replace("min_n = 20", "min_n = 5"),
                          encoding="utf-8")
            page = bi.build(fp, d, ROOT / "web" / "interpretation_template.html")
        self.assertIn("Figures have changed – review", page)
        self.assertIn("(review)", page)


FREE_SUMMARY_COLS = ["gauge", "short", "chainage_km", "pub_hw_lag_min", "pub_lw_lag_min", "n_hw", "hw_delay_min",
                     "hw_delay_sd", "n_lw", "lw_delay_min", "lw_delay_sd", "gap_min", "gap_2se_min", "pub_gap_min"]
FREE_EVENT_COLS = ["gauge", "kind", "bar_time", "meas_time", "delay_min", "pub_lag_min"]


def free_fixture(d):
    """F8's files: G1 with low water 2 min quicker before 1 Dec and 8 min slower after."""
    ev = []
    for day, gap in [("2026-11-20", -2), ("2026-11-21", -2), ("2026-12-02", 8), ("2026-12-03", 8)]:
        ev.append({"gauge": "G1", "kind": "HW", "bar_time": "", "meas_time": f"{day} 10:00", "delay_min": 30, "pub_lag_min": 30})
        ev.append({"gauge": "G1", "kind": "LW", "bar_time": "", "meas_time": f"{day} 16:00", "delay_min": 30 + gap, "pub_lag_min": 45})
    write_csv(Path(d) / "events_free.csv", FREE_EVENT_COLS, ev)
    write_csv(Path(d) / "summary_free.csv", FREE_SUMMARY_COLS, [
        {"gauge": "G1", "short": "Gauge one", "chainage_km": 20, "pub_hw_lag_min": 30, "pub_lw_lag_min": 45, "n_hw": 4,
         "hw_delay_min": 30, "hw_delay_sd": 0, "n_lw": 4, "lw_delay_min": 33, "lw_delay_sd": 5.8, "gap_min": 3,
         "gap_2se_min": 5.8, "pub_gap_min": 15}])


GAP_FINDING = FINDING.replace('type = "timing"', 'type = "gap"').replace(
    'stat = "hw_dt"', 'stat = "free_gap"\nsince = "2026-12-01"').replace('pair = "mp"\ngauge = "G1"', 'pair = "free"\ngauge = "G1"').replace(
    'holds = "<= 0"', 'holds = "abs<= 5"').replace("min_n = 20", "min_n = 2")


class Free(unittest.TestCase):
    def test_free_gap_all_and_since(self):
        with tempfile.TemporaryDirectory() as d:
            fixture(d)
            free_fixture(d)
            data = bi.Data(d)
            self.assertEqual(data.stat("free", "G1", "free_gap"), (3.0, 4))
            self.assertEqual(data.stat("free", "G1", "free_gap", "2026-12-01"), (8.0, 2))

    def test_older_folders_without_free_files(self):
        with tempfile.TemporaryDirectory() as d:
            data = fixture(d)
            self.assertEqual(data.stat("free", "G1", "free_gap"), (None, 0))

    def test_free_gap_only_with_pair_free(self):
        bad = FINDING.replace('stat = "hw_dt"', 'stat = "free_gap"')
        with tempfile.TemporaryDirectory() as d:
            fp = Path(d) / "f.toml"
            fp.write_text(bad, encoding="utf-8")
            with self.assertRaises(ValueError):
                bi.load_findings(fp)

    def test_gap_picture_and_rule(self):
        with tempfile.TemporaryDirectory() as d:
            fixture(d)
            free_fixture(d)
            fp = Path(d) / "f.toml"
            fp.write_text(GAP_FINDING, encoding="utf-8")
            page = bi.build(fp, d, ROOT / "web" / "interpretation_template.html")
        self.assertIn("Figures have changed – review", page)       # 8 min after 1 Dec
        self.assertIn("Gauge one, MSQ's tables: +15.0 min", page)
        self.assertEqual(page.count('class="pic wide"'), 1)


class Withdrawn(unittest.TestCase):
    def test_withdrawn_kept_and_not_judged(self):
        text = FINDING.replace('written = "2026-11-30"', 'written = "2026-11-30"\nwithdrawn = "2026-12-01"\n'
                               'withdrawn_note = "Its test <was> flawed."').replace('holds = "<= 0"', 'holds = "<= -3"').replace(
                               "min_n = 20", "min_n = 5")
        with tempfile.TemporaryDirectory() as d:
            fixture(d)
            fp = Path(d) / "f.toml"
            fp.write_text(text, encoding="utf-8")
            page = bi.build(fp, d, ROOT / "web" / "interpretation_template.html")
        self.assertIn("Withdrawn 1 Dec 2026.</b> Its test &lt;was&gt; flawed.", page)
        self.assertIn("(withdrawn)", page)
        self.assertIn("A test &lt;finding&gt;", page)               # kept as written
        self.assertNotIn("(review)", page)
        self.assertIn('class="finding k-hypothesis withdrawn"', page)
        self.assertNotIn('class="pic wide"', page)                 # no picture of today's figures

    def test_superseded_marked(self):
        text = FINDING.replace('written = "2026-11-30"', 'written = "2026-11-30"\nsuperseded = "2026-12-01"\n'
                               'superseded_note = "The page changed."')
        with tempfile.TemporaryDirectory() as d:
            fixture(d)
            fp = Path(d) / "f.toml"
            fp.write_text(text, encoding="utf-8")
            page = bi.build(fp, d, ROOT / "web" / "interpretation_template.html")
        self.assertIn("Superseded 1 Dec 2026.</b> The page changed.", page)
        self.assertIn("(superseded)", page)

    def test_not_both_withdrawn_and_superseded(self):
        text = FINDING.replace('written = "2026-11-30"', 'written = "2026-11-30"\nsuperseded = "2026-12-01"\n'
                               'superseded_note = "x"\nwithdrawn = "2026-12-01"\nwithdrawn_note = "y"')
        with tempfile.TemporaryDirectory() as d:
            fp = Path(d) / "f.toml"
            fp.write_text(text, encoding="utf-8")
            with self.assertRaises(ValueError):
                bi.load_findings(fp)

    def test_withdrawn_needs_a_note(self):
        text = FINDING.replace('written = "2026-11-30"', 'written = "2026-11-30"\nwithdrawn = "2026-12-01"')
        with tempfile.TemporaryDirectory() as d:
            fp = Path(d) / "f.toml"
            fp.write_text(text, encoding="utf-8")
            with self.assertRaises(ValueError):
                bi.load_findings(fp)


class LinkBars(unittest.TestCase):
    def test_every_template_has_the_same_link_bar(self):
        for t in sorted((ROOT / "web").glob("*_template.html")):
            nav = re.search(r'<nav class="pages">(.*?)</nav>', t.read_text(encoding="utf-8")).group(1)
            names = re.findall(r">([^<]+)</a>", nav)
            self.assertEqual(names, ["Predictions", "Measurements", "Guesses", "Trip planner", "Comparisons", "Sanity check", "Interpretation",
                                     "Report the flow", "Report the flow (results)", "Data status", "GitHub"], t.name)


if __name__ == "__main__":
    unittest.main()
