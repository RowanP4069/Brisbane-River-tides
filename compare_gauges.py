#!/usr/bin/env python3
"""Compare measured water levels, the predictions and the guesses: the Comparisons page
(compare.html).

Reads the readings collect_gauges.py saves on the gauge-data branch, works out what
river_tides.py predicts at each gauge for the same times, and what the Guesswork page's
model (river_tides.py --sandbox) guesses there, and reports how well they agree, as a
page (compare.html on the website) where any period and any two of the three can be
picked (roadmap item 30: measured vs predicted, measured vs guesses, guesses vs
predicted), plus a printed summary and CSVs. The results feed roadmap decisions 4 (separate HW/LW lags)
and 5 (ratio varying spring <-> neap); nothing here changes the model.

Python does all the fitting, once, over all the readings: the datum offset, gauge
floors, and the timing and height of each high and low water. The page only picks out
the readings and events in the chosen period and averages them (the Stats block in
web/compare_template.html; check_parity.py checks it matches this script's summary).

Gauges: the MSQ Brisbane Bar gauge (metres above LAT), Brisbane City Council's
eight river gauges (metres AHD, positions from data/gauges.csv) and BoM's Goodna
gauge 540670 (metres on its own local gauge height, LGH, whose zero BoM doesn't
publish). The model is applied at each gauge's chainage exactly as on the
predictions page.

Datum: council gauges read AHD, the model gives local LAT, and the gap between the
two differs along the river. So for each council gauge (and Goodna) the script FITS the offset
(the mean of measured minus predicted) and reports it, rather than assuming one.
That offset also absorbs any average weather or freshwater effect over the period;
the Bar row (same datum both sides, offset not fitted) shows how big that is.

What it measures, per gauge:
  - height residual (measured - predicted - offset): RMS, 95th percentile, worst
  - timing error at each high and low water, separately (measured minus predicted,
    minutes; positive = the river turned later than predicted). Item 4.
  - height error at each high and low water.
  - range of each rise or fall, measured / predicted, against the predicted range
    (big = spring, small = neap). Item 5; needs a spring-neap cycle (~15 days).

Timing a high or low water (see match_events): the council gauges report only when
the level has moved a step (1, 2 or 5 cm depending on the gauge), so near the turn
there are few readings. Instead the predicted curve within SEARCH_MIN of the turn is
shifted in time to fit the readings, using the busy rise and fall either side.
Tested on made-up data with known shifts (2026-11-09):
  - 5 cm steps make the river look about 3 minutes early; 1-2 cm steps, under 1.
    The step size is in the report; City Gauge (1 cm) is the cleanest timing.
  - the fit sees the upper (or lower) part of the curve, not only the turn, so a
    real difference between the HW and LW lags shows up only about half as large.
    Compare HW dt with LW dt for direction, not exact size.

Gauge floors: some gauges seem unable to read below a level (sensor dry at low
water?). find_floor detects it; readings near it and the low waters it hides are
left out, and the floor is reported.

Guesses (item 30): measured vs guesses is the same comparison with the guess model,
its datum offset fitted separately. Where the guesses are MSQ's figures (the Bar, Goodna,
Moggill) the results are the measured vs predicted ones. Each gauge carries the guesses
behind its guess model and their not_a_test_on days, so the page can mark a period
in-sample. Guesses vs predicted uses no readings: both models every GP_STEP_MIN minutes
over the readings' whole days, and each predicted high and low water paired with the
guess model's (analyse_gp). Colleges Crossing has no prediction, so it is in measured vs
guesses only.

Writes (output/ is not committed):
  output/compare.html                the page (web/compare_template.html with the data inlined)
  output/compare/summary.csv         measured vs predicted, over all the readings used
  output/compare/events.csv          every matched high and low water, measured vs predicted
  output/compare/summary_guess.csv   measured vs guesses (Colleges Crossing included)
  output/compare/events_guess.csv
  output/compare/summary_gp.csv      guess - predicted (gauges where they differ)
  output/compare/events_gp.csv
  output/compare/summary_free.csv    high and low water timed from the readings alone,
  output/compare/events_free.csv     after the Bar's measured turns (finding F8; chord_turn)
  output/compare/slope.csv           Colleges Crossing minus Moggill in m AHD, measured and
                                     guessed, every 5 min both read (finding F14; slope_pairs)

Usage:
  git fetch origin gauge-data          # get the latest readings first
  python compare_gauges.py
  python compare_gauges.py --since 2026-11-10 --until 2026-11-25    # printout and CSVs
  python compare_gauges.py --stamp --out site/compare.html          # as the website is built

The Bar's 1-minute readings are thinned to every 5 minutes, like the council slots.
The page holds every reading, about 8 KB a day; at some 3 MB a year that's fine for now,
but by mid-2027 consider monthly data files the page loads as needed.

Weather, surge, wind and freshwater flow are all in the measured data and none are
in the model, so the residuals are an upper limit on the model's own error.
"""
import argparse
import io
import json
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd

from river_tides import (BRISBANE, DATA, HERE, MODEL_COLS, _bracket, add_corrections, apply_guess_lag_ratio, bar_turns,
                         apply_guess_carry, apply_guess_lags, apply_guess_msl, apply_guess_ratios, guess_carry,
                         guess_lag_table,
                         guess_ratio_table, heights,
                         lat_in_ahd, load_bars, load_guesses, load_stations, msl_anchors, range_payload, to_json,
                         write_html)
import rivers

# The three pairs the page can compare (item 30): measured vs predicted, measured vs
# guesses, guesses vs predicted. The first named is A in 'A - B'.
PAIRS = {"mp": "measured vs predicted", "mg": "measured vs guesses", "gp": "guesses vs predicted"}

BAR_GAUGE = "046046A"           # MSQ station number for Brisbane Bar (collect_gauges.py)

# Finding high and low water (minutes).
SEARCH_MIN = 120     # readings within this of a predicted high or low water are fitted
                     # (narrower: closer to the turn but too few readings at 5 cm gauges)
MAX_SHIFT_MIN = 90   # largest timing error tried
MIN_READINGS = 12    # readings needed in that window
FIT_HALF_MIN = 60    # predicted extreme: quadratic fitted within this of the top sample
MIN_SIDE = 3         # readings needed on each side of the turn
PAIR_MAX_H = 9       # a rise or fall longer than this means a turning point is missing

# Gauges that dry out at low water (see find_floor).
FLOOR_GAP_MIN = 180  # a silence at least this long...
FLOOR_MIN_TIMES = 2  # ...ending at the same level, this many times, means a floor
FLOOR_MARGIN_M = 0.05  # readings within this of the floor are left out

GP_STEP_MIN = 5      # guesses vs predicted: heights compared every this many minutes

# Model-free timing (finding F8, 2026-11-30): each high and low water timed from the
# readings alone, as the midpoint of the two times the level passes CHORD_M short of
# the extreme (chord_turn). The model only says where to look (within CHORD_WIN_MIN of
# the Bar's measured turn plus MSQ's lag). Tested on made-up data (5 cm and 2 cm steps,
# 5-minute slots): no HW-LW gap where there is none (-0.3 to -0.2 min), 1.4 to 1.8 min
# for a 1.5 min gap, about 85% of a 20 min gap; every time about 2.5 min late from the
# reporting slots, the same at high and low water.
CHORD_M = 0.10
CHORD_WIN_MIN = 150
CHORD_GAP_MAX_MIN = 60   # the two readings either side of a crossing at most this apart
# Council gauges report in 5-minute slots, so their readings-only times come out about
# this late (made-up data, above); taken off in hw_vs_pub_min and lw_vs_pub_min (F12).
CHORD_SLOT_MIN = 2.5

