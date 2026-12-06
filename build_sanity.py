#!/usr/bin/env python3
"""Build the Sanity Check page (sanity.html on the website; roadmap item 39b).

Checks MSQ's figures (the Predictions page) and the guesses (the Guesswork page) against
the physical rules in docs/rules.md, with the numbers in data/rules.toml (sanity.py does
the checking). A scorecard of rules by models opens on the reference cycle and can be
switched to any spring-neap cycle (neap to neap) of the Bar predictions held; below it,
for the reference cycle, one section per rule with a picture and the breaks found, each
labelled known (rules.md already names it) or new. A break is a reason to look, not a
verdict: nothing here stops the build.

R8 (gauges) uses the readings on the gauge-data branch and the Comparisons page's CSVs,
so compare_gauges.py runs first.

Usage:
  python compare_gauges.py && python build_sanity.py                  # output/sanity.html
  python build_sanity.py --stamp --out site/sanity.html
"""
import argparse
import base64
import html
import json
import struct
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

import compare_gauges as cg
import river_tides as rt
import sanity as S

HERE = Path(__file__).parent
AEST = timezone(timedelta(hours=10))
E = html.escape
COL = {"msq": "#2a78d6", "guesses": "#eb6834"}
UNITS = {"R1": "cm/km", "R2": "cm/km", "R3": "min", "R4": "min", "R5": "cm", "R7": "cm/km"}
FLOOR_MARGIN_M = 0.05      # as compare_gauges.py: readings this near a gauge's floor are left out


# ---- R8 --------------------------------------------------------------------------------

class Gauges:
    """Readings, floors and low-flow days for R8, read once."""
    def __init__(self, ref, csv_dir, st, guesses, bar):
        self.meta, pred, guess = cg.gauge_list(st, guesses)
        self.models = {"msq": pred, "guesses": guess}
        self.bar = bar
        r = pd.concat([cg.read_branch(ref, "bcc"), cg.bom_readings(ref)]).dropna(subset=["value_m"])
        self.readings = r.drop_duplicates(["gauge", "time"])
        b = cg.read_branch(ref, "msq_bar").dropna(subset=["value_m"]).drop_duplicates("time")
        b = b[b.time.dt.minute % 5 == 0].set_index("time").value_m
        self.bar_meas = b
        self.surge = S.bar_surge(b, bar.bar)
        self.low = cg.low_flow_days(ref)
        csv = Path(csv_dir)
        fl = pd.read_csv(csv / "summary_guess.csv", dtype={"gauge": str})
        self.floor = {g: (None if pd.isna(f) else float(f)) for g, f in zip(fl.gauge, fl.floor_m)}
        self.events = {"msq": pd.read_csv(csv / "events.csv", dtype={"gauge": str}),
                       "guesses": pd.read_csv(csv / "events_guess.csv", dtype={"gauge": str})}
        self.first, self.last = self.readings.time.min(), self.readings.time.max()

    def low_mask(self, times):
        return pd.DatetimeIndex(times).strftime("%Y-%m-%d").isin(self.low)

    def check(self, cfg, a, b):
        """R8 for [a, b): (rows, breaks). rows: one per gauge with both models' figures."""
        R = cfg["rules"]["R8"]
        if b <= self.first or a >= self.last:
            return None, {"msq": [], "guesses": []}
        rows, brk = [], {"msq": [], "guesses": []}
        ids = [g for g in self.meta.sensor_id if g != cg.BAR_GAUGE]
        ev = {}
        for m, e in self.events.items():
            e = e[pd.to_datetime(e.pred_time).dt.strftime("%Y-%m-%d").isin(self.low)]
            ev[m] = S.r8_timing(e, a, b, ids, R["min_tides"])
        for i, g in self.meta.iterrows():
            gid = g.sensor_id
            if gid == cg.BAR_GAUGE:
                continue
            row = {"gauge": gid, "short": g.short, "km": float(g.chainage_km)}
            r = self.readings[(self.readings.gauge == gid) & (self.readings.time >= a) & (self.readings.time < b)]
            f = self.floor.get(gid)
            if f is not None:
                r = r[r.value_m > f + FLOOR_MARGIN_M]
            r = r[self.low_mask(r.time)]
            for m, model in self.models.items():
                pts = model.loc[[i], rt.MODEL_COLS].astype(float)
                if pts.lag_min.isna().any():
                    row[m] = None
                    continue
                t = ev[m].get(gid, {"hw": (None, 0), "lw": (None, 0)})
                lev, n = (None, 0)
                if g.datum == "AHD" and len(r):
                    h = rt.heights(self.bar.bar, pd.DatetimeIndex(r.time), pts, self.bar.msl,
                                   ranges=self.bar.ranges, turns=self.bar.turns)[:, 0] + float(g.lat_ahd_m)
                    lev, n = S.r8_level(r.time, r.value_m.to_numpy(float), h, float(pts.lag_min.iloc[0]),
                                        self.surge, R["min_tides"])
                row[m] = {"hw": t["hw"], "lw": t["lw"], "level": (lev, n)}
                bad = []
                for k, nm in (("hw", "high water"), ("lw", "low water")):
                    v = t[k][0]
                    if v is not None and abs(v) > R["time_limit"]:
                        bad.append((abs(v) / R["time_limit"], f"{v:+.1f} min at {nm}", v))
                if lev is not None and abs(lev) > R["level_limit"]:
                    bad.append((abs(lev) / R["level_limit"], f"level {lev:+.1f} cm", lev))
                if bad:
                    w = max(bad)
                    d = S._brk("R8", m, g.chainage_km, g.chainage_km, w[2], None,
                               g.short + ": " + "; ".join(x[1] for x in bad))
                    d["gauge"] = gid
                    brk[m].append(d)
            rows.append(row)
        return rows, brk


