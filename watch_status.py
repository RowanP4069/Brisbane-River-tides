#!/usr/bin/env python3
"""Collection watch: raise a GitHub issue when a data source stops being collected.

Reads the status/ files on the data branches (the same files, and the same allowlist
check, as the Data status page) and judges each active source in data/sources.toml the
way the page does: the age of its last successful collector run. A source needs
attention when that age is over its notify_after (default: its warn_after), or when it
has no successful run at all. A single failed run inside the limit is left to the page.

With --github it keeps one open issue, labelled collection-watch and assigned to the
owner, so GitHub emails (and pushes, in its app) when collection falls behind:
  - problems and no open issue: open one;
  - the set of problems changed: update the issue and add a comment (one email);
  - same problems: update the issue's ages quietly (no email);
  - no problems and an issue open: comment and close it.
The issue uses logical source names only, like the public status page.

  python watch_status.py                       # print what it finds
  python watch_status.py --github --assignee RowanP4069
  python watch_status.py --now "2026-12-13 11:00"   # pretend it is this AEST time

Uses only the standard library, plus the gh command (preinstalled on GitHub's runners)
for --github.
"""
import argparse
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import build_status
import sources as source_defs

AEST = timezone(timedelta(hours=10))
LABEL = "collection-watch"
TITLE = "Collection needs attention"
STATUS_PAGE = "https://rowanp4069.github.io/Brisbane-River-tides/status.html"
KEY_MARK = "<!-- watch-key: "


def parse_time(t):
    return datetime.strptime(t, "%Y-%m-%d %H:%M")


def ago(td):
    mins = int(td.total_seconds() // 60)
    if mins < 120:
        return f"{mins} min"
    if mins < 48 * 60:
        return f"{mins / 60:.0f} h"
    return f"{mins / 1440:.1f} d"


def judge(src, records, now):
    """None if the source is fine, else a dict describing why it needs attention.

    records: every status record (any branch). Mirrors sourceStatus() in
    web/status_template.html: a source's run time is its own run_time when carried
    forward, else the record's."""
    runs = []
    for r in records:
        for s in r.get("sources", []):
            if s.get("source") == src["id"]:
                runs.append((parse_time(s.get("run_time") or r["run_time"]), s))
    ok = [t for t, s in runs if s.get("result") != "failed"]
    notify = source_defs.duration(src.get("notify_after", src["warn_after"]))
    alert = source_defs.duration(src["alert_after"])
    if not ok:
        return {"id": src["id"], "name": src["name"], "level": "warn",
                "why": "no successful run on record" if runs else "no status yet"}
    last_ok = max(ok)
    age = now - last_ok
    if age <= notify:
        return None
    out = {"id": src["id"], "name": src["name"], "level": "alert" if age > alert else "warn",
           "why": f"last successful run {last_ok:%Y-%m-%d %H:%M} AEST, {ago(age)} ago",
           "last_ok": f"{last_ok:%Y-%m-%d %H:%M}"}
    ret = src.get("retention_at_source")
    if ret not in (None, "forever"):
        left = source_defs.duration(ret) - age
        if source_defs.duration(ret) > timedelta(0):
            out["buffer"] = (f"the source keeps {ret}: readings start to be lost in {ago(left)}"
                             if left > timedelta(0) else
                             f"the source keeps {ret}: older readings are already being lost")
    return out


def find_problems(refs, now):
    data = source_defs.load()
    snapshot, bad = build_status.status_snapshot(refs)
    records = [rec for files in snapshot.values() for rec in files.values()]
    problems = [p for src in data["source"] if src["status"] == "active"
                for p in [judge(src, records, now)] if p]
    return problems, bad


def key_of(problems):
    """What counts as a change worth an email: which sources, at which level."""
    return ",".join(f"{p['id']}:{p['level']}" for p in sorted(problems, key=lambda p: p["id"]))


def issue_body(problems, now, bad):
    lines = [f"Checked {now:%Y-%m-%d %H:%M} AEST by the Watch collection workflow.", ""]
    for p in problems:
        line = f"- **{p['name']}** ({p['level']}): {p['why']}"
        if p.get("buffer"):
            line += f"; {p['buffer']}"
        lines.append(line)
    if bad:
        lines += ["", f"{len(bad)} status file(s) failed the allowlist check and were left out."]
    lines += ["", f"Data status page: {STATUS_PAGE}",
              "This issue updates itself and closes when every source is back within its limits.",
              "", f"{KEY_MARK}{key_of(problems)} -->"]
    return "\n".join(lines)


def decide(problems, open_issue):
    """('open' | 'change' | 'refresh' | 'close' | 'none'). open_issue: None or its body."""
    if problems:
        if open_issue is None:
            return "open"
        old = open_issue.split(KEY_MARK, 1)[1].split(" -->", 1)[0] if KEY_MARK in open_issue else None
        return "refresh" if old == key_of(problems) else "change"
    return "close" if open_issue is not None else "none"


def gh(*args, input_text=None):
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True,
                          input=input_text).stdout


def run_github(problems, now, bad, assignee):
    found = json.loads(gh("issue", "list", "--label", LABEL, "--state", "open",
                          "--json", "number,body", "--limit", "5"))
    issue = found[0] if found else None
    action = decide(problems, issue["body"] if issue else None)
    body = issue_body(problems, now, bad) if problems else ""
    if action == "open":
        gh("label", "create", LABEL, "--color", "B60205", "--force",
           "--description", "Raised by the Watch collection workflow")
        args = ["issue", "create", "--title", TITLE, "--label", LABEL, "--body-file", "-"]
        if assignee:
            args += ["--assignee", assignee]
        print(gh(*args, input_text=body).strip())
    elif action in ("change", "refresh"):
        n = str(issue["number"])
        gh("issue", "edit", n, "--body-file", "-", input_text=body)
        if action == "change":
            summary = "; ".join(f"{p['name']} ({p['level']})" for p in problems)
            gh("issue", "comment", n, "--body-file", "-", input_text=f"Changed: now {summary}.")
    elif action == "close":
        n = str(issue["number"])
        gh("issue", "comment", n, "--body-file", "-",
           input_text=f"Every source is back within its limits ({now:%Y-%m-%d %H:%M} AEST). Closing.")
        gh("issue", "close", n)
    print(f"watch: {action}; {len(problems)} source(s) need attention")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--gauge-ref", default="origin/gauge-data")
    ap.add_argument("--reports-ref", default="origin/reports")
    ap.add_argument("--now", help="pretend it is this AEST time, YYYY-MM-DD HH:MM (tests)")
    ap.add_argument("--github", action="store_true", help="open, update or close the issue")
    ap.add_argument("--assignee", help="GitHub user to assign a new issue to (they get notified)")
    args = ap.parse_args()
    now = parse_time(args.now) if args.now else datetime.now(AEST).replace(tzinfo=None, second=0, microsecond=0)
    problems, bad = find_problems({"gauge-data": args.gauge_ref, "reports": args.reports_ref}, now)
    if args.github:
        run_github(problems, now, bad, args.assignee)
    else:
        print(issue_body(problems, now, bad) if problems else "watch: every source is within its limits")
    return 0


if __name__ == "__main__":
    sys.exit(main())
