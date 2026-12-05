#!/usr/bin/env python3
"""Build the Interpretation page (interpretation.html on the website; roadmap item 28).

What the differences between the measured water levels, the published predictions and
our guesses tell us, as dated findings in plain language, each with a picture.

The findings are written by hand in data/findings.toml: a headline, a few sentences of
fact, a status (conclusion, hypothesis or open question), the rule that would show it
wrong, and the figures it rests on. This script never changes their words. It works
each figure out again from the Comparisons page's CSV files (compare_gauges.py, run
first) and shows it as when the finding was written and as of this build. A figure
that no longer meets its finding's rule marks the finding 'Figures have changed –
review'; one that needs more tides than it has so far shows 'Waiting for data'. The
pictures are drawn here, as SVG, from the same figures.

Usage:
  python compare_gauges.py && python build_interpretation.py        # output/interpretation.html
  python build_interpretation.py --stamp --out site/interpretation.html
  python build_interpretation.py --print-figures                    # figures now, for 'then ='
"""
import argparse
import csv
import html
import math
import statistics
import tomllib
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).parent
AEST = timezone(timedelta(hours=10))
BAR = "046046A"
PAIRS = {"mp": ("summary.csv", "events.csv"),          # measured vs predicted
         "mg": ("summary_guess.csv", "events_guess.csv"),  # measured vs guesses
         "free": ("summary_free.csv", "events_free.csv")}  # timed from the readings alone (F8)
KINDS = {"conclusion": "Conclusion", "hypothesis": "Hypothesis", "open": "Open question"}
SERIES = ["#2a78d6", "#eb6834"]   # first and second series in a picture
STATS = {   # stat: (unit, how it is shown)
    "hw_dt": ("min", "High water, minutes after the time compared with (− = earlier)"),
    "lw_dt": ("min", "Low water, minutes after the time compared with (− = earlier)"),
    "hw_sd": ("min", "High water, spread from tide to tide (SD), minutes"),
    "range_pct": ("%", "Tide size, % bigger than compared with"),
    "range_cm": ("cm", "Tide size, cm bigger than compared with (average tide)"),
    "lag_gap": ("min", "Measured low-water delay minus high-water delay, minutes"),
    "new_hw_dt": ("min", "High water on new tides, minutes after the guess"),
    "rms_cm": ("cm", "Typical height difference (RMS), cm"),
    # Item 26, pair "mg": high water on new tides against the guess on the Guesswork page's
    # own height zero (not the fitted one), less the Bar's measured-minus-predicted level.
    "new_hw_level_cm": ("cm", "High water on new tides, cm above the guess (on its own datum, Bar's surge taken off)"),
    "new_hw_level_trend": ("cm", "The same, change per metre of the Bar's tide range, cm"),
    # pair "slope" only (item 26, F14): Colleges Crossing minus Moggill in m AHD, low-flow days.
    "flood_slope_cm": ("cm", "Upper half of the flood: Colleges Crossing minus Moggill, measured, cm"),
    "flood_slope_err_cm": ("cm", "Upper half of the flood: that difference, measured minus guessed, cm"),
    "ebb_slope_err_cm": ("cm", "Ebb: Colleges Crossing minus Moggill, measured minus guessed, cm"),
    # pair "free" only: from the readings alone, against the Bar's measured times (F8).
    "free_gap": ("min", "Low-water delay minus high-water delay, timed from the readings alone, minutes"),
    "free_hw_vs_pub": ("min", "High-water delay after the Bar's measured high water minus MSQ's, timed from the readings alone, minutes"),
}
SLOPE_STATS = {"flood_slope_cm": ("rising", False), "flood_slope_err_cm": ("rising", True),
               "ebb_slope_err_cm": ("falling", True)}
FLOOD_FROM_M = 1.0     # m AHD at Moggill: the upper half of the flood there
SLOPE_MIN_SLOTS = 3    # 5-minute slots a tide needs to count
OPS = {">=": lambda v, x: v >= x, "<=": lambda v, x: v <= x, ">": lambda v, x: v > x,
       "<": lambda v, x: v < x, "abs<=": lambda v, x: abs(v) <= x, "abs>=": lambda v, x: abs(v) >= x}


# ---- data -----------------------------------------------------------------------------

def num(s):
    return float(s) if s not in (None, "") else None


