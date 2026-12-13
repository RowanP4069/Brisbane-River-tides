#!/usr/bin/env python3
"""Brisbane River predicted tide explorer.

Pipeline:
  Brisbane Bar 10-min predictions
  -> points along the river centreline (data/centreline.csv), every 500 m by default
  -> lag, ratio and MSL at each point, interpolated along chainage from the
     secondary-port stations (data/stations.csv)
  -> absolute height per point per frame over the window (48 h by default), for the
     --json reference
  -> output/index.html: web/predictions_template.html with the data inlined
     (3D map of bars + linked profile; open it from disk in a normal browser). The
     page gets the whole Bar series and each point's lag, ratio and MSL, and works
     out the heights itself for whichever day the viewer picks (check_parity.py
     checks it matches the heights here).

Tide model (secondary-port method):
    height(x, t) = MSL(x) + ratio(x, R) * (Bar(tau) - MSL_Bar),  tau = t - lag(x, tau)
MSL_Bar is the Brisbane Bar row's msl_m in stations.csv (1.32 m), not a mean of
the Bar file. At the Bar (lag 0, ratio 1) this returns the Bar prediction exactly.
lag(x, tau) (roadmap item 4): MSQ publishes a high-water and a low-water time
difference for each place. The lag is the place's HW lag at the Bar's high water and
its LW lag at the Bar's low water, on a half-cosine in time between (bar_lag), so each
place's high and low water fall at MSQ's published times. tau is found by fixed-point
steps (bar_times). Between turning points the curve is the project's choice: MSQ
publishes only the turning points.
ratio(x, R) (roadmap item 5): R is the Bar's range of the rise or fall under way at
t - lag(x), and the ratio lies on the straight line through the place's neap ratio
at the Bar's neap range and its spring ratio at the Bar's spring range (ratio_at).
Where MSQ publishes one ratio (Pinkenba to Indooroopilly) the two are equal, so the
ratio is constant there, as before.

IMPORTANT: heights are on each station's LOCAL LAT datum. They can be shown
per point but must not be differenced between points (see data/README.md).
Excludes freshwater flow, wind, surge and dam releases. Anything derived from
the heights (rising/falling, rate, slope) is a direction proxy, not a current.

Usage:
  python river_tides.py --start 2026-11-08            # uses every data/bar_YYYY_10min.csv
  python river_tides.py --csv OTHER.csv --start ...   # different Bar file(s)
  python river_tides.py --start ... --json output/check.json   # also dump the data
  python river_tides.py --stamp                       # as the hosted page is built

Sources: see data/README.md.
"""
import argparse
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import rivers

# Default paths are relative to this script, so it works from any current folder.
HERE = Path(__file__).parent
DATA = HERE / "data"

# All times are Brisbane local (AEST, UTC+10, no daylight saving). "Now" is taken in
# this zone so a machine on another clock (e.g. a UTC build server) gets the same day.
BRISBANE = "Australia/Brisbane"

# Roadmap item 5: the ratio varies with the size of the tide. The Bar's spring range
# (MHWS - MLWS, 2.22 - 0.42) and neap range (MHWN - MLWN, 1.84 - 0.81), MSQ 2027
# planes; each station's ratio_spring and ratio_neap in stations.csv are its own
# spring and neap ranges divided by these.
BAR_SPRING_RANGE_M = 1.80
BAR_NEAP_RANGE_M = 1.03
# The Bar's range (0.38 to 2.58 m in 2026-27) is held within these limits before the
# ratio is read off the spring-neap line, so the line is extended this far and no
# further. Chosen from the compare_gauges.py before/after test (data/README.md).
RANGE_CLIP_M = (0.7, 2.2)
# Columns interpolated along the river from the stations (add_corrections).
# lag_min (the mean of the HW and LW lags) is shown on the pages; the model reads
# lag_hw_min and lag_lw_min (item 4).
MODEL_COLS = ["lag_min", "lag_hw_min", "lag_lw_min", "ratio", "ratio_spring", "ratio_neap", "msl_m"]
# Item 4: fixed-point steps that find the Bar time a place reads (bar_times). Each step
# shrinks the error by at least LAG_CONTRACTION_MAX (checked), so 8 steps leave well
# under a millisecond.
LAG_STEPS = 8
LAG_CONTRACTION_MAX = 0.5


# --- Inputs ----------------------------------------------------------------------

def load_bars(paths):
    """Brisbane Bar predictions from one or more yearly files, joined in time order.

    The files must join without a gap or overlap (checked after joining), so a
    window can run across New Year.
    """
    return check_steps(pd.concat([load_bar(p) for p in paths]).sort_index(),
                       ", ".join(str(p) for p in paths))


def load_bar(path):
    """Brisbane Bar predictions as a time-indexed Series (metres above LAT).

    Expects the data.qld.gov.au interval CSV: columns _id, Date, Time, Ind, Reading.
    Only Date, Time and Reading are used (_id is a row number; Ind is 9 on every row
    and its meaning is undocumented, see data/README.md).
    Times are AEST (UTC+10, no daylight saving), kept as naive local time.

    Stops with an error if the readings are not a continuous 10-minute series:
    later steps interpolate between samples and would silently bridge a gap.
    """
    # utf-8-sig strips the byte-order mark the file starts with.
    df = pd.read_csv(path, encoding="utf-8-sig")
    df.columns = [c.strip().lower() for c in df.columns]
    stamp = df["date"].astype(str).str.strip() + " " + df["time"].astype(str).str.strip()
    t = pd.to_datetime(stamp, dayfirst=True)       # dayfirst: Australian DD/MM/YYYY
    # errors="coerce" turns unreadable values into NaN; dropna removes them, and
    # check_steps() then reports the hole they leave.
    s = pd.Series(pd.to_numeric(df["reading"], errors="coerce").values, index=t)
    return check_steps(s.dropna().sort_index(), path)


def check_steps(s, label):
    """Return s unchanged if every step is exactly 10 minutes; otherwise stop."""
    steps = s.index.to_series().diff().dropna()
    bad = steps[steps != pd.Timedelta(minutes=10)]
    if not bad.empty:
        raise SystemExit(f"{label}: {len(bad)} step(s) are not 10 min, first ending at "
                         f"{bad.index[0]} ({bad.iloc[0]}). Missing or duplicate readings?")
    return s


def load_stations(path, river=rivers.DEFAULT):
    """Stations with complete lag, ratio, MSL and chainage, ordered mouth -> upstream.

    The model reads name, chainage_km, lag_hw_min, lag_lw_min, ratio_spring,
    ratio_neap and msl_m (item 4: MSQ's high- and low-water lags, since 2026-11-30);
    lag_min (their mean) and ratio (the mean, or MSQ's published ratio) are shown on
    the pages. The other columns (lat, lon, range_m, note) are reference only. A row
    without lag_hw_min or lag_lw_min takes lag_min for it.
    Only the given river's rows are used (column river; blank = brisbane). A file
    without ratio_spring or ratio_neap (or a blank one) takes ratio for it.
    """
    st = rivers.only(pd.read_csv(path), river)
    for col in ["ratio_spring", "ratio_neap"]:
        st[col] = st[col].fillna(st.ratio) if col in st else st.ratio
    for col in ["lag_hw_min", "lag_lw_min"]:
        st[col] = st[col].fillna(st.lag_min) if col in st else st.lag_min
    need = ["chainage_km", "lag_min", "ratio", "msl_m"]
    # Mt Crosby Weir is expected here: it is not in the MSQ tables, so its row is blank.
    skipped = st[st[need].isna().any(axis=1)].name.tolist()
    if skipped:
        print("Skipped (incomplete row):", ", ".join(skipped))
    # kind="stable" keeps rows with equal chainage in file order (default sort may not).
    st = st.dropna(subset=need).sort_values("chainage_km", kind="stable").reset_index(drop=True)
    # Boat Passage and the Bar share chainage 0 with identical values. np.interp needs
    # x to increase, so keep one row per chainage: the first in the file, i.e. the Bar.
    return st.drop_duplicates(subset="chainage_km", keep="first").reset_index(drop=True)


def sample_centreline(path, step_km, end_km):
    """Points every step_km along the centreline from 0 to end_km (end included).

    lon/lat are interpolated linearly between centreline vertices by chainage, so each
    point lies exactly on the centreline polyline. How closely that follows the real
    river depends on the centreline itself (vertices typically ~100 m apart).
    """
    cl = pd.read_csv(path)
    # np.arange stops BEFORE end_km, so add end_km as a final point unless the last
    # step already landed on it. 1e-9 absorbs floating-point error in the steps.
    ch = np.arange(0.0, end_km, step_km)
    if end_km - ch[-1] > 1e-9:
        ch = np.append(ch, end_km)          # finish exactly at the last station
    lon, lat = lonlat_at(cl, ch)
    return pd.DataFrame({"chainage_km": np.round(ch, 3), "lon": lon, "lat": lat})


def lonlat_at(cl, chainage_km):
    """lon, lat of the centreline cl at the given chainage(s), by linear interpolation
    between its vertices. Shared by the model points and the station labels so both
    are placed the same way."""
    return (np.interp(chainage_km, cl.chainage_km, cl.lon),
            np.interp(chainage_km, cl.chainage_km, cl.lat))


# --- Model -----------------------------------------------------------------------

