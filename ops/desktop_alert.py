#!/usr/bin/env python3
"""Desktop notification when a local scheduled job stops running, for the machine that
runs the local collectors only.

The daily 540063 web-table fill (roadmap item 17c) runs as a scheduled task in the
Claude desktop app. When the app skips it (for example because Claude Code's sign-in
has lapsed) nothing reaches the public status files for two days, so this check, run at
the end of every local timer run, raises a desktop notification at once (on GNOME, a
banner at the top of the screen that stays until dismissed, then kept in the
notification list). It notices:
  - skips the desktop app recorded since the task's last run, with their reason;
  - the task switched off;
  - no line in the fill log for longer than fill_stale_after_hours (any other cause).
A problem is shown once, again every renotify_hours while it lasts, and once more when
it clears. State is kept in desktop-alert.json in private_status_dir.

  python ops/desktop_alert.py --local-config /path/outside/clone/ops/local.toml
  python ops/desktop_alert.py --local-config ... --dry-run    # print, don't notify
  python ops/desktop_alert.py --local-config ... --test       # show a test notification

Settings come from the local config (template: ops/local.example.toml): desktop_tasks
(the scheduled-task records to read and the task ids to watch) and fill_log; optional
fill_stale_after_hours (26) and renotify_hours (6). Uses only the standard library and
notify-send.
"""
import argparse
import glob
import json
import os
import subprocess
import tomllib
from datetime import datetime, timedelta, timezone
from pathlib import Path

AEST = timezone(timedelta(hours=10))
APP = "Brisbane River Tides"


def aest(dt):
    return dt.astimezone(AEST).strftime("%-d %b %H:%M")


def task_problems(records, task_ids):
    """Problems from the desktop app's scheduled-task records (parsed JSON)."""
    out = []
    for rec in records:
        tasks = {t.get("id"): t for t in rec.get("scheduledTasks", [])}
        for tid in task_ids:
            t = tasks.get(tid)
            if t is None:
                continue
            name = t.get("displayName", tid)
            if not t.get("enabled", True):
                out.append((f"{tid}:off", f"{name} is switched off",
                            "Switch it back on in the Claude desktop app's scheduled tasks."))
                continue
            last = t.get("lastRunAt")
            last = datetime.fromisoformat(last.replace("Z", "+00:00")) if last else None
            skips = [s for s in rec.get("recordedSkips", {}).get(tid, [])
                     if last is None or datetime.fromtimestamp(s["at"] / 1000, timezone.utc) > last]
            if skips:
                first = datetime.fromtimestamp(min(s["at"] for s in skips) / 1000, timezone.utc)
                reasons = sorted({s.get("reason", "unknown") for s in skips})
                hint = ("Sign in to Claude Code again in the Claude desktop app."
                        if "sign_in_required" in reasons else
                        "Check the task in the Claude desktop app's scheduled tasks.")
                out.append((f"{tid}:skip:{','.join(reasons)}",
                            f"{name} skipped",
                            f"Skipped {len(skips)} time(s) since {aest(first)} "
                            f"({', '.join(reasons)}). {hint}"))
    return out


def log_problem(fill_log, stale_after, now):
    """A problem if the newest line in the fill log is older than stale_after."""
    try:
        lines = Path(fill_log).read_text().splitlines()
    except FileNotFoundError:
        return [("fill-log:missing", "540063 fill log missing", str(fill_log))]
    stamps = [ln[:19] for ln in lines if len(ln) >= 19 and ln[4] == "-" and ln[13] == ":"]
    if not stamps:
        return []
    newest = datetime.strptime(max(stamps), "%Y-%m-%d %H:%M:%S").replace(tzinfo=AEST)
    age = now - newest
    if age <= stale_after:
        return []
    return [("fill-log:stale", "540063 fill hasn't run",
             f"Last run {aest(newest)}, {age.total_seconds() / 3600:.0f} h ago. "
             "BoM's table keeps 14 days.")]


def decide(problems, state, now, renotify):
    """(notifications to show, new state). problems: [(key, title, body)]."""
    shown = []
    keys = {k for k, _, _ in problems}
    old = state.get("active", {})
    active = {}
    for k, title, body in problems:
        last = old.get(k)
        if last is None or now - datetime.fromisoformat(last) >= renotify:
            shown.append(("critical", title, body))
            active[k] = now.isoformat()
        else:
            active[k] = last
    if old and not keys:
        shown.append(("normal", "540063 fill back to normal", "The daily fill has run again."))
    return shown, {"active": active}


def notify(urgency, title, body):
    env = dict(os.environ)
    # A systemd user service may lack the session bus address; the user bus is standard.
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path=/run/user/{os.getuid()}/bus")
    subprocess.run(["notify-send", "-u", urgency, "-a", APP, "-i",
                    "dialog-warning" if urgency == "critical" else "dialog-information",
                    title, body], env=env, check=True, timeout=10)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--local-config", required=True)
    ap.add_argument("--dry-run", action="store_true", help="print what would be shown")
    ap.add_argument("--test", action="store_true", help="show a test notification and stop")
    args = ap.parse_args()
    if args.test:
        notify("critical", "Test: Brisbane River Tides alert",
               "This is how a collection problem will look. Dismiss it to close.")
        return
    with open(args.local_config, "rb") as f:
        cfg = tomllib.load(f)
    now = datetime.now(AEST)
    dt = cfg.get("desktop_tasks", {})
    records = []
    for path in sorted(glob.glob(os.path.expanduser(dt.get("records", "")))):
        try:
            records.append(json.loads(Path(path).read_text()))
        except (OSError, ValueError):
            pass
    problems = task_problems(records, dt.get("task_ids", []))
    if cfg.get("fill_log"):
        problems += log_problem(cfg["fill_log"], timedelta(hours=cfg.get("fill_stale_after_hours", 26)), now)
    state_file = Path(cfg["private_status_dir"]) / "desktop-alert.json"
    try:
        state = json.loads(state_file.read_text())
    except (FileNotFoundError, ValueError):
        state = {}
    shown, new_state = decide(problems, state, now, timedelta(hours=cfg.get("renotify_hours", 6)))
    for urgency, title, body in shown:
        if args.dry_run:
            print(f"[{urgency}] {title}: {body}")
        else:
            notify(urgency, title, body)
            print(f"notified: {title}")
    if args.dry_run:
        print(f"{len(problems)} problem(s); state not saved")
        return
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(json.dumps(new_state))


if __name__ == "__main__":
    main()