# ---- checking ----------------------------------------------------------------------------

def run_cycle(cfg, models, bar, a, b, stations_km, guesses_km, gauges=None):
    """Every rule, both models, period [a, b). {rule: {model: [breaks]}}, R8 rows, surfaces."""
    T = S.frames(a, b, cfg["scope"]["step_min"])
    out = {r: {m: [] for m in models} for r in S.RULE_IDS}
    surf = {}
    for m, p in models.items():
        h = bar.surface(p, T)
        surf[m] = h
        for rule, bl in S.check_model(cfg, m, p, h, T, bar.turns).items():
            out[rule][m] = bl
    rows = None
    if gauges is not None:
        rows, r8 = gauges.check(cfg, pd.Timestamp(a), pd.Timestamp(b))
        for m in models:
            out["R8"][m] = r8[m]
    for rule in out:
        for m in out[rule]:
            for brk in out[rule][m]:
                brk["label"], brk["note"] = S.label(brk, cfg, stations_km, guesses_km)
    return out, rows, T, surf


def scorecard(cfg, res, rows):
    """{rule: {model: cell}}, with the rules that aren't judged marked."""
    R = cfg["rules"]
    card = {}
    for rule in S.RULE_IDS:
        card[rule] = {}
        for m in S.MODELS:
            bl = res[rule][m]
            if R[rule].get("checked") is False:
                c = {"status": "na"}
            elif rule == "R8" and rows is None:
                c = {"status": "nodata"}
            else:
                c = S.cell(bl)
                if R[rule].get("judged") is False and bl:
                    c["status"] = "trial"
                    c.pop("new", None)
                wl = [x for x in bl if rule != "R3" or "steps back" in x["what"]]
                if wl and rule in UNITS:
                    w = max(wl, key=lambda x: abs(x["worst"] or 0))["worst"]
                    if w is not None:
                        c["worst"] = f"{abs(w):.1f} {UNITS[rule]}"
            card[rule][m] = c
    return card


# ---- pictures ----------------------------------------------------------------------------