def add_corrections(pts, st):
    """Interpolate lag, ratio and MSL from the stations onto each point.

    Adds the columns to pts itself (and returns it, for readability at the call site).
    np.interp needs st.chainage_km strictly increasing; load_stations guarantees it.

    ASSUMPTION: each varies linearly along the river between stations.
    Points beyond the last station would take its values; sample_centreline stops there.
    NOTE: this is where the published lag reversal enters the model. Between
    Indooroopilly (km 37.6, 92.5 min) and Seventeen Mile Rocks (km 44.7, 80 min) the
    interpolated lag falls going upstream (see data/README.md, Known limitations).
    """
    for col in MODEL_COLS:
        pts[col] = np.interp(pts.chainage_km, st.chainage_km, st[col])
    return pts


def station_table(river=rivers.DEFAULT, stations_path=DATA / "stations.csv"):
    """The stations a river's lag, ratio and MSL are interpolated between, by km on
    that river (columns name, chainage_km, lag_min, ratio, msl_m and, for the
    Brisbane, the rest of stations.csv). For a branch: a first row at km 0 with the
    parent's interpolated values at the confluence, then the branch's own stations.
    Shared by this page, the report page and build_results.py, so they agree."""
    st = load_stations(stations_path)
    if river == rivers.DEFAULT:
        return st
    row = rivers.load()[river]
    conf_km = float(row["confluence_km"])
    bst = load_stations(stations_path, river=river)
    if bst.empty:
        raise SystemExit(f"{river}: no complete stations in {stations_path}")
    conf = {"name": f"Confluence (Brisbane km {conf_km:g})", "chainage_km": 0.0}
    conf.update({c: float(np.interp(conf_km, st.chainage_km, st[c])) for c in MODEL_COLS})
    return pd.concat([pd.DataFrame([conf]), bst[list(conf)]], ignore_index=True)


def branch_points(river, st_parent, stations_path, spacing_km):
    """Model points along a branch of the Brisbane (roadmap item 19), km 0 at the
    confluence, up to the branch's last MSQ station (the 14 Nov rule: no prediction
    above it). Returns (points, the branch's stations, its centreline path).

    ASSUMPTION: lag, ratio and MSL vary linearly along the branch from the parent's
    values at the confluence (interpolated along the parent as usual) to the branch's
    stations. For the Bremer that is Brisbane km 70.05 (lag ~150 min) to Warrego
    Highway Bridge, Bremer km 5.3 (162.5 min, derived ratio 1.21, MSL 1.21).
    """
    table = station_table(river, stations_path)
    bst = load_stations(stations_path, river=river)
    path = DATA / rivers.load()[river]["centreline"]
    pts = add_corrections(sample_centreline(path, spacing_km, float(bst.chainage_km.max())), table)
    return pts, bst, path


def bar_turns(bar):
    """The Bar's turning points (items 4 and 5): (t, height_m, is_hw).

    A turning point is a reading where the series changes direction; over a flat
    stretch (equal readings) the direction before it is carried on, so the turn falls
    on its last reading. is_hw: the series rose into it. Checked on the 2026-27
    predictions: 2822 turning points, 5 to 7.5 h apart (no spurious small wiggles).
    """
    v = bar.to_numpy(float)
    s = np.sign(np.diff(v))
    nz = np.flatnonzero(s)
    s = s[nz[np.maximum(np.searchsorted(nz, np.arange(len(s)), side="right") - 1, 0)]]
    tp = np.flatnonzero(s[1:] != s[:-1]) + 1
    return bar.index[tp], v[tp], s[tp - 1] > 0


def bar_ranges(bar):
    """The Bar's range of each whole rise and fall, placed at its middle (item 5).

    Returns (mid, range_m): mid a DatetimeIndex halfway between the low and high water
    that bound it (bar_turns), range_m the height difference between them. The
    part-cycles before the first and after the last turning point are not used.
    Ranges 0.38 to 2.58 m in 2026-27.
    """
    t, v, _ = bar_turns(bar)
    return t[:-1] + (t[1:] - t[:-1]) / 2, np.abs(np.diff(v))


def hw_weight(tau_sec, turn_sec, turn_hw):
    """1 at the Bar's high waters, 0 at its low waters, on a half-cosine in time between
    them (item 4), held at the first and last turning point. Times in seconds on one
    clock. The cosine is flat at each turn, so the lag changes slowest where the curve
    turns and keeps the shape of high and low water."""
    n = len(turn_sec)
    i = np.clip(np.searchsorted(turn_sec, tau_sec, side="right") - 1, 0, n - 2)
    a, b = turn_sec[i], turn_sec[i + 1]
    f = np.clip((tau_sec - a) / (b - a), 0.0, 1.0)
    wa, wb = turn_hw[i].astype(float), turn_hw[i + 1].astype(float)
    return wa + (wb - wa) * (1 - np.cos(np.pi * f)) / 2


def bar_times(frame_sec, lag_hw_min, lag_lw_min, turn_sec, turn_hw):
    """The Bar time (s) each point reads at each frame (item 4): tau = t - lag(tau),
    lag(tau) = LW lag + (HW lag - LW lag) * hw_weight(tau). Returns [frame, point].

    Found by LAG_STEPS fixed-point steps from the mean lag. A step shrinks the error by
    at most max|HW - LW lag| * pi / 2 / the shortest rise or fall (about 0.13 with
    MSQ's 25 min and the Bar's 5 h); refused above LAG_CONTRACTION_MAX. Where the two
    lags are equal it is t - lag exactly, as before item 4.
    """
    hw = np.asarray(lag_hw_min, float)[None, :] * 60
    lw = np.asarray(lag_lw_min, float)[None, :] * 60
    d = hw - lw
    gap = np.diff(turn_sec).min() if len(turn_sec) > 1 else np.inf
    k = np.abs(d).max(initial=0) * np.pi / 2 / gap
    if k > LAG_CONTRACTION_MAX:
        raise SystemExit(f"HW and LW lags differ by up to {np.abs(d).max() / 60:.0f} min: "
                         f"too much for the Bar's {gap / 3600:.1f} h rises and falls")
    t = np.asarray(frame_sec, float)[:, None]
    tau = t - (lw + hw) / 2
    if not np.any(d):
        return t - lw
    for _ in range(LAG_STEPS):
        tau = t - (lw + d * hw_weight(tau, turn_sec, turn_hw))
    return tau


def ratio_at(ratio_spring, ratio_neap, bar_range_m):
    """The ratio for a Bar range (item 5): on the straight line through the neap ratio
    at BAR_NEAP_RANGE_M and the spring ratio at BAR_SPRING_RANGE_M, with the range
    held within RANGE_CLIP_M first. Works on numbers or numpy arrays."""
    r = np.clip(bar_range_m, *RANGE_CLIP_M)
    return ratio_neap + (ratio_spring - ratio_neap) * (r - BAR_NEAP_RANGE_M) / (
        BAR_SPRING_RANGE_M - BAR_NEAP_RANGE_M)


def range_payload(bar):
    """The Bar ranges for a page's model block (as bar_ranges, for the same Bar
    series the page gets): each mid time as whole minutes after the series' first
    reading, each range in whole mm (exact: the readings are whole mm), and the
    constants ratio_at() uses."""
    mid, rng = bar_ranges(bar)
    t = ((mid - bar.index[0]) / pd.Timedelta(minutes=1)).to_numpy(float)
    if np.abs(t - np.round(t)).max(initial=0) > 1e-9:
        raise SystemExit("Bar range mid times are not whole minutes")
    tt, _, hw = bar_turns(bar)
    tt = ((tt - bar.index[0]) / pd.Timedelta(minutes=1)).to_numpy(float)
    return {"range_t_min": np.round(t).astype(int).tolist(),
            "range_mm": np.round(rng * 1000).astype(int).tolist(),
            # Item 4: the Bar's turning points, minutes after its first reading, and
            # which are high waters (1) and low waters (0), for hw_weight().
            "turn_t_min": np.round(tt).astype(int).tolist(),
            "turn_hw": hw.astype(int).tolist(),
            "lag_steps": LAG_STEPS,
            "range_neap_m": BAR_NEAP_RANGE_M, "range_spring_m": BAR_SPRING_RANGE_M,
            "range_clip_m": list(RANGE_CLIP_M)}