class Data:
    """The Comparisons page's CSVs: summary rows by gauge, and event rows, per pair."""

    def __init__(self, csv_dir):
        d = Path(csv_dir)
        self.summary, self.events = {}, {}
        for pair, (s, e) in PAIRS.items():
            # The "free" files came with F8 (2026-11-30); older CSV folders lack them.
            rows = lambda name: (list(csv.DictReader((d / name).read_text(encoding="utf-8").splitlines()))
                                 if (d / name).exists() or pair != "free" else [])
            self.summary[pair] = {r["gauge"]: r for r in rows(s)}
            self.events[pair] = rows(e)
        # Item 26 (F14): slope.csv came with 2026-12-05; older CSV folders lack it.
        p = d / "slope.csv"
        self.slope = list(csv.DictReader(p.read_text(encoding="utf-8").splitlines())) if p.exists() else []

    def slope_stat(self, phase, err, since):
        """Item 26: (cm, tides) Colleges Crossing minus Moggill in m AHD (slope.csv), on low-flow
        days, in the upper half of the flood (phase rising, Moggill at FLOOD_FROM_M m AHD or
        more) or anywhere on the ebb (falling): each tide's (run's) mean over its slots, at
        least SLOPE_MIN_SLOTS, then the mean over tides that start on or after since.
        err: measured minus guessed instead of measured."""
        runs = {}
        for r in self.slope:
            if r["phase"] != phase or r["low_flow"] != "1":
                continue
            if phase == "rising" and float(r["low_m"]) < FLOOD_FROM_M:
                continue
            v = float(r["meas_d_m"]) - (float(r["guess_d_m"]) if err else 0.0)
            runs.setdefault(r["run"], []).append((r["time"], v))
        vals = [statistics.fmean(v for _, v in rs) * 100 for rs in runs.values()
                if len(rs) >= SLOPE_MIN_SLOTS and (not since or rs[0][0][:10] >= since)]
        return (statistics.fmean(vals), len(vals)) if vals else (None, 0)

    def short(self, gauge):
        for pair in ("mg", "mp"):
            if gauge in self.summary[pair]:
                return self.summary[pair][gauge]["short"]
        return gauge

    def km(self, gauge):
        for pair in ("mg", "mp"):
            if gauge in self.summary[pair]:
                return float(self.summary[pair][gauge]["chainage_km"])
        return None

    def stat(self, pair, gauge, stat, since=None):
        """(value, number of tides) of one stat at one gauge; (None, 0) if not there."""
        if stat in SLOPE_STATS:                # pair "slope": slope.csv, no summary rows
            phase, err = SLOPE_STATS[stat]
            return self.slope_stat(phase, err, since)
        row = self.summary[pair].get(gauge)
        if stat == "free_gap":
            evs = [e for e in self.events[pair] if e["gauge"] == gauge
                   and (not since or e["meas_time"][:10] >= since)]
            h = [float(e["delay_min"]) for e in evs if e["kind"] == "HW"]
            lw = [float(e["delay_min"]) for e in evs if e["kind"] == "LW"]
            return (statistics.fmean(lw) - statistics.fmean(h) if h and lw else None), min(len(h), len(lw))
        if stat in ("new_hw_level_cm", "new_hw_level_trend"):
            return self.hw_level(pair, gauge, since, trend=stat == "new_hw_level_trend")
        if stat == "free_hw_vs_pub":
            return (None, 0) if row is None else (num(row["hw_vs_pub_min"]), int(row["n_hw"] or 0))
        if stat in ("range_cm", "new_hw_dt"):
            evs = [e for e in self.events[pair] if e["gauge"] == gauge]
            if stat == "range_cm":
                v = [(float(e["meas_range"]) - float(e["pred_range"])) * 100
                     for e in evs if e["pred_range"] and e["meas_range"]]
            else:
                v = [float(e["dt_min"]) for e in evs
                     if e["kind"] == "HW" and since and e["meas_time"][:10] >= since]
            return (statistics.fmean(v), len(v)) if v else (None, 0)
        if row is None:
            return None, 0
        if stat == "hw_dt":
            return num(row["hw_dt_min"]), int(row["n_hw"] or 0)
        if stat == "lw_dt":
            return num(row["lw_dt_min"]), int(row["n_lw"] or 0)
        if stat == "hw_sd":
            return num(row["hw_dt_sd"]), int(row["n_hw"] or 0)
        if stat == "range_pct":
            r = num(row["range_ratio"])
            return (None if r is None else (r - 1) * 100), int(row["n_range"] or 0)
        if stat == "lag_gap":
            hw, lw = num(row["meas_hw_lag_min"]), num(row["meas_lw_lag_min"])
            n = min(int(row["n_hw"] or 0), int(row["n_lw"] or 0))
            return (None if hw is None or lw is None else lw - hw), n
        if stat == "rms_cm":
            r = num(row["rms_m"])
            return (None if r is None else r * 100), int(row["readings"] or 0)
        raise ValueError(f"unknown stat {stat!r}")

    def hw_level(self, pair, gauge, since, trend=False):
        """Item 26: (cm, tides) of high water on tides from since on, against the guess on
        the Guesswork page's height zero there (summary guess_lat_below_ahd_m), not the
        offset fitted over all the readings; less the Bar's measured-minus-predicted
        level at the Bar high water the model reads for that tide (nearest to the
        predicted time minus the model's high-water lag, within 60 min), since the page
        starts from MSQ's prediction for the Bar. trend: the slope against the Bar's
        predicted tide range at that high water instead (cm per m)."""
        row = self.summary[pair].get(gauge)
        if row is None or not since or not row.get("guess_lat_below_ahd_m") or not row.get("lat_below_ahd_m"):
            return None, 0
        shift = float(row["guess_lat_below_ahd_m"]) - float(row["lat_below_ahd_m"])
        lag = timedelta(minutes=float(row["meas_hw_lag_min"]) - float(row["hw_dt_min"]))
        when = lambda s: datetime.strptime(s, "%Y-%m-%d %H:%M")
        bar = [(when(e["pred_time"]), float(e["dh_m"]), num(e["pred_range"]))
               for e in self.events[pair] if e["gauge"] == BAR and e["kind"] == "HW"]
        xs, ys = [], []
        for e in self.events[pair]:
            if e["gauge"] != gauge or e["kind"] != "HW" or e["meas_time"][:10] < since:
                continue
            t = when(e["pred_time"]) - lag
            near = min(bar, key=lambda b: abs(b[0] - t), default=None)
            if near is None or abs(near[0] - t) > timedelta(minutes=60):
                continue
            xs.append(near[2]); ys.append((float(e["dh_m"]) + shift - near[1]) * 100)
        if not trend:
            return (statistics.fmean(ys), len(ys)) if ys else (None, 0)
        pts = [(x, y) for x, y in zip(xs, ys) if x is not None]
        if len(pts) < 3:
            return None, len(pts)
        return statistics.linear_regression(*zip(*pts)).slope, len(pts)

    def figure(self, f):
        """A figure from findings.toml: (value, tides), against the Bar's own if asked."""
        v, n = self.stat(f["pair"], f["gauge"], f["stat"], f.get("since"))
        if v is not None and f.get("relative_to_bar"):
            b, _ = self.stat(f["pair"], BAR, f["stat"], f.get("since"))
            if b is None:
                return None, n
            if f["stat"] == "range_pct":
                v = ((1 + v / 100) / (1 + b / 100) - 1) * 100
            else:
                v = v - b
        return v, n