REF = pd.Timestamp("2026-01-01")    # times become minutes since this, for the fits

# Colleges Crossing (BoM 540063, km 83.81), above Kholo Creek: compared with the
# Guesswork page's GUESS there (data/guesses.csv) only; there is no prediction. Its readings
# are m AHD (gauge zero 0.00 AHD). bom-filled/ holds the full series from BoM's web
# table, bom/ the 15-minute FTP collection.
GUESS_GAUGE = "540063"
GUESS_FEATURE = "gauge-colleges-crossing"   # its km, from data/features.csv
# BoM's series has one-off telemetry glitches: a single reading often 0.40 or 0.80 m out
# (8 or 16 of the gauge's 0.05 m steps), back to normal minutes later, usually in the
# same minute as a real reading (see bom_clean). A lone reading this far from the
# median of it and its 4 neighbours is dropped too. Freshwater rises are gradual (step
# by step), so they stay in.
SPIKE_M = 0.25
GUESS_FLOOR_M = 0.59  # 540063 reads nothing below this (data/features.csv, from BoM)

# Goodna (BoM 540670), compared with the model like the council gauges. BoM's index of
# Queensland river height stations (flood warning networks, section 3) puts it at
# 27 36 01 S, 152 53 39 E: on the river 75 m from the centreline at km 62.3, 0.6 km
# above MSQ's Goodna station (km 61.7). Section 6 gives no gauge zero for it, so its
# readings are LGH on an unknown datum: the fitted offset says where LAT lies below the
# gauge's zero, not below AHD. Collected from the FTP bulletin only (bom/), every 15 min.
BOM_GAUGES = [{"sensor_id": "540670", "short": "Goodna", "name": "Goodna (BoM 540670)",
               "chainage_km": 62.30, "datum": "LGH"}]
# BoM's gauges report at fixed intervals, not on a 5 cm change, so a long silence is
# lost data (the OptiPlex asleep, a missed bulletin), not a stuck sensor, and find_floor
# would read it as a floor. 540670 reads through low water (down to -0.75 m LGH in Nov
# 2026), so it gets no floor (roadmap item 4, 2026-11-30: sleep gaps had set one at 0.15 m
# and hidden every Goodna low water).
NO_FLOOR = {g["sensor_id"] for g in BOM_GAUGES}


# --- Inputs ----------------------------------------------------------------------

def git(*args):
    return subprocess.run(["git", "-C", str(HERE), *args], check=True,
                          capture_output=True, text=True).stdout


def read_branch(ref, folder):
    """All monthly CSVs in folder on the branch ref, as one DataFrame (time, gauge, value_m)."""
    names = [n for n in git("ls-tree", "--name-only", f"{ref}:{folder}").split()
             if n.endswith(".csv")]
    if not names:
        raise SystemExit(f"No CSV files in {ref}:{folder}")
    df = pd.concat([pd.read_csv(io.StringIO(git("show", f"{ref}:{folder}/{n}")),
                                dtype={"gauge": str}) for n in sorted(names)])
    df["time"] = pd.to_datetime(df.time_aest, format="%Y-%m-%d %H:%M")
    return df.drop(columns="time_aest").sort_values(["gauge", "time"])


def gauge_list(stations, guesses):
    """Every gauge compared, mouth to upstream, with both models at each (item 30).

    Returns (meta, pred, guess): meta has sensor_id, short, name, chainage_km, datum,
    the published HW and LW lags interpolated as the model's lag is (for comparison
    only; NaN above Kholo Creek) and the guess-page details below; pred and guess have
    MODEL_COLS for the predictions page's model and the Guesswork page's, worked out
    with the pages' own functions (add_corrections, then apply_guess_lag_ratio,
    apply_guess_ratios and apply_guess_lags), in the same row order. pred is NaN above
    Kholo Creek, where there are no predictions (Colleges Crossing).

    meta also gets: same (the guesses equal the predictions here), guess_ids (the rows
    of guesses.csv behind the guess model here), in_sample (their not_a_test_on days,
    as [first, last] runs) and lat_ahd_m / lat_ahd_src (the Guesswork page's m AHD of
    this place's LAT: 'survey mark', 'interpolated' between marks, or 'G-datum').
    G-floor-cc (0.75 m above Kholo LAT, about -0.19 m AHD by G-datum) lies below
    Colleges Crossing's own 0.59 m floor, so it is not applied: it would only change
    the model where the readings are left out anyway."""
    g = rivers.only(pd.read_csv(DATA / "gauges.csv", dtype={"sensor_id": str}))
    fe = pd.read_csv(DATA / "features.csv").set_index("feature_id")
    rows = [pd.DataFrame([{"sensor_id": BAR_GAUGE, "short": "Bar", "name": "Brisbane Bar",
                           "chainage_km": 0.0, "datum": "LAT"}]),
            g[["sensor_id", "short", "name", "chainage_km"]].assign(datum="AHD"),
            pd.DataFrame(BOM_GAUGES),
            pd.DataFrame([{"sensor_id": GUESS_GAUGE, "short": "Colleges Crossing",
                           "name": "Colleges Crossing (BoM 540063)",
                           "chainage_km": float(fe.loc[GUESS_FEATURE, "km"]), "datum": "AHD"}])]
    meta = pd.concat(rows, ignore_index=True).sort_values("chainage_km", kind="stable").reset_index(drop=True)
    kholo = float(stations.chainage_km.max())
    above = meta.chainage_km > kholo + 1e-9
    for col in ["lag_hw_min", "lag_lw_min"]:
        meta[col] = np.where(above, np.nan, np.interp(meta.chainage_km, stations.chainage_km, stations[col]))
    pred = add_corrections(meta[["chainage_km"]].copy(), stations)
    guess = apply_guess_lag_ratio(pred.copy(), guesses, kholo)
    guess, _ = apply_guess_ratios(guess, guesses, stations)
    guess, _ = apply_guess_carry(guess, guesses, stations, kholo)
    guess = apply_guess_msl(guess, guesses, stations, kholo)
    guess, _ = apply_guess_lags(guess, guesses, stations)
    pred, guess = pred[MODEL_COLS].copy(), guess[MODEL_COLS].copy()
    pred.loc[above, MODEL_COLS] = np.nan
    meta["same"] = ~above & (np.abs(pred.to_numpy(float) - guess.to_numpy(float)) < 1e-12).all(axis=1)
    meta["guess_ids"] = [[] if s else guesses_used(km, guesses, stations)
                         for km, s in zip(meta.chainage_km, meta.same)]
    meta["in_sample"] = [day_runs(sorted({d for i in ids for d in guesses.loc[i, "not_a_test_on"]}))
                         for ids in meta.guess_ids]
    meta["lat_ahd_m"] = lat_in_ahd(meta, stations, guesses, kholo)
    marks = stations.dropna(subset=["lat_below_ahd_m"]).chainage_km.to_numpy(float)
    meta["lat_ahd_src"] = ["G-datum" if a else "survey mark" if np.abs(marks - km).min() < 0.05 else "interpolated"
                           for km, a in zip(meta.chainage_km, above)]
    return meta, pred, guess