def heights(bar, frames, pts, bar_msl, ranges=None, turns=None):
    """Absolute height (m above local LAT) as a 2-D array [frame, point].

    For each point, look up the Bar lag minutes earlier (linear interpolation between
    10-minute samples), take its departure from the Bar's MSL, scale it by the
    point's ratio at that moment, and add the point's own MSL.

    The lag (item 4): pts.lag_hw_min at the Bar's high waters, pts.lag_lw_min at its
    low waters, varying between them (bar_times); pts without them use pts.lag_min.
    turns: bar_turns() of a longer Bar series, as ranges (default: from bar).

    The ratio (item 5): pts.ratio_spring and pts.ratio_neap, with the Bar range at the
    same lagged moment, linear in time between the middles of the Bar's rises and
    falls (bar_ranges; held at the ends), through ratio_at(). Changing it smoothly
    from one rise or fall to the next keeps the curve free of steps at high and low
    water. ranges: bar_ranges() of a longer Bar series, so a trimmed bar gives the
    same ratios as the page (default: worked out from bar). pts without ratio_spring
    and ratio_neap (or with them blank) keeps pts.ratio throughout.

    Linear interpolation between 10-minute samples is accurate to under 1 mm here
    (error <= A*w^2*dt^2/8 with amplitude A ~1 m, M2 w = 0.51 rad/h, dt = 1/6 h),
    which is below the mm rounding of the output.
    """
    # np.interp works on plain numbers, not datetimes, so express every time as
    # seconds since the first Bar reading.
    t0 = bar.index[0]
    bar_sec = (bar.index - t0).total_seconds().values
    frame_sec = (frames - t0).total_seconds().values
    anomaly_bar = bar.values - bar_msl

    # want[f, p] = time (s) at which the Bar must be read for frame f at point p.
    # MINUS the lag: the tide reaches upstream later, so a point now shows what the
    # Bar showed lag minutes ago.
    # The [:, None] / [None, :] pairs make numpy build the full grid in one step.
    if {"lag_hw_min", "lag_lw_min"} <= set(pts.columns):
        lag_hw = pts.lag_hw_min.fillna(pts.lag_min).to_numpy(float)
        lag_lw = pts.lag_lw_min.fillna(pts.lag_min).to_numpy(float)
    else:
        lag_hw = lag_lw = pts.lag_min.to_numpy(float)
    tt, _, thw = bar_turns(bar) if turns is None else turns
    want = bar_times(frame_sec, lag_hw, lag_lw, (tt - t0).total_seconds().to_numpy(float), thw)
    max_lag = float(max(lag_hw.max(), lag_lw.max()))
    # left/right=NaN: a time outside the Bar data gives NaN instead of the edge value.
    anomaly = np.interp(want.ravel(), bar_sec, anomaly_bar,
                        left=np.nan, right=np.nan).reshape(want.shape)
    if np.isnan(anomaly).any():
        # Say which end is short. main() has already trimmed bar to the window +/- 1 day,
        # so whichever edge falls inside that margin is the edge of the CSV itself.
        need_from = frames[0] - pd.Timedelta(minutes=max_lag)
        why = []
        if need_from < bar.index[0]:
            why.append(f"needs Bar data from {need_from:%Y-%m-%d %H:%M} (upstream points "
                       f"read up to {max_lag:.0f} min earlier), but the CSV "
                       f"starts {bar.index[0]:%Y-%m-%d %H:%M}")
        if frames[-1] > bar.index[-1]:
            why.append(f"ends {frames[-1]:%Y-%m-%d %H:%M} (the last frame is included), "
                       f"but the CSV ends {bar.index[-1]:%Y-%m-%d %H:%M}")
        raise SystemExit("Window " + "; and ".join(why or ["is not covered by the Bar data"])
                         + ". Adjust --start/--hours, or add that year's CSV "
                           "(fetch_bar.py --year YYYY).")
    ratio = pts.ratio.to_numpy(float)[None, :]
    if {"ratio_spring", "ratio_neap"} <= set(pts.columns):
        mid, rng = bar_ranges(bar) if ranges is None else ranges
        mid_sec = (mid - t0).total_seconds().to_numpy(float)
        rs = pts.ratio_spring.fillna(pts.ratio).to_numpy(float)[None, :]
        rn = pts.ratio_neap.fillna(pts.ratio).to_numpy(float)[None, :]
        r_bar = np.interp(want.ravel(), mid_sec, rng).reshape(want.shape)
        ratio = ratio_at(rs, rn, r_bar)
    return pts.msl_m.values[None, :] + ratio * anomaly


# --- Output ----------------------------------------------------------------------

def station_labels(st, centreline_path):
    """Station labels placed ON the centreline at each station's chainage.

    The table's lat/lon are rounded to ~1 arc-minute and can sit off the river, so the
    label goes where the model actually puts the station.

    st is the output of load_stations, so Mt Crosby Weir (no data) and Boat Passage
    (merged into the Bar at km 0) get no label.
    """
    cl = pd.read_csv(centreline_path)
    lon, lat = lonlat_at(cl, st.chainage_km)
    # Short form for the profile's x axis: drop anything in brackets.
    short = st.name.str.replace(r"\s*\(.*\)", "", regex=True)
    return [{"name": n, "short": s, "chainage_km": round(float(c), 1),
             "lon": round(float(x), 6), "lat": round(float(y), 6)}
            for n, s, c, x, y in zip(st.name, short, st.chainage_km, lon, lat)]


def ramp_places(path, end_km):
    """Boat ramps from data/ramps.csv inside the predicted reach (km 0 to end_km), for
    the page's Place list. Location references only: name and chainage, as on the
    report page."""
    r = rivers.only(pd.read_csv(path))
    r = r[(r.km >= 0) & (r.km <= end_km)].sort_values("km")
    return [{"name": n, "chainage_km": round(float(k), 2)} for n, k in zip(r.name, r.km)]


def club_places(path, river_ends):
    """Clubs from data/places.csv (item 24) on the predicted reach of each river drawn,
    for the page's Place list: name, km on its river and the river's index on the page.
    river_ends: {river id: (index, last predicted km)}. Landmarks only."""
    if not Path(path).exists():
        return []
    c = pd.read_csv(path)
    c = c[c.kind == "club"].assign(river=lambda d: d.river.map(rivers.norm))
    out = []
    for r in c.sort_values("km").itertuples():
        if r.river in river_ends and 0 <= r.km <= river_ends[r.river][1]:
            out.append({"name": r.name, "chainage_km": round(float(r.km), 2), "river": river_ends[r.river][0]})
    return sorted(out, key=lambda x: (x["river"], x["chainage_km"]))


def build_payload(frames, pts, h, bar_msl, step_min, stations, full_bar, hours,
                  start_is_default, built=None, ramps=(), river_list=None, clubs=()):
    """Everything the page needs, as plain lists (JSON-ready). Becomes DATA in the page.

    The page computes heights itself for whichever day the viewer picks, from "model":
    the whole Bar series (full_bar, in mm) and each point's lag, ratio and MSL at full
    precision, so it matches heights() here (check_parity.py tests that). Python stays
    the source of truth for everything about places; the page only applies the formula.

    "times" and "heights" are this run's window (--start, --hours) worked out by
    heights(). They go into the --json file, as the reference check_parity.py compares
    the page against, but not into the page (write_html leaves them out).

    hours, start_is_default: the page opens on this window length, and on the --start
    day if one was given, otherwise on the viewer's today (Brisbane).
    built: when the page was made, as a naive AEST Timestamp, or None to leave the
    stamp out (the default, so repeat runs give byte-identical output).
    ramps: boat ramps for the page's Place list (see ramp_places).
    river_list: the rivers drawn, Brisbane first (item 19). pts holds every river's
    points, Brisbane's first; pts.river is the index into river_list, pts.chainage_km
    the km on that river, pts.path_km the distance from the Bar along the profile path.

    Rounding in "points" (for display): chainage to 1 m, lon/lat to 6 decimals (~0.1 m),
    lag to 0.1 min, ratio to 4 decimals; "heights" to 1 mm. Finer than the model's
    accuracy. "model" is not rounded; the Bar series is whole mm, as published.
    """
    meta = {
        "start": frames[0].isoformat(),
        "start_is_default": start_is_default,
        "hours": hours,
        "step_min": step_min,
        "timezone": "AEST (UTC+10)",
        "bar_msl_m": bar_msl,
        "datum": "metres above each station's local LAT "
                 "(Queensland Port Datum, assumed; see data/README.md)",
        "model": "MSL(x) + ratio(x, R) * (Bar(tau) - MSL_Bar), tau = t - lag(x, tau), "
                 "lag from the HW lag at the Bar's high water to the LW lag at its low "
                 "water (item 4); R = the Bar's range of the rise or fall under way (item 5)",
    }
    if built is not None:
        meta["built"] = built.strftime("%Y-%m-%dT%H:%M")    # same format as times
    bar_mm = np.round(full_bar.values * 1000).astype(int)
    # The CSVs give metres to 3 decimals, so whole mm lose nothing; check, in case a
    # future file has more decimals.
    if np.abs(bar_mm / 1000 - full_bar.values).max() > 1e-9:
        raise SystemExit("Bar readings are not whole millimetres; the page's mm encoding "
                         "would round them")
    return {
        # The page reads meta.step_min, start, start_is_default, hours and (if present)
        # built. The other fields describe the data for anyone reading the --json file.
        "meta": meta,
        "model": {
            "bar_start": full_bar.index[0].strftime("%Y-%m-%dT%H:%M"),
            "bar_step_min": 10,                         # load_bars() guarantees it
            "bar_mm": bar_mm.tolist(),
            "bar_msl_m": bar_msl,
            # Not rounded (unlike "points"), so the page reproduces heights() exactly.
            "lag_min": pts.lag_min.tolist(),
            "lag_hw_min": pts.lag_hw_min.tolist(),
            "lag_lw_min": pts.lag_lw_min.tolist(),
            "ratio_spring": pts.ratio_spring.tolist(),
            "ratio_neap": pts.ratio_neap.tolist(),
            "msl_m": pts.msl_m.tolist(),
            **range_payload(full_bar),
        },
        # Naive AEST, no seconds. fmtTime() in the template appends ":00" to parse
        # these, so change both together.
        "times": [t.strftime("%Y-%m-%dT%H:%M") for t in frames],
        "stations": stations,
        "ramps": list(ramps),
        "clubs": list(clubs),                        # item 24: landmarks only
        "rivers": river_list or [{"id": "brisbane", "name": "Brisbane River",
                                  "confluence_km": None}],
        "points": {
            "chainage_km": pts.chainage_km.round(3).tolist(),
            "river": (pts.river if "river" in pts else pd.Series(0, index=pts.index)).astype(int).tolist(),
            "path_km": (pts.path_km if "path_km" in pts else pts.chainage_km).round(3).tolist(),
            "lon": pts.lon.round(6).tolist(),
            "lat": pts.lat.round(6).tolist(),
            "lag_min": pts.lag_min.round(1).tolist(),
            "lag_hw_min": pts.lag_hw_min.round(1).tolist(),
            "lag_lw_min": pts.lag_lw_min.round(1).tolist(),
            "ratio": pts.ratio.round(4).tolist(),
            "ratio_spring": pts.ratio_spring.round(4).tolist(),
            "ratio_neap": pts.ratio_neap.round(4).tolist(),
            "msl_m": pts.msl_m.round(3).tolist(),
            # Guesswork page only (item 29): points whose ratios are guessed below Kholo.
            **({"guess_ratio": pts.guess_ratio.astype(bool).tolist()} if "guess_ratio" in pts else {}),
            **({"guess_lag": pts.guess_lag.astype(bool).tolist()} if "guess_lag" in pts else {}),
            # Item 33: each point's LAT in m AHD (the m AHD view).
            **({"lat_ahd_m": pts.lat_ahd_m.round(4).tolist()} if "lat_ahd_m" in pts else {}),
        },
        # heights[frame][point]
        "heights": np.round(h, 3).tolist(),
    }