# ---- findings -------------------------------------------------------------------------

REQUIRED = ("id", "kind", "written", "headline", "body", "figures", "picture")
# Retired findings stay on the page as written, no longer judged and with no picture,
# under a dated note: withdrawn (its test was flawed) or superseded (what it described
# changed, e.g. the Predictions page).
RETIRED = {"withdrawn": "Withdrawn", "superseded": "Superseded"}


def retired(f):
    """(state, 'Withdrawn 30 Nov 2026', note) for a retired finding, else None."""
    for k, word in RETIRED.items():
        if f.get(k):
            return k, f"{word} {datetime.strptime(f[k], '%Y-%m-%d'):%-d %b %Y}", f[f"{k}_note"]
    return None


def load_findings(path):
    doc = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    out = doc.get("finding", [])
    seen = set()
    for f in out:
        for k in REQUIRED:
            if k not in f:
                raise ValueError(f"finding {f.get('id', '?')}: missing {k!r}")
        if f["id"] in seen:
            raise ValueError(f"duplicate finding id {f['id']}")
        seen.add(f["id"])
        if f["kind"] not in KINDS:
            raise ValueError(f"finding {f['id']}: kind must be one of {sorted(KINDS)}")
        if f["kind"] == "hypothesis" and not f.get("wrong_if"):
            raise ValueError(f"finding {f['id']}: a hypothesis needs wrong_if")
        datetime.strptime(f["written"], "%Y-%m-%d")
        for g in f["figures"]:
            for k in ("label", "pair", "gauge", "stat"):
                if k not in g:
                    raise ValueError(f"finding {f['id']}: figure missing {k!r}")
            if (g["pair"] not in PAIRS and g["pair"] != "slope") or g["stat"] not in STATS:
                raise ValueError(f"finding {f['id']}: bad pair or stat in {g['label']!r}")
            if "holds" in g:
                op, _, x = g["holds"].partition(" ")
                if op not in OPS:
                    raise ValueError(f"finding {f['id']}: bad rule {g['holds']!r}")
                float(x)
            if g["stat"] == "new_hw_dt" and "since" not in g:
                raise ValueError(f"finding {f['id']}: new_hw_dt needs since")
            if g["stat"].startswith("free_") != (g["pair"] == "free"):
                raise ValueError(f"finding {f['id']}: free_ stats go with pair free, and only they")
            if (g["stat"] in SLOPE_STATS) != (g["pair"] == "slope"):
                raise ValueError(f"finding {f['id']}: slope stats go with pair slope, and only they")
        if f["picture"].get("type") not in PICTURES:
            raise ValueError(f"finding {f['id']}: picture type must be one of {sorted(PICTURES)}")
        done = [k for k in RETIRED if k in f]
        if len(done) > 1:
            raise ValueError(f"finding {f['id']}: withdrawn or superseded, not both")
        for k in done:
            datetime.strptime(f[k], "%Y-%m-%d")
            if not f.get(f"{k}_note"):
                raise ValueError(f"finding {f['id']}: a {k} finding needs {k}_note")
    return doc.get("page", {}), out