def msl_ids(km, G, stations, kholo):
    """Item 26: the G-msl rows behind the mean level at km (the anchors either side, or the
    last two beyond the last), none below the first anchor (river_tides.msl_anchors)."""
    rows = sorted((float(r.km), r.id) for r in G.itertuples() if r.id.startswith("G-msl-"))
    if not rows:
        return []
    lo = msl_anchors(G, stations, kholo)[0][0]
    if km <= lo + 1e-9:
        return []
    if km > rows[-1][0] + 1e-9:
        return [i for _, i in rows[-2:]]
    return _bracket(km, rows)


def guesses_used(km, guesses, stations):
    """ids of the guesses.csv rows behind the guess model at km: above Kholo Creek G-lag,
    the G-lag-<place> rows above it, G-ratio-spring and G-ratio-neap; below it the
    guessed ratios (item 29) and lags (item 32) on either side of km, as the model
    interpolates between them (river_tides._bracket, as the item 35 table)."""
    kholo = float(stations.chainage_km.max())
    G = guesses[guesses.km.notna()]
    carry = ["G-carry-spring", "G-carry-neap"] if "G-carry-spring" in guesses.index else []
    if km > kholo + 1e-9:
        return ["G-lag", "G-split"] + [r.id for r in G.itertuples() if r.id.startswith("G-lag-") and float(r.km) > kholo] \
            + ["G-ratio-spring", "G-ratio-neap"] + carry \
            + msl_ids(km, G, stations, kholo)
    ids = msl_ids(km, G, stations, kholo)
    # Item 26: from Wacol up, MSQ's ratios times the factor fitted at Goodna.
    c = guess_carry(guesses, stations)
    if c is not None and c[0] + 1e-9 < km:
        ids += carry
    rt = guess_ratio_table(guesses, stations)
    if rt is not None and rt[0] + 1e-9 < km < rt[1] - 1e-9:
        slugs = sorted((float(r.km), r.id[len("G-neap-"):]) for r in G.itertuples() if r.id.startswith("G-neap-"))
        for s in _bracket(km, slugs):
            ids += [f"G-neap-{s}", f"G-spring-{s}"]
    lt = guess_lag_table(guesses, stations)
    if lt is not None and lt[0] + 1e-9 < km < lt[1] - 1e-9:
        lags = sorted((float(r.km), r.id) for r in G.itertuples()
                      if r.id.startswith("G-lag-") and float(r.km) < kholo)
        ids += _bracket(km, lags)
    return ids


def day_runs(days):
    """Sorted 'YYYY-MM-DD' days as runs of consecutive days, [[first, last], ...]."""
    out = []
    for d in days:
        if out and pd.Timestamp(d) - pd.Timestamp(out[-1][1]) == pd.Timedelta(days=1):
            out[-1][1] = d
        else:
            out.append([d, d])
    return out


def bom_readings(ref):
    """Readings of the BoM gauges used here (540063 and BOM_GAUGES), each cleaned by
    bom_clean. 540063 also has the full web-table series (bom-filled/)."""
    parts = pd.concat([read_branch(ref, f) for f in ("bom-filled", "bom")])
    ids = [GUESS_GAUGE] + [b["sensor_id"] for b in BOM_GAUGES]
    return pd.concat([bom_clean(parts[parts.gauge == gid], gid) for gid in ids])


def bom_clean(r, gid):
    """One BoM gauge's readings, the same reading from bom-filled/ and bom/ kept once,
    with glitches dropped (SPIKE_M)."""
    r = r.dropna(subset=["value_m"]).drop_duplicates(subset=["time", "value_m"])
    r = r.sort_values("time", kind="stable").reset_index(drop=True)
    n0 = len(r)
    # 1. Most glitches share their minute with a real reading (e.g. 0.99 and 1.79 at
    #    10:57). Where a minute has more than one value, keep the one nearest the middle
    #    of the readings in the minutes either side.
    times = r.time.drop_duplicates().reset_index(drop=True)
    first = r.groupby("time").value_m.first()
    keep = []
    for i, t in enumerate(times):
        vals = r.value_m[r.time == t]
        if len(vals) == 1 or vals.nunique() == 1:
            keep.append(vals.index[0])
            continue
        around = [first[times[j]] for j in (i - 1, i + 1) if 0 <= j < len(times)]
        mid = np.mean(around) if around else vals.median()
        keep.append((vals - mid).abs().idxmin())
    r = r.loc[keep].reset_index(drop=True)
    # 2. A remaining single reading far from its neighbours (SPIKE_M).
    med = r.value_m.rolling(5, center=True, min_periods=1).median()
    spike = (r.value_m - med).abs() >= SPIKE_M
    print(f"{gid}: {n0} readings; {n0 - len(r)} glitches sharing a minute and "
          f"{spike.sum()} lone spikes dropped")
    return r[~spike][["gauge", "value_m", "time"]]


# --- High and low water ------------------------------------------------------------

def minutes(times):
    return (pd.DatetimeIndex(times) - REF).total_seconds().values / 60


def turning_points(h):
    """Indices and kinds ("HW"/"LW") of the local extremes of a smooth series."""
    d = np.diff(h)
    out = []
    for i in range(1, len(h) - 1):
        if d[i - 1] > 0 >= d[i]:
            out.append((i, "HW"))
        elif d[i - 1] < 0 <= d[i]:
            out.append((i, "LW"))
    return out


def fit_extreme(x, h, kind):
    """Time and height of high (or low) water from samples x (minutes), h (metres).

    Takes the highest (lowest) sample, after a 3-point median to ignore single spikes,
    fits a quadratic to the samples within FIT_HALF_MIN of it and returns the vertex.
    None if the samples don't pin it down: too few each side, the extreme sample at
    the edge of the search window, or the fitted curve the wrong way up.
    """
    if len(x) < 2 * MIN_SIDE + 1:
        return None
    smooth = pd.Series(h).rolling(3, center=True, min_periods=1).median().values
    j = int(np.argmax(smooth) if kind == "HW" else np.argmin(smooth))
    if x[j] - x[0] < 10 or x[-1] - x[j] < 10:
        return None                         # extreme is at the window edge, or beyond
    near = np.abs(x - x[j]) <= FIT_HALF_MIN
    xs, hs = x[near] - x[j], h[near]
    if (xs < 0).sum() < MIN_SIDE or (xs > 0).sum() < MIN_SIDE:
        return None
    a, b, c = np.polyfit(xs, hs, 2)
    if (kind == "HW") != (a < 0):
        return None
    v = -b / (2 * a)
    if abs(v) > FIT_HALF_MIN:
        return None
    return x[j] + v, c - b * b / (4 * a)


def fit_shift(gx, gh, mx, mh):
    """Best time shift tau (minutes) and a, b such that mh ~ a + b * pred(mx - tau).

    gx, gh: predicted heights every minute; mx, mh: readings around one high or low
    water. Tries every whole minute of shift up to MAX_SHIFT_MIN and keeps the one with
    the smallest squared error. None if the best shift is at the limit (no real fit).
    """
    best = None
    for tau in range(-MAX_SHIFT_MIN, MAX_SHIFT_MIN + 1):
        p = np.interp(mx - tau, gx, gh)
        b, a = np.polyfit(p, mh, 1)
        sse = float(np.sum((mh - a - b * p) ** 2))
        if best is None or sse < best[0]:
            best = (sse, tau, a, b)
    _, tau, a, b = best
    return None if abs(tau) == MAX_SHIFT_MIN else (tau, a, b)