# --- Sandbox: the Guesswork page (--sandbox) -------------------------------------------
# Above Kholo Creek the project makes no predictions (docs/hypotheses.md). The sandbox
# page carries on to the old weir ruin with GUESSES, each named and dated in
# data/guesses.csv, so they can be looked at and argued with. Nothing here changes the
# model below Kholo, and the normal page is built without any of it.

SANDBOX_END_FEATURE = "weir-ruin"             # the sandbox reach ends at the old weir ruin
# Features labelled on the sandbox map and profile axis (feature_id -> short name), as
# the MSQ stations are below Kholo.
SANDBOX_LABELS = {"bridge-colleges-crossing": "Colleges Crossing", "weir-ruin": "Weir ruin"}
# The sandbox page's <title>, and the tag that keeps it out of search engines.
SANDBOX_TITLE = "Guesswork: Brisbane Bar to the weir ruin"
NOINDEX = '<meta name="robots" content="noindex">'
# Kayak trip planner (roadmap item 10): the same page with a trip panel (--trip), on
# MSQ's predictions (trip.html) or on the guesses (--trip --sandbox, trip-guesses.html).
TRIP_TITLE = "Kayak trip planner: Brisbane River"
TRIP_PAGES = {False: "trip.html", True: "trip-guesses.html"}


def load_trip_guesses(path):
    """data/trip_guesses.csv: the trip planner's named, dated guesses, km/h: tidal
    influence presets (T-influence-<name>) and paddling speeds by boat and paddler
    (T-speed-<boat>-<relaxed|steady|fit>). Checked here so a bad row stops the build."""
    t = pd.read_csv(path, dtype=str).fillna("")
    for col in ["id", "dated", "value", "unit", "label", "basis"]:
        if col not in t:
            raise SystemExit(f"{path}: no column {col}")
    speed = t.id.str.match(r"^T-speed-[a-z]+-(relaxed|steady|fit)$")
    if t.id.duplicated().any() or not (t.id.str.startswith("T-influence-") | speed).all():
        raise SystemExit(f"{path}: ids must be unique, T-influence-<name> or T-speed-<boat>-<relaxed|steady|fit>")
    if (t.unit != "km/h").any():
        raise SystemExit(f"{path}: unit must be km/h")
    vals = pd.to_numeric(t.value, errors="coerce")
    if vals.isna().any() or (vals < 0).any() or (vals > 20).any() or (vals[~speed] > 5).any():
        raise SystemExit(f"{path}: value must be km/h: 0 to 5 for tidal influence, 0 to 20 for speeds")
    return [{"id": r.id, "dated": r.dated, "value": float(v), "label": r.label, "basis": r.basis}
            for r, v in zip(t.itertuples(), vals)]


def _expand_days(s):
    """not_a_test_on: dates separated by ';', each a day or a run 'YYYY-MM-DD..YYYY-MM-DD'."""
    out = []
    for part in [p for p in s.split(";") if p]:
        a, _, b = part.partition("..")
        out += [f"{d:%Y-%m-%d}" for d in pd.date_range(a, b or a, freq="D")] if b else [a]
    return out


# Item 35: how a guess was set (guesses.csv status). Only fitted and extrapolated ones
# have n, pm (half-width of the 95% interval) and sd (tide-to-tide spread).
GUESS_STATUSES = {
    "fitted": "fitted to our gauge data",
    "extrapolated": "fitted to our gauge data, read a little beyond it",
    "held": "held at MSQ's Kholo Creek figure",
    # Item 26: MSQ's figure times a factor fitted lower down (G-carry-*), not fitted here.
    "carried": "MSQ's figure scaled by the difference fitted at Goodna, carried up",
    "survey mark": "from a survey mark",
    "judgement": "judgement from field visits",
}


def load_guesses(path):
    """data/guesses.csv, one row per guess, indexed by id. not_a_test_on becomes a list
    of dates (a guess tuned on a day's data can't count as a test on that day)."""
    g = pd.read_csv(path, dtype={"not_a_test_on": str, "feature_id": str, "place": str, "status": str})
    # As written, for the page's list ("A..B" is a run of days, A to B inclusive).
    g["not_a_test_text"] = g.not_a_test_on.fillna("").str.replace("..", " to ", regex=False).str.replace(";", ", ")
    g["not_a_test_on"] = g.not_a_test_on.fillna("").map(_expand_days)
    g["feature_id"] = g.feature_id.fillna("")
    # Item 35: where the guess is anchored, how it was set, and its uncertainty.
    for col in ["place", "status"]:
        if col not in g:
            raise SystemExit(f"{path}: no column {col}")
        g[col] = g[col].fillna("")
    bad = sorted(set(g.status) - set(GUESS_STATUSES))
    if bad:
        raise SystemExit(f"{path}: unknown status {bad}; use one of {sorted(GUESS_STATUSES)}")
    for col in ["n", "pm", "sd"]:
        if col not in g:
            raise SystemExit(f"{path}: no column {col}")
    fit = g.status.isin(["fitted", "extrapolated"])
    if g.loc[fit, ["n", "pm", "sd"]].isna().any().any() or g.loc[~fit, ["n", "pm", "sd"]].notna().any().any():
        raise SystemExit(f"{path}: n, pm and sd are filled in for fitted and extrapolated guesses only")
    for need in ["G-lag", "G-split", "G-ratio-spring", "G-ratio-neap", "G-datum"]:
        if need not in set(g.id):
            raise SystemExit(f"{path}: no row for {need}")
    if g.id.duplicated().any():
        raise SystemExit(f"{path}: duplicate ids {sorted(set(g.id[g.id.duplicated()]))}")
    # Item 26: G-carry-spring and G-carry-neap come as a pair, at one km; each G-msl-<place>
    # row needs a km.
    carry = g[g.id.isin(["G-carry-spring", "G-carry-neap"])]
    if len(carry) == 1 or (len(carry) == 2 and carry.km.nunique() != 1) or carry.km.isna().any():
        raise SystemExit(f"{path}: G-carry-spring and G-carry-neap must both be there, at the same km")
    if g[g.id.str.startswith("G-msl-")].km.isna().any():
        raise SystemExit(f"{path}: every G-msl-<place> row needs a km")
    return g.set_index("id", drop=False)


def lag_above_kholo(guesses, km, from_km):
    """Guessed HIGH-WATER lag at km above from_km (Kholo Creek), roadmap item 27: G-lag at Kholo
    (MSQ's Kholo high-water lag since item 4; the low-water lag is this plus G-split),
    then the G-lag-<place> rows above Kholo (e.g. G-lag-colleges-crossing), linear in km
    between them and carried on beyond the last one at the same rate as the last stretch
    (Rowan's choice, 2026-11-29; about 182 min at the weir ruin since item 4). Shared by the Guesswork
    page and compare_gauges.py (the guess model at Colleges Crossing, item 30)."""
    rows = guesses[guesses.id.str.startswith("G-lag-")]
    rows = rows[rows.km.astype(float) > from_km + 1e-9].sort_values("km")
    xs = [from_km] + rows.km.astype(float).tolist()
    ys = [float(guesses.loc["G-lag", "value"])] + rows.value.astype(float).tolist()
    km = np.asarray(km, float)
    out = np.interp(km, xs, ys)
    if len(xs) > 1:                     # beyond the last place: the last stretch's rate
        rate = (ys[-1] - ys[-2]) / (xs[-1] - xs[-2])
        out = np.where(km > xs[-1], ys[-1] + rate * (km - xs[-1]), out)
    return out