def png(rgb):
    """A minimal PNG of an [h, w, 3] uint8 array (stdlib only)."""
    h, w, _ = rgb.shape
    raw = b"".join(b"\x00" + rgb[y].tobytes() for y in range(h))
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def diverging(v, lim):
    """Blue (pushing in) through white to red (draining out); NaN grey."""
    blue, white, red = np.array([33, 102, 172]), np.array([247, 247, 247]), np.array([178, 24, 43])
    x = np.clip(np.nan_to_num(v, nan=0.0) / lim, -1, 1)[..., None]
    c = np.where(x < 0, white + (blue - white) * -x, white + (red - white) * x)
    c = np.where(np.isnan(v)[..., None], 225, c)
    return c.round().astype(np.uint8)


class Axes:
    """km along x, upstream to the left (as on the Predictions page)."""
    def __init__(self, W, H, x0, x1, y0, y1, log=False, L=52, R=12, T=14, B=34):
        self.W, self.H, self.x0, self.x1, self.y0, self.y1, self.log = W, H, x0, x1, y0, y1, log
        self.L, self.R, self.T, self.B = L, R, T, B

    def X(self, km):
        return self.L + (self.x1 - km) / (self.x1 - self.x0) * (self.W - self.L - self.R)

    def Y(self, v):
        if self.log:
            v, lo, hi = np.log10(np.maximum(v, self.y0)), np.log10(self.y0), np.log10(self.y1)
        else:
            lo, hi = self.y0, self.y1
        return self.T + (hi - v) / (hi - lo) * (self.H - self.T - self.B)

    def frame(self, yticks, ylabel, fmt="{:g}"):
        o = [f'<svg viewBox="0 0 {self.W} {self.H}" class="pic" role="img">']
        for v in yticks:
            y = self.Y(v)
            o.append(f'<line class="grid" x1="{self.L}" x2="{self.W - self.R}" y1="{y:.1f}" y2="{y:.1f}"/>'
                     f'<text class="tick" x="{self.L - 4}" y="{y + 4:.1f}" text-anchor="end">{fmt.format(v)}</text>')
        for km in range(0, int(self.x1) + 1, 10):
            if km >= self.x0:
                x = self.X(km)
                o.append(f'<text class="tick" x="{x:.1f}" y="{self.H - self.B + 14}" text-anchor="middle">{km}</text>')
        o.append(f'<text class="tick" x="{(self.L + self.W - self.R) / 2:.0f}" y="{self.H - 4}" text-anchor="middle">'
                 f'km from the Bar (upstream to the left)</text>'
                 f'<text class="tick" x="10" y="{(self.T + self.H - self.B) / 2:.0f}" text-anchor="middle" '
                 f'transform="rotate(-90 10 {(self.T + self.H - self.B) / 2:.0f})">{E(ylabel)}</text>')
        return o

    def line(self, km, v, colour, dash="", width=1.8, opacity=1):
        pts = " ".join(f"{self.X(k):.1f},{self.Y(y):.1f}" for k, y in zip(km, v) if np.isfinite(y))
        d = f' stroke-dasharray="{dash}"' if dash else ""
        return (f'<polyline fill="none" stroke="{colour}" stroke-width="{width}"{d} opacity="{opacity}" '
                f'points="{pts}"/>')

    def bands(self, breaks, colour):
        """Shaded km ranges of breaks, under the curves."""
        o = []
        for b in breaks:
            x1, x2 = self.X(b["km_to"] + 0.25), self.X(b["km_from"] - 0.25)
            o.append(f'<rect x="{x1:.1f}" y="{self.T}" width="{max(x2 - x1, 2):.1f}" height="{self.H - self.T - self.B}" '
                     f'fill="{colour}" opacity="{0.22 if b["label"] == "new" else 0.10}"/>')
        return o


def legend(items):
    return ('<p class="legend">' + " ".join(
        f'<span><i style="border-color:{c};{"border-top-style:dashed;" if d else ""}"></i>{E(t)}</span>'
        for c, d, t in items) + "</p>")