def judge(fig, value, n):
    """'holds', 'waiting', 'review' or 'info' for one figure as of now."""
    if "holds" not in fig:
        return "info"
    need = fig.get("min_n", 1)
    if value is None or n < need:
        return "waiting"
    op, _, x = fig["holds"].partition(" ")
    return "holds" if OPS[op](value, float(x)) else "review"


def finding_state(states):
    if "review" in states:
        return "review"
    if "waiting" in states:
        return "waiting"
    return "holds"


# ---- formatting -----------------------------------------------------------------------

E = html.escape


def fmt(v, unit, signed=True):
    if v is None:
        return "—"
    s = f"{v:+.1f}" if signed else f"{v:.1f}"
    s = s.replace("-", "−")
    return f"{s} {unit}" if unit != "%" else f"{s}%"


def rule_text(fig):
    if "holds" not in fig:
        return "context"
    op, _, x = fig["holds"].partition(" ")
    words = {">=": "at least", "<=": "at most", ">": "more than", "<": "less than",
             "abs<=": "within ±", "abs>=": "at least ±"}[op]
    unit = STATS[fig["stat"]][0]
    sep = "" if words.endswith("±") else " "
    t = f"{words}{sep}{x.replace('-', '−')}{'' if unit == '%' else ' '}{unit}"
    if fig.get("min_n", 1) > 1:
        t += f" ({fig['min_n']}+ tides)"
    return t


# ---- pictures -------------------------------------------------------------------------

def svg_open(W, H, pic, narrow):
    """Each picture is drawn twice: wide, and narrow for phones (the page shows one)."""
    return (f'<svg viewBox="0 0 {W} {H}" class="pic {"narrow" if narrow else "wide"}" role="img" '
            f'aria-label="{E(pic.get("alt", ""))}">')


def nice_range(vals, lo0, hi0, step=5):
    """Axis ends: multiples of step taking in lo0, hi0 and every value."""
    lo = min([lo0] + vals)
    hi = max([hi0] + vals)
    return int(step * math.floor(lo / step)), int(step * math.ceil(hi / step))


