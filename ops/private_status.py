#!/usr/bin/env python3
"""Private collection status page, for the machine that runs the local collectors only
(roadmap item 17f).

The public page (status.html) shows sanitised status. This one shows the full private
detail that never leaves the machine: each collector job's latest run with its error
text, the recent runs one by one, push results, the staged hand fill, the scheduled
job's state, and the end of each log. It is served on 127.0.0.1 only, read-only (one
page, no actions), and rebuilt from the files on every request.

  python ops/private_status.py --local-config /path/outside/clone/ops/local.toml
  then open http://127.0.0.1:8766/ on the same machine (Ctrl+C stops it)

Settings come from the local config (template: ops/local.example.toml):
private_status_dir (required), and optionally timer_log, fill_log, staged_file,
systemd_units (user units to show), port.

Uses only the standard library.
"""
import argparse
import html
import json
import os
import subprocess
import tomllib
from collections import deque
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

AEST = timezone(timedelta(hours=10))
HOST = "127.0.0.1"            # never anything else: this page is for this machine only
RECENT_RUNS = 60
LOG_LINES = 25

CSS = """
body { font: 14px/1.45 system-ui, sans-serif; margin: 0; background: #f6f7f8; color: #1d2329; }
header, main { padding: 8px 16px; max-width: 1200px; }
h1 { font-size: 17px; margin: 4px 0; } h2 { font-size: 15px; margin: 18px 0 6px; }
.sub { color: #5d6873; font-size: 12px; }
.box { background: #fff; border: 1px solid #d5dbe0; border-radius: 6px; padding: 8px 12px; margin: 8px 0; }
table { border-collapse: collapse; width: 100%; font-size: 12px; background: #fff; }
th, td { text-align: left; padding: 3px 8px; border-bottom: 1px solid #e3e7ea; vertical-align: top; }
th { color: #5d6873; }
.f { color: #a3261b; font-weight: 600; } .ok { color: #2e7d32; }
pre { background: #1d2329; color: #e8ecef; padding: 8px 10px; border-radius: 6px; overflow-x: auto;
  font-size: 12px; line-height: 1.35; margin: 4px 0; }
code { font-size: 12px; }
"""


def esc(x):
    return html.escape("" if x is None else str(x))


def load_config(path):
    with open(path, "rb") as f:
        cfg = tomllib.load(f)
    if "private_status_dir" not in cfg:
        raise SystemExit(f"{path}: private_status_dir is required")
    return cfg


def tail(path, n=LOG_LINES):
    try:
        with open(path, errors="replace") as f:
            return "".join(deque(f, n))
    except OSError as e:
        return f"(can't read: {e.strerror})"


def runs(pdir, months=2):
    """The latest private run records, newest first (push lines included)."""
    files = sorted(Path(pdir).glob("runs-*.jsonl"))[-months:]
    out = []
    for f in files:
        for line in f.read_text(errors="replace").splitlines():
            if line.strip():
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
    return out[::-1]


def unit_state(unit):
    """systemctl --user state for one unit, or a note why it isn't available."""
    env = dict(os.environ)
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    props = "ActiveState,SubState,LastTriggerUSec,NextElapseUSecRealtime,Result"
    try:
        r = subprocess.run(["systemctl", "--user", "show", unit, "-p", props],
                           capture_output=True, text=True, timeout=5, env=env)
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"error": str(e)}
    if r.returncode:
        return {"error": (r.stderr or r.stdout).strip()[:200]}
    return dict(line.split("=", 1) for line in r.stdout.splitlines() if "=" in line)


def steps_html(steps):
    parts = []
    for s in steps or []:
        name, result = s[0], s[1]
        cls = s[2] if len(s) > 2 else None
        css = "f" if result == "failed" else "ok"
        parts.append(f'<span class="{css}">{esc(name)} {esc(result)}{" (" + esc(cls) + ")" if cls else ""}</span>')
    return " · ".join(parts) or "–"


def results_html(results):
    parts = []
    for sid, r in sorted((results or {}).items()):
        if r.get("ok"):
            parts.append(f'{esc(sid)} <span class="ok">ok</span> {esc(r.get("fetched"))} fetched, '
                         f'{esc(r.get("new_or_changed"))} new, newest {esc(r.get("newest_reading"))}')
        else:
            parts.append(f'{esc(sid)} <span class="f">failed</span>: {esc(r.get("error_type"))}: '
                         f'{esc(r.get("error_text"))}')
    return "<br>".join(parts) or "–"