def pic_r1(models, surf, res):
    km = {m: p.chainage_km.to_numpy(float) for m, p in models.items()}
    ax = Axes(680, 230, 0, 84, 0.05, 50, log=True)
    o = ax.frame([0.1, 1, 10], "cm per km", "{:g}")
    for m in models:
        o += ax.bands(res["R1"][m], COL[m])
    o.append(f'<line class="zero" stroke-dasharray="4 3" x1="{ax.L}" x2="{ax.W - ax.R}" y1="{ax.Y(1):.1f}" y2="{ax.Y(1):.1f}"/>')
    for m, h in surf.items():
        k = np.abs(np.diff(S.slopes(h, km[m]), axis=1)).max(axis=0)
        o.append(ax.line(km[m][1:-1], k, COL[m], width=1.4))
    o.append("</svg>")
    return "".join(o) + legend([(COL["msq"], 0, "MSQ"), (COL["guesses"], 0, "Guesses"),
                                ("#9aa3ab", 1, "limit, 1 cm per km")])


def pic_slope_maps(models, bar, day, scope_end):
    """Slope by km and time over one day, both models, as one SVG with two raster panels."""
    T = S.frames(day, pd.Timestamp(day) + pd.Timedelta(days=1), 10)
    out = ['<svg viewBox="0 0 680 300" class="pic" role="img">']
    for j, (m, p) in enumerate(models.items()):
        km = p.chainage_km.to_numpy(float)
        s = S.slopes(bar.surface(p, T), km)
        n_full = int(round(scope_end / 0.5))
        grid = np.full((len(T), n_full), np.nan)
        grid[:, :s.shape[1]] = s[:, :n_full]
        img = diverging(grid[:, ::-1], 6)                           # upstream to the left
        x0, w, y0, hgt = 52 + j * 318, 300, 22, 240
        b64 = base64.b64encode(png(img)).decode()
        out.append(f'<text class="lab" x="{x0}" y="14">{E(S.MODELS[m])}</text>'
                   f'<image x="{x0}" y="{y0}" width="{w}" height="{hgt}" preserveAspectRatio="none" '
                   f'style="image-rendering:pixelated" href="data:image/png;base64,{b64}"/>')
        for km_t in range(0, 81, 20):
            x = x0 + (scope_end - km_t) / scope_end * w
            out.append(f'<text class="tick" x="{x:.0f}" y="{y0 + hgt + 14}" text-anchor="middle">{km_t}</text>')
        if j == 0:
            for hr in range(0, 25, 6):
                y = y0 + hr / 24 * hgt
                out.append(f'<text class="tick" x="{x0 - 4}" y="{y + 4:.0f}" text-anchor="end">{hr:02d}:00</text>')
    out.append('<text class="tick" x="370" y="296" text-anchor="middle">km from the Bar (upstream to the left)</text></svg>')
    scale = ('<p class="legend"><span class="ramp"></span> −6 to +6 cm per km: blue, higher downstream '
             '(pushing in); red, higher upstream (draining out); grey, no model</p>')
    return "".join(out) + scale