def svg_timing(pic, data, narrow=False):
    """Dot chart: one row per gauge, minutes early (left) or late (right)."""
    series = pic["series"]
    rows = pic["gauges"]
    pts, allv = [], []
    for si, s in enumerate(series):
        for ri, g in enumerate(rows):
            stat = "free_hw_vs_pub" if s["pair"] == "free" else "hw_dt" if s["kind"] == "HW" else "lw_dt"
            v, n = data.figure({"pair": s["pair"], "gauge": g, "stat": stat,
                                "relative_to_bar": s.get("relative_to_bar", False)})
            sd = data.stat(s["pair"], g, "hw_sd")[0] if (pic.get("spread") and s["kind"] == "HW") else None
            if v is None or n == 0:
                continue
            pts.append((si, ri, v, sd, n))
            allv += [v - (sd or 0), v + (sd or 0)]
    lo, hi = nice_range(allv, -5, 5)
    W, left, right, top, rh = (400, 132, 390, 44, 32) if narrow else (680, 170, 650, 44, 32)
    H = top + rh * len(rows) + 46
    x = lambda m: left + (m - lo) * (right - left) / (hi - lo)
    o = [svg_open(W, H, pic, narrow)]
    lx = 10 if narrow else left
    for si, s in enumerate(series):
        c = SERIES[si]
        hollow = s.get("hollow", False)
        mark = (f'<circle cx="{lx + 6}" cy="20" r="5.5" fill="{"none" if hollow else c}" stroke="{c}" stroke-width="2"/>'
                if s["kind"] == "HW" else
                f'<rect x="{lx}" y="14" width="11" height="11" rx="1" fill="{"none" if hollow else c}" stroke="{c}" stroke-width="2"/>')
        o.append(mark + f'<text x="{lx + 18}" y="24" class="lab">{E(s["label"])}</text>')
        lx += 30 + (6.6 if narrow else 7.2) * len(s["label"])
    if pic.get("spread"):
        o.append(f'<line x1="{lx}" y1="20" x2="{lx + 22}" y2="20" class="whisk"/>'
                 f'<text x="{lx + 28}" y="24" class="lab">spread from tide to tide</text>')
    t = lo
    while t <= hi:
        cls = "zero" if t == 0 else "grid"
        o.append(f'<line x1="{x(t):.1f}" y1="{top - 6}" x2="{x(t):.1f}" y2="{top + rh * len(rows) - 6}" class="{cls}"/>')
        lab = "on time" if t == 0 else f"{t:+d}".replace("-", "−")
        o.append(f'<text x="{x(t):.1f}" y="{top + rh * len(rows) + 10}" class="tick" text-anchor="middle">{lab}</text>')
        t += 5
    yb = top + rh * len(rows) + 30
    o.append(f'<text x="{left}" y="{yb}" class="lab">← earlier' + ('' if narrow else f' than {E(pic.get("vs", "published"))}') + ' (minutes)</text>')
    o.append(f'<text x="{right}" y="{yb}" class="lab" text-anchor="end">later →</text>')
    for ri, g in enumerate(rows):
        y = top + rh * ri + 10
        km = data.km(g)
        o.append(f'<text x="{left - 12}" y="{y + 4}" class="lab" text-anchor="end">{E(data.short(g))}'
                 f'{"" if km is None or narrow else f" <tspan class=km>km {km:.0f}</tspan>"}</text>')
    off = {0: -5, 1: 5} if len(series) > 1 else {0: 0}
    for si, ri, v, sd, n in pts:
        s, c = series[si], SERIES[si]
        y = top + rh * ri + 10 + (off.get(si, 0) if len(series) > 1 and series[0]["kind"] == series[-1]["kind"] else 0)
        if sd:
            o.append(f'<line x1="{x(v - sd):.1f}" y1="{y}" x2="{x(v + sd):.1f}" y2="{y}" class="whisk" stroke="{c}"/>')
        fill = "none" if s.get("hollow") else c
        spread = f", spread {sd:.1f} min" if sd else ""
        tip = f'<title>{E(data.short(rows[ri]))}, {E(s["label"])}: {fmt(v, "min")}{spread} ({n} tides)</title>'
        if s["kind"] == "HW":
            o.append(f'<circle cx="{x(v):.1f}" cy="{y}" r="6" fill="{fill}" stroke="{c}" stroke-width="2">{tip}</circle>')
        else:
            o.append(f'<rect x="{x(v) - 6:.1f}" y="{y - 6}" width="12" height="12" rx="1" fill="{fill}" stroke="{c}" stroke-width="2">{tip}</rect>')
    o.append("</svg>")
    return "".join(o)