def msl_anchors(guesses, st, from_km):
    """The mean-level guesses as (km, correction m) anchors, mouth to upstream, starting
    with a 0 (roadmap item 26). Rows G-msl-<place>: how far the mean water level at km
    stands above MSQ's (above from_km, Kholo Creek, above Kholo's, which add_corrections
    holds). The first anchor is 0 at from_km when every row lies above it; otherwise at
    the MSQ station below the two either side of the lowest row (Wacol, for a row at the
    Moggill gauge), as guess_carry ramps in. [] without G-msl rows."""
    rows = guesses[guesses.id.str.startswith("G-msl-")].sort_values("km")
    if rows.empty:
        return []
    a = [(float(r.km), float(r.value)) for r in rows.itertuples()]
    if a[0][0] > from_km + 1e-9:
        lo = from_km
    else:
        below = st[st.chainage_km < a[0][0] - 1e-9].chainage_km
        if len(below) < 2:
            raise SystemExit("guesses.csv: a G-msl row below Kholo needs two MSQ stations below it")
        lo = float(below.iloc[-2])
    return [(lo, 0.0)] + a


def msl_delta(guesses, st, km, from_km):
    """Guessed correction to the mean water level (m) at km (msl_anchors): 0 below the first
    anchor, linear in km between anchors, and carried on beyond the last at the last
    stretch's rate, as the lag is above Kholo (lag_above_kholo). Zeros without G-msl rows."""
    a = msl_anchors(guesses, st, from_km)
    km = np.asarray(km, float)
    if not a:
        return np.zeros_like(km)
    xs, ys = map(list, zip(*a))
    out = np.interp(km, xs, ys)
    rate = (ys[-1] - ys[-2]) / (xs[-1] - xs[-2])
    return np.where(km > xs[-1], ys[-1] + rate * (km - xs[-1]), out)


def apply_guess_msl(pts, guesses, st, from_km):
    """Points take the guessed correction to the mean level (msl_delta, item 26) on msl_m;
    heights stay on each point's own LAT. Returns pts."""
    pts["msl_m"] = pts.msl_m + msl_delta(guesses, st, pts.chainage_km, from_km)
    return pts


def apply_guess_lag_ratio(pts, guesses, from_km):
    """Points above from_km (Kholo Creek) take the guessed lag (lag_above_kholo: G-lag at
    Kholo rising to G-lag-colleges-crossing, item 27), G-ratio-spring and G-ratio-neap
    (the ratio follows the size of each tide, as below Kholo; item 29). Their MSL is
    Kholo Creek's (add_corrections holds the last station's value), to which
    apply_guess_msl adds the guessed correction (item 26), and their heights are on
    Kholo Creek's LAT. ratio (shown on the page) is the mean of the two."""
    above = pts.chainage_km > from_km + 1e-9
    rs, rn = (float(guesses.loc[f"G-ratio-{k}", "value"]) for k in ("spring", "neap"))
    hw = lag_above_kholo(guesses, pts.chainage_km[above], from_km)
    # Item 4 (Rowan, 30 Nov): the high-water lag rises from MSQ's at Kholo to the one
    # fitted at Colleges Crossing; low water keeps MSQ's Kholo difference (G-split), as
    # there are no low waters measured above Kholo.
    lw = hw + float(guesses.loc["G-split", "value"])
    pts.loc[above, "lag_hw_min"], pts.loc[above, "lag_lw_min"] = hw, lw
    pts.loc[above, "lag_min"] = (hw + lw) / 2
    pts.loc[above, "ratio_spring"], pts.loc[above, "ratio_neap"] = rs, rn
    pts.loc[above, "ratio"] = (rs + rn) / 2
    return pts


def guess_ratio_table(guesses, st):
    """The guessed spring and neap ratios below Kholo (roadmap item 29), or None.

    Rows G-neap-<place> and G-spring-<place> in guesses.csv, each with the place's km,
    measured at the council gauges. They replace MSQ's ratio_spring and ratio_neap
    from the MSQ station just below them (lo_km: Cairncross Dock) to the first station
    above them with spring and neap figures of its own (hi_km: Seventeen Mile Rocks, the
    first ** station). Stations between with one published ratio for every tide
    (Indooroopilly) are what the guesses replace, so they are skipped.
    Returns (lo_km, hi_km, table): table has chainage_km, ratio_spring, ratio_neap for
    the two end stations and the guessed places, mouth to upstream.
    """
    rows = {}
    for g in guesses.itertuples():
        for kind in ("neap", "spring"):
            if g.id.startswith(f"G-{kind}-"):
                if pd.isna(g.km):
                    raise SystemExit(f"guesses.csv: {g.id} needs a km")
                rows.setdefault(g.id[len(f"G-{kind}-"):], {})[kind] = (float(g.km), float(g.value))
    if not rows:
        return None
    anchors = []
    for slug, kv in rows.items():
        if set(kv) != {"neap", "spring"} or kv["neap"][0] != kv["spring"][0]:
            raise SystemExit(f"guesses.csv: G-neap-{slug} and G-spring-{slug} must both be there, at the same km")
        anchors.append({"chainage_km": kv["neap"][0], "ratio_spring": kv["spring"][1], "ratio_neap": kv["neap"][1]})
    a = pd.DataFrame(anchors).sort_values("chainage_km")
    below = st[st.chainage_km < a.chainage_km.min() - 1e-9]
    above = st[(st.chainage_km > a.chainage_km.max() + 1e-9)
               & ((st.ratio_spring - st.ratio_neap).abs() > 1e-9)]
    if below.empty or above.empty:
        raise SystemExit("guesses.csv: guessed ratios need an MSQ station below them and one "
                         "with spring and neap figures above them")
    ends = pd.concat([below.iloc[[-1]], above.iloc[[0]]])[["chainage_km", "ratio_spring", "ratio_neap"]]
    table = pd.concat([ends, a]).sort_values("chainage_km").reset_index(drop=True)
    return float(below.chainage_km.iloc[-1]), float(above.chainage_km.iloc[0]), table


def guess_lag_table(guesses, st):
    """The guessed lags below Kholo (roadmap item 32), or None.

    Rows G-lag-<place> in guesses.csv, each with the place's km (measured at council
    gauges). They replace MSQ's lags between the MSQ station just below the first and
    the one just above the last (lo_km, hi_km: Port Office and Wacol since G-lag-st-lucia, item 39c); stations between
    (Indooroopilly, Seventeen Mile Rocks, whose published lags run backwards) are skipped.
    Returns (lo_km, hi_km, table of chainage_km, lag_min, lag_hw_min and lag_lw_min,
    mouth to upstream). A guess is one lag for high and low water (item 4: the gauges
    measure them equal here); the end stations keep MSQ's two, so the lags join them.
    """
    rows = guesses[guesses.id.str.startswith("G-lag-")]
    if rows.km.isna().any():
        raise SystemExit("guesses.csv: every G-lag-<place> row needs a km")
    # Places above the last station (Kholo Creek) belong to the guesses above it
    # (lag_above_kholo, item 27), not to this reach.
    rows = rows[rows.km.astype(float) < st.chainage_km.max() - 1e-9]
    if rows.empty:
        return None
    v = rows.value.astype(float)
    a = pd.DataFrame({"chainage_km": rows.km.astype(float), "lag_min": v,
                      "lag_hw_min": v, "lag_lw_min": v}).sort_values("chainage_km")
    below = st[st.chainage_km < a.chainage_km.min() - 1e-9]
    above = st[st.chainage_km > a.chainage_km.max() + 1e-9]
    if below.empty or above.empty:
        raise SystemExit("guesses.csv: guessed lags need an MSQ station below and above them")
    ends = pd.concat([below.iloc[[-1]], above.iloc[[0]]])[["chainage_km", "lag_min", "lag_hw_min", "lag_lw_min"]]
    table = pd.concat([ends, a]).sort_values("chainage_km").reset_index(drop=True)
    return float(below.chainage_km.iloc[-1]), float(above.chainage_km.iloc[0]), table


def apply_guess_lags(pts, guesses, st):
    """Points strictly between the guessed-lag reach's end stations take the guessed
    lags (guess_lag_table), interpolated along the river. Adds pts.guess_lag. Returns
    (pts, [lo_km, hi_km] or None)."""
    t = guess_lag_table(guesses, st)
    pts["guess_lag"] = False
    if t is None:
        return pts, None
    lo, hi, table = t
    inside = (pts.chainage_km > lo + 1e-9) & (pts.chainage_km < hi - 1e-9)
    for col in ("lag_min", "lag_hw_min", "lag_lw_min"):
        pts.loc[inside, col] = np.interp(pts.chainage_km[inside], table.chainage_km, table[col])
    pts["guess_lag"] = inside
    return pts, [lo, hi]


def lat_in_ahd(pts, st, guesses, from_km):
    """Each point's local LAT in m AHD (roadmap item 33), for the Guesswork page's m AHD
    view: minus stations.csv lat_below_ahd_m (the six MSQ survey marks, docs/
    data-sources.md), linear in km between marks (a guess between them), and G-datum
    above from_km (Kholo Creek), whose heights are on Kholo's LAT."""
    m = st.dropna(subset=["lat_below_ahd_m"]) if "lat_below_ahd_m" in st else st.iloc[:0]
    if len(m) < 2:
        raise SystemExit("stations.csv: lat_below_ahd_m needs at least two survey marks")
    v = -np.interp(pts.chainage_km, m.chainage_km, m.lat_below_ahd_m)
    return np.where(pts.chainage_km > from_km + 1e-9, float(guesses.loc["G-datum", "value"]), v)