def match_events(gid, grid_x, grid_h, mx, mh, offset, lowest=-np.inf):
    """Each predicted high and low water at a gauge, with the measured one near it.

    grid_x, grid_h: predicted heights every minute. mx, mh: measured readings.
    lowest: skip turning points predicted below this (the gauge's floor, model datum).

    The council gauges report only when the level has moved 5 cm, so near high and
    low water, where the level hardly moves, there are few readings, often none for
    an hour. So the measured turning point isn't read off the readings near the top:
    instead the predicted curve within SEARCH_MIN of it is shifted in time (and scaled)
    to fit the readings, which uses the busy rising and falling parts either side.
    Measured time = predicted time + shift; measured height = the fitted curve's
    extreme. The same method is used at the Bar (1-minute readings) for consistency.

    Returns a DataFrame, one row per turning point found in both, in time order,
    with the range of the rise or fall that ended there when the previous one matched.
    """
    rows = []
    for i, kind in turning_points(grid_h):
        tp = grid_x[i]
        win = np.abs(grid_x - tp) <= SEARCH_MIN
        p = fit_extreme(grid_x[win], grid_h[win], kind)
        win = np.abs(mx - tp) <= SEARCH_MIN
        # Enough readings, and some on both sides of the turn.
        if (p is None or p[1] < lowest or win.sum() < MIN_READINGS or (mx[win] < tp).sum() < MIN_SIDE
                or (mx[win] > tp).sum() < MIN_SIDE):
            continue
        f = fit_shift(grid_x, grid_h, mx[win], mh[win])
        if f is None:
            continue
        tau, a, b = f
        meas_h = a + b * p[1] - offset
        rows.append({"gauge": gid, "kind": kind,
                     "pred_time": p[0], "meas_time": p[0] + tau,
                     "dt_min": float(tau),
                     "pred_h": p[1], "meas_h": meas_h,
                     "dh_m": meas_h - p[1], "readings": int(win.sum())})
    ev = pd.DataFrame(rows)
    if ev.empty:
        return ev
    prev = ev.shift(1)
    ok = (prev.kind != ev.kind) & (ev.pred_time - prev.pred_time <= PAIR_MAX_H * 60)
    ev["pred_range"] = np.where(ok, (ev.pred_h - prev.pred_h).abs(), np.nan)
    ev["meas_range"] = np.where(ok, (ev.meas_h - prev.meas_h).abs(), np.nan)
    ev["range_ratio"] = ev.meas_range / ev.pred_range
    for col in ["pred_time", "meas_time"]:
        ev[col] = REF + pd.to_timedelta(ev[col], unit="min")
    return ev


# --- Analysis ----------------------------------------------------------------------

def chord_crossing(x, v, i0, step, level, kind, on_change):
    """Walk from index i0 by step (+1 or -1) to the first reading beyond level (below it
    for HW, above for LW): the time the level was passed, or None.

    on_change (council gauges, which report only when the level enters a new step): a
    reading's time is when its step was entered, so the crossing is the inside reading's
    time on the way in (step -1) and the outside reading's time on the way out (step +1),
    the same true level both times. Otherwise (fixed-interval readings: the Bar, BoM):
    linear between the two readings."""
    i = i0
    while 0 <= i + step < len(v):
        j = i + step
        if (v[j] < level) if kind == "HW" else (v[j] > level):
            if abs(x[j] - x[i]) > CHORD_GAP_MAX_MIN:
                return None
            if on_change:
                return x[i] if step < 0 else x[j]
            return x[i] + (level - v[i]) * (x[j] - x[i]) / (v[j] - v[i])
        i = j
    return None


def chord_turn(x, v, centre, kind, on_change=False, floor=None, d=CHORD_M):
    """Time (minutes) of the high or low water near centre, from readings (x minutes, v m)
    alone: the midpoint of the two times the level passes d short of the extreme
    reading (equal extreme readings: from the first and last of them). None if the
    extreme is at the window's edge or at a floor, or a side has no crossing."""
    w = np.flatnonzero(np.abs(x - centre) <= CHORD_WIN_MIN)
    if len(w) < 6:
        return None
    xs, vs = x[w], v[w]
    ext = vs.max() if kind == "HW" else vs.min()
    same = np.flatnonzero(vs == ext)
    if same[0] == 0 or same[-1] == len(vs) - 1:
        return None
    if floor is not None and kind == "LW" and ext <= floor + FLOOR_MARGIN_M:
        return None
    level = ext - d if kind == "HW" else ext + d
    a = chord_crossing(xs, vs, int(same[0]), -1, level, kind, on_change)
    b = chord_crossing(xs, vs, int(same[-1]), +1, level, kind, on_change)
    return None if a is None or b is None else (a + b) / 2


SLOPE_LOW, SLOPE_HIGH = "E1764", GUESS_GAUGE   # item 26: Moggill and Colleges Crossing, both m AHD
SLOPE_STEP = "5min"
SLOPE_FILL = 2       # steps a reading is carried to the next slot (15 min, the BoM collection rate)
WEIR_GAUGE, WEIR_MAX_M = "540199", 7.00   # Mt Crosby weir pool (BoM, LGH): low flow at or below


def low_flow_days(ref):
    """Item 26: days of low flow over Mt Crosby Weir: the weir pool (BoM 540199) at most
    WEIR_MAX_M all day and all the day before. A set of 'YYYY-MM-DD'."""
    r = read_branch(ref, "bom")
    r = r[(r.gauge == WEIR_GAUGE)].dropna(subset=["value_m"])
    if r.empty:
        return set()
    top = r.groupby(r.time.dt.floor("D")).value_m.max()
    prev = top.shift(1, freq="D").reindex(top.index)
    ok = (top <= WEIR_MAX_M) & (prev <= WEIR_MAX_M)
    return {f"{d:%Y-%m-%d}" for d in top.index[ok]}


def slope_pairs(meta, guess, readings, bar, bar_msl, floor_high, low_days=frozenset()):
    """Item 26 (finding F14): the water surface from Moggill up to Colleges Crossing, in m AHD.

    Every 5-minute slot with a reading at both gauges (each carried at most 15 min) and
    Colleges Crossing above its floor: the measured difference (Colleges Crossing minus
    Moggill), the Guesswork page's difference at the same minute (its heights plus each
    place's LAT in m AHD), and whether the tide is rising at Moggill (the guess model 10
    min on is higher). run numbers each rising or falling stretch, so a finding can count
    tides; low_flow is 1 on a day in low_days (low_flow_days). Not on the Comparisons
    page. Returns a DataFrame (empty if either is missing)."""
    cols = ["time", "phase", "run", "low_flow", "low_m", "high_m", "meas_d_m", "guess_d_m"]
    if not {SLOPE_LOW, SLOPE_HIGH} <= set(meta.sensor_id):
        return pd.DataFrame(columns=cols)

    def series(sid):
        r = readings[readings.gauge == sid].set_index("time").value_m.sort_index()
        r = r[~r.index.duplicated()]
        return r.resample(SLOPE_STEP).mean().interpolate(limit=SLOPE_FILL, limit_area="inside")
    both = pd.concat({"low_m": series(SLOPE_LOW), "high_m": series(SLOPE_HIGH)}, axis=1).dropna()
    both = both[both.high_m > floor_high + FLOOR_MARGIN_M]
    if both.empty:
        return pd.DataFrame(columns=cols)
    t = pd.DatetimeIndex(both.index)
    rows = [meta.index[meta.sensor_id == s][0] for s in (SLOPE_LOW, SLOPE_HIGH)]
    pts = guess.loc[rows, MODEL_COLS].astype(float).reset_index(drop=True)
    ahd = meta.loc[rows, "lat_ahd_m"].to_numpy(float)
    h = heights(bar, t, pts, bar_msl) + ahd
    ahead = heights(bar, t + pd.Timedelta(minutes=10), pts, bar_msl)[:, 0] + ahd[0]
    out = both.reset_index(names="time")
    out["phase"] = np.where(ahead > h[:, 0], "rising", "falling")
    # A new run where the phase changes or the readings break for over an hour.
    brk = (out.phase != out.phase.shift()) | (out.time.diff() > pd.Timedelta(hours=1))
    out["run"] = brk.cumsum()
    out["low_flow"] = out.time.dt.strftime("%Y-%m-%d").isin(low_days).astype(int)
    out["meas_d_m"] = out.high_m - out.low_m
    out["guess_d_m"] = h[:, 1] - h[:, 0]
    return out[cols]


