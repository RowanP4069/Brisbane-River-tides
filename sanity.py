"""Checks of the models against the physical rules in docs/rules.md (roadmap item 39b).

Used by build_sanity.py (the Sanity Check page) and tests/test_sanity.py. Two models are
checked: MSQ's figures as on the Predictions page (Bar to Kholo Creek) and the Guesswork
page's guesses (Bar to the Colleges Crossing run), both built with the pages' own
functions in river_tides.py and put in m AHD as the Guesswork page's m AHD view does
(river_tides.lat_in_ahd). Heights come from the Bar's PREDICTIONS, so the checks test
the models, not the weather; only R8 uses readings.

Each check returns a list of breaks, one per run of neighbouring stretches that break
the rule: dict(rule, model, km_from, km_to, worst, when, what). label() then marks each
known (rules.md already names it, data/rules.toml 'known') or new. The numbers come
from data/rules.toml; docs/rules.md explains them.
"""
import tomllib
from pathlib import Path

import numpy as np
import pandas as pd

import river_tides as rt

RULES_PATH = rt.DATA / "rules.toml"
MODELS = {"msq": "MSQ (Predictions)", "guesses": "Guesses"}
RULE_IDS = ["R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8"]


def load_rules(path=RULES_PATH):
    return tomllib.loads(Path(path).read_text(encoding="utf-8"))


# ---- the models ------------------------------------------------------------------------

def build_models(cfg, st=None, guesses=None):
    """{'msq': pts, 'guesses': pts}: points every scope.spacing_km with MODEL_COLS and
    lat_ahd_m (their LAT in m AHD). MSQ stops at Kholo Creek, the guesses at scope.end_km."""
    st = rt.load_stations(rt.DATA / "stations.csv") if st is None else st
    g = rt.load_guesses(rt.DATA / "guesses.csv") if guesses is None else guesses
    kholo = float(st.chainage_km.max())
    sp, end = cfg["scope"]["spacing_km"], cfg["scope"]["end_km"]
    cl = rt.DATA / "centreline.csv"
    msq = rt.add_corrections(rt.sample_centreline(cl, sp, kholo), st)
    q = rt.add_corrections(rt.sample_centreline(cl, sp, end), st)
    q = rt.apply_guess_lag_ratio(q, g, kholo)
    q, _ = rt.apply_guess_ratios(q, g, st)
    q, _ = rt.apply_guess_carry(q, g, st, kholo)
    q = rt.apply_guess_msl(q, g, st, kholo)
    q, _ = rt.apply_guess_lags(q, g, st)
    for p in (msq, q):
        p["lat_ahd_m"] = rt.lat_in_ahd(p, st, g, kholo)
    return {"msq": msq, "guesses": q}


class Bar:
    """The Bar's predictions with their turning points and ranges worked out once."""
    def __init__(self, bar=None, st=None):
        self.bar = rt.load_bars(sorted(rt.DATA.glob("bar_*_10min.csv"))) if bar is None else bar
        st = rt.load_stations(rt.DATA / "stations.csv") if st is None else st
        self.msl = float(st.loc[st.chainage_km == 0, "msl_m"].iloc[0])
        self.turns, self.ranges = rt.bar_turns(self.bar), rt.bar_ranges(self.bar)

    def surface(self, pts, times):
        """Water surface in m AHD, [time, point]."""
        h = rt.heights(self.bar, pd.DatetimeIndex(times), pts[rt.MODEL_COLS], self.msl,
                       ranges=self.ranges, turns=self.turns)
        return h + pts.lat_ahd_m.to_numpy(float)[None, :]


def frames(start, end, step_min):
    """Times from start up to (not including) end."""
    return pd.date_range(pd.Timestamp(start), pd.Timestamp(end) - pd.Timedelta(minutes=step_min),
                         freq=f"{step_min}min")


def cycles(bar, margin_days=1):
    """Spring-neap cycles in the Bar's predictions, neap to neap: [(start, end), ...] as
    midnights. A neap is the smallest day-averaged range within 5 days either side."""
    mid, rng = bar.ranges
    s = pd.Series(rng, index=mid).rolling("25h", center=True).mean()
    day = s.groupby(s.index.floor("D")).mean()
    neaps = [d for d in day.index
             if day[d] == day[(day.index >= d - pd.Timedelta(days=5)) & (day.index <= d + pd.Timedelta(days=5))].min()]
    first = bar.bar.index[0].ceil("D") + pd.Timedelta(days=margin_days)
    last = bar.bar.index[-1].floor("D") - pd.Timedelta(days=margin_days)
    neaps = [d for d in neaps if first <= d <= last]
    return [(a, b) for a, b in zip(neaps[:-1], neaps[1:])]