def pic_r3(models, surf, res):
    """R3: per model, the steady slope (average) and the tide's swing around it (5 to 95% of
    the time), with the R3 breaks shaded. Where the swing hardly crosses zero, the slope
    seldom turns (blocked); where the steady slope steps, the turn jumps (steps back)."""
    out = []
    for m, p in models.items():
        km = p.chainage_km.to_numpy(float)
        mean, lo, hi = S.steady_slope(surf[m], km)
        ax = Axes(680, 190, 0, 84, -6, 6, T=18)
        o = ax.frame([-6, -3, 0, 3, 6], "cm per km")
        o.append(f'<text class="lab" x="{ax.L}" y="12">{E(S.MODELS[m])}</text>')
        o += ax.bands(res["R3"][m], "#e08a2c")
        # step outlines: each stretch is flat between its two points
        xs = np.repeat(km, 2)[1:-1]
        up, dn, mid = (np.clip(np.repeat(v, 2), -6, 6) for v in (hi, lo, mean))
        poly = " ".join(f"{ax.X(x):.1f},{ax.Y(y):.1f}" for x, y in zip(xs, up)) + " " + \
            " ".join(f"{ax.X(x):.1f},{ax.Y(y):.1f}" for x, y in zip(xs[::-1], dn[::-1]))
        o.append(f'<polygon points="{poly}" fill="#9cc3e6" opacity="0.55"/>')
        o.append(f'<line class="zero" x1="{ax.L}" x2="{ax.W - ax.R}" y1="{ax.Y(0):.1f}" y2="{ax.Y(0):.1f}"/>')
        o.append(ax.line(xs, mid, "#b2182b", width=1.8))
        o.append("</svg>")
        out.append("".join(o))
    return "".join(out) + ('<p class="legend"><span><i style="border-color:#9cc3e6;border-top-width:8px"></i>'
                           "the tide's swing of slope (5 to 95% of the time)</span>"
                           '<span><i style="border-color:#b2182b"></i>steady slope (the average)</span>'
                           "<span>shaded amber: R3 breaks (darker: new)</span></p>")


def pic_lags(models, res):
    ax = Axes(680, 240, 0, 84, 0, 200)
    o = ax.frame([0, 50, 100, 150, 200], "minutes after the Bar")
    for m in models:
        o += ax.bands(res["R4"][m], COL[m])
    for m, p in models.items():
        km = p.chainage_km.to_numpy(float)
        o.append(ax.line(km, p.lag_hw_min.to_numpy(float), COL[m]))
        o.append(ax.line(km, p.lag_lw_min.to_numpy(float), COL[m], dash="5 3"))
    o.append("</svg>")
    return "".join(o) + legend([(COL["msq"], 0, "MSQ high water"), (COL["msq"], 1, "MSQ low water"),
                                (COL["guesses"], 0, "Guesses high water"), (COL["guesses"], 1, "Guesses low water")])


def pic_mean(models, surf, res):
    v = {m: S.mean_level(h) for m, h in surf.items()}
    lo = min(x.min() for x in v.values())
    hi = max(x.max() for x in v.values())
    lo, hi = np.floor(lo * 20) / 20, np.ceil(hi * 20) / 20
    ax = Axes(680, 220, 0, 84, lo, hi)
    o = ax.frame(list(np.round(np.arange(lo, hi + 1e-9, 0.05), 2)), "m AHD", "{:.2f}")
    for m in models:
        o += ax.bands(res["R5"][m], COL[m])
    for m, p in models.items():
        o.append(ax.line(p.chainage_km.to_numpy(float), v[m], COL[m]))
    o.append("</svg>")
    return "".join(o) + legend([(COL["msq"], 0, "MSQ mean level"), (COL["guesses"], 0, "Guesses mean level")])


def pic_range(models, surf, res):
    v = {m: S.tide_range(h) for m, h in surf.items()}
    lo = np.floor(min(x.min() for x in v.values()) * 10) / 10
    hi = np.ceil(max(x.max() for x in v.values()) * 10) / 10
    ax = Axes(680, 220, 0, 84, lo, hi)
    o = ax.frame(list(np.round(np.arange(lo, hi + 1e-9, 0.1), 1)), "m, average range", "{:.1f}")
    for m in models:
        o += ax.bands(res["R7"][m], COL[m])
    for m, p in models.items():
        o.append(ax.line(p.chainage_km.to_numpy(float), v[m], COL[m]))
    o.append("</svg>")
    return "".join(o) + legend([(COL["msq"], 0, "MSQ"), (COL["guesses"], 0, "Guesses")])


SNAP_COLOURS = ["#440154", "#443983", "#31688e", "#21918c", "#35b779", "#90d743", "#d8c51f"]