def render(cfg, now=None):
    now = now or datetime.now(AEST)
    pdir = Path(cfg["private_status_dir"])
    out = [f"<!doctype html><html lang='en'><head><meta charset='utf-8'>"
           f"<meta name='viewport' content='width=device-width, initial-scale=1'>"
           f"<meta http-equiv='refresh' content='60'><title>Collection status (private)</title>"
           f"<style>{CSS}</style></head><body><header><h1>Collection status – private, this machine only</h1>"
           f"<div class='sub'>Built {esc(now.strftime('%Y-%m-%d %H:%M:%S'))} AEST from {esc(pdir)}; "
           f"refreshes every minute. Public page: "
           f"<a href='https://rowanp4069.github.io/Brisbane-River-tides/status.html'>status.html</a></div>"
           f"</header><main>"]

    # Latest run of each collector job, with the private detail.
    out.append("<h2>Collector jobs: latest run</h2>")
    latest = sorted(pdir.glob("latest-*.json"))
    if not latest:
        out.append("<p class='box'>No private status records yet.</p>")
    for f in latest:
        try:
            d = json.loads(f.read_text())
        except ValueError:
            out.append(f"<p class='box f'>{esc(f.name)}: not readable JSON</p>")
            continue
        push = d.get("push") or {}
        probs = d.get("allowlist_problems") or []
        notes = d.get("notes") or {}
        out.append(
            f"<div class='box'><b>{esc(d.get('collector'))} / {esc(d.get('job'))}</b> – run {esc(d.get('run_time'))}"
            f" (logged {esc(d.get('logged'))})<br>Steps: {steps_html(d.get('steps'))}<br>"
            f"Sources: {results_html(d.get('results'))}<br>"
            f"Last push: <span class='{'f' if push.get('result') == 'failed' else 'ok'}'>{esc(push.get('result') or '–')}</span>"
            f" {esc(push.get('logged') or '')}"
            + (f"<br>Notes: {esc(', '.join(f'{k} {v}' for k, v in notes.items()))}" if notes else "")
            + (f"<br><span class='f'>Allowlist problems (public file made vaguer): {esc('; '.join(probs))}</span>" if probs else "")
            + "</div>")

    # Scheduled jobs.
    units = cfg.get("systemd_units", [])
    if units:
        out.append("<h2>Scheduled jobs</h2><table><tr><th>Unit</th><th>State</th><th>Last trigger</th>"
                   "<th>Next</th><th>Result</th></tr>")
        for u in units:
            s = unit_state(u)
            if "error" in s:
                out.append(f"<tr><td>{esc(u)}</td><td colspan='4' class='f'>{esc(s['error'])}</td></tr>")
            else:
                out.append(f"<tr><td>{esc(u)}</td><td>{esc(s.get('ActiveState'))} ({esc(s.get('SubState'))})</td>"
                           f"<td>{esc(s.get('LastTriggerUSec'))}</td><td>{esc(s.get('NextElapseUSecRealtime'))}</td>"
                           f"<td>{esc(s.get('Result'))}</td></tr>")
        out.append("</table>")

    # Staged hand fill.
    staged = cfg.get("staged_file")
    if staged:
        p = Path(staged)
        if p.exists():
            rows = max(len(p.read_text(errors="replace").splitlines()) - 1, 0)
            out.append(f"<h2>Staged hand fill</h2><p class='box'>{rows} rows waiting for the timer "
                       f"(file modified {esc(datetime.fromtimestamp(p.stat().st_mtime, AEST).strftime('%Y-%m-%d %H:%M'))})</p>")
        else:
            out.append("<h2>Staged hand fill</h2><p class='box'>Nothing staged.</p>")

    # Recent runs.
    out.append(f"<h2>Recent runs (newest first, last {RECENT_RUNS})</h2><table><tr><th>Time</th>"
               "<th>Collector / job</th><th>Steps</th><th>Sources</th></tr>")
    for r in runs(pdir)[:RECENT_RUNS]:
        if "push" in r and "run_time" not in r:
            p = r["push"]
            out.append(f"<tr><td>{esc(p.get('logged', '')[:19].replace('T', ' '))}</td>"
                       f"<td>{esc(r.get('collector'))} / {esc(r.get('job'))}</td>"
                       f"<td class='{'f' if p.get('result') == 'failed' else 'ok'}'>push {esc(p.get('result'))}</td><td></td></tr>")
            continue
        out.append(f"<tr><td>{esc(r.get('run_time'))}</td><td>{esc(r.get('collector'))} / {esc(r.get('job'))}</td>"
                   f"<td>{steps_html(r.get('steps'))}</td><td>{results_html(r.get('results'))}</td></tr>")
    out.append("</table>")

    # Logs.
    for key, label in (("timer_log", "Timer log"), ("fill_log", "Fill log")):
        if cfg.get(key):
            out.append(f"<h2>{label} (last {LOG_LINES} lines)</h2><div class='sub'>{esc(cfg[key])}</div>"
                       f"<pre>{esc(tail(cfg[key]))}</pre>")
    out.append("</main></body></html>")
    return "".join(out)


def make_handler(cfg):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path not in ("/", "/index.html"):
                self.send_error(404)
                return
            body = render(cfg).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):     # quiet: no access log
            pass

    return Handler


def serve(cfg, port):
    server = ThreadingHTTPServer((HOST, port), make_handler(cfg))
    print(f"Private status page: http://{HOST}:{port}/  (this machine only; Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--local-config", required=True, help="the local config file (outside the clone)")
    ap.add_argument("--port", type=int, help="port on 127.0.0.1 (default: the config's port, else 8766)")
    ap.add_argument("--once", metavar="FILE", help="write the page to FILE instead of serving it")
    args = ap.parse_args()
    cfg = load_config(args.local_config)
    if args.once:
        Path(args.once).write_text(render(cfg), encoding="utf-8")
        print("Wrote", args.once)
        return
    serve(cfg, args.port or cfg.get("port", 8766))


if __name__ == "__main__":
    main()
