#!/usr/bin/env python3
"""Load and check data/sources.toml, the list of collected data sources.

The collection status pages (roadmap item 17) are built from this file. Running it
checks the file and prints one line per source:

  python sources.py
  python sources.py --file other.toml

Uses only the standard library (tomllib, Python 3.11+), like the collectors.
"""
import argparse
import re
import sys
import tomllib
from datetime import timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCES_FILE = HERE / "data" / "sources.toml"

STATUSES = {"active", "planned"}
KINDS = {"gauge", "report", "camera", "observation"}
EXPECTED_RULES = {"median_count", "median_interval", "count_only"}
DURATION_KEYS = ("cadence", "retention_at_source", "warn_after", "alert_after",
                 "unit_silent_after", "wanted_interval", "notify_after")
# Keys an active source must have; unit_silent_after only where units have readings.
ACTIVE_REQUIRED = ("name", "kind", "status", "stored_at", "collectors", "cadence",
                   "expected", "retention_at_source", "recoverable", "warn_after",
                   "alert_after")
UNITS = {"min": "minutes", "h": "hours", "d": "days"}
FOREVER = "forever"


def duration(text):
    """'15min', '36h', '7d' -> timedelta; 'forever' -> None."""
    if text == FOREVER:
        return None
    m = re.fullmatch(r"(\d+)(min|h|d)", text)
    if not m:
        raise ValueError(f"bad duration {text!r} (want e.g. 15min, 36h, 7d or forever)")
    return timedelta(**{UNITS[m[2]]: int(m[1])})


def check(data):
    """List of problems in the parsed file (empty if none)."""
    errs = []
    if data.get("version") != 1:
        errs.append("version must be 1")
    collectors = data.get("collectors", {})
    try:
        if duration(data.get("defaults", {}).get("gap_flag_after", "")) is None:
            raise ValueError("can't be forever")
    except ValueError as e:
        errs.append(f"defaults: gap_flag_after: {e}")
    ids = set()
    for i, s in enumerate(data.get("source", [])):
        sid = s.get("id") or f"source #{i + 1}"
        where = f"{sid}:"
        if sid in ids:
            errs.append(f"{where} duplicate id")
        ids.add(sid)
        if s.get("status") not in STATUSES:
            errs.append(f"{where} status must be one of {sorted(STATUSES)}")
        if s.get("kind") not in KINDS:
            errs.append(f"{where} kind must be one of {sorted(KINDS)}")
        if s.get("status") != "active":
            continue
        errs += [f"{where} missing {k}" for k in ACTIVE_REQUIRED if k not in s]
        for c in s.get("collectors", []):
            if c not in collectors:
                errs.append(f"{where} unknown collector {c!r}")
        exp = s.get("expected")
        if not (isinstance(exp, int) and exp > 0) and exp not in EXPECTED_RULES:
            errs.append(f"{where} expected must be a positive number or one of {sorted(EXPECTED_RULES)}")
        if s.get("kind") == "gauge" and "unit_silent_after" not in s and exp != "count_only":
            errs.append(f"{where} missing unit_silent_after")
        # Coverage is judged against wanted_interval: every source with readings to judge.
        if exp != "count_only" and "wanted_interval" not in s:
            errs.append(f"{where} missing wanted_interval")
        by_unit = s.get("wanted_by_unit", {})
        if not isinstance(by_unit, dict):
            errs.append(f"{where} wanted_by_unit must be a table of unit = duration")
            by_unit = {}
        for u, v in by_unit.items():
            try:
                if not duration(v):
                    raise ValueError("must be more than 0")
            except (ValueError, TypeError) as e:
                errs.append(f"{where} wanted_by_unit {u}: {e}")
        d = {}
        for k in DURATION_KEYS:
            if k in s:
                try:
                    d[k] = duration(s[k])
                except ValueError as e:
                    errs.append(f"{where} {k}: {e}")
        if d.get("warn_after") and d.get("alert_after") and d["warn_after"] >= d["alert_after"]:
            errs.append(f"{where} warn_after must be shorter than alert_after")
        if "notify_after" in d and (not d["notify_after"] or (d.get("warn_after") and d["notify_after"] < d["warn_after"])):
            errs.append(f"{where} notify_after must be at least warn_after")
        if "wanted_interval" in d and not d["wanted_interval"]:
            errs.append(f"{where} wanted_interval must be more than 0")
        # A recoverable source should alert while its readings can still be fetched.
        ret = d.get("retention_at_source")
        if s.get("recoverable") and ret and d.get("alert_after") and d["alert_after"] >= ret:
            errs.append(f"{where} alert_after must be shorter than retention_at_source")
    return errs


def load(path=SOURCES_FILE):
    """The parsed file, after checking it. Raises ValueError listing any problems."""
    with open(path, "rb") as f:
        data = tomllib.load(f)
    errs = check(data)
    if errs:
        raise ValueError(f"{path}:\n  " + "\n  ".join(errs))
    return data


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--file", default=SOURCES_FILE, help="sources file (default: data/sources.toml)")
    args = ap.parse_args()
    try:
        data = load(args.file)
    except ValueError as e:
        sys.exit(str(e))
    for s in data["source"]:
        if s["status"] == "active":
            print(f"{s['id']:<18} {s['stored_at']:<24} {', '.join(s['collectors']):<29} "
                  f"every {s['cadence']:<6} keeps {s['retention_at_source']:<7} "
                  f"warn {s['warn_after']:<4} alert {s['alert_after']}")
        else:
            print(f"{s['id']:<18} (planned)")
    print(f"OK: {len(data['source'])} sources")


if __name__ == "__main__":
    main()
