#!/usr/bin/env python3
"""Collection status files (roadmap item 17d): a sanitised public file per collector
job, daily public counts, and a private local record with full detail.

The public files go into a status/ folder on the data branch the job writes to, in the
same commit as its data, so status reaches GitHub only by the collectors pushing out.
Everything public passes a fixed allowlist here, where it is written: no free text,
only known fields with strict formats, and failures as an error class. A value that
fails the allowlist makes the entry vaguer (failed / other), never more detailed; the
reason goes to the private record.

Collectors write a raw results file (collect_gauges.py --results, collect_reports.py
--results, append-540063-table.py --deliver --results), which may hold error text; it
is never committed. This script reads it:

  status.py write --collector C --job J [--out DIR] [--results FILE ...]
                  [--step NAME=RESULT[:CLASS] ...] [--note KEY=VALUE ...]
                  [--private-dir DIR | --local-config FILE] [--heartbeat MINUTES]
  status.py push  --collector C --job J --result ok|failed (--private-dir | --local-config)

write: --out DIR is the data branch's status/ folder (omit for a private-only record).
With a private record, the public daily file is rebuilt from it, so runs that never got
their own push (a failed pull, say) are still counted. previous_push is the most recent
push attempt, carried forward until the next one. Without one (GitHub Actions),
today's counts are updated in place. --heartbeat N skips the public files when the last
public run is under N minutes old, nothing failed, a previous push included, and the run
touched the same sources as the last one (for quiet timer runs). The public file keeps,
with its own run_time, the last entry for any active source the run didn't touch, so a
source a job touches only sometimes keeps its last successful run. push: records a push result
privately; the next write reports it as the step previous_push.

Uses only the standard library.
"""
import argparse
import csv
import json
import os
import re
import sys
import tempfile
import tomllib
from datetime import datetime, timedelta, timezone
from pathlib import Path

import sources as source_defs

AEST = timezone(timedelta(hours=10))
VERSION = 1
JOBS = {"collect-bom", "collect-gauges", "collect-reports", "fill-540063"}
RESULTS = {"ok", "no_new", "failed"}
STEP_RESULTS = {"ok", "failed"}
ERROR_CLASSES = {"network", "timeout", "source_format", "git_pull", "git_push", "other"}
FIXED_STEPS = {"pull", "collect", "deliver_fill", "previous_push"}
TIME = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}")
DAILY_FIELDS = ["date", "source", "runs", "ok", "no_new", "failed"]
# Error classes by exception type name (the raw results carry the type, not the text).
CLASS_BY_TYPE = {
    "URLError": "network", "HTTPError": "network", "ConnectionError": "network",
    "ConnectionResetError": "network", "ConnectionRefusedError": "network",
    "gaierror": "network", "RemoteDisconnected": "network", "IncompleteRead": "network",
    "TimeoutError": "timeout", "timeout": "timeout",
    "ValueError": "source_format", "KeyError": "source_format", "IndexError": "source_format",
    "JSONDecodeError": "source_format", "UnicodeDecodeError": "source_format",
}


class Invalid(ValueError):
    """A value that may not go into a public file."""


def now():
    return datetime.now(AEST).strftime("%Y-%m-%d %H:%M")


def classify(error_type):
    """Exception type name -> public error class. The message is never looked at."""
    return CLASS_BY_TYPE.get(error_type or "", "other")


def known_ids():
    data = source_defs.load()
    collectors = set(data["collectors"])
    active = {s["id"] for s in data["source"] if s["status"] == "active"}
    return collectors, active


# ---- the allowlist ------------------------------------------------------------------

def _time(v):
    if not isinstance(v, str) or not TIME.fullmatch(v):
        raise Invalid("time")
    return v


def _count(v):
    if not isinstance(v, int) or isinstance(v, bool) or v < 0:
        raise Invalid("count")
    return v


def _one_of(v, allowed, what):
    if v not in allowed:
        raise Invalid(what)
    return v


