"""Tests for ops/private_status.py (roadmap item 17f)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ops"))
import private_status as ps  # noqa: E402


def make(tmp_path, error_text="ConnectionError: <script>alert(1)</script>"):
    pdir = tmp_path / "status"
    pdir.mkdir()
    latest = {"collector": "local_timer", "job": "collect-bom", "run_time": "2026-11-29 11:32",
              "logged": "2026-11-29T11:33:02+10:00",
              "results": {"bom": {"ok": False, "error_type": "ConnectionError", "error_text": error_text}},
              "steps": [["pull", "ok"], ["collect", "failed", "network"]],
              "allowlist_problems": [], "notes": {"lag": "3"},
              "push": {"result": "failed", "logged": "2026-11-29T11:33:05+10:00"}}
    (pdir / "latest-local_timer-collect-bom.json").write_text(json.dumps(latest))
    with open(pdir / "runs-2026-11.jsonl", "w") as f:
        f.write(json.dumps(latest) + "\n")
        f.write(json.dumps({"push": latest["push"], "collector": "local_timer", "job": "collect-bom"}) + "\n")
    log = tmp_path / "timer.log"
    log.write_text("".join(f"line {i} <b>\n" for i in range(40)))
    staged = tmp_path / "staged.csv"
    staged.write_text("time,value\r\na,1\r\nb,2\r\n")
    return {"private_status_dir": str(pdir), "timer_log": str(log), "staged_file": str(staged)}


def test_render_shows_private_detail_escaped(tmp_path):
    page = ps.render(make(tmp_path))
    assert "local_timer / collect-bom" in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page and "<script>" not in page
    assert "collect failed (network)" in page
    assert "2 rows waiting" in page
    assert "line 39 &lt;b&gt;" in page and "line 14 " not in page   # last 25 lines only
    assert "push failed" in page


def test_render_copes_with_missing_and_bad_files(tmp_path):
    cfg = {"private_status_dir": str(tmp_path), "timer_log": str(tmp_path / "nope.log"),
           "staged_file": str(tmp_path / "nope.csv")}
    (tmp_path / "latest-x-y.json").write_text("{not json")
    page = ps.render(cfg)
    assert "not readable JSON" in page and "Nothing staged" in page and "can&#x27;t read" in page


def test_write_page_is_atomic_and_complete(tmp_path):
    cfg = make(tmp_path)
    out = tmp_path / "private-status.html"
    out.write_text("old")
    ps.write_page(cfg, out)
    page = out.read_text()
    assert page.startswith("<!doctype html>") and page.endswith("</html>")
    assert "location.reload()" in page
    assert not (tmp_path / "private-status.html.tmp").exists()
