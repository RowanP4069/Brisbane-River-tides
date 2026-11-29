"""Tests for ops/private_status.py (roadmap item 17f)."""
import json
import sys
import threading
import urllib.request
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


def test_serves_on_loopback_only(tmp_path):
    assert ps.HOST == "127.0.0.1"
    cfg = make(tmp_path)
    server = ps.ThreadingHTTPServer((ps.HOST, 0), ps.make_handler(cfg))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        port = server.server_address[1]
        assert server.server_address[0] == "127.0.0.1"
        body = urllib.request.urlopen(f"http://127.0.0.1:{port}/").read().decode()
        assert "Collection status" in body
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/../etc/passwd")
            raise AssertionError("expected 404")
        except urllib.error.HTTPError as e:
            assert e.code == 404
    finally:
        server.shutdown()