def pic_snapshots(models, bar, day, gauges, bar_lat_ahd):
    """The surface every 2 hours through a day: guesses solid, MSQ dashed, readings as dots."""
    T = pd.DatetimeIndex([pd.Timestamp(day) + pd.Timedelta(hours=hr) for hr in range(8, 21, 2)])
    hs = {m: bar.surface(p, T) for m, p in models.items()}
    lo = np.floor(min(h.min() for h in hs.values()) * 2) / 2
    hi = np.ceil(max(h.max() for h in hs.values()) * 2) / 2
    ax = Axes(680, 300, 0, 84, lo, hi)
    o = ax.frame(list(np.arange(lo, hi + 1e-9, 0.5)), "m AHD", "{:.1f}")
    for i in range(len(T)):
        for m, dash in (("msq", "4 3"), ("guesses", "")):
            o.append(ax.line(models[m].chainage_km.to_numpy(float), hs[m][i], SNAP_COLOURS[i], dash=dash, width=1.5))
    dots = []
    if gauges is not None:
        r = gauges.readings
        for _, g in gauges.meta.iterrows():
            if g.datum != "AHD" and g.sensor_id != cg.BAR_GAUGE:
                continue
            if g.sensor_id == cg.BAR_GAUGE:
                ser, off, f = gauges.bar_meas, -bar_lat_ahd, None
            else:
                rr = r[r.gauge == g.sensor_id]
                ser, off, f = rr.set_index("time").value_m.sort_index(), 0.0, gauges.floor.get(g.sensor_id)
            for i, t in enumerate(T):
                w = ser[(ser.index >= t - pd.Timedelta(minutes=10)) & (ser.index <= t + pd.Timedelta(minutes=10))]
                if len(w) and (f is None or w.mean() > f + FLOOR_MARGIN_M):
                    dots.append(f'<circle cx="{ax.X(g.chainage_km):.1f}" cy="{ax.Y(w.mean() + off):.1f}" r="4.5" '
                                f'fill="{SNAP_COLOURS[i]}" stroke="#1d2329" stroke-width="1"/>')
    o += dots
    o.append("</svg>")
    leg = " ".join(f'<span><i style="border-color:{c}"></i>{t:%H:%M}</span>' for c, t in zip(SNAP_COLOURS, T))
    return "".join(o) + f'<p class="legend">{leg} · solid: guesses, dashed: MSQ, dots: gauge readings</p>'


# ---- page ----------------------------------------------------------------------------------

PILL = {"ok": ("ok", "p-ok"), "known": ("known", "p-known"), "new": ("new", "p-new"), "trial": ("trial", "p-grey"),
        "na": ("not checked", "p-grey"), "nodata": ("no readings", "p-grey")}


def breaks_table(cfg, rule, res):
    rows = []
    for m in S.MODELS:
        for b in res[rule][m]:
            where = f"km {b['km_from']:g}" + (f" to {b['km_to']:g}" if b["km_to"] != b["km_from"] else "")
            worst = "" if b["worst"] is None else f"{abs(b['worst']):.1f} {UNITS.get(rule, '')}".strip()
            if rule == "R3" and "blocked" in b["what"]:
                worst = f"{int(b['worst'])} tides"
            if rule == "R8":
                worst = ""
            when = f" ({datetime.strptime(b['when'], '%Y-%m-%d %H:%M'):%-d %b %H:%M})" if b["when"] else ""
            lab = "trial" if cfg["rules"][rule].get("judged") is False else b["label"]
            t, c = PILL[lab]
            rows.append(f"<tr><td>{E(S.MODELS[m])}</td><td>{where}</td><td class=n>{E(worst)}{when}</td>"
                        f"<td>{E(b['what'])}</td><td><span class='pill {c}'>{t}</span> {E(b['note'])}</td></tr>")
    if not rows:
        return '<p class="none">No breaks in the reference cycle.</p>'
    return (f'<details{" open" if len(rows) <= 6 else ""}><summary>Breaks in the reference cycle ({len(rows)})'
            '</summary><div class="tw"><table>'
            '<tr><th>Model</th><th>Where</th><th>Worst</th><th>What</th><th>Label</th></tr>'
            + "".join(rows) + "</table></div></details>")