def apply_guess_ratios(pts, guesses, st):
    """Points strictly between the guessed reach's end stations take the guessed spring
    and neap ratios (guess_ratio_table), interpolated along the river as the stations'
    are; their lag and MSL stay MSQ's, so heights there are on local LAT as usual.
    Adds pts.guess_ratio (True there). Returns (pts, [lo_km, hi_km] or None)."""
    t = guess_ratio_table(guesses, st)
    pts["guess_ratio"] = False
    if t is None:
        return pts, None
    lo, hi, table = t
    inside = (pts.chainage_km > lo + 1e-9) & (pts.chainage_km < hi - 1e-9)
    for col in ["ratio_spring", "ratio_neap"]:
        pts.loc[inside, col] = np.interp(pts.chainage_km[inside], table.chainage_km, table[col])
    pts.loc[inside, "ratio"] = (pts.ratio_spring + pts.ratio_neap)[inside] / 2
    pts["guess_ratio"] = inside
    return pts, [lo, hi]


def guess_carry(guesses, st):
    """The ratio difference fitted at Goodna and carried up (roadmap item 26), or None.

    Rows G-carry-spring and G-carry-neap: our spring and neap ratios at one place (km),
    from its measured ranges. Each becomes a factor on MSQ's figure there (MSQ's
    ratio_spring and ratio_neap, linear in km between stations as everywhere). The
    factor applies to the two MSQ stations either side of the place (Goodna and Moggill:
    MSQ's figure at the place comes from them), so it is 1 at the station with spring and
    neap figures below those (lo_km: Wacol), rises in a straight line to the fitted factor
    at the place, and is
    held from there to Kholo Creek and above it, where G-ratio-spring and G-ratio-neap
    must be Kholo's MSQ figures times it (checked, to 0.0005).
    Returns (lo_km, at_km, {'spring': f, 'neap': f}).
    """
    if "G-carry-spring" not in guesses.index:
        return None
    at = float(guesses.loc["G-carry-spring", "km"])
    sn = st[(st.ratio_spring - st.ratio_neap).abs() > 1e-9]
    below = sn[sn.chainage_km < at - 1e-9]
    if len(below) < 2 or at >= st.chainage_km.max() - 1e-9:
        raise SystemExit("guesses.csv: G-carry needs two MSQ stations with spring and neap figures "
                         "below it, and must lie below Kholo Creek")
    kholo = st.iloc[st.chainage_km.argmax()]
    f = {}
    for k in ("spring", "neap"):
        f[k] = float(guesses.loc[f"G-carry-{k}", "value"]) / float(np.interp(at, st.chainage_km, st[f"ratio_{k}"]))
        want = float(kholo[f"ratio_{k}"]) * f[k]
        if abs(float(guesses.loc[f"G-ratio-{k}", "value"]) - want) > 0.0005:
            raise SystemExit(f"guesses.csv: G-ratio-{k} should be {want:.3f} (Kholo Creek's MSQ figure "
                             f"times the G-carry-{k} factor {f[k]:.4f})")
    return float(below.chainage_km.iloc[-2]), at, f


def apply_guess_carry(pts, guesses, st, from_km):
    """Points from the carry's lo_km to from_km (Kholo Creek) take MSQ's spring and neap
    ratios times the carried factor (guess_carry); above Kholo apply_guess_lag_ratio's
    G-ratio rows say the same. Adds pts.guess_carry. Returns (pts, [lo_km, from_km] or None)."""
    c = guess_carry(guesses, st)
    pts["guess_carry"] = False
    if c is None:
        return pts, None
    lo, at, f = c
    inside = (pts.chainage_km > lo + 1e-9) & (pts.chainage_km <= from_km + 1e-9)
    for k in ("spring", "neap"):
        fac = np.interp(pts.chainage_km[inside], [lo, at], [1.0, f[k]])
        pts.loc[inside, f"ratio_{k}"] = pts[f"ratio_{k}"][inside] * fac
    pts.loc[inside, "ratio"] = (pts.ratio_spring + pts.ratio_neap)[inside] / 2
    pts["guess_carry"] = inside
    if "guess_ratio" in pts:                    # drawn as guessed ratios on the page
        pts["guess_ratio"] = pts.guess_ratio | inside
    return pts, [lo, from_km]


def sandbox_block(guesses, features, obs, from_km, to_km, ratio_reach=None, lag_reach=None,
                  carry_reach=None):
    """What the template needs to draw the guess reach (DATA.sandbox).

    floors: gravel-run crests (G-floor-*). Above a crest's km the guess height is the
      larger of the tide and the crest; the page applies this after the model.
    places: river features in the guess reach, for the Place list.
    observations: the project's field observations above from_km, as dark markers.
    """
    fe = features.set_index("feature_id", drop=False)
    rows = []
    for g in guesses.itertuples():
        km = g.km if pd.notna(g.km) else None
        rows.append({"id": g.id, "dated": g.dated, "value": float(g.value),
                     "unit": g.unit if pd.notna(g.unit) else "",
                     "place": g.place, "status": g.status,
                     "n": int(g.n) if pd.notna(g.n) else None,
                     "pm": float(g.pm) if pd.notna(g.pm) else None,
                     "sd": float(g.sd) if pd.notna(g.sd) else None,
                     "feature": fe.loc[g.feature_id, "name"] if g.feature_id else "",
                     "km": km, "not_a_test_on": g.not_a_test_on, "not_a_test_text": g.not_a_test_text,
                     "basis": g.basis})
    floors = [{"id": r["id"], "km": r["km"], "crest_m": r["value"], "name": r["feature"]}
              for r in rows if r["id"].startswith("G-floor")]
    if any(f["km"] is None for f in floors):
        raise SystemExit("guesses.csv: every G-floor row needs a km")
    places = []
    for f in features.itertuples():
        if from_km < f.km <= to_km and f.kind in ("gravel run", "structure", "gauge"):
            pl = {"name": f.name, "chainage_km": round(float(f.km), 2)}
            if f.feature_id in SANDBOX_LABELS:       # also labelled on the map and profile
                pl.update(short=SANDBOX_LABELS[f.feature_id],
                          lon=round(float(f.lon), 6), lat=round(float(f.lat), 6))
            places.append(pl)
    observations = []
    for o in obs.itertuples():
        k_from, k_to = float(o.km_from), float(o.km_to)
        if k_to <= from_km:
            continue
        f = fe.loc[o.feature_id] if o.feature_id in fe.index else None
        # A height only for the state of a level mark (covered or not): that says where
        # the water was. A high-water time read at a gauge plate is not a height.
        ahd = (f.height_m_ahd if o.quantity == "mark_state" and f is not None
               and pd.notna(f.height_m_ahd) else None)
        observations.append({
            "id": o.obs_id, "from": o.time_from_aest.replace(" ", "T"),
            "to": o.time_to_aest.replace(" ", "T"), "km": round((k_from + k_to) / 2, 2),
            "quantity": o.quantity, "value": o.value, "confidence": o.confidence,
            "feature": f["name"] if f is not None else "",
            "height_m_ahd": float(ahd) if ahd is not None else None,
        })
    return {"from_km": from_km, "to_km": to_km,
            # Item 29: the reach below Kholo where the ratios are guessed, [lo, hi] km.
            "ratio_reach": ratio_reach,
            # Item 32: the reach below Kholo where the lags are guessed, [lo, hi] km.
            "lag_reach": lag_reach,
            # Item 26: the reach below Kholo where MSQ's ratios are scaled by the factor
            # fitted at Goodna, [lo, Kholo] km (above Kholo the guesses carry it on).
            "carry_reach": carry_reach,
            "datum_ahd": float(guesses.loc["G-datum", "value"]),
            "guesses": rows, "floors": sorted(floors, key=lambda f: f["km"]),
            "places": sorted(places, key=lambda p: p["chainage_km"]),
            "observations": sorted(observations, key=lambda o: (o["from"], o["km"]))}


# --- Item 35: the Guesswork page's table of differences from the published figures ----

def _msq_where(st, km):
    """How MSQ's figure at km is found, in words: 'at X' or 'between X and Y'."""
    short = st.name.str.replace(r"\s*\(.*\)", "", regex=True).to_numpy()
    k = st.chainage_km.to_numpy(float)
    hit = np.flatnonzero(np.abs(k - km) < 1e-6)
    if hit.size:
        return f"at {short[hit[0]]}"
    i = int(np.searchsorted(k, km))
    return f"between {short[i - 1]} and {short[i]}"


def _bracket(km, anchors):
    """ids of the anchors (km, id) at km, or else on either side of it (one or two)."""
    at = [i for k, i in anchors if abs(k - km) < 1e-6]
    if at:
        return at
    lo = [i for k, i in anchors if k < km]
    hi = [i for k, i in anchors if k > km]
    return lo[-1:] + hi[:1]