def free_timing(meta, readings, bar_1min, bar, floors):
    """Model-free delays after the Bar (F8): (summary, events) DataFrames.

    The Bar's measured turns (chord_turn on its 1-minute readings, near each predicted
    turn), then each gauge's, near the Bar's plus MSQ's HW or LW lag; delay = gauge time
    minus the Bar's. Gauges without MSQ lags (above Kholo Creek) are left out. A floor
    hides low waters as in analyse()."""
    b = bar_1min.sort_values("time")
    bx, bv = minutes(b.time), b.value_m.to_numpy(float)
    tt, _, hw = bar_turns(bar)
    keep = (tt >= b.time.min()) & (tt <= b.time.max())
    turns = []
    for t, k in zip(minutes(tt[keep]), hw[keep]):
        m = chord_turn(bx, bv, t, "HW" if k else "LW")
        if m is not None:
            turns.append(("HW" if k else "LW", m))
    rows, evs = [], []
    for _, g in meta.iterrows():
        if g.sensor_id == BAR_GAUGE or np.isnan(g.lag_hw_min):
            continue
        r = readings[readings.gauge == g.sensor_id].sort_values("time")
        if len(r) < 50:
            continue
        x, v = minutes(r.time), r.value_m.to_numpy(float)
        floor = floors.get(g.sensor_id)
        if floor is not None:
            ok = v > floor + FLOOR_MARGIN_M
            x, v = x[ok], v[ok]
        d = {"HW": [], "LW": []}
        for kind, bt in turns:
            lag = g.lag_hw_min if kind == "HW" else g.lag_lw_min
            m = chord_turn(x, v, bt + lag, kind, on_change=g.datum == "AHD", floor=floor)
            if m is not None:
                d[kind].append(m - bt)
                evs.append({"gauge": g.sensor_id, "kind": kind, "bar_time": bt, "meas_time": m,
                            "delay_min": round(m - bt, 2), "pub_lag_min": lag})
        h, l = np.array(d["HW"]), np.array(d["LW"])
        slot = CHORD_SLOT_MIN if g.datum == "AHD" else 0.0
        sd = lambda a: float(a.std(ddof=1)) if len(a) > 1 else np.nan
        gap = float(l.mean() - h.mean()) if len(h) and len(l) else np.nan
        se = np.sqrt(sd(h) ** 2 / len(h) + sd(l) ** 2 / len(l)) if len(h) > 1 and len(l) > 1 else np.nan
        rows.append({"gauge": g.sensor_id, "short": g.short, "chainage_km": g.chainage_km,
                     "pub_hw_lag_min": g.lag_hw_min, "pub_lw_lag_min": g.lag_lw_min,
                     "n_hw": len(h), "hw_delay_min": h.mean() if len(h) else np.nan, "hw_delay_sd": sd(h),
                     "n_lw": len(l), "lw_delay_min": l.mean() if len(l) else np.nan, "lw_delay_sd": sd(l),
                     "gap_min": gap, "gap_2se_min": 2 * se, "pub_gap_min": g.lag_lw_min - g.lag_hw_min,
                     # Delay minus MSQ's, with the slot allowance off for council gauges (F12).
                     "hw_vs_pub_min": (h.mean() - slot - g.lag_hw_min) if len(h) else np.nan,
                     "lw_vs_pub_min": (l.mean() - slot - g.lag_lw_min) if len(l) else np.nan})
    ev = pd.DataFrame(evs)
    for col in ["bar_time", "meas_time"]:
        if not ev.empty:
            ev[col] = REF + pd.to_timedelta(ev[col], unit="min")
    return pd.DataFrame(rows), ev


def find_floor(mx, mh):
    """The level a gauge can't read below, if it seems to have one, else None.

    Some council gauges (seen at Jindalee and Moggill) go silent for hours around
    low water and come back at the same level they left at, while the tide elsewhere
    falls and rises a metre or more: most likely the sensor sits above low water and
    dries out. Since the gauges report only on a 5 cm change, a long silence that ends
    at the same level means the reading was stuck. Floor = the highest such level,
    if it happens at least FLOOR_MIN_TIMES times.
    """
    long_gap = np.diff(mx) >= FLOOR_GAP_MIN
    same = np.abs(np.diff(mh)) <= 0.05 + 1e-9
    hits = mh[1:][long_gap & same]
    return float(hits.max()) if len(hits) >= FLOOR_MIN_TIMES else None


def analyse(row, model, readings, bar, bar_msl, guess=False):
    """Residuals and events for one gauge against one model (model: the gauge's row of
    pred or guess from gauge_list; guess: it is the guess model). Returns (summary,
    events, the page's fit entry)."""
    r = readings[readings.gauge == row.sensor_id]
    pts = pd.DataFrame([model])[MODEL_COLS]
    times = pd.DatetimeIndex(r.time)
    pred = heights(bar, times, pts, bar_msl)[:, 0]
    meas = r.value_m.values
    fit = row.sensor_id != BAR_GAUGE
    # Colleges Crossing's floor is known (BoM: it reads nothing below 0.59 m), and a
    # long quiet spell in a fresh (e.g. 16 Nov, 0.89 -> 0.84 m over 5 h) would fool
    # find_floor, so it isn't detected there.
    if not fit or row.sensor_id in NO_FLOOR:
        floor = None
    elif row.sensor_id == GUESS_GAUGE:
        floor = GUESS_FLOOR_M
    else:
        floor = find_floor(minutes(times), meas)
    # Readings at or near a floor are not real levels: leave them out of everything
    # except the plot.
    ok = meas > floor + FLOOR_MARGIN_M if floor is not None else np.ones(len(meas), bool)
    offset = float(np.mean((meas - pred)[ok])) if fit else 0.0
    resid = np.where(ok, meas - pred - offset, np.nan)

    # Margin so shifted lookups near the ends stay inside the grid.
    margin = pd.Timedelta(hours=4)
    grid = pd.date_range(times[0].floor("h") - margin, times[-1].ceil("h") + margin,
                         freq="1min")
    grid_h = heights(bar, grid, pts, bar_msl)[:, 0]
    # Below the floor (in the gauge's datum) a turning point can't be seen.
    lowest = floor + FLOOR_MARGIN_M - offset if floor is not None else -np.inf
    ev = match_events(row.sensor_id, minutes(grid), grid_h, minutes(times)[ok], meas[ok],
                      offset, lowest)
    summary = {
        "gauge": row.sensor_id, "short": row.short, "chainage_km": row.chainage_km,
        "datum": row.datum, "readings": len(r),
        "first": f"{times[0]:%Y-%m-%d %H:%M}", "last": f"{times[-1]:%Y-%m-%d %H:%M}",
        # For AHD gauges: how far LAT (as the model uses it there) lies below AHD.
        # For LGH (Goodna): how far it lies below the gauge's own zero.
        "lat_below_ahd_m": -offset if fit else np.nan,
        "bar_mean_resid_m": float(np.mean(meas - pred)) if not fit else np.nan,
        "floor_m": floor if floor is not None else np.nan,
        # Smallest change between readings: the gauge's reporting step.
        "step_cm": float(np.min(d[d > 0.0005]) * 100) if len(d := np.abs(np.diff(meas))) else np.nan,
        "rms_m": float(np.sqrt(np.nanmean(resid ** 2))),
        "p95_abs_m": float(np.nanpercentile(np.abs(resid), 95)),
        "max_abs_m": float(np.nanmax(np.abs(resid))),
        **(es := event_stats(ev)),
        "model_lag_min": model.lag_min,
        "pub_hw_lag_min": row.lag_hw_min, "pub_lw_lag_min": row.lag_lw_min,
        # Item 4: each against the model's own HW or LW lag.
        "meas_hw_lag_min": model.lag_hw_min + es["hw_dt_min"], "meas_lw_lag_min": model.lag_lw_min + es["lw_dt_min"],
        "guess": bool(guess),
        # The Guesswork page's LAT in m AHD here (survey marks, G-datum above Kholo),
        # beside the fitted value, for the guess model.
        "guess_lat_below_ahd_m": -float(row.lat_ahd_m) if guess else np.nan,
    }
    return summary, ev, {"offset_m": offset, "ev": page_events(ev)}, (floor, summary["step_cm"])