def r8_table(rows):
    if not rows:
        return '<p class="none">No readings in the reference cycle.</p>'
    def f(v, unit):
        x, n = v
        return "–" if x is None else f"{x:+.1f}"
    out = ['<div class="tw"><table><tr><th>Gauge</th><th class=n>km</th>'
           '<th class=n>MSQ HW min</th><th class=n>MSQ LW min</th><th class=n>MSQ level cm</th>'
           '<th class=n>Guesses HW min</th><th class=n>Guesses LW min</th><th class=n>Guesses level cm</th></tr>']
    for r in rows:
        cells = []
        for m in ("msq", "guesses"):
            d = r.get(m)
            if d is None:
                cells += ['<td class=n>–</td>'] * 3
                continue
            for k in ("hw", "lw", "level"):
                x, n = d[k]
                cells.append(f'<td class=n title="{n} tides">{"–" if x is None else f"{x:+.1f}"} <small>({n})</small></td>')
        out.append(f"<tr><td>{E(r['short'])}</td><td class=n>{r['km']:g}</td>{''.join(cells)}</tr>")
    out.append("</table></div>")
    return "".join(out)


def rule_section(cfg, rule, body):
    R = cfg["rules"][rule]
    return f'<section class="rule" id="{rule}"><h2>{rule} · {E(R["title"])}</h2>{body}</section>'


