#!/usr/bin/env python3
"""Build the collection status page (status.html on the website; roadmap item 17e).

One row per data source in data/sources.toml: whether its collection is keeping up,
when it last ran, the newest reading, how much the source still holds (the buffer), and
a coverage strip for the last 7 days (readings at the interval we want, and each day's
longest gap); each row opens to its detail (item 17g): where the
data is stored and since when, how many units are reporting, a table of the units
(gauges, sites), the runs per day over the last 7 days and the source's rules. Planned
sources show as placeholder rows.

Two halves:
  - Built here, from the data branches: per-unit daily counts over the last
    expected_window_days, daily coverage against each unit's wanted interval, the
    unit's usual rate (the rules in data/sources.toml, shown, not judged), each
    unit's newest reading, and which units have gone silent. These are as of the build.
  - Worked out by the page when it opens: the age of each source's last successful
    collector run and its status (ok, warn, alert), from the status/ files on the data
    branches, fetched live from GitHub. The build's copy of those files is the fallback.

Every status file is checked against status.py's allowlist before it is used; one that
fails is left out (its sources show "no status yet") and the build prints a GitHub
warning, without stopping the rest of the site.

Usage:
  python build_status.py                                  # write output/status.html
  python build_status.py --stamp --out site/status.html   # as the website is built
  python build_status.py --gauge-ref origin/gauge-data --reports-ref origin/reports
"""
import argparse
import bisect
import csv
import io
import json
import re
import statistics
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import sources as source_defs
import status as status_files
from collect_gauges import BCC_GAUGES, CDS_SITES, MSQ_BAR_GAUGE

HERE = Path(__file__).parent
AEST = timezone(timedelta(hours=10))
RAW = "https://raw.githubusercontent.com/RowanP4069/Brisbane-River-tides/"
STRIP_DAYS = 7                     # days shown in the coverage strip (today included)
# Status files each data branch can hold, by collector and job (status.py writes them).
STATUS_FILES = {"gauge-data": ["local_timer-collect-bom.json", "github_actions-collect-gauges.json",
                               "github_actions-collect-bom.json"],
                "reports": ["github_actions-collect-reports.json"]}


def git(*args):
    return subprocess.run(["git", *args], cwd=HERE, check=True, capture_output=True,
                          text=True).stdout


def branch_files(ref, folder):
    """Names of the files in ref:folder ([] if the folder isn't there)."""
    try:
        return [n for n in git("ls-tree", "--name-only", f"{ref}:{folder}").split()]
    except subprocess.CalledProcessError:
        return []


def read_csvs(ref, folder, months):
    """Rows of folder/YYYY-MM.csv on ref for the given months."""
    rows = []
    names = set(branch_files(ref, folder))
    for m in months:
        if f"{m}.csv" in names:
            rows += list(csv.DictReader(io.StringIO(git("show", f"{ref}:{folder}/{m}.csv"))))
    return rows


def parse_time(t):
    return datetime.strptime(t[:16], "%Y-%m-%d %H:%M")


# ---- units and readings per source --------------------------------------------------

def bom_stations(ref):
    try:
        text = git("show", f"{ref}:bom/stations.csv")
    except subprocess.CalledProcessError:
        return {}
    out = {}
    for r in csv.DictReader(io.StringIO(text)):
        river = (r.get("river") or "brisbane").capitalize()
        out[r["gauge"]] = f"{river} River at {r['name']}"
    return out


def readings(sid, refs, months):
    """{unit: [times]} and {unit: name} for one source, from its data branch."""
    g, rp = refs["gauge-data"], refs["reports"]
    if sid == "bcc":
        names = dict(BCC_GAUGES)
        rows = read_csvs(g, "bcc", months)
    elif sid == "msq_bar":
        names = {MSQ_BAR_GAUGE: "Brisbane Bar (Whyte Island)"}
        rows = read_csvs(g, "msq_bar", months)
    elif sid == "cds":
        names = dict(CDS_SITES)
        rows = read_csvs(g, "cds", months)
    elif sid == "bom":
        names = bom_stations(g)
        rows = read_csvs(g, "bom", months)
    elif sid == "bom_filled":
        names = {"540063": "Brisbane River at Colleges Crossing (web table)"}
        try:
            rows = list(csv.DictReader(io.StringIO(git("show", f"{g}:bom-filled/540063.csv"))))
        except subprocess.CalledProcessError:
            rows = []
    elif sid == "reports":
        names = {"reports": "Flow reports (by time sent)"}
        rows = [{"time_aest": r["submitted_aest"], "gauge": "reports"}
                for r in read_csvs(rp, "reports", months)]
    else:
        return {}, {}
    times = {u: [] for u in names}
    for r in rows:
        u = r.get("gauge")
        if u in times:
            times[u].append(parse_time(r["time_aest"]))
    return {u: sorted(set(ts)) for u, ts in times.items()}, names