def svg_range(pic, data, narrow=False, stat="range_cm", words=("← smaller tide (cm)", "bigger", "tide than"),
              step=2):
    """Bars: how many cm bigger (right) or smaller (left) the measured tide is, per gauge.
    Also the level picture (svg_level): another stat, axis words and step; each series may
    have its own since (from that day on)."""
    series, rows = pic["series"], pic["gauges"]
    vals = {}
    for si, s in enumerate(series):
        for g in rows:
            vals[si, g] = data.stat(s["pair"], g, s.get("stat", stat), s.get("since"))
    allv = [v for v, n in vals.values() if v is not None]
    lo, hi = nice_range(allv, -step, step, step=step)
    W, left, right, top = (400, 132, 390, 44) if narrow else (680, 170, 650, 44)
    bh, gap = 11, 10
    rh = bh * len(series) + gap
    H = top + rh * len(rows) + 40
    x = lambda v: left + (v - lo) * (right - left) / (hi - lo)
    o = [svg_open(W, H, pic, narrow)]
    lx = 10 if narrow else left
    for si, s in enumerate(series):
        o.append(f'<rect x="{lx}" y="14" width="11" height="11" rx="2" fill="{SERIES[si]}"/>'
                 f'<text x="{lx + 18}" y="24" class="lab">{E(s["label"])}</text>')
        lx += 30 + (6.6 if narrow else 7.2) * len(s["label"])
    t = lo
    while t <= hi:
        o.append(f'<line x1="{x(t):.1f}" y1="{top - 6}" x2="{x(t):.1f}" y2="{top + rh * len(rows) - gap + 4}" class="{"zero" if t == 0 else "grid"}"/>')
        o.append(f'<text x="{x(t):.1f}" y="{top + rh * len(rows) + 8}" class="tick" text-anchor="middle">{f"{t:+d}".replace("-", "−") if t else "0"}</text>')
        t += step
    o.append(f'<text x="{left}" y="{top + rh * len(rows) + 28}" class="lab">{words[0]}</text>'
             f'<text x="{right}" y="{top + rh * len(rows) + 28}" class="lab" text-anchor="end">{words[1]}' + ('' if narrow else f' {words[2]} {E(pic.get("vs", "published"))}') + ' →</text>')
    for ri, g in enumerate(rows):
        y0 = top + rh * ri
        km = data.km(g)
        o.append(f'<text x="{left - 12}" y="{y0 + bh * len(series) / 2 + 4:.1f}" class="lab" text-anchor="end">{E(data.short(g))}'
                 f'{"" if km is None or narrow else f" <tspan class=km>km {km:.0f}</tspan>"}</text>')
        for si, s in enumerate(series):
            v, n = vals[si, g]
            if v is None:
                continue
            a, b = sorted((x(0), x(v)))
            o.append(f'<rect x="{a:.1f}" y="{y0 + si * bh}" width="{max(b - a, 1):.1f}" height="{bh - 2}" rx="2" fill="{SERIES[si]}">'
                     f'<title>{E(data.short(g))}, {E(s["label"])}: {fmt(v, "cm")} ({n} tides)</title></rect>')
    o.append("</svg>")
    return "".join(o)