def build(args):
    cfg = S.load_rules(args.rules)
    st = rt.load_stations(rt.DATA / "stations.csv")
    g = rt.load_guesses(rt.DATA / "guesses.csv")
    models = S.build_models(cfg, st, g)
    bar = S.Bar(st=st)
    skm = st.chainage_km.tolist()
    gkm = g.km.dropna().astype(float).tolist()
    gauges = None if args.no_gauges else Gauges(args.ref, args.csv_dir, st, g, bar)
    ref = cfg["reference"]

    res, rows, T, surf = run_cycle(cfg, models, bar, ref["start"], ref["end"], skm, gkm, gauges)
    cycles = [{"label": ref["label"], "card": scorecard(cfg, res, rows)}]
    for a, b in S.cycles(bar):
        r, rw, _, _ = run_cycle(cfg, models, bar, a, b, skm, gkm, gauges)
        cycles.append({"label": f"{a:%-d %b %Y} to {(b - pd.Timedelta(days=1)):%-d %b %Y}",
                       "card": scorecard(cfg, r, rw)})
        print(f"{a:%Y-%m-%d}: " + " ".join(f"{k}:{v['msq']['status'][0]}{v['guesses']['status'][0]}"
                                          for k, v in cycles[-1]["card"].items()))

    end = cfg["scope"]["end_km"]
    day = ref["picture_day"]
    R = cfg["rules"]
    bar_lat = float(st.loc[st.chainage_km == 0, "lat_below_ahd_m"].iloc[0])
    sec = []
    sec.append(rule_section(cfg, "R1", '<p>At any moment, the slope of the water should change only gradually along '
               'the river. The picture shows, for each place, the largest change of slope between the 0.5 km stretches '
               'either side at any moment of the cycle.</p>'
               f'<figure>{pic_r1(models, surf, res)}</figure>' + breaks_table(cfg, "R1", res)))
    sec.append(rule_section(cfg, "R2", '<p>The slope of the water should stay small. The pictures show the slope '
               f'through one day ({datetime.strptime(day, "%Y-%m-%d"):%-d %b %Y}, low flow), place by place: the '
               'diagonal bands are the tide travelling up the river; a stripe that stays put is a fault in the model '
               'at that place (R3 too).</p>'
               f'<figure>{pic_slope_maps(models, bar, day, end)}</figure>' + breaks_table(cfg, "R2", res)))
    sec.append(rule_section(cfg, "R3", '<p>At near-slack water, around the top and bottom of each tide, the slope '
               'flips between flood and ebb; that flip travels up the river with the tide, and nothing stays fixed '
               'in place. Looked for twice for every high and low water at the Bar: the slope must turn at every place '
               '(otherwise <b>blocked</b>), and later going upstream (otherwise it <b>steps back</b>).</p>'
               '<p>The pictures show one cause. The <b>steady slope</b> (red, the slope averaged over the tides) is a '
               'staircase that changes at each MSQ station and each guess, because mean levels and LATs are joined by '
               'straight lines. Where the tide\'s swing (blue) hardly reaches past zero, the slope seldom turns; where '
               'the staircase steps, the turn jumps.</p>'
               f'<p class="trial">{E(R["R3"]["why"])}</p>'
               f'<figure>{pic_r3(models, surf, res)}</figure>' + breaks_table(cfg, "R3", res)))
    sec.append(rule_section(cfg, "R4", '<p>High water and low water should both arrive later the further up the '
               'river. The model\'s own delays after the Bar; a shaded band is where one falls going upstream.</p>'
               f'<figure>{pic_lags(models, res)}</figure>' + breaks_table(cfg, "R4", res)))
    sec.append(rule_section(cfg, "R5", '<p>Averaged over the cycle, the water should be level or rise going up the '
               'river. In practice a fall is more likely a datum or a guess of LAT between survey marks than real water.</p>'
               f'<figure>{pic_mean(models, surf, res)}</figure>' + breaks_table(cfg, "R5", res)))
    sec.append(rule_section(cfg, "R6", f'<p class="trial">Not checked. {E(R["R6"]["why"])}</p>'))
    sec.append(rule_section(cfg, "R7", '<p>The size of the tide should change smoothly along the river. The average '
               'range over the cycle (corners in the delays show up as kinks under R1).</p>'
               f'<figure>{pic_range(models, surf, res)}</figure>' + breaks_table(cfg, "R7", res)))
    sec.append(rule_section(cfg, "R8", '<p>Gauges and the models should agree within about '
               f'{R["R8"]["level_limit"]:g} cm in level and {R["R8"]["time_limit"]:g} minutes in timing, on low-flow days, '
               'the Bar\'s surge taken off the level. Measured minus model; tides counted in brackets. A disagreement '
               'is a prompt to look: the gauge, its zero or the model could be wrong. More on the '
               '<a href="compare.html">Comparisons</a> page.</p>'
               f'<figure>{pic_snapshots(models, bar, day, gauges, bar_lat)}<figcaption>The water surface every 2 hours, '
               f'{datetime.strptime(day, "%Y-%m-%d"):%-d %b %Y}.</figcaption></figure>'
               + r8_table(rows) + breaks_table(cfg, "R8", res)))

    tpl = Path(args.template).read_text(encoding="utf-8")
    payload = {"cycles": cycles, "rules": {k: R[k]["title"] for k in S.RULE_IDS}, "models": S.MODELS,
               "pills": {k: list(v) for k, v in PILL.items()}}
    built = f"Built {datetime.now(AEST):%-d %b %Y %H:%M} AEST." if args.stamp else ""
    return (tpl.replace("/*__DATA__*/null", json.dumps(payload, separators=(",", ":")))
            .replace("<!--__SECTIONS__-->", "".join(sec))
            .replace("<!--__BUILT__-->", built))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--rules", default=str(S.RULES_PATH))
    ap.add_argument("--ref", default="origin/gauge-data", help="git ref holding the readings (R8)")
    ap.add_argument("--csv-dir", default=str(HERE / "output" / "compare"),
                    help="where compare_gauges.py wrote its CSVs (its --csv-dir)")
    ap.add_argument("--no-gauges", action="store_true", help="leave R8 out (no readings needed)")
    ap.add_argument("--template", default=str(HERE / "web" / "sanity_template.html"))
    ap.add_argument("--out", default=str(HERE / "output" / "sanity.html"))
    ap.add_argument("--stamp", action="store_true", help="add the build time to the page")
    args = ap.parse_args()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build(args), encoding="utf-8")
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