# ---- helpers ---------------------------------------------------------------------------

def runs(flags):
    """Runs of True in a 1-D bool array: [(i0, i1), ...] inclusive."""
    out, i = [], 0
    f = np.asarray(flags, bool)
    while i < len(f):
        if f[i]:
            j = i
            while j + 1 < len(f) and f[j + 1]:
                j += 1
            out.append((i, j))
            i = j + 1
        else:
            i += 1
    return out


def slopes(h, km):
    """Surface slope per stretch, cm per km, + = higher upstream. [time, stretch]."""
    return np.diff(h, axis=1) / np.diff(km)[None, :] * 100


def _brk(rule, model, km_from, km_to, worst, when=None, what=""):
    return {"rule": rule, "model": model, "km_from": round(float(km_from), 2), "km_to": round(float(km_to), 2),
            "worst": None if worst is None else round(float(worst), 2),
            "when": None if when is None else f"{pd.Timestamp(when):%Y-%m-%d %H:%M}", "what": what}


# ---- the rules -------------------------------------------------------------------------

def r1_kinks(h, km, times, limit, model):
    """R1: change of slope between neighbouring stretches, its largest at any moment, per
    joint (a point with a stretch either side)."""
    k = np.abs(np.diff(slopes(h, km), axis=1))            # [time, joint]; joint i is point i+1
    worst, at = k.max(axis=0), k.argmax(axis=0)
    out = []
    for i0, i1 in runs(worst > limit):
        i = i0 + int(worst[i0:i1 + 1].argmax())
        out.append(_brk("R1", model, km[i0 + 1], km[i1 + 1], worst[i], times[at[i]], "cm per km kink"))
    return out


def r2_steep(h, km, times, limit, model):
    """R2: the slope's size, its largest at any moment, per stretch."""
    s = np.abs(slopes(h, km))
    worst, at = s.max(axis=0), s.argmax(axis=0)
    out = []
    for i0, i1 in runs(worst > limit):
        i = i0 + int(worst[i0:i1 + 1].argmax())
        out.append(_brk("R2", model, km[i0], km[i1 + 1], worst[i], times[at[i]], "cm per km slope"))
    return out


def slack_crossings(s_col, t_min):
    """Moments (minutes) the slope of one stretch changes sign, with the sign after it."""
    a, b = s_col[:-1], s_col[1:]
    i = np.flatnonzero((np.sign(a) != np.sign(b)) & (np.sign(b) != 0))
    frac = a[i] / (a[i] - b[i])
    return t_min[i] + frac * (t_min[i + 1] - t_min[i]), np.sign(b[i])