def event_stats(ev):
    """Mean timing and height errors at high and low water, and the mean range ratio."""
    def stats(kind, col):
        s = ev[ev.kind == kind][col] if not ev.empty else pd.Series(dtype=float)
        return s.mean(), s.std(), len(s)
    hw_dt, hw_sd, n_hw = stats("HW", "dt_min")
    lw_dt, lw_sd, n_lw = stats("LW", "dt_min")
    rr = ev.range_ratio.dropna() if not ev.empty else pd.Series(dtype=float)
    return {"n_hw": n_hw, "hw_dt_min": hw_dt, "hw_dt_sd": hw_sd,
            "n_lw": n_lw, "lw_dt_min": lw_dt, "lw_dt_sd": lw_sd,
            "hw_dh_m": stats("HW", "dh_m")[0], "lw_dh_m": stats("LW", "dh_m")[0],
            "n_range": len(rr), "range_ratio": rr.mean()}


def analyse_gp(row, pred_m, guess_m, bar, bar_msl, a, b):
    """Guesses vs predicted at one gauge (item 30): no readings, model against model,
    over [a, b) (the readings' whole days). Differences are guess - predicted.

    Heights: both models every GP_STEP_MIN minutes from a (the page's grid, which starts
    on the chosen day). High and low water: each predicted one found as match_events
    does (fit_extreme on the 1-minute curve), paired with the guess model's of the same
    kind nearest in time (within MAX_SHIFT_MIN); timing to 0.1 min (as the page gets
    it). Ranges as match_events."""
    pp, pg = (pd.DataFrame([m])[MODEL_COLS] for m in (pred_m, guess_m))
    t5 = pd.date_range(a, b, freq=f"{GP_STEP_MIN}min", inclusive="left")
    d = heights(bar, t5, pg, bar_msl)[:, 0] - heights(bar, t5, pp, bar_msl)[:, 0]
    margin = pd.Timedelta(hours=4)
    grid = pd.date_range(a - margin, b + margin, freq="1min")
    gx = minutes(grid)
    hp, hg = heights(bar, grid, pp, bar_msl)[:, 0], heights(bar, grid, pg, bar_msl)[:, 0]
    tg = turning_points(hg)
    lo, hi = minutes([a])[0], minutes([b])[0]
    rows = []
    for i, kind in turning_points(hp):
        if not lo - 2 <= gx[i] < hi + 2:      # rough cut; the exact one is below
            continue
        near = [j for j, k in tg if k == kind and abs(gx[j] - gx[i]) <= MAX_SHIFT_MIN]
        if not near:
            continue
        j = min(near, key=lambda j: abs(gx[j] - gx[i]))
        w = np.abs(gx - gx[i]) <= SEARCH_MIN
        p = fit_extreme(gx[w], hp[w], kind)
        w = np.abs(gx - gx[j]) <= SEARCH_MIN
        q = fit_extreme(gx[w], hg[w], kind)
        if p is None or q is None:
            continue
        # In [a, b) by the predicted time as the page gets it (whole minutes, page_events),
        # not by the 1-minute grid point: a turn at 23:59 fitted to 23:59.6 is the next
        # day's on the page (check_parity failed on 2 Dec 2026, St Lucia LW).
        if not lo <= round(float(p[0])) < hi:
            continue
        rows.append({"gauge": row.sensor_id, "kind": kind, "pred_time": p[0], "meas_time": q[0],
                     "dt_min": round(float(q[0] - p[0]), 1), "pred_h": p[1], "meas_h": q[1],
                     "dh_m": q[1] - p[1]})
    ev = pd.DataFrame(rows)
    if not ev.empty:
        prev = ev.shift(1)
        ok = (prev.kind != ev.kind) & (ev.pred_time - prev.pred_time <= PAIR_MAX_H * 60)
        ev["pred_range"] = np.where(ok, (ev.pred_h - prev.pred_h).abs(), np.nan)
        ev["meas_range"] = np.where(ok, (ev.meas_h - prev.meas_h).abs(), np.nan)
        ev["range_ratio"] = ev.meas_range / ev.pred_range
        for col in ["pred_time", "meas_time"]:
            ev[col] = REF + pd.to_timedelta(ev[col], unit="min")
    summary = {"gauge": row.sensor_id, "short": row.short, "chainage_km": row.chainage_km,
               "points": len(d), "rms_m": float(np.sqrt(np.mean(d ** 2))),
               "p95_abs_m": float(np.percentile(np.abs(d), 95)), "max_abs_m": float(np.abs(d).max()),
               **event_stats(ev),
               "pred_lag_min": pred_m.lag_min, "guess_lag_min": guess_m.lag_min}
    return summary, ev, {"ev": page_events(ev)}


def page_events(ev):
    """Matched high and low waters for the page: predicted time (whole minutes since
    REF; the page counts an event in a window by it), kind, timing error, height error
    (whole mm) and range ratio."""
    e = ev if not ev.empty else pd.DataFrame(columns=["pred_time", "kind", "dt_min", "dh_m", "range_ratio"])
    return {
        "t": [int(round(x)) for x in minutes(e.pred_time)],
        "kind": "".join(k[0] for k in e.kind),           # "H" / "L"
        # Whole minutes against readings; 0.1 min between the models (already rounded).
        "dt": [int(x) if float(x).is_integer() else float(x) for x in e.dt_min],
        "dh_mm": [int(round(x * 1000)) for x in e.dh_m],
        "rr": [None if np.isnan(x) else round(float(x), 4) for x in e.range_ratio],
    }