def svg_gap(pic, data, narrow=False):
    """Dot chart (F8): per gauge, the measured low-water delay minus high-water delay
    (timed from the readings alone, with its 95% interval) beside MSQ's (hollow)."""
    rows = pic["gauges"]
    pts, allv = [], []
    for ri, g in enumerate(rows):
        r = data.summary["free"].get(g)
        if not r:
            continue
        v, e, pub = num(r["gap_min"]), num(r["gap_2se_min"]), num(r["pub_gap_min"])
        n = min(int(r["n_hw"] or 0), int(r["n_lw"] or 0))
        pts.append((ri, v, e, pub, n))
        allv += [x for x in (pub, None if v is None else v - (e or 0), None if v is None else v + (e or 0)) if x is not None]
    lo, hi = nice_range(allv, -5, 5)
    W, left, right, top, rh = (400, 132, 390, 44, 32) if narrow else (680, 170, 650, 44, 32)
    H = top + rh * len(rows) + 46
    x = lambda m: left + (m - lo) * (right - left) / (hi - lo)
    c = SERIES[0]
    o = [svg_open(W, H, pic, narrow)]
    lx = 10 if narrow else left
    o.append(f'<circle cx="{lx + 6}" cy="20" r="5.5" fill="{c}" stroke="{c}" stroke-width="2"/>'
             f'<text x="{lx + 18}" y="24" class="lab">Measured</text>')
    lx += 30 + 7.2 * 8
    o.append(f'<path d="M{lx + 6} 14 l6 6 l-6 6 l-6 -6 z" fill="none" stroke="{SERIES[1]}" stroke-width="2"/>'
             f'<text x="{lx + 18}" y="24" class="lab">MSQ\'s tables</text>')
    t = lo
    while t <= hi:
        o.append(f'<line x1="{x(t):.1f}" y1="{top - 6}" x2="{x(t):.1f}" y2="{top + rh * len(rows) - 6}" class="{"zero" if t == 0 else "grid"}"/>')
        o.append(f'<text x="{x(t):.1f}" y="{top + rh * len(rows) + 10}" class="tick" text-anchor="middle">'
                 f'{"same" if t == 0 else f"{t:+d}".replace("-", "−")}</text>')
        t += 5
    yb = top + rh * len(rows) + 30
    o.append(f'<text x="{left}" y="{yb}" class="lab">← low water quicker (minutes)</text>'
             f'<text x="{right}" y="{yb}" class="lab" text-anchor="end">low water slower →</text>')
    for ri, g in enumerate(rows):
        km = data.km(g)
        o.append(f'<text x="{left - 12}" y="{top + rh * ri + 14}" class="lab" text-anchor="end">{E(data.short(g))}'
                 f'{"" if km is None or narrow else f" <tspan class=km>km {km:.0f}</tspan>"}</text>')
    for ri, v, e, pub, n in pts:
        y = top + rh * ri + 10
        name = E(data.short(rows[ri]))
        if pub is not None:
            o.append(f'<path d="M{x(pub):.1f} {y - 7} l7 7 l-7 7 l-7 -7 z" fill="none" stroke="{SERIES[1]}" stroke-width="2">'
                     f'<title>{name}, MSQ\'s tables: {fmt(pub, "min")}</title></path>')
        if v is not None:
            if e:
                o.append(f'<line x1="{x(v - e):.1f}" y1="{y}" x2="{x(v + e):.1f}" y2="{y}" class="whisk" stroke="{c}"/>')
            o.append(f'<circle cx="{x(v):.1f}" cy="{y}" r="6" fill="{c}" stroke="{c}" stroke-width="2">'
                     f'<title>{name}, measured: {fmt(v, "min")}' + (f' ± {e:.1f}' if e else '') + f' ({n} tides)</title></circle>')
    o.append("</svg>")
    return "".join(o)


def svg_level(pic, data, narrow=False):
    """Bars (item 26): high water's height above (right) or below (left) the guess, cm, on
    the guess's own datum with the Bar's surge taken off (new_hw_level_cm), per gauge; or,
    where a series names its own stat (F14: the slope stats), that stat."""
    return svg_range(pic, data, narrow, stat="new_hw_level_cm",
                     words=("← lower (cm)", "higher", "than"), step=5)


PICTURES = {"timing": svg_timing, "range": svg_range, "gap": svg_gap, "level": svg_level}


# ---- page -----------------------------------------------------------------------------

BADGE = {"holds": ("Figures still hold", "b-ok"), "info": ("Figures only", "b-grey"), "waiting": ("Waiting for data", "b-grey"),
         "review": ("Figures have changed – review", "b-warn"), "withdrawn": ("Withdrawn", "b-grey"),
         "superseded": ("Superseded", "b-grey")}


