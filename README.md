# Brisbane River tides

Interactive pages that show the **predicted tide** along the Brisbane River, from the Brisbane Bar to Kholo Creek (and up the Bremer River to Warrego Highway Bridge), for any day in 2026 and 2027, alongside what the river actually did and what people on the water saw. It's a personal hobby project, made by a kayaker who wanted to see when the tide turns along different reaches of the river.

**Open the site: <https://rowanp4069.github.io/Brisbane-River-tides/>** It opens on today in Brisbane. Pick another day with the ◀ ▶ buttons or the calendar, and share a day with a link such as `…/Brisbane-River-tides/#2026-12-25`.

> **Predicted astronomical tide only. Not for navigation.**
> The model leaves out river flow, rain and dam releases, wind and storm surge. After rain the ebb can run for hours longer than shown, and the flood can disappear upriver altogether. The colours are proxies for flow direction worked out from predicted water level. They are not measured or modelled currents. Use Maritime Safety Queensland's official tide tables and local knowledge for planning.

![The page at 02:50 on 8 November 2026, coloured by rate of change: the tide is falling (blue) from Indooroopilly to Kholo Creek, while near the mouth it is close to turning (pale, with a hint of red at the Bar).](docs/screenshot.png)

## Contents

- [The pages](#the-pages)
- [Height predictions](#height-predictions)
  - [What it shows](#what-it-shows)
  - [How it works](#how-it-works)
  - [Limitations](#limitations)
- [Gauges (measured)](#gauges-measured)
- [Comparisons](#comparisons)
- [Sanity check](#sanity-check)
- [Interpretation](#interpretation)
- [Report the flow](#report-the-flow)
  - [Results page](#results-page)
- [Guesswork: Brisbane Bar to the weir ruin](#guesswork-brisbane-bar-to-the-weir-ruin)
- [Run it locally](#run-it-locally)
- [Run your own copy (fork)](#run-your-own-copy-fork)
- [Data and attribution](#data-and-attribution)
- [Acknowledgements](#acknowledgements)
- [Licence](#licence)

## The pages

All the pages share a link bar at the top, in this order. The site is rebuilt every night and after each daily data collection.

| Page | Address | What it is |
|---|---|---|
| Predictions | [index](https://rowanp4069.github.io/Brisbane-River-tides/) | The predicted tide along the river: 3D map and profile, any day in 2026 and 2027 |
| Measurements | [gauges.html](https://rowanp4069.github.io/Brisbane-River-tides/gauges.html) | Measured river levels from the last 24 to 72 hours |
| Guesses | [guesswork.html](https://rowanp4069.github.io/Brisbane-River-tides/guesswork.html) | A sandbox: the model with named guesses from the Bar to the old weir ruin, carried on above Kholo Creek where MSQ's figures stop |
| Trip planner | [trip.html](https://rowanp4069.github.io/Brisbane-River-tides/trip.html) | Kayak trips, one way or return: when to launch so the tide carries you from one place to another (and back), on MSQ's predictions or (trip-guesses.html) on the guesses |
| Comparisons | [compare.html](https://rowanp4069.github.io/Brisbane-River-tides/compare.html) | Any two of the saved readings, the predictions and the guesses compared, for a period you choose |
| Sanity check | [sanity.html](https://rowanp4069.github.io/Brisbane-River-tides/sanity.html) | Whether the predictions and the guesses obey the physical rules in [docs/rules.md](docs/rules.md), with the breaks labelled known or new |
| Interpretation | [interpretation.html](https://rowanp4069.github.io/Brisbane-River-tides/interpretation.html) | What the differences tell us: dated findings in plain language, each with a picture, their figures worked out again every night |
| Report the flow | [report.html](https://rowanp4069.github.io/Brisbane-River-tides/report.html) | Report which way the water was moving (citizen science) |
| Report the flow (results) | [results.html](https://rowanp4069.github.io/Brisbane-River-tides/results.html) | Every report and field observation so far, by reach |
| Data status | [status.html](https://rowanp4069.github.io/Brisbane-River-tides/status.html) | Whether the data collection is keeping up: per source, the last run, the buffer at the source and 7 days of coverage; open a source for its units, runs per day and rules |

## Height predictions

### What it shows

- **3D map:** a bar every 500 m along the river. Bar height is the predicted water level, and the colour shows whether it's rising or falling (or the rate of change, or a surface-slope proxy).
- **Bremer River** (since 2026-11-28): bars also run up the Bremer from its confluence (Brisbane km 70.05) to Warrego Highway Bridge (Bremer km 5.3), MSQ's only Bremer station; Ipswich is above it, so it has no prediction. The **Profile** list picks which river the profile follows: the Brisbane, or the Brisbane to the confluence and then up the Bremer. Places on the Bremer are written as Bremer km, and links carry the river (`…/#2026-12-25/bremer/km3`).
- **Profile:** the same data along the river as a chart. A shaded band shows the range at each point over the whole 24 h or 48 h window: its top line (solid) is the highest level there, its bottom line (dashed) the lowest. Each point reaches its highest at a different time (the tide arrives later upstream), so the top line is not the river at any one moment.
- **Marked place:** tap or drag on the profile, click a bar on the map, or pick a tide station, boat ramp or club from the **Place** list (clubs are landmarks only: `data/places.csv`). The place gets a purple line on the profile and a purple ring and label on the map, and a readout of its height now, whether it's rising or falling, and its highest and lowest in the window with their times. It snaps to the nearest 500 m point, and goes in the address too (e.g. `…/#2026-12-25/km2.5`) so a link opens on the same day and place.
- **Day:** ◀ ▶ for the previous or next day, a date box with a calendar, **Today**, and a 24 h or 48 h window. Changing day keeps the same time of day, and the day goes in the address so a link opens on it.
- **Time controls:** 10-minute steps through the window, with play/pause, speed, and arrow keys to step through it. **Now** jumps to the current time in Brisbane and pauses there; **−1 h** and **+1 h** step an hour at a time, carrying on into the next or previous day.

### How it works

Only the Brisbane Bar has a published 10-minute prediction. Upriver places are published as corrections relative to the Bar: high-water and low-water time lags and a height ratio (Maritime Safety Queensland's *Semidiurnal Tidal Planes*). For each point along the river, the script takes the Bar prediction, delays it by that point's lag, scales it by its ratio, and adds the local Mean Sea Level (MSL):

    height(x, t) = MSL(x) + ratio(x) × (Bar(t − lag(x, t)) − MSL_Bar)

The lag is the place's high-water lag at the Bar's high water and its low-water lag at the Bar's low water, changing smoothly between them, so each place's high and low water come at MSQ's published times. MSQ publishes only those turning points; the curve between them is this project's choice.

Lag, ratio and MSL are interpolated along the river between the published places. Distances are measured along the river centreline, built from Queensland watercourse data.

Python is the source of truth: `river_tides.py` works out everything about places (the points, and each one's lag, ratio and MSL) and puts them in the page with the whole Bar series. The page computes each day's heights itself with the same one-line formula, so it can show any day without a rebuild. `check_parity.py` checks that the two agree (see [Run it locally](#run-it-locally)).

### Limitations

The main ones are below. `data/README.md` covers them in full, along with the data sources and how each file was made.

- Heights at each place are above that place's own Lowest Astronomical Tide (LAT), so they can't be compared as one water surface.
- Between high and low water the curve is the Bar's, stretched in time to meet MSQ's two lags; MSQ publishes nothing in between.
- From Seventeen Mile Rocks upstream MSQ publishes no single ratio, only spring and neap tide heights, so the ratio changes with the size of each tide, read off those two. Below there, one published ratio per place is used for every tide, although the gauges suggest it varies there too (`data/README.md`).
- Between Indooroopilly and Seventeen Mile Rocks the published low-water lag decreases going upstream, so the tide appears to arrive earlier further up. This is in the published tables (the same in 2025 and 2026), and the page marks it.

## Gauges (measured)

The **Gauges** page shows what the river actually did: the last 24, 48 or 72 hours of readings from Maritime Safety Queensland's Brisbane Bar gauge (km 0), Brisbane City Council's eight Brisbane River gauges, from Breakfast Creek to Moggill, and the Bureau of Meteorology's Goodna (540670, km 62.3) and Colleges Crossing (540063, km 83.8, above Kholo Creek) gauges.

- The page fetches the council's readings **live** from its open data service when it opens (⟳ Refresh fetches again). Nothing is forecast.
- Heights are **metres AHD** (Australian Height Datum), one datum for every gauge (Goodna's through an estimate, below), so unlike the predictions they form a real water surface. The predictions use each place's LAT, about 1.2 m lower at Port Office.
- Readings arrive at irregular times. Gaps of up to an hour are bridged with a straight line; longer gaps, and gauges whose latest readings haven't arrived yet, show as *no reading*.
- Rising, falling or near slack comes from a straight line fitted to the readings within 45 minutes either side (slack below 3 cm/h), because readings wobble by a centimetre or more near high and low water. A level with too few readings around it to tell its direction shows as *direction unknown*.
- **Brisbane Bar** comes from the project's own copy of MSQ's readings on the `gauge-data` branch (`msq_bar/`), because MSQ's live feed can't be read by other websites' pages. Every 5th minute's reading is shown. It reads metres above LAT, and LAT is **1.243 m below AHD** there: MSQ's own figure for the gauge (station 046046A), not estimated. The survey marks agree within 5 mm: PSM 88814 is 4.622 m above LAT (MSQ's tidal planes) and 3.384 m AHD (Queensland's survey control register), so 1.238 m. The same check at Port Office gives 1.229 m, against 1.22 m measured. `docs/data-sources.md` has the table for all six of MSQ's river marks.
- **Colleges Crossing** comes from the project's own copy of BoM's readings on the `gauge-data` branch (`bom/`, collected every 15 minutes, and `bom-filled/`, filled by hand from BoM's table), so it can lag a little; the page says when its latest reading is over an hour old. It reports only each 0.05 m change, so its last level is held for up to 3 hours. It reads nothing below 0.59 m AHD, shown as *at gauge floor* (0.59 m or lower). One-off telemetry glitches are left out, by the same rule as `compare_gauges.py`.
- **Goodna** comes the same way, from `bom/` only (no hand-filled series), so it misses the readings between 15-minute collections. It reads its own local gauge height, and BoM publishes no gauge zero for it, so in m AHD it is shown through an **estimated** zero of −0.30 m AHD (about ±0.1 m), marked *est.* with a dashed outline. Two estimates agree: from Goodna's high waters against Moggill's and Jindalee's measured ones (−0.30), and through the model's fitted LAT (−0.32); `GOODNA_ZERO_AHD_EST` in `build_gauges.py` gives the working. *Minus window mean* doesn't depend on it. It reads through low water (no floor).
- `build_gauges.py` builds it. `data/gauges.csv` holds each gauge's position along the river; `build_gauges.py --download` remakes it from the council's gauge list.

## Comparisons

The **Comparisons** page (`compare.html`; called Measured vs predicted before v0.25.0) compares two of three versions of the water level at each gauge, for any period there are readings for: what was **measured**, what the predictions page's model **predicted**, and what the [Guesswork](#guesswork-brisbane-bar-to-the-weir-ruin) page's model **guesses**. Tick two: measured vs predicted (the default), measured vs guesses, or guesses vs predicted. Charts for each gauge come first, then a table of differences place by place (in the style of the Guesswork page's table, details on hover or tap), with the full figures folded below it. The choice goes into the link, e.g. `compare.html#mg/2026-11-24/2026-11-30`; older links (`#2026-11-24/2026-11-30`) open as measured vs predicted.

**The saved readings.** The sources keep readings only briefly (the council 72 hours, the MSQ Bar feed about a week, the storm tide feed 7 days), so `collect_gauges.py` saves them before they go, to the [`gauge-data` branch](https://github.com/RowanP4069/Brisbane-River-tides/tree/gauge-data):

- daily (GitHub Action `collect-gauges.yml`, about 03:00 AEST): the eight council gauges, the MSQ Brisbane Bar gauge, and 11 Queensland Government storm tide gauges around Moreton Bay, Pumicestone Passage and the Broadwater, with their official predictions (for future Moreton Bay work);
- every 15 minutes: BoM river heights for the Brisbane River gauges the council doesn't have, including Colleges Crossing (540063) and Kholo Bridge (540256). BoM's bulletin holds only each gauge's latest reading, so gaps from late runs are filled by hand from BoM's web table (`bom-filled/`). GitHub's 15-minute schedule (`collect-bom.yml`) didn't fire reliably, so for this site the same command runs on a schedule outside GitHub. That schedule also collects the Brisbane Bar every 15 minutes, so the gauges page has it within about 20 minutes; the daily job alone would leave it up to a day behind.

`docs/data-sources.md` describes the sources.

## Sanity check

The **Sanity check** page (`sanity.html`, noindex; roadmap item 39) checks both models, MSQ's figures on the Predictions page and the guesses on the Guesswork page, against the physical rules the tidal river should follow, written in [`docs/rules.md`](docs/rules.md): a smooth, nearly flat surface, the tide arriving later upstream, a mean level that doesn't fall going upstream, and so on. The scope is the Bar to the Colleges Crossing run at low flow, in m AHD, using the Bar's predicted tides (so it tests the models, not the weather); only R8 (gauges agree with the model) uses readings.

A scorecard of rules by models opens on a reference cycle (20 Nov to 4 Dec 2026) and can be switched to any spring–neap cycle, neap to neap, of the Bar predictions held. Below it, for the reference cycle, each rule has a picture and a list of breaks. A break is labelled **known** when `docs/rules.md` already names it (listed in [`data/rules.toml`](data/rules.toml)) and **new** otherwise. A break is a reason to look, not a verdict; nothing on the page stops the build. The thresholds are in `data/rules.toml`, and a test checks that each one appears word for word in `docs/rules.md`, so the two can't drift apart. `build_sanity.py` builds the page and `sanity.py` does the checking.

## Interpretation

The **Interpretation** page (`interpretation.html`, noindex) says what the differences on the Comparisons page tell us, as dated findings in plain language, each with a picture drawn from the data. Each finding is a **conclusion** (seen at two or more neighbouring gauges, from 20 or more tides each, and not resting on figures fitted to the same tides), a **hypothesis** (with what would show it wrong written down first) or an **open question**.

The findings are written by hand in [`data/findings.toml`](data/findings.toml); the build never changes their words. `build_interpretation.py` works each finding's figures out again from the CSVs `compare_gauges.py` writes to `output/compare/`, and shows them as when the finding was written and as now. A figure that no longer meets its finding's rule marks the finding *Figures have changed – review*; one that needs more tides shows *Waiting for data*. Timing figures can be taken *against the Bar's own* difference, since everything up the river starts from MSQ's prediction for the Bar. Above Kholo Creek the rule in [`docs/hypotheses.md`](docs/hypotheses.md) still applies: hypotheses only.

**The comparison.** `compare_gauges.py` reads the saved readings: run `git fetch origin gauge-data`, then `python compare_gauges.py` (optionally `--since` / `--until`). For each gauge it reports the datum offset (council gauges read AHD, the model LAT), how far the measured level strays from the prediction, and how early or late each high and low water came, with high and low water reported separately. The fitting is done once in Python; the page only averages over the period you choose. The script's description lists the method's known limits. Two things the council data does: a gauge only reports when the level moves a step (1 to 5 cm), and the Jindalee and Moggill gauges seem unable to read low water.

**Guesses** (roadmap item 30). The guess model at each gauge is worked out with the Guesswork page's own functions: our ratios from Cairncross Dock to Seventeen Mile Rocks, our lags from Port Office to Wacol, MSQ's ratios scaled by the factor fitted at Goodna from Wacol up (item 26), the mean level raised from Wacol up (G-msl), and G-lag, G-ratio-spring and G-ratio-neap above Kholo Creek; at the Bar the guesses are MSQ's figures, marked "same as predictions". Against the readings the datum offset is fitted separately for each model. A guess fitted to a day's readings can't be tested on it (`not_a_test_on` in `data/guesses.csv`), so measured vs guesses marks a row *in-sample* when the period overlaps those days; most guesses were fitted to readings from 1 Nov to 6 Dec 2026. Guesses vs predicted needs no readings: the two models every 5 minutes over the chosen days, and their high and low waters paired. `compare_gauges.py` writes `summary.csv` and `events.csv` (measured vs predicted), `summary_guess.csv` and `events_guess.csv` (measured vs guesses, Colleges Crossing included) and `summary_gp.csv` and `events_gp.csv` (guess − predicted). It also writes `summary_free.csv` and `events_free.csv`: each high and low water timed from the readings alone (the midpoint of the two times the level passes 10 cm short of the turn), as delays after the Bar's own measured turns, for the Interpretation page's F8; they are not on the Comparisons page.

Colleges Crossing, above Kholo Creek where there are no predictions, shows only with Guesses ticked: its timing tests G-lag, and its fitted "LAT below AHD" sits beside G-datum. BoM's series has one-off telemetry glitches (a single reading 0.40 or 0.80 m out, often in the same minute as a real one); `compare_gauges.py` drops those, but not freshwater after rain, which raises the whole level for hours or days and shows in the residuals.

BoM's Goodna gauge (540670, km 62.3) is compared with the model like the council gauges. It reads metres on its own local gauge height, and BoM doesn't publish where that gauge's zero is, so its fitted offset is LAT below the gauge's zero rather than below AHD; timing, range and residuals don't depend on it. Its position (km 62.3) is from BoM's index of Queensland river height stations (*Queensland Flood Warning Networks*, Section 3). It has only the 15-minute collection behind it, so fewer of its tides are timed.

## Report the flow

The **Report the flow** page lets people on the river report which way the water was moving, how strongly, and how the water looked. Reports are taken from the mouth up to the old weir ruin below Mt Crosby (km 87.4), where the tide stops, and, since 2026-11-28, on the Bremer River from its confluence up to the rock race at Sadliers Crossing (Bremer km 22.3): a pin snaps to whichever river is nearer. When a report is sent below Kholo Creek (or, on the Bremer, below Warrego Highway Bridge, km 5.3), the page compares it with the model at that place and time (rising level: water coming in; falling: going out; within 45 minutes of high or low water: turning) and says whether it matches. A mismatch is useful data: the current turns later than the level, and freshwater flow pushes it downstream.

- `build_report.py` builds the page. Reports go to a Google Form owned by the project. Its sheet publishes only the time and the public part of each report: the place as km up the river and which bank, never the exact position, and not the notes.
- `collect_reports.py` checks the published reports once a day (time, place, values; exact repeats dropped) and rewrites the [`reports` branch](https://github.com/RowanP4069/Brisbane-River-tides/tree/reports), whose README describes the columns. Reports are published at that daily run, never live. The page's map and list show the last 30 days.
- The map shows public boat ramps (`data/ramps.csv`, from Brisbane City Council and MSQ's Beacon to Beacon guide) as places to find; tapping one sets the report's place.
- Above Kholo Creek, where the tide tables stop, reports are recorded without a verdict.
- The page remembers the reporter's name in the browser (local storage, not a cookie) and gives each device a random ID. Reports publish its first 8 characters as `device`, so reports from one device can be grouped; the private part keeps the whole ID. Nothing about the person or their IP address is stored.
- To hide a report, add its `submitted_aest` to `data/reports_hidden.csv`; to hide every report from a device, fill in the `device` column instead. They disappear at the next daily run.
- [docs/report-form-setup.md](docs/report-form-setup.md) says how the Google Form and its sheet are set up, to check or rebuild them.
- Reports are shared under CC BY 4.0.

### Results page

**Report the flow (results)** gathers everything seen so far: every accepted report and the project's own field observations (`data/observations.csv`), on a map with two confidence lines (Indooroopilly, where MSQ's published ratios end, and Kholo Creek, where MSQ's figures end), a summary by reach, and a chart of where along the river and how long before or after high water at the Bar each was seen. Since 2026-11-28 it covers the Bremer River too: its reaches have their own rows (confluence to Warrego Highway Bridge, then the rock races above Ipswich), the map has a line where MSQ's Bremer figures end, and the chart has a **River** choice: the Bremer's runs by distance from the Bar, up the Brisbane to the confluence and then up the Bremer. The H1 window is on the Brisbane chart only.

- `build_results.py` builds it, working each report's verdict out again against the current model, so the match rate follows the model as it improves. The build prints any report whose verdict differs from the one the reporter was shown.
- A reach's match rate shows as "m of n" until it has 5 checkable reports, then as a percentage. Reports from one device are counted as one device, so a single keen paddler doesn't look like many confirmations.
- Above Kholo Creek the page shows the hypotheses under test (`docs/hypotheses.md`) with their running tallies.

## Guesswork: Brisbane Bar to the weir ruin

A **sandbox**, not predictions (the "Guesses" link on every page; kept out of search engines). It is the predictions page with **guesses**, each named and dated in `data/guesses.csv`: below Kholo Creek, our own spring and neap ratios (Cairncross Dock to Seventeen Mile Rocks) and lags (Port Office to Wacol) where our gauges disagree with MSQ's figures, and MSQ's ratios scaled by the difference measured at the Goodna gauge from Wacol to Kholo; above it, the model carried on to the old weir ruin (km 87.4) with G-lag, G-ratio (Kholo Creek's scaled the same way), G-msl (the mean water level raised from Wacol up, fitted at the Moggill gauge and Colleges Crossing), G-datum (Kholo Creek's LAT in m AHD, so heights can be read against the gauge and level marks) and G-floor (the crests of the gravel runs: above a run the water can't fall below its crest, and the bar shows it "running fresh"). Guess bars are pale and hatched; the project's own field observations are dark markers, with a list under the profile. At the foot of the page a table shows, place by place, how each guess differs from MSQ's published figures (lag in minutes, spring and neap tide range in cm), with the 95% interval where a guess was fitted; the full list of guesses is folded away below it.

- `river_tides.py --sandbox` builds it.
- A guess tuned on a day's data can't count as a test on that day (`not_a_test_on`). Changing a guess means a new date on its row; git keeps the old value.
- Guesses are not hypotheses. Claims tested against data set in advance stay in `docs/hypotheses.md`, and only they can ever reach the Height predictions page.
- Physical rules any model of the estuary should follow (a smooth, nearly flat surface; later upstream; mean level not falling upstream; and so on) are in [`docs/rules.md`](docs/rules.md), with what is known for each and where MSQ's figures and the guesses break them. The [Sanity check](#sanity-check) page shows those checks at each build (roadmap item 39).

## Run it locally

Needs Python 3 (developed on 3.14). From the project folder:

    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt
    .venv/bin/python river_tides.py --start 2026-11-08

You only need this to make pages for other dates or settings, or to work on the code; the hosted site is built the same way (see `.github/workflows/pages.yml`). Each script writes to `output/`, with the same file names as the website so the links between pages work. Open the files in a web browser. The pages need an internet connection for the map libraries and tiles, and the 3D map needs WebGL (without it, the profile and controls still work).

| Page | Command | Writes |
|---|---|---|
| Height predictions | `river_tides.py` | `output/index.html` |
| Guesses | `river_tides.py --sandbox` | `output/guesswork.html` |
| Trip planner | `river_tides.py --trip` (`--trip --sandbox` for the guesses) | `output/trip.html`, `output/trip-guesses.html` |
| Gauges | `build_gauges.py` | `output/gauges.html` |
| Comparisons | `compare_gauges.py` | `output/compare.html` |
| Sanity check | `build_sanity.py` (after `compare_gauges.py`) | `output/sanity.html` |
| Interpretation | `build_interpretation.py` (after `compare_gauges.py`) | `output/interpretation.html` |
| Report the flow | `build_report.py` | `output/report.html` |
| Report the flow (results) | `build_results.py` | `output/results.html` |
| Data status | `build_status.py` | `output/status.html` |

Comparisons reads the `gauge-data` branch, the two Report the flow pages read the `reports` branch, and Data status reads both, so run `git fetch origin gauge-data reports` first.

Useful `river_tides.py` options (`--help` lists them all; each script has its own `--help`):

- `--start 2026-11-08T06:00`: the day the page opens on, and the time of day each window starts (local AEST). Without it, the page opens on the viewer's today.
- `--hours 12`: window length (default 48). The page offers 24 h and 48 h, plus this if different.
- `--csv FILE ...`: different Brisbane Bar prediction file(s). By default it uses every `data/bar_YYYY_10min.csv`; 2026 and 2027 are committed. `fetch_bar.py --year YYYY` fetches another year.
- `--json FILE`: also save the page data as JSON.
- `--stamp`: show when the page was built (AEST). The hosted site uses it; it's off by default so repeat runs give identical files.

Other tools:

- `check_parity.py` checks that the page and Python agree to within the 1 mm rounding, over a set of test days; run it after changing the model on either side (it needs Node.js). It also checks that the Comparisons page's statistics match `compare_gauges.py`, for all three pairs. The site build stops if it fails.
- `build_centreline.py` rebuilds `data/centreline.csv` from the saved watercourse data (`--river bremer`: `data/centreline_bremer.csv`). You only need it if that data or the station positions change.
- `fetch_bar.py --year YYYY` fetches a year of Brisbane Bar predictions from data.qld.gov.au.

## Run your own copy (fork)

Everything the site needs is in this repository and its two data branches; no keys or secrets are used. A fork needs these steps:

1. **Copy all the branches.** When forking, untick "Copy the `main` branch only". The site build fetches the `gauge-data` and `reports` branches and stops if they are missing.
2. **Turn on Actions.** Forks start with workflows, and their schedules, turned off. Turn them on from the Actions tab. GitHub also turns off schedules in a public repository after 60 days with no activity.
3. **Turn on Pages.** Settings → Pages → Source: GitHub Actions.
4. **Use your own report form, or none.** `FORM` in `build_report.py` and `PUBLIC_CSV` in `collect_reports.py` point at this project's Google Form and sheet. Left as they are, reports sent from your copy's page land in this project's sheet. Either make your own form and sheet ([docs/report-form-setup.md](docs/report-form-setup.md)) and put in their addresses, or set the form's `action` to `""`: the page still works and gives its verdict, but says the report wasn't sent.
5. **Point the remaining addresses at your copy.** `BOM_FILES` in `build_gauges.py` reads Goodna and Colleges Crossing from this repository's `gauge-data` branch, `web/results_template.html` and `web/sanity_template.html` link to this repository's `docs/hypotheses.md` and `docs/rules.md`, and the link bar on every page (`web/*_template.html`) ends with a GitHub link to this repository.
6. **Expect gaps in the BoM readings.** `collect-bom.yml` asks for a run every 15 minutes, but GitHub delays and skips frequent scheduled runs. For the hosted site, the same `collect_gauges.py --sources bom` command runs on a schedule outside GitHub. A collector you run outside GitHub can write status too (`status.py --local-config`): copy `ops/local.example.toml` to a folder outside your clone and fill in your own paths. `ops/private_status.py --local-config <file>` then writes that collector's full status, error text and logs included, to a private HTML file outside your clone (`private_page`); run it at the end of each collector run and bookmark the file. `ops/desktop_alert.py --local-config <file>` (settings under `[desktop_tasks]`) shows a desktop notification when a local scheduled job, such as a daily hand fill, stops running; run it at the end of each collector run too.
7. **Set who is told when collection falls behind.** `watch-collection.yml` runs `watch_status.py` every 3 hours and keeps one issue open, labelled `collection-watch`, while any source has gone longer than its `notify_after` (default `warn_after`, in `data/sources.toml`) without a successful run; it closes the issue when all are back. It assigns the issue to `RowanP4069`, so GitHub notifies that account: change `--assignee` to your own.
8. **Add each new year's Bar predictions** with `fetch_bar.py`. The committed files end on 31 December 2027, and the predictions page needs the next year before then.

The data branches carry this project's readings and reports. Keep the attribution below if you publish them.

## Data and attribution

Source data and its licences (details for each file in `data/README.md`, and for the measured sources in `docs/data-sources.md`):

- **Maritime Safety Queensland** (© State of Queensland, Department of Transport and Main Roads), CC BY 4.0: Brisbane Bar predicted tides, the *Semidiurnal Tidal Planes*, Brisbane Bar gauge readings, and three boat ramp positions from the *Beacon to Beacon Guide: Brisbane River and Bremer River*.
- **Queensland Department of Resources** (© State of Queensland), CC BY 4.0: Watercourse lines – Queensland.
- **Queensland Government Coastal Data System**, CC BY 4.0: storm tide gauge readings and predictions.
- **Brisbane City Council**, CC BY 4.0: river gauge readings and the gauge list, and boat ramp locations.
- **Bureau of Meteorology**: river heights, used under the CC BY terms stated on its bulletins.
- **OpenStreetMap** (© OpenStreetMap contributors, ODbL): positions of the Colleges Crossing bridge, the pipe crossing, the weir ruin and the power lines in `data/features.csv`.
- **Flow reports** from the Report the flow page are shared under CC BY 4.0.

Basemap: [OpenFreeMap](https://openfreemap.org), © OpenMapTiles, data from OpenStreetMap. The map shows this attribution itself.

## Acknowledgements

Built with help from Claude (Anthropic), using Claude Code.

## Licence

The code (the Python scripts in the top folder, `web/` and the GitHub workflows in `.github/workflows/`) is under the MIT licence; see [LICENSE](LICENSE). The files in `data/` keep their original licences, as listed above.