def public_source(raw_id, raw, active):
    """One source's public entry, or failed/other if anything doesn't pass."""
    sid = _one_of(raw_id, active, "source")
    try:
        if raw.get("ok"):
            entry = {"source": sid, "fetched": _count(raw.get("fetched", 0)),
                     "new_or_changed": _count(raw.get("new_or_changed", 0))}
            entry["result"] = "ok" if entry["new_or_changed"] else "no_new"
            if raw.get("newest_reading") is not None:
                entry["newest_reading"] = _time(raw["newest_reading"])
            return entry
        return {"source": sid, "result": "failed", "error_class": classify(raw.get("error_type"))}
    except Invalid:
        return {"source": sid, "result": "failed", "error_class": "other"}


def public_step(name, result, error_class, active):
    if not (name in FIXED_STEPS or (name.startswith("fetch:") and name[6:] in active)):
        raise Invalid("step")
    step = {"step": name, "result": _one_of(result, STEP_RESULTS, "step result")}
    if result == "failed":
        step["error_class"] = error_class if error_class in ERROR_CLASSES else "other"
    return step


def build_public(collector, job, run_time, results, steps):
    """The public record. Raises Invalid only for collector/job (no file can be named);
    anything else that fails is reduced to failed/other, and the reasons are returned."""
    collectors, active = known_ids()
    _one_of(collector, collectors, "collector")
    _one_of(job, JOBS, "job")
    problems = []
    out_sources = []
    for sid, raw in sorted(results.items()):
        try:
            out_sources.append(public_source(sid, raw, active))
        except Invalid as e:
            problems.append(f"source {sid!r}: {e}")
    out_steps = [{"step": f"fetch:{s['source']}", "result": "failed" if s["result"] == "failed" else "ok",
                  **({"error_class": s["error_class"]} if s["result"] == "failed" else {})}
                 for s in out_sources]
    for name, result, cls in steps:
        try:
            out_steps.append(public_step(name, result, cls, active))
        except Invalid as e:
            problems.append(f"step {name!r}: {e}")
            if name in FIXED_STEPS:          # a bad result or class: report it vaguely
                out_steps.append({"step": name, "result": "failed", "error_class": "other"})
    try:
        run_time = _time(run_time)
    except Invalid:
        problems.append("run_time")
        run_time = now()
    record = {"version": VERSION, "collector": collector, "job": job, "run_time": run_time,
              "sources": out_sources, "steps": out_steps}
    check_public(record)          # belt and braces: what is written must pass on reading
    return record, problems


def check_public(record):
    """Raise Invalid unless record has only allowlisted keys and values."""
    collectors, active = known_ids()
    if set(record) != {"version", "collector", "job", "run_time", "sources", "steps"}:
        raise Invalid("keys")
    if record["version"] != VERSION:
        raise Invalid("version")
    _one_of(record["collector"], collectors, "collector")
    _one_of(record["job"], JOBS, "job")
    _time(record["run_time"])
    for s in record["sources"]:
        if not set(s) <= {"source", "result", "fetched", "new_or_changed", "newest_reading", "error_class",
                          "run_time"}:
            raise Invalid("source keys")
        _one_of(s["source"], active, "source")
        _one_of(s["result"], RESULTS, "result")
        if "run_time" in s:
            _time(s["run_time"])
        for k in ("fetched", "new_or_changed"):
            if k in s:
                _count(s[k])
        if "newest_reading" in s:
            _time(s["newest_reading"])
        if "error_class" in s:
            _one_of(s["error_class"], ERROR_CLASSES, "error class")
    for st in record["steps"]:
        if not set(st) <= {"step", "result", "error_class"}:
            raise Invalid("step keys")
        public_step(st["step"], st["result"], st.get("error_class"), active)
        if "error_class" in st:
            _one_of(st["error_class"], ERROR_CLASSES, "error class")