# ---- expected rate and coverage -----------------------------------------------------

def expected_per_day(rule, times, window_start, today_start, unit, event_units, upto=None):
    """Expected readings per day for a unit, or None (count only / not enough data).

    Only whole days that have been collected count: when the source's newest reading
    (upto) is before today, the day it falls on is only partly collected and is left out.
    """
    if unit in event_units or rule == "count_only":
        return None
    if isinstance(rule, int):
        return float(rule)
    end = today_start
    if upto is not None and upto < today_start:
        end = datetime(upto.year, upto.month, upto.day)
    past = [t for t in times if window_start <= t < end]
    if rule == "median_count":
        days = {}
        for t in past:
            days[t.date()] = days.get(t.date(), 0) + 1
        first = min(days) if days else None
        if first is None:
            return None
        counts = [days.get(first + timedelta(d), 0)
                  for d in range((end.date() - first).days)]
        return float(statistics.median(counts)) if counts else None
    if rule == "median_interval":
        gaps = [(b - a).total_seconds() / 60 for a, b in zip(past, past[1:]) if b > a]
        return 1440.0 / statistics.median(gaps) if gaps else None
    return None


def day_coverage(times, start, end, step):
    """(covered share of start..end, longest gap in minutes) for sorted reading times.

    A gap between readings longer than 1.5 x step loses everything after the first step;
    shorter gaps lose nothing (readings jitter around the interval). end (the day's end,
    or the source's newest reading) counts as a reading when there's none after it; with
    no reading before the day, its start doesn't, so a unit with no readings scores 0.
    The longest gap is the whole gap, even where it runs past midnight.
    """
    tol = 1.5 * step
    i, j = bisect.bisect_left(times, start), bisect.bisect_left(times, end)
    head = times[i - 1] if i > 0 else None          # None: no reading before the day
    pts = [head or start] + times[i:j] + ([times[j]] if j < len(times) else [end])
    lost, longest = timedelta(0), timedelta(0)
    for k, (a, b) in enumerate(zip(pts, pts[1:])):
        if b <= start or a >= end:
            continue
        longest = max(longest, b - a)
        if b - a > tol:
            credit = timedelta(0) if k == 0 and head is None else step   # the day's start isn't a reading
            lo, hi = max(a + credit, start), min(b, end)
            if hi > lo:
                lost += hi - lo
    span = (end - start).total_seconds()
    return 1 - lost.total_seconds() / span, longest.total_seconds() / 60


def unit_entry(unit, name, times, src, defaults, now, source_newest):
    window = defaults["expected_window_days"]
    today = datetime(now.year, now.month, now.day)
    window_start = today - timedelta(days=window)
    event_units = set(src.get("event_units", []))
    recent = [t for t in times if t >= window_start]
    data_days = len({t.date() for t in recent if t < today})
    # Collected up to the source's newest reading, not up to now: a daily collector has
    # only reached its last run. Each day is judged only up to then, and a day that starts
    # after it is "not collected yet" (pending), not lost. Only for judged units: where
    # readings are counted, not judged (reports, event gauges), the newest reading is the
    # last event, not the collection's cut-off, and a quiet day is a real zero.
    upto = min(now, source_newest) if source_newest else now
    exp = expected_per_day(src["expected"], times, window_start, today, unit, event_units, upto)
    learning = data_days < defaults["learning_days"] and src["expected"] != "count_only" \
        and unit not in event_units
    # Coverage: against the interval we want from this unit, not its usual rate.
    wanted = None
    if src["expected"] != "count_only" and unit not in event_units:
        w = src.get("wanted_by_unit", {}).get(unit, src.get("wanted_interval"))
        wanted = source_defs.duration(w) if w else None
    flag_after = source_defs.duration(defaults["gap_flag_after"])
    strip = []
    for d in range(STRIP_DAYS - 1, -1, -1):
        day = today - timedelta(days=d)
        n = sum(1 for t in recent if day <= t < day + timedelta(days=1))
        end = min(day + timedelta(days=1), upto)
        pending = bool(wanted) and end <= day
        cell = {"date": day.strftime("%Y-%m-%d"), "n": n, "coverage": None}
        if pending:
            cell["pending"] = True
        elif wanted:
            cov, gap = day_coverage(times, day, end, wanted)
            cell["coverage"] = round(cov, 3)
            cell["gap_min"] = round(gap)
            if gap > max(flag_after, 1.5 * wanted).total_seconds() / 60:
                cell["gap_flag"] = True
        strip.append(cell)
    newest = max(times) if times else None
    silent_after = src.get("unit_silent_after")
    if not recent:
        state = "not reporting"            # nothing in the window: manual or offline gauge
    elif learning:
        state = "learning"
    elif silent_after and source_newest and newest and \
            source_newest - newest > source_defs.duration(silent_after):
        state = "silent"
    else:
        state = "ok"
    return {"unit": unit, "name": name, "newest": newest.strftime("%Y-%m-%d %H:%M") if newest else None,
            "expected_per_day": round(exp, 1) if exp and not learning else None,
            "wanted": src.get("wanted_by_unit", {}).get(unit, src.get("wanted_interval")) if wanted else None,
            "state": state, "strip": strip}