def r3_band(h, pts, times, turns, limit, match_min, edge_min, model):
    """R3: the near-slack band (the surface slope changing sign) must pass every stretch on
    every tide, and arrive later going upstream. Each of the Bar's turns (high and low
    water, bar_turns) is looked for at each stretch as the slope flip nearest the turn's
    time plus the stretch's mean lag, within match_min. A stretch with no flip for a turn
    is blocked on that tide; where a stretch and the one below it both flip for the same
    turn, the upstream flip coming more than limit minutes earlier steps back. Turns whose
    expected time falls within edge_min of either end of the period are not judged.
    Returns breaks; worst is the number of tides blocked, or the minutes stepped back."""
    km = pts.chainage_km.to_numpy(float)
    s = slopes(h, km)
    ti = pd.DatetimeIndex(times)
    tm = (ti - ti[0]).total_seconds().to_numpy() / 60
    tt = turns[0]
    tb = (tt[(tt >= ti[0]) & (tt <= ti[-1])] - ti[0]).total_seconds().to_numpy() / 60
    lag = ((pts.lag_hw_min + pts.lag_lw_min) / 2).to_numpy(float)
    want = tb[:, None] + ((lag[1:] + lag[:-1]) / 2)[None, :]          # [turn, stretch]
    judged = (want >= tm[0] + edge_min) & (want <= tm[-1] - edge_min)
    flip = np.full(want.shape, np.nan)
    for j in range(s.shape[1]):
        tc, _ = slack_crossings(s[:, j], tm)
        if tc.size == 0:
            continue
        d = np.abs(tc[None, :] - want[:, j][:, None])
        k = d.argmin(axis=1)
        ok = judged[:, j] & (d[np.arange(len(tb)), k] <= match_min)
        flip[ok, j] = tc[k[ok]]
    missing = (judged & np.isnan(flip)).sum(axis=0)
    n_tides = judged.sum(axis=0)
    step = np.diff(flip, axis=1)                                      # stretch j+1 minus j, per turn
    with np.errstate(all="ignore"):
        back = np.r_[np.nan, np.where(np.isnan(step).all(axis=0), np.nan, np.nanmin(np.where(np.isnan(step), np.inf, step), axis=0))]
        back_at = np.r_[0, np.nanargmin(np.where(np.isnan(step), np.inf, step), axis=0)]
    out = []
    for i0, i1 in runs(missing > 0):
        i = i0 + int(missing[i0:i1 + 1].argmax())
        out.append(_brk("R3", model, km[i0], km[i1 + 1], missing[i], None,
                        f"no turn on {missing[i]} of {n_tides[i]} tides (blocked)"))
    for i0, i1 in runs(np.nan_to_num(back, nan=0.0) < -limit):
        i = i0 + int(np.nanargmin(back[i0:i1 + 1]))
        when = ti[0] + pd.Timedelta(minutes=float(flip[back_at[i], i - 1]))
        out.append(_brk("R3", model, km[i0], km[i1 + 1], back[i], when, "min earlier upstream (steps back)"))
    return sorted(out, key=lambda b: b["km_from"])


def steady_slope(h, km):
    """Per stretch: the slope's average over the period and its 5th and 95th percentiles
    (cm per km), for the R3 picture."""
    s = slopes(h, km)
    return s.mean(axis=0), np.percentile(s, 5, axis=0), np.percentile(s, 95, axis=0)


def r4_lags(pts, limit, model):
    """R4: the high- and low-water lags must not fall going upstream (the model's own
    figures, per stretch)."""
    km = pts.chainage_km.to_numpy(float)
    out = []
    for col, nm in [("lag_hw_min", "high water"), ("lag_lw_min", "low water")]:
        d = np.diff(pts[col].to_numpy(float))
        for i0, i1 in runs(d < -limit - 1e-9):
            fall = float(pts[col].iloc[i0] - pts[col].iloc[i1 + 1])
            out.append(_brk("R4", model, km[i0], km[i1 + 1], fall, None, f"min earlier going upstream ({nm})"))
    return sorted(out, key=lambda b: b["km_from"])


def mean_level(h):
    return h.mean(axis=0)


def r5_mean(h, km, limit, model):
    """R5: the period's mean level may fall by at most limit cm per km between neighbours."""
    m = mean_level(h)
    fall = -np.diff(m) / np.diff(km) * 100
    out = []
    for i0, i1 in runs(fall > limit):
        drop = (m[i0] - m[i1 + 1]) * 100
        out.append(_brk("R5", model, km[i0], km[i1 + 1], drop, None, "cm lower upstream"))
    return out


def tide_range(h):
    """Each point's average range over the period (m): mean of its high waters minus mean
    of its low waters (turning points in time)."""
    a, b, c = h[:-2], h[1:-1], h[2:]
    hi = (b > a) & (b >= c)
    lo = (b < a) & (b <= c)
    return np.array([b[hi[:, i], i].mean() - b[lo[:, i], i].mean() for i in range(h.shape[1])])


def r7_size(h, km, limit, model):
    """R7 (tide size): the range's gradient along the river may change by at most limit
    cm per km between neighbouring stretches. Lag corners are judged by R1."""
    r = tide_range(h) * 100
    g = np.diff(r) / np.diff(km)
    c = np.abs(np.diff(g))                    # joint i is point i+1
    out = []
    for i0, i1 in runs(c > limit):
        i = i0 + int(c[i0:i1 + 1].argmax())
        out.append(_brk("R7", model, km[i0 + 1], km[i1 + 1], c[i], None, "cm per km change in the range's gradient"))
    return out