def delta_table(guesses, st, from_km):
    """Rows for the Guesswork page's table of differences from the published figures
    (roadmap item 35), mouth to upstream.

    Places: the MSQ stations from the lower end of the guessed reaches (Cairncross Dock)
    to Kholo Creek; the places where a guess is anchored (km of a G-neap-, G-spring- or
    G-lag- row, named by its place column); and the features labelled above Kholo
    (SANDBOX_LABELS, which the caller passes as features). Both models are worked out
    at each place with the profile's own functions (add_corrections for MSQ's; then
    apply_guess_lag_ratio, apply_guess_ratios and apply_guess_lags for the guesses), so
    the table can't disagree with the page.

    One row per place, mouth to upstream: lag_hw and lag_lw (if guessed there; item 4),
    spring and neap (if
    its spring or neap ratio is guessed, as tide range in cm at the Bar's spring and
    neap ranges), each None where MSQ's figure stands; used lists the guesses behind the
    row. Each value cell:
    g (guess) and p (MSQ; None above Kholo), and how: 'anchor' (with the guess's id,
    status, n, pm and sd, pm and sd in the cell's unit), 'interpolated' (between
    anchors), 'extended' (beyond the last anchor at the last stretch's rate), 'held'
    (held at Kholo's figures), 'carried' (item 26: MSQ's figure times the factor fitted
    at Goodna, from Goodna up and above Kholo), 'split' (low water above Kholo: high water
    plus G-split) or 'same' (MSQ's figure stands). Above Kholo each row also has msl: the
    guessed rise of the mean level over Kholo's (cm; anchor, interpolated or extended), or
    None.
    """
    lag_t, ratio_t = guess_lag_table(guesses, st), guess_ratio_table(guesses, st)
    kholo = float(st.chainage_km.max())
    lows = [t[0] for t in (lag_t, ratio_t) if t is not None]
    places = []                                        # [km, name], first name wins

    def add(km, name):
        if not any(abs(km - k) < 0.02 for k, _ in places):
            places.append([km, name])
    G = guesses[guesses.km.notna()]
    lag_a = sorted((float(r.km), r.id) for r in G.itertuples() if r.id.startswith("G-lag-"))
    rat_a = {}
    for r in G.itertuples():
        for kind in ("neap", "spring"):
            if r.id.startswith(f"G-{kind}-"):
                rat_a.setdefault(float(r.km), {})[kind] = r.id
    for r in G.itertuples():
        if r.id.startswith(("G-lag-", "G-neap-", "G-spring-", "G-carry-", "G-msl-")):
            add(float(r.km), r.place or r.id)
    carry = guess_carry(guesses, st)               # item 26: (lo_km, at_km, factors) or None
    msl_a = sorted((float(r.km), r.id) for r in G.itertuples() if r.id.startswith("G-msl-"))
    for r in st.itertuples():
        if r.chainage_km >= min(lows, default=kholo) - 1e-9:
            add(float(r.chainage_km), re.sub(r"\s*\(.*\)", "", r.name))
    for f in sandbox_features(from_km):
        add(*f)
    places.sort()
    km = np.array([p[0] for p in places])
    pub = add_corrections(pd.DataFrame({"chainage_km": km}), st)
    gs = add_corrections(pd.DataFrame({"chainage_km": km}), st)
    gs = apply_guess_lag_ratio(gs, guesses, from_km)
    gs, _ = apply_guess_ratios(gs, guesses, st)
    gs, _ = apply_guess_carry(gs, guesses, st, from_km)
    gs = apply_guess_msl(gs, guesses, st, from_km)
    gs, _ = apply_guess_lags(gs, guesses, st)
    ahd = lat_in_ahd(gs, st, guesses, from_km)
    marks = st.dropna(subset=["lat_below_ahd_m"]).chainage_km.to_numpy(float)
    up_lag = [(from_km, "G-lag")] + [a for a in lag_a if a[0] > from_km + 1e-9]

    def cell(g, p, how, gid=None, scale=1.0, nd=1):
        c = {"g": round(g * scale, nd), "p": None if p is None else round(p * scale, nd), "how": how}
        if gid:
            r = guesses.loc[gid]
            c.update(id=gid, status=r.status, n=None if pd.isna(r.n) else int(r.n),
                     pm=None if pd.isna(r.pm) else round(float(r.pm) * scale, nd),
                     sd=None if pd.isna(r.sd) else round(float(r.sd) * scale, nd))
        return c
    rows = []
    for i, (k, name) in enumerate(places):
        above = k > from_km + 1e-9
        base = {"km": round(k, 2), "place": name,
                "msq": None if above else _msq_where(st, k),
                "ahd": {"v": round(float(ahd[i]), 3),
                        "src": "G-datum" if above else
                        ("survey mark" if np.any(np.abs(marks - k) < 1e-6) else "interpolated")}}
        # Item 26: the guessed correction to the mean level (cm; above Kholo, over Kholo's),
        # shown with the height zero; how as the lags: anchor, interpolated or extended.
        base["msl"] = None
        rise = float(msl_delta(guesses, st, [k], from_km)[0])
        if msl_a and (abs(rise) > 1e-9 or any(abs(a - k) < 1e-6 for a, _ in msl_a)):
            at = [gid for a, gid in msl_a if abs(a - k) < 1e-6]
            how = "anchor" if at else ("extended" if k > msl_a[-1][0] else "interpolated")
            base["msl"] = cell(rise, None, how, at[0] if at else None, 100)
            ids = _bracket(k, msl_a)
            if how == "extended" and len(msl_a) > 1:
                ids = [msl_a[-2][1], msl_a[-1][1]]          # the last stretch, carried on
            base["msl"]["used"] = ids
        # Item 4: high and low water separately (MSQ's two lags against the guesses).
        lg = {c: float(gs[f"lag_{c}_min"][i]) for c in ("hw", "lw")}
        lp = {c: float(pub[f"lag_{c}_min"][i]) for c in ("hw", "lw")}
        out = []
        if above or max(abs(lg[c] - lp[c]) for c in lg) > 1e-6:
            ids = _bracket(k, up_lag if above else lag_a)
            at = len(ids) == 1 and any(abs(a - k) < 1e-6 for a, _ in (up_lag if above else lag_a))
            how = "anchor" if at else ("extended" if above and k > up_lag[-1][0] else "interpolated")
            if above and len(ids) == 1 and not at:
                ids = [up_lag[-2][1], ids[0]]           # the last stretch, carried on
            hw = cell(lg["hw"], None if above else lp["hw"], how, ids[0] if at else None)
            # Above Kholo low water is high water plus G-split; below, the same guessed lag.
            lw = (cell(lg["lw"], None, "split") if above
                  else cell(lg["lw"], lp["lw"], how, ids[0] if at else None))
            out.append(dict(used=ids + (["G-split"] if above else []), lag_hw=hw, lag_lw=lw))
        rg = {c: float(gs[f"ratio_{c}"][i]) for c in ("spring", "neap")}
        rp = {c: float(pub[f"ratio_{c}"][i]) for c in ("spring", "neap")}
        in_carry = carry is not None and carry[0] + 1e-9 < k <= from_km + 1e-9
        if above or max(abs(rg[c] - rp[c]) for c in rg) > 1e-9:
            if above:
                how = "carried" if guesses.loc["G-ratio-spring", "status"] == "carried" else "held"
                ids, aid = ["G-ratio-spring", "G-ratio-neap"], {}
            elif in_carry:                      # item 26: MSQ's ratios times Goodna's factor
                ids = ["G-carry-spring", "G-carry-neap"]
                if abs(k - carry[1]) < 1e-6:
                    how, aid = "anchor", {"spring": "G-carry-spring", "neap": "G-carry-neap"}
                else:
                    how, aid = ("interpolated" if k < carry[1] else "carried"), {}
            else:
                anchors = sorted((a, v) for a, v in rat_a.items())
                at = [v for a, v in anchors if abs(a - k) < 1e-6]
                how = "anchor" if at else "interpolated"
                if at:
                    aid = at[0]
                    ids = [aid["spring"], aid["neap"]]
                else:
                    aid = {}
                    ids = [x for pair in _bracket(k, [(a, v["spring"]) for a, v in anchors])
                           for x in (pair, pair.replace("G-spring-", "G-neap-"))]
            ranges = {"spring": BAR_SPRING_RANGE_M, "neap": BAR_NEAP_RANGE_M}
            out.append(dict(used=ids, **{
                c: cell(rg[c], None if above else rp[c], how, aid.get(c), ranges[c] * 100) for c in rg}))
        row = dict(base, lag_hw=None, lag_lw=None, spring=None, neap=None, used=[])
        for o in out:
            row["used"] += o.pop("used")
            row.update(o)
        if row["msl"]:
            row["used"] += [u for u in row["msl"].pop("used") if u not in row["used"]]
        rows.append(row)
    return rows


def sandbox_features(from_km):
    """(km, short name) of the features labelled on the Guesswork page above from_km."""
    f = rivers.only(pd.read_csv(DATA / "features.csv")).set_index("feature_id")
    return [(float(f.loc[fid, "km"]), name) for fid, name in SANDBOX_LABELS.items()
            if fid in f.index and float(f.loc[fid, "km"]) > from_km]


def write_html(payload, template_path, out_path):
    """Inline the payload into the page template and write a single self-contained file.

    "times" and "heights" are left out: the page computes its own windows from "model".
    """
    html = Path(template_path).read_text(encoding="utf-8")
    payload = {k: v for k, v in payload.items() if k not in ("times", "heights")}
    # The template has `const DATA = /*__DATA__*/null;`. The trailing null keeps the
    # unfilled template valid JavaScript, so opening it directly fails cleanly
    # (DATA is null) rather than with a syntax error.
    marker = "/*__DATA__*/null"
    if html.count(marker) != 1:
        raise SystemExit(f"Template must contain {marker} exactly once: {template_path}")
    # "</" is escaped so a stray "</script>" inside the data can never close the script tag.
    data = to_json(payload).replace("</", "<\\/")
    if "sandbox" in payload or "trip" in payload:
        # Done here, not by the page's script, so a search engine that doesn't run
        # JavaScript still sees them.
        title = (TRIP_TITLE + (" (guesses)" if "sandbox" in payload else "")) if "trip" in payload \
            else SANDBOX_TITLE
        swaps = [("<title>Brisbane River Tides</title>", f"<title>{title}</title>")]
        if "sandbox" in payload:
            swaps.append(('<meta charset="utf-8">', '<meta charset="utf-8">\n' + NOINDEX))
        for old, new in swaps:
            if html.count(old) != 1:
                raise SystemExit(f"Template must contain {old} exactly once: {template_path}")
            html = html.replace(old, new)
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(html.replace(marker, data), encoding="utf-8")