# ---- collected since, and runs per day ------------------------------------------------

MONTH_FILE = re.compile(r"^\d{4}-\d{2}\.csv$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def first_time(text):
    """The earliest reading time in a data CSV (time_aest or submitted_aest), or None."""
    times = []
    for r in csv.DictReader(io.StringIO(text)):
        t = r.get("time_aest") or r.get("submitted_aest") or ""
        if re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}", t):
            times.append(t[:16])
    return min(times) if times else None


def collected_since(stored_at, refs):
    """The first reading saved for a source ("YYYY-MM-DD HH:MM"), from its oldest file."""
    branch, _, folder = stored_at.partition(":")
    ref, folder = refs.get(branch), folder.rstrip("/")
    if not ref or not folder:
        return None
    names = branch_files(ref, folder)
    months = sorted(n for n in names if MONTH_FILE.match(n))
    others = sorted(n for n in names if n.endswith(".csv") and n != "stations.csv" and n not in months)
    firsts = [first_time(git("show", f"{ref}:{folder}/{n}")) for n in (months[:1] or others)]
    firsts = [t for t in firsts if t]
    return min(firsts) if firsts else None


def parse_daily(name, text, collectors, active, dates):
    """Rows of one public daily counts file (status/daily/<collector>-<job>-YYYY-MM.csv) for
    the given dates, checked field by field: anything unexpected is left out."""
    m = re.match(r"^(" + "|".join(map(re.escape, collectors)) + r")-([a-z0-9-]+)-\d{4}-\d{2}\.csv$", name)
    if not m or m.group(2) not in status_files.JOBS:
        return []
    out = []
    for r in csv.DictReader(io.StringIO(text)):
        try:
            if not DATE.match(r["date"]) or r["date"] not in dates or r["source"] not in active:
                continue
            n = {k: int(r[k]) for k in ("runs", "ok", "no_new", "failed")}
        except (KeyError, TypeError, ValueError):
            continue
        if min(n.values()) < 0:
            continue
        out.append({"date": r["date"], "source": r["source"], "collector": m.group(1), **n})
    return out


def run_history(refs, collectors, active, now):
    """{source: [{date, collector, runs, ok, no_new, failed}]}, newest day first, for the
    last STRIP_DAYS days, from the daily counts files on the data branches."""
    days = [(now - timedelta(days=d)).strftime("%Y-%m-%d") for d in range(STRIP_DAYS)]
    months = {d[:7] for d in days}
    rows = []
    for ref in refs.values():
        for name in branch_files(ref, "status/daily"):
            if name.endswith(".csv") and name[-11:-4] in months:
                rows += parse_daily(name, git("show", f"{ref}:status/daily/{name}"),
                                    collectors, active, set(days))
    out = {}
    for r in sorted(rows, key=lambda r: (r["date"], r["collector"]), reverse=True):
        out.setdefault(r.pop("source"), []).append(r)
    return out


# ---- status files ---------------------------------------------------------------------