def check_model(cfg, model, pts, h, times, turns):
    """Every model rule (R1 to R5, R7) for one model over one period. turns: the Bar's
    turning points (river_tides.bar_turns), for R3."""
    R = cfg["rules"]
    km = pts.chainage_km.to_numpy(float)
    return {"R1": r1_kinks(h, km, times, R["R1"]["limit"], model),
            "R2": r2_steep(h, km, times, R["R2"]["limit"], model),
            "R3": r3_band(h, pts, times, turns, R["R3"]["limit"], R["R3"]["match_min"], R["R3"]["edge_min"], model),
            "R4": r4_lags(pts, R["R4"]["limit"], model),
            "R5": r5_mean(h, km, R["R5"]["limit"], model),
            "R7": r7_size(h, km, R["R7"]["range_limit"], model)}


# ---- R8: gauges ------------------------------------------------------------------------

def r8_timing(events, start, end, gauges, min_n):
    """Mean high- and low-water timing (min, measured minus model) per gauge in [start, end)
    from a Comparisons events CSV (compare_gauges.py). {sensor: {'hw': (mean, n), 'lw': ...}}"""
    e = events.copy()
    e["t"] = pd.to_datetime(e.pred_time)
    e = e[(e.t >= start) & (e.t < end) & e.gauge.isin(gauges)]
    out = {}
    for gid, grp in e.groupby("gauge"):
        d = {}
        for k in ("HW", "LW"):
            v = grp[grp.kind == k].dt_min.dropna()
            d[k.lower()] = (float(v.mean()) if len(v) >= min_n else None, int(len(v)))
        out[gid] = d
    return out


def bar_surge(bar_meas, bar_pred):
    """The Bar's measured minus predicted level, 3-hour running mean (m), indexed by time."""
    b = bar_meas.sort_index()
    pb = bar_pred.reindex(bar_pred.index.union(b.index)).interpolate("time").reindex(b.index)
    return (b - pb).rolling("3h", center=True).mean()


def r8_level(times, values, model_h, lag_min, surge, min_n):
    """A gauge's mean level minus the model's (cm), the Bar's surge at the time less the lag
    taken off; averaged tide by tide (12.42 h). (mean, n tides); mean None below min_n."""
    if len(times) == 0:
        return None, 0
    tl = pd.DatetimeIndex(times) - pd.Timedelta(minutes=float(lag_min))
    s = surge.reindex(surge.index.union(tl)).interpolate("time").reindex(tl).to_numpy()
    e = np.asarray(values, float) - model_h - s
    ok = np.isfinite(e)
    if not ok.any():
        return None, 0
    tt = pd.DatetimeIndex(times)[ok]
    tide = ((tt - tt[0]) / pd.Timedelta(hours=12.42)).astype(int)
    per = pd.Series(e[ok]).groupby(np.asarray(tide)).mean()
    n = int(len(per))
    return (float(per.mean()) * 100 if n >= min_n else None), n


# ---- labels and summaries --------------------------------------------------------------

def label(brk, cfg, stations_km, guesses_km):
    """'known' with its note if data/rules.toml lists a known break it overlaps, else 'new'."""
    near = cfg["known_near"]["near_km"]
    for k in cfg.get("known", []):
        if k["rule"] != brk["rule"] or k["model"] not in (brk["model"], "both"):
            continue
        if "what" in k and k["what"] not in brk["what"]:
            continue
        if "gauge" in k:
            if brk.get("gauge") == k["gauge"]:
                return "known", k["note"]
            continue
        a, b = brk["km_from"], brk["km_to"]
        if "km" in k:
            if a <= k["km"][1] and b >= k["km"][0]:
                return "known", k["note"]
        else:
            pts = stations_km if k["at"] == "stations" else guesses_km
            if any(a - near <= x <= b + near for x in pts):
                return "known", k["note"]
    return "new", ""


def cell(breaks):
    """A scorecard cell: status (ok, known or new), the number of breaks and the worst."""
    if not breaks:
        return {"status": "ok", "n": 0}
    st = "new" if any(b["label"] == "new" for b in breaks) else "known"
    return {"status": st, "n": len(breaks), "new": sum(b["label"] == "new" for b in breaks)}