def model_entry(m):
    """A model's values at a gauge for the page, full precision (so the page's heights
    match heights() here), or None (no predictions above Kholo Creek)."""
    if m is None or np.isnan(m.lag_min):
        return None
    return {k: float(m[k]) for k in MODEL_COLS}


def page_gauge(row, pred_m, guess_m, times, meas, floor, step_cm, fits):
    """One gauge's entry in the page data: both models, the readings (minutes since
    REF as differences, whole mm), the floor, the guess details, and the fits per pair
    (fits: {pair: {offset_m, ev}}; 'mg' left out where the guesses are the same as
    the predictions, so the page reuses 'mp').

    The page works out residuals and statistics for whichever window and pair are
    chosen, from these alone (the Stats block in web/compare_template.html;
    check_parity.py checks it reproduces this script's summaries over all the data).
    """
    t = np.round(minutes(times)).astype(int)
    mm = np.round(meas * 1000).astype(int)
    if np.abs(mm / 1000 - meas).max() > 1e-9:
        raise SystemExit(f"{row.sensor_id}: readings are not whole mm")
    return {
        "id": row.sensor_id, "short": row.short, "name": row["name"],
        "km": round(float(row.chainage_km), 2), "datum": row.datum,
        "P": model_entry(pred_m), "G": model_entry(guess_m), "same": bool(row.same),
        "guess_ids": list(row.guess_ids), "in_sample": row.in_sample,
        "lat_ahd": {"v": round(float(row.lat_ahd_m), 3), "src": row.lat_ahd_src},
        "floor_m": floor,
        # Readings at or below this are left out (None: no floor).
        "floor_cut_m": floor + FLOOR_MARGIN_M if floor is not None else None,
        "step_cm": step_cm,
        # None where MSQ publishes none (above Kholo Creek).
        "pub_hw_lag_min": None if np.isnan(row.lag_hw_min) else float(row.lag_hw_min),
        "pub_lw_lag_min": None if np.isnan(row.lag_lw_min) else float(row.lag_lw_min),
        "t0": int(t[0]), "dt": np.diff(t).tolist(), "mm": mm.tolist(),
        "fits": fits,
    }


# --- Output ------------------------------------------------------------------------

def fmt(v, spec, missing="-"):
    return missing if v is None or (isinstance(v, float) and np.isnan(v)) else format(v, spec)


def print_summary(s):
    print(f"\n{'gauge':12} {'km':>5} {'n':>6} {'step':>4} {'LAT-AHD':>7} {'rms':>5} {'p95':>5}  "
          f"{'HW dt (n)':>12} {'LW dt (n)':>12} {'HW dh':>6} {'LW dh':>6} "
          f"{'range':>10}  {'lag: model':>10} {'pub HW/LW':>9} {'meas HW/LW':>10}")
    for _, r in s.iterrows():
        datum = (fmt(r.lat_below_ahd_m, ".2f") + ("g" if r.datum == "LGH" else "") if r.datum != "LAT"
                 else f"({fmt(r.bar_mean_resid_m, '+.2f')})")
        if not np.isnan(r.floor_m):
            datum += "*"
        print(f"{r.short:12} {r.chainage_km:5.1f} {r.readings:6d} {r.step_cm:3.1f}c {datum:>7} "
              f"{r.rms_m:5.2f} {r.p95_abs_m:5.2f}  "
              f"{fmt(r.hw_dt_min, '+5.0f'):>5}±{fmt(r.hw_dt_sd, '<3.0f'):3} ({r.n_hw:d}) "
              f"{fmt(r.lw_dt_min, '+5.0f'):>5}±{fmt(r.lw_dt_sd, '<3.0f'):3} ({r.n_lw:d}) "
              f"{fmt(r.hw_dh_m, '+6.2f'):>6} {fmt(r.lw_dh_m, '+6.2f'):>6} "
              f"{fmt(r.range_ratio, '5.2f'):>5} ({r.n_range:2d})  "
              f"{r.model_lag_min:10.0f} {r.pub_hw_lag_min:4.0f}/{r.pub_lw_lag_min:<4.0f} "
              f"{fmt(r.meas_hw_lag_min, '5.0f'):>5}/{fmt(r.meas_lw_lag_min, '<4.0f')}")
    print("\nLAT-AHD: fitted, metres LAT lies below AHD (g: below the gauge's own zero, LGH; "
          "Bar: mean measured - predicted, i.e. weather).\ndt: measured minus predicted time, minutes (+ = later). "
          "dh: height error at HW/LW, m.\nrange: measured / predicted range of each rise "
          "or fall. Lags in minutes after the Bar.")
    for _, r in s[s.floor_m.notna()].iterrows():
        print(f"* {r.short}: reads no lower than about {r.floor_m:.2f} m {r.datum} (sensor dry at "
              f"low water?); readings near it and the low waters below it are left out.")


def print_gp(s):
    """Guesses vs predicted: the printout (differences are guess - predicted)."""
    print(f"{'gauge':12} {'km':>5} {'rms':>5} {'p95':>5} {'max':>5}  {'HW dt (n)':>12} {'LW dt (n)':>12} "
          f"{'HW dh':>6} {'LW dh':>6} {'range':>10}  {'lag: pred':>9} {'guess':>6}")
    for _, r in s.iterrows():
        print(f"{r.short:12} {r.chainage_km:5.1f} {r.rms_m:5.3f} {r.p95_abs_m:5.3f} {r.max_abs_m:5.3f}  "
              f"{fmt(r.hw_dt_min, '+5.1f'):>5}±{fmt(r.hw_dt_sd, '<4.1f'):4} ({r.n_hw:d}) "
              f"{fmt(r.lw_dt_min, '+5.1f'):>5}±{fmt(r.lw_dt_sd, '<4.1f'):4} ({r.n_lw:d}) "
              f"{fmt(r.hw_dh_m, '+6.3f'):>6} {fmt(r.lw_dh_m, '+6.3f'):>6} "
              f"{fmt(r.range_ratio, '5.3f'):>5} ({r.n_range:2d})  {r.pred_lag_min:9.1f} {r.guess_lag_min:6.1f}")
    print("Guess minus predicted; gauges where the guesses are the predictions are left out.")