def carry_forward(record, previous):
    """The record to publish: this run's entries, plus the previous file's entry for any
    active source this run didn't touch, stamped with its own run_time. A job that
    touches a source only on some runs (the timer delivering a 540063 fill) would
    otherwise drop it from its file at the next run, and the page would lose its last
    successful run. Carried entries go into the published file only, never into the
    daily counts or the private record. A previous file that doesn't pass is ignored."""
    try:
        check_public(previous)
        _, active = known_ids()
        have = {s["source"] for s in record["sources"]}
        carried = [{**s, "run_time": s.get("run_time", previous["run_time"])}
                   for s in previous["sources"] if s["source"] not in have and s["source"] in active]
        if not carried:
            return record
        out = {**record, "sources": sorted(record["sources"] + carried, key=lambda s: s["source"])}
        check_public(out)
        return out
    except (Invalid, KeyError, TypeError):
        return record


def same_sources(record, previous):
    """Whether this run touched the same sources as the previous file's own run
    (carried entries, which have their own run_time, don't count)."""
    try:
        prev = {s["source"] for s in previous["sources"] if "run_time" not in s}
    except (KeyError, TypeError):
        return False
    return {s["source"] for s in record["sources"]} == prev


# ---- files --------------------------------------------------------------------------

def write_atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    with os.fdopen(fd, "w", newline="") as f:
        f.write(text)
    os.replace(tmp, path)


def daily_rows(record):
    """Counts this run adds: one row per source, plus a 'run' row for the whole run."""
    rows = {}
    for s in record["sources"]:
        rows[s["source"]] = {"ok": int(s["result"] == "ok"), "no_new": int(s["result"] == "no_new"),
                             "failed": int(s["result"] == "failed")}
    failed = any(st["result"] == "failed" for st in record["steps"] if st["step"] != "previous_push")
    rows["run"] = {"ok": int(not failed), "no_new": 0, "failed": int(failed)}
    return rows


def write_daily(path, counts):
    """counts: {(date, source): {runs, ok, no_new, failed}} -> CSV, sorted."""
    lines = [",".join(DAILY_FIELDS)]
    for (d, s), c in sorted(counts.items()):
        lines.append(",".join([d, s] + [str(c[k]) for k in DAILY_FIELDS[2:]]))
    write_atomic(path, "\n".join(lines) + "\n")


def add(counts, date, rows):
    for src, c in rows.items():
        t = counts.setdefault((date, src), {"runs": 0, "ok": 0, "no_new": 0, "failed": 0})
        t["runs"] += 1
        for k in ("ok", "no_new", "failed"):
            t[k] += c[k]


def read_daily(path):
    counts = {}
    if path.exists():
        with path.open(newline="") as f:
            for r in csv.DictReader(f):
                counts[(r["date"], r["source"])] = {k: int(r[k]) for k in DAILY_FIELDS[2:]}
    return counts


def private_dir(args):
    if args.private_dir:
        return Path(args.private_dir)
    if args.local_config:
        with open(args.local_config, "rb") as f:
            return Path(tomllib.load(f)["private_status_dir"])
    return None


def private_runs(pdir, month):
    path = pdir / f"runs-{month}.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def last_push(pdir, collector, job):
    path = pdir / f"latest-{collector}-{job}.json"
    if path.exists():
        return json.loads(path.read_text()).get("push")
    return None


# ---- commands -----------------------------------------------------------------------

def parse_steps(items):
    steps = []
    for item in items or []:
        name, _, rest = item.partition("=")
        result, _, cls = rest.partition(":")
        steps.append((name, result, cls or None))
    return steps


def load_results(files):
    results, problems = {}, []
    for f in files or []:
        try:
            results.update(json.loads(Path(f).read_text())["sources"])
        except (OSError, ValueError, KeyError) as e:
            problems.append(f"results file {f}: {type(e).__name__}: {e}")
    return results, problems