def to_json(payload):
    """Compact JSON (no spaces) for the page and the --json file."""
    return json.dumps(payload, separators=(",", ":"))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--csv", nargs="+",
                    default=sorted(str(p) for p in DATA.glob("bar_*_10min.csv")),
                    help="Brisbane Bar 10-min prediction CSV file(s), joined in time order "
                         "(default: every data/bar_YYYY_10min.csv, so windows can cross New Year)")
    ap.add_argument("--stations", default=str(DATA / "stations.csv"),
                    help="secondary-port stations: chainage, lag, ratio, MSL (default: data/)")
    ap.add_argument("--centreline", default=str(DATA / "centreline.csv"),
                    help="river centreline from build_centreline.py (default: data/)")
    ap.add_argument("--start",
                    help="window start, local AEST, e.g. 2026-11-08 or 2026-11-08T06:00. "
                         "The page opens on this day (and keeps the time of day when "
                         "another day is picked). Default: today 00:00 in Brisbane, and "
                         "the page opens on the viewer's today")
    ap.add_argument("--hours", type=float, default=48,
                    help="window length in hours; the end frame is included (default: 48). "
                         "The page offers 24 and 48, plus this if different")
    ap.add_argument("--step-min", type=int, default=10,
                    help="minutes between frames (default: 10). If it does not divide the "
                         "window evenly, the window ends on the last whole step")
    ap.add_argument("--spacing-km", type=float, default=0.5,
                    help="distance between bars along the river, km (default: 0.5)")
    ap.add_argument("--ramps", default=str(DATA / "ramps.csv"),
                    help="boat ramps for the page's Place list (default: data/)")
    ap.add_argument("--out",
                    help="page to write (default: output/index.html, as on the website; "
                         "output/guesswork.html with --sandbox; output/trip.html with --trip, "
                         "output/trip-guesses.html with --trip --sandbox)")
    ap.add_argument("--sandbox", action="store_true",
                    help="build the Guesswork page instead: the same model to Kholo Creek, "
                         "then GUESSES from data/guesses.csv up to the old weir ruin")
    ap.add_argument("--trip", action="store_true",
                    help="build the kayak trip planner (roadmap item 10): the same page with a "
                         "trip panel, on MSQ's predictions, or on the guesses with --sandbox")
    ap.add_argument("--template", default=str(HERE / "web" / "predictions_template.html"),
                    help="page template with the /*__DATA__*/null marker (default: web/)")
    ap.add_argument("--json", help="also write the page data to this JSON file")
    ap.add_argument("--stamp", action="store_true",
                    help="show on the page when it was built (AEST). Off by default so "
                         "repeat runs give identical files; the hosted page uses it")
    args = ap.parse_args()

    if args.step_min < 1:
        ap.error("--step-min must be at least 1")
    if args.spacing_km <= 0:
        ap.error("--spacing-km must be more than 0")
    start_is_default = args.start is None
    start = pd.Timestamp(args.start or pd.Timestamp.now(tz=BRISBANE).date())
    frames = pd.date_range(start, start + pd.Timedelta(hours=args.hours),
                           freq=f"{args.step_min}min")
    # The page works out rates from neighbouring frames, so it needs at least two.
    if len(frames) < 2:
        ap.error(f"--hours {args.hours:g} with --step-min {args.step_min} gives "
                 f"{len(frames)} frame(s); need at least 2")

    st = load_stations(args.stations)
    # MSL_Bar in the model: the Bar's row (chainage 0) of stations.csv, 1.32 m.
    bar_msl = float(st.loc[st.chainage_km == 0, "msl_m"].iloc[0])

    full = load_bars(args.csv)
    # Trim to the window with a 1-day margin each side, which is ample for the largest
    # lag (175 min, the Bremer's low water). heights() checks the coverage exactly.
    bar = full[start - pd.Timedelta(days=1): frames[-1] + pd.Timedelta(days=1)]
    if bar.empty:
        raise SystemExit(f"No Bar data near the window: the CSV covers "
                         f"{full.index[0]:%Y-%m-%d %H:%M} to {full.index[-1]:%Y-%m-%d %H:%M}. "
                         "Check --start, or add that year's CSV (fetch_bar.py --year YYYY).")

    kholo_km = float(st.chainage_km.max())
    end_km = kholo_km
    if args.sandbox:
        features = rivers.only(pd.read_csv(DATA / "features.csv"))
        end_km = float(features.loc[features.feature_id == SANDBOX_END_FEATURE, "km"].iloc[0])
        guesses = load_guesses(DATA / "guesses.csv")
    if args.out is None:
        args.out = str(HERE / "output" / (TRIP_PAGES[args.sandbox] if args.trip
                                          else "guesswork.html" if args.sandbox else "index.html"))

    pts = sample_centreline(args.centreline, args.spacing_km, end_km)
    pts = add_corrections(pts, st)
    ratio_reach = lag_reach = carry_reach = None
    if args.sandbox:
        pts = apply_guess_lag_ratio(pts, guesses, kholo_km)
        pts, ratio_reach = apply_guess_ratios(pts, guesses, st)
        pts, carry_reach = apply_guess_carry(pts, guesses, st, kholo_km)
        pts = apply_guess_msl(pts, guesses, st, kholo_km)
        pts, lag_reach = apply_guess_lags(pts, guesses, st)
        pts["lat_ahd_m"] = lat_in_ahd(pts, st, guesses, kholo_km)
    bris_end_km = float(pts.chainage_km.max())
    labels = [dict(s, river=0, path_km=s["chainage_km"]) for s in station_labels(st, args.centreline)]
    river_list = [{"id": rivers.DEFAULT, "name": rivers.load()[rivers.DEFAULT]["name"],
                   "confluence_km": None}]
    pts["river"], pts["path_km"] = 0, pts.chainage_km
    # Branches of the Brisbane (item 19), after its points so their indices are
    # unchanged. Not on the Guesswork page, which follows the Brisbane to the weir ruin.
    if not args.sandbox:
        for rid, row in rivers.load().items():
            if row["parent"] != rivers.DEFAULT:
                continue
            bpts, bst, bpath = branch_points(rid, st, args.stations, args.spacing_km)
            conf_km = float(row["confluence_km"])
            bpts["river"], bpts["path_km"] = len(river_list), conf_km + bpts.chainage_km
            labels += [dict(s, river=len(river_list), path_km=round(conf_km + s["chainage_km"], 2))
                       for s in station_labels(bst, bpath)]
            river_list.append({"id": rid, "name": row["name"], "confluence_km": conf_km})
            pts = pd.concat([pts, bpts], ignore_index=True)
            print(f"{row['name']}: {len(bpts)} points to km {bpts.chainage_km.max():g}, "
                  f"lag {bpts.lag_min.iloc[0]:.1f} to {bpts.lag_min.iloc[-1]:.1f} min")
    h = heights(bar, frames, pts, bar_msl, ranges=bar_ranges(full), turns=bar_turns(full))

    print(f"{len(frames)} frames x {len(pts)} points, "
          f"{frames[0]:%Y-%m-%d %H:%M} to {frames[-1]:%Y-%m-%d %H:%M} AEST; "
          f"heights {h.min():.2f} to {h.max():.2f} m")

    built = pd.Timestamp.now(tz=BRISBANE).tz_localize(None) if args.stamp else None
    payload = build_payload(frames, pts, h, bar_msl, args.step_min,
                            labels, full, args.hours,
                            start_is_default, built,
                            ramp_places(args.ramps, bris_end_km), river_list,
                            club_places(DATA / "places.csv",
                                        {rv["id"]: (i, float(pts[pts.river == i].chainage_km.max()))
                                         for i, rv in enumerate(river_list)}))
    if args.sandbox:
        obs = rivers.only(pd.read_csv(DATA / "observations.csv", dtype=str).fillna(""))
        payload["sandbox"] = sandbox_block(guesses, features, obs, kholo_km, end_km, ratio_reach, lag_reach,
                                           carry_reach)
        payload["sandbox"]["deltas"] = delta_table(guesses, st, kholo_km)
        payload["sandbox"]["statuses"] = GUESS_STATUSES
        payload["sandbox"]["bar_ranges"] = {"spring": BAR_SPRING_RANGE_M, "neap": BAR_NEAP_RANGE_M}
    if args.trip:
        tg = load_trip_guesses(DATA / "trip_guesses.csv")
        payload["trip"] = {"presets": [g for g in tg if g["id"].startswith("T-influence-")],
                           "default_preset": "T-influence-moderate",
                           "speeds": [g for g in tg if g["id"].startswith("T-speed-")],
                           "default_speed": "T-speed-touring-steady",
                           "other_page": TRIP_PAGES[not args.sandbox],
                           # Sunrise and sunset for the launch choices: Brisbane CBD.
                           "sun_lat": -27.47, "sun_lon": 153.02}
    write_html(payload, args.template, args.out)
    print("Wrote", args.out)
    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(to_json(payload))
        print("Wrote", args.json)


if __name__ == "__main__":
    main()