def build_payload(gauges_page, bar, bar_msl, readings, ref, guesses, built=None):
    """Everything the page needs (becomes DATA in web/compare_template.html)."""
    first, last = readings.time.min(), readings.time.max()
    # The Bar series the page's model reads: the readings' span plus a day each side,
    # ample for the largest lag (Moggill, about 2.5 h).
    b = bar[first.floor("D") - pd.Timedelta(days=1): last.ceil("D") + pd.Timedelta(days=1)]
    bar_mm = np.round(b.values * 1000).astype(int)
    meta = {
        "ref_time": REF.strftime("%Y-%m-%dT%H:%M"),   # reading times count minutes from this
        "first_day": f"{first:%Y-%m-%d}", "last_day": f"{last:%Y-%m-%d}",
        "last_reading": f"{last:%Y-%m-%dT%H:%M}",
        "source": ref,
    }
    if built is not None:
        meta["built"] = built.strftime("%Y-%m-%dT%H:%M")
    return {
        "meta": meta,
        "model": {"bar_start": b.index[0].strftime("%Y-%m-%dT%H:%M"), "bar_step_min": 10,
                  "bar_mm": bar_mm.tolist(), "bar_msl_m": bar_msl, **range_payload(b)},
        "gauges": gauges_page,
        # The guesses behind the guess model at the gauges, for the page's tooltips.
        "guesses": {i: {"value": float(guesses.loc[i, "value"]),
                        "unit": "" if pd.isna(guesses.loc[i, "unit"]) else guesses.loc[i, "unit"],
                        "place": guesses.loc[i, "place"], "status": guesses.loc[i, "status"],
                        "not_a_test_text": guesses.loc[i, "not_a_test_text"]}
                    for i in sorted({i for g in gauges_page for i in g["guess_ids"]})},
        "pairs": PAIRS,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ref", default="origin/gauge-data",
                    help="git ref holding the readings (default: origin/gauge-data; "
                         "run 'git fetch origin gauge-data' first for the latest)")
    ap.add_argument("--since", help="first day to include, e.g. 2026-11-10 (AEST)")
    ap.add_argument("--until", help="last day to include, e.g. 2026-11-25 (AEST)")
    ap.add_argument("--out", default=str(HERE / "output" / "compare.html"),
                    help="page to write (default: output/compare.html; compare.html on the website)")
    ap.add_argument("--template", default=str(HERE / "web" / "compare_template.html"),
                    help="page template with the /*__DATA__*/null marker (default: web/)")
    ap.add_argument("--csv-dir", default=str(HERE / "output" / "compare"),
                    help="where to write summary*.csv and events*.csv (default: output/compare)")
    ap.add_argument("--json", help="also write the page data, plus this script's summary, "
                                   "to this JSON file (check_parity.py uses it)")
    ap.add_argument("--stamp", action="store_true",
                    help="show on the page when it was built (AEST); the website uses it")
    args = ap.parse_args()

    st = load_stations(DATA / "stations.csv")
    bar_msl = float(st.loc[st.chainage_km == 0, "msl_m"].iloc[0])
    bar = load_bars(sorted(DATA.glob("bar_*_10min.csv")))
    guesses = load_guesses(DATA / "guesses.csv")
    meta, pred, guess = gauge_list(st, guesses)

    bar_readings = read_branch(args.ref, "msq_bar")
    bar_1min = bar_readings.dropna(subset=["value_m"])      # all of it, for free_timing
    # The Bar reads every minute; every 5th minute is plenty for the fits and the page,
    # and matches the council gauges' 5-minute slots.
    bar_readings = bar_readings[bar_readings.time.dt.minute % 5 == 0]
    readings = pd.concat([read_branch(args.ref, "bcc"), bar_readings,
                          bom_readings(args.ref)])
    if args.since:
        readings = readings[readings.time >= pd.Timestamp(args.since)]
        bar_1min = bar_1min[bar_1min.time >= pd.Timestamp(args.since)]
    if args.until:
        readings = readings[readings.time < pd.Timestamp(args.until) + pd.Timedelta(days=1)]
        bar_1min = bar_1min[bar_1min.time < pd.Timestamp(args.until) + pd.Timedelta(days=1)]
    # Keep readings the predictions cover, with a day's margin for the largest lag.
    readings = readings[(readings.time >= bar.index[0] + pd.Timedelta(days=1)) &
                        (readings.time <= bar.index[-1] - pd.Timedelta(days=1))]
    readings = readings.dropna(subset=["value_m"])
    # Guesses vs predicted is worked out over the readings' whole days, as the page's
    # periods are.
    day_a = readings.time.min().floor("D")
    day_b = readings.time.max().floor("D") + pd.Timedelta(days=1)

    summaries = {k: [] for k in PAIRS}
    events = {k: [] for k in PAIRS}
    page = []
    floors = {}
    for i, g in meta.iterrows():
        if (readings.gauge == g.sensor_id).sum() < 50:
            print(f"{g.short}: too few readings, skipped")
            continue
        p_m, g_m = pred.loc[i], guess.loc[i]
        has_pred = not np.isnan(p_m.lag_min)
        fits = {}
        if has_pred:
            s, ev, fits["mp"], (floor, step) = analyse(g, p_m, readings, bar, bar_msl)
            summaries["mp"].append(s)
            events["mp"].append(ev)
        if not g.same:
            s, ev, fits["mg"], (floor, step) = analyse(g, g_m, readings, bar, bar_msl, guess=True)
        else:                                   # where the same, the mp results stand
            s = dict(s, guess=True, guess_lat_below_ahd_m=-float(g.lat_ahd_m))
        summaries["mg"].append(s)
        events["mg"].append(ev)
        if has_pred and not g.same:
            s, ev, fits["gp"] = analyse_gp(g, p_m, g_m, bar, bar_msl, day_a, day_b)
            summaries["gp"].append(s)
            events["gp"].append(ev)
        floors[g.sensor_id] = floor
        r = readings[readings.gauge == g.sensor_id]
        page.append(page_gauge(g, p_m if has_pred else None, g_m, pd.DatetimeIndex(r.time),
                               r.value_m.values, floor, step, fits))
    if not summaries["mp"]:
        raise SystemExit("No gauge has enough readings in that period.")
    summary = {k: pd.DataFrame(v) for k, v in summaries.items()}
    for k, label in PAIRS.items():
        print(f"\n=== {label} ===")
        (print_gp if k == "gp" else print_summary)(summary[k])

    out = Path(args.csv_dir)
    out.mkdir(parents=True, exist_ok=True)
    # F8: high and low water timed from the readings alone (not on the page).
    free, free_ev = free_timing(meta, readings, bar_1min, bar, floors)
    free.to_csv(out / "summary_free.csv", index=False, float_format="%.3f")
    free_ev.to_csv(out / "events_free.csv", index=False, float_format="%.3f", date_format="%Y-%m-%d %H:%M")
    print("\n=== timed from the readings alone (F8): delay after the Bar's measured turn, min ===")
    for r in free.itertuples():
        print(f"{r.short:18} HW {fmt(r.hw_delay_min, '6.1f')} ({r.n_hw:2d})  LW {fmt(r.lw_delay_min, '6.1f')} ({r.n_lw:2d})"
              f"  gap {fmt(r.gap_min, '+5.1f')} ± {fmt(r.gap_2se_min, '3.1f')}  MSQ gap {r.pub_gap_min:+5.1f}")
    # F14 (item 26): Moggill to Colleges Crossing, measured and guessed (not on the page).
    slope_pairs(meta, guess, readings, bar, bar_msl, GUESS_FLOOR_M, low_flow_days(args.ref)).to_csv(
        out / "slope.csv", index=False, float_format="%.3f", date_format="%Y-%m-%d %H:%M")
    for k, suffix in [("mp", ""), ("mg", "_guess"), ("gp", "_gp")]:
        summary[k].to_csv(out / f"summary{suffix}.csv", index=False, float_format="%.3f")
        e = [x for x in events[k] if not x.empty]
        (pd.concat(e, ignore_index=True) if e else pd.DataFrame()).to_csv(
            out / f"events{suffix}.csv", index=False, float_format="%.3f", date_format="%Y-%m-%d %H:%M")

    built = pd.Timestamp.now(tz=BRISBANE).tz_localize(None) if args.stamp else None
    payload = build_payload(page, bar, bar_msl, readings, args.ref, guesses, built)
    write_html(payload, args.template, args.out)
    print(f"\nWrote {args.out}, and summary*.csv, events*.csv in {out}")
    if args.json:
        payload["summary"] = {k: json.loads(v.to_json(orient="records")) for k, v in summary.items()}
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(to_json(payload))
        print("Wrote", args.json)


if __name__ == "__main__":
    main()