def cmd_write(args):
    run_time = args.run_time or now()
    pdir = private_dir(args)
    steps = parse_steps(args.step)
    if pdir is not None and args.out:
        prev = last_push(pdir, args.collector, args.job)
        if prev:
            steps.append(("previous_push", prev["result"], "git_push" if prev["result"] == "failed" else None))
    results, problems = load_results(args.results)
    if problems and not results:   # the collector died before writing its results
        steps.append(("collect", "failed", "other"))
    record, more = build_public(args.collector, args.job, run_time, results, steps)
    problems += more
    if pdir is not None:
        detail = {"collector": args.collector, "job": args.job, "run_time": run_time,
                  "logged": datetime.now(AEST).isoformat(timespec="seconds"),
                  "results": results, "steps": [list(s) for s in steps], "public": record,
                  "allowlist_problems": problems,
                  "notes": dict(n.partition("=")[::2] for n in args.note or [])}
        pdir.mkdir(parents=True, exist_ok=True)
        with (pdir / f"runs-{run_time[:7]}.jsonl").open("a") as f:
            f.write(json.dumps(detail) + "\n")
        latest = pdir / f"latest-{args.collector}-{args.job}.json"
        detail["push"] = last_push(pdir, args.collector, args.job)   # the most recent push attempt
        write_atomic(latest, json.dumps(detail, indent=1) + "\n")
    if not args.out:
        return
    out = Path(args.out)
    pub = out / f"{args.collector}-{args.job}.json"
    failed = any(x["result"] == "failed" for x in record["sources"] + record["steps"])
    try:
        previous = json.loads(pub.read_text()) if pub.exists() else None
    except ValueError:
        previous = None
    # Failures always go out at once, and so does a run that touched a source the
    # previous run didn't (a fill delivery), or it would never be published.
    if args.heartbeat and previous and not failed and same_sources(record, previous):
        try:
            last = datetime.strptime(previous["run_time"], "%Y-%m-%d %H:%M")
            cur = datetime.strptime(record["run_time"], "%Y-%m-%d %H:%M")
            if cur - last < timedelta(minutes=args.heartbeat):
                return
        except (ValueError, KeyError, TypeError):
            pass
    published = carry_forward(record, previous) if previous else record
    write_atomic(pub, json.dumps(published, indent=1) + "\n")
    month = record["run_time"][:7]
    daily = out / "daily" / f"{args.collector}-{args.job}-{month}.csv"
    if pdir is not None:      # rebuilt from the private record: every run counts
        counts = {}
        for r in private_runs(pdir, month):
            if "public" in r and r["collector"] == args.collector and r["job"] == args.job:
                add(counts, r["public"]["run_time"][:10], daily_rows(r["public"]))
    else:                     # no private record (GitHub Actions): add this run
        counts = read_daily(daily)
        add(counts, record["run_time"][:10], daily_rows(record))
    write_daily(daily, counts)
    print(f"status: {pub.name} {record['run_time']}"
          + "".join(f" | {s['source']} {s['result']}" for s in record["sources"]))


def cmd_push(args):
    pdir = private_dir(args)
    latest = pdir / f"latest-{args.collector}-{args.job}.json"
    detail = json.loads(latest.read_text()) if latest.exists() else {}
    detail["push"] = {"result": args.result, "logged": datetime.now(AEST).isoformat(timespec="seconds")}
    write_atomic(latest, json.dumps(detail, indent=1) + "\n")
    with (pdir / f"runs-{now()[:7]}.jsonl").open("a") as f:
        f.write(json.dumps({"push": detail["push"], "collector": args.collector, "job": args.job}) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("write", "push"):
        p = sub.add_parser(name)
        p.add_argument("--collector", required=True)
        p.add_argument("--job", required=True)
        p.add_argument("--private-dir")
        p.add_argument("--local-config")
    w = sub.choices["write"]
    w.add_argument("--out")
    w.add_argument("--results", action="append")
    w.add_argument("--step", action="append")
    w.add_argument("--note", action="append")
    w.add_argument("--run-time")
    w.add_argument("--heartbeat", type=int)
    sub.choices["push"].add_argument("--result", required=True, choices=sorted(STEP_RESULTS))
    args = ap.parse_args()
    try:
        cmd_write(args) if args.cmd == "write" else cmd_push(args)
    except Invalid as e:
        sys.exit(f"status: not written ({e})")


if __name__ == "__main__":
    main()