def status_snapshot(refs):
    """{branch: {file name: record}} for every status file that passes the allowlist."""
    out, bad = {}, []
    for branch, ref in refs.items():
        out[branch] = {}
        for name in branch_files(ref, "status"):
            if not name.endswith(".json"):
                continue
            try:
                rec = json.loads(git("show", f"{ref}:status/{name}"))
                status_files.check_public(rec)
                if name != f"{rec['collector']}-{rec['job']}.json":
                    raise status_files.Invalid("file name")
            except (ValueError, KeyError, TypeError, status_files.Invalid) as e:
                bad.append(f"{branch}:status/{name} ({type(e).__name__}: {e})")
                continue
            out[branch][name] = rec
    for b in bad:
        print(f"::warning title=Status file left out::{b} failed the allowlist check")
    return out, bad


def build_payload(refs, now, built=None):
    data = source_defs.load()
    defaults = data["defaults"]
    window = defaults["expected_window_days"]
    months = sorted({(now - timedelta(days=d)).strftime("%Y-%m") for d in range(window + 1)})
    snapshot, bad = status_snapshot(refs)
    active = {s["id"] for s in data["source"] if s["status"] == "active"}
    history = run_history(refs, list(data["collectors"]), active, now)
    out_sources = []
    for src in data["source"]:
        entry = {"id": src["id"], "name": src["name"], "kind": src["kind"], "status": src["status"]}
        if src["status"] != "active":
            out_sources.append(entry)
            continue
        for k in ("stored_at", "collectors", "cadence", "retention_at_source", "recoverable",
                  "warn_after", "alert_after", "unit_silent_after", "expected", "value_units",
                  "event_units", "wanted_interval", "wanted_by_unit"):
            if k in src:
                entry[k] = src[k]
        times, names = readings(src["id"], refs, months)
        all_times = [t for ts in times.values() for t in ts]
        newest = max(all_times) if all_times else None
        units = [unit_entry(u, names.get(u, u), times.get(u, []), src, defaults, now, newest)
                 for u in sorted(names, key=lambda u: names[u])]
        entry["units"] = units
        entry["newest_reading"] = newest.strftime("%Y-%m-%d %H:%M") if newest else None
        entry["since"] = collected_since(src.get("stored_at", ""), refs)
        entry["history"] = history.get(src["id"], [])
        out_sources.append(entry)
    meta = {"timezone": "AEST (UTC+10)", "now": now.strftime("%Y-%m-%d %H:%M"),
            "window_days": window, "strip_days": STRIP_DAYS,
            "gap_flag_after": defaults["gap_flag_after"],
            "collectors": {k: v["name"] for k, v in data["collectors"].items()},
            "status_urls": {b: RAW + b + "/status/" for b in refs},
            # The files the page fetches live (raw.githubusercontent can't list a folder).
            "status_files": {b: sorted(set(STATUS_FILES[b]) | set(snapshot.get(b, {}))) for b in refs},
            "status_left_out": len(bad)}
    if built is not None:
        meta["built"] = built.strftime("%Y-%m-%dT%H:%M")
    return {"meta": meta, "sources": out_sources, "status": snapshot}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=str(HERE / "output" / "status.html"))
    ap.add_argument("--template", default=str(HERE / "web" / "status_template.html"))
    ap.add_argument("--gauge-ref", default="origin/gauge-data")
    ap.add_argument("--reports-ref", default="origin/reports")
    ap.add_argument("--now", help="pretend it is this AEST time, YYYY-MM-DD HH:MM (tests)")
    ap.add_argument("--stamp", action="store_true", help="show on the page when it was built (AEST)")
    args = ap.parse_args()
    now = parse_time(args.now) if args.now else datetime.now(AEST).replace(tzinfo=None, second=0, microsecond=0)
    payload = build_payload({"gauge-data": args.gauge_ref, "reports": args.reports_ref}, now,
                            now if args.stamp else None)
    html = Path(args.template).read_text(encoding="utf-8")
    marker = "/*__DATA__*/null"
    if html.count(marker) != 1:
        raise SystemExit(f"Template must contain {marker} exactly once: {args.template}")
    text = json.dumps(payload, separators=(",", ":")).replace("</", "<\\/")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(html.replace(marker, text), encoding="utf-8")
    print("Wrote", args.out, f"({len(text) // 1024} KB of data;",
          f"{payload['meta']['status_left_out']} status files left out)")


if __name__ == "__main__":
    main()