def render_finding(f, data):
    rows, states = [], []
    for g in f["figures"]:
        v, n = data.figure(g)
        st = judge(g, v, n)
        if st != "info":
            states.append(st)
        unit = STATS[g["stat"]][0]
        then = g.get("then")
        need = g.get("min_n", 1)
        nt = f"{n}" + (f" of {need}" if st == "waiting" and need > 1 else "")
        cls = {"review": ' class="f"', "waiting": ' class="w"'}.get(st, "")
        rows.append(f"<tr><td>{E(g['label'])}</td><td class=n>{fmt(then, unit)}</td>"
                    f"<td class=n><span{cls}>{fmt(v, unit)}</span></td><td class=n>{nt}</td>"
                    f"<td class=r>{E(rule_text(g))}</td></tr>")
    state = finding_state(states) if states else "info"       # no rules: figures only
    ret = retired(f)
    if ret:                         # kept as written, no longer judged
        state = ret[0]
    label, bcls = BADGE[state]
    if ret:
        label = ret[1]
    if state == "waiting":
        w = [(g, data.figure(g)[1]) for g in f["figures"] if "holds" in g and judge(g, *data.figure(g)) == "waiting"]
        label += f" ({min(n for _, n in w)} of {max(g.get('min_n', 1) for g, _ in w)} tides)"
    pic = f["picture"]
    draw = PICTURES[pic["type"]]
    # A retired finding's words are frozen; a picture of today's figures beside them
    # would contradict them, so it is not drawn (the figures table stays in the detail).
    svg = "" if ret else draw(pic, data) + draw(pic, data, narrow=True)
    body = "".join(f"<p>{E(p)}</p>" for p in (f["body"] if isinstance(f["body"], list) else [f["body"]]))
    o = [f'<article class="finding k-{f["kind"]}{" withdrawn" if ret else ""}" id="{E(f["id"])}">',
         f'<div class="meta"><span class="kind">{f["id"]} · {KINDS[f["kind"]]}</span>'
         f'<span class="badge {bcls}">{E(label)}</span>'
         f'<span class="date">written {datetime.strptime(f["written"], "%Y-%m-%d"):%-d %b %Y}</span></div>',
         f'<h2>{E(f["headline"])}</h2>',
         (f'<p class="wd"><b>{ret[1]}.</b> {E(ret[2])}</p>' if ret else ""),
         body, (f'<figure>{svg}'
         + (f'<figcaption>{E(pic["caption"])}</figcaption>' if pic.get("caption") else "") + "</figure>" if svg else "")]
    if f.get("statement"):
        o.append(f'<p class="stmt"><b>{KINDS[f["kind"]]}:</b> {E(f["statement"])}</p>')
    if f.get("wrong_if"):
        o.append(f'<p class="stmt"><b>It would be wrong if</b> {E(f["wrong_if"])}</p>')
    if f.get("in_sample_until"):
        o.append(f'<p class="insample">Our guesses were fitted to the tides up to '
                 f'{datetime.strptime(f["in_sample_until"], "%Y-%m-%d"):%-d %b %Y}, so on those days they are not being tested.</p>')
    det = "".join(f"<p>{E(p)}</p>" for p in f.get("detail", []))
    o.append(f'<details><summary>The detail</summary>{det}<div class="tw"><table>'
             f'<tr><th>Figure</th><th>When written</th><th>Now</th><th>Tides</th><th>Holds while</th></tr>'
             f'{"".join(rows)}</table></div>'
             + "".join(f'<p class="links">{l}</p>' for l in f.get("links", [])) + "</details>")
    o.append("</article>")
    return "".join(o), state


def build(findings_path, csv_dir, template, stamp=False):
    page, findings = load_findings(findings_path)
    data = Data(csv_dir)
    parts, toc = [], []
    for f in findings:
        h, state = render_finding(f, data)
        parts.append(h)
        toc.append(f'<li><a href="#{E(f["id"])}">{f["id"]}</a> <span class="tk k-{f["kind"]}">{KINDS[f["kind"]]}</span> '
                   f'{E(f["headline"])}{" <b class=rv>(review)</b>" if state == "review" else f" <b class=wdn>({state})</b>" if state in RETIRED else ""}</li>')
    html_text = Path(template).read_text(encoding="utf-8")
    period = ""
    bar = data.summary["mp"].get(BAR)
    if bar:
        day = lambda t: f"{datetime.strptime(t[:10], '%Y-%m-%d'):%-d %b %Y}"
        period = f"Tides from {day(bar['first'])} to {day(bar['last'])}."
    built = (f"Built {datetime.now(AEST):%-d %b %Y %H:%M} AEST." if stamp else "")
    return (html_text.replace("<!--__TOC__-->", "".join(toc))
            .replace("<!--__FINDINGS__-->", "".join(parts))
            .replace("<!--__PERIOD__-->", E(period))
            .replace("<!--__BUILT__-->", built))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--findings", default=str(HERE / "data" / "findings.toml"))
    ap.add_argument("--csv-dir", default=str(HERE / "output" / "compare"),
                    help="where compare_gauges.py wrote its CSVs (its --csv-dir)")
    ap.add_argument("--template", default=str(HERE / "web" / "interpretation_template.html"))
    ap.add_argument("--out", default=str(HERE / "output" / "interpretation.html"))
    ap.add_argument("--stamp", action="store_true", help="add the build time to the page")
    ap.add_argument("--print-figures", action="store_true",
                    help="print every figure as of now (for the 'then' values) and stop")
    args = ap.parse_args()
    if args.print_figures:
        _, findings = load_findings(args.findings)
        data = Data(args.csv_dir)
        for f in findings:
            for g in f["figures"]:
                v, n = data.figure(g)
                print(f"{f['id']:4} {g['label'][:60]:60} {'' if v is None else round(v, 1)!s:>7} n={n} "
                      f"{judge(g, v, n)}")
        return
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build(args.findings, args.csv_dir, args.template, args.stamp), encoding="utf-8")
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
