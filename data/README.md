# data/

Input data for `river_tides.py`. These files are committed to the repo on purpose. The online sources can be revised, replaced or taken down, and a committed copy keeps every tagged version reproducible.

Placeholders marked `TODO` are things I couldn't confirm from here. Fill them in from your browser history or download folder.

| File | What it is | Origin |
|---|---|---|
| `bar_2026_10min.csv` | Brisbane Bar predicted water level, 10-minute interval, 2026 | Downloaded from MSQ / Queensland open data |
| `stations.csv` | Secondary-port corrections (lag, ratio) and chainage per station | Hand-built from the MSQ tidal planes PDF (2026 edition; 2027 identical, adopted 2026-11-17); chainage from `build_centreline.py` |
| `qld_watercourse_brisbane_river.geojson` | Brisbane River segments of the QLD watercourse lines layer, as downloaded | QLD Department of Resources spatial service |
| `centreline.csv` | Single ordered river centreline, Brisbane Bar gauge upstream, with chainage | Derived by `build_centreline.py` from the file above |
| `features.csv` | Gravel runs and landmarks between Kholo Creek and the old weir ruin | Field visits and OpenStreetMap |
| `observations.csv` | What field visits showed at those features (run running or drowned, water surface) | Field visits, with photos and videos kept privately |
| `guesses.csv` | Named, dated guesses for the Guesswork (sandbox) page: above Kholo Creek, the height ratios from Cairncross Dock to Seventeen Mile Rocks, and the lags from Port Office to Wacol | The project's own guesses; not predictions |
| `rivers.csv` | The rivers places can be on, and how a branch joins its parent | The project's own list (roadmap item 6) |
| `places.csv` | Clubs on the rivers (rowing, canoe, sailing, dragon boat), as landmarks | Rowing Queensland's club list, OpenStreetMap and the project owner (roadmap item 24) |
| `qld_watercourse_bremer_river.geojson` | Bremer River segments of the same QLD watercourse lines layer, as downloaded | QLD Department of Resources spatial service |
| `centreline_bremer.csv` | Bremer River centreline, km 0 at the confluence with the Brisbane, 30 km upstream | Derived by `build_centreline.py --river bremer` from the file above |
| `sources.toml` | The collected data sources: storage, collectors, retention at source, and when to warn | The project's own list (roadmap item 17), checked by `sources.py` |

---

## Rivers: the `river` column and `rivers.csv`

Added 2026-11-28 (roadmap item 6), ahead of the Bremer River branch (item 19). A place is a river and a km on that river's own centreline. The Brisbane River's km runs from the Bar gauge; a branch (a tributary of the Brisbane, such as the Bremer) will have km 0 at its confluence.

- `rivers.csv`: one row per river. `river` is the id used everywhere else (lower case, e.g. `brisbane`), `name` the label shown on pages, `parent` and `confluence_km` (the parent's km at the confluence) blank for the Brisbane, `centreline` the file in this folder, `report_km_max` how far up it flow reports are taken (Brisbane 87.4, the old weir ruin; Bremer 22.3, the Sadliers Crossing race; item 19b). Rows: `brisbane`, and since 2026-11-28 `bremer` (item 19a: parent `brisbane`, confluence at Brisbane km 70.05, `centreline_bremer.csv`).
- `stations.csv`, `features.csv`, `observations.csv`, `ramps.csv` and `gauges.csv` have a `river` column just before their km column. All `brisbane` except the Warrego Highway Bridge station (`bremer`, 2026-11-28).
- Flow reports carry `river` too: the report page sends it inside the report's JSON (no extra Form question), and `collect_reports.py` writes it as a column of the reports CSV. Reports sent before 2026-11-28 have none, and are saved as `brisbane`. Since 19b (2026-11-28) the page sets it from the nearer centreline, or from a river list beside the km box when there is no map; a Bremer report's km is on `centreline_bremer.csv`. The results page shows Brisbane reports only until item 19c.
- A blank or missing `river` means `brisbane` everywhere, so older files and links keep their meaning. Every script uses only the Brisbane rows for now (`rivers.py`).
- Links on the predictions page: `#YYYY-MM-DD/km2.5` is a place on the Brisbane, as before; a place on another river carries its id, `#YYYY-MM-DD/bremer/km3.1`. Until that river is built, such a link opens the day without a marked place.

---

## `bar_2026_10min.csv`

**Source**

- 2026 resource page (Queensland Government open data portal, dataset *Brisbane Bar tide gauge — predicted interval data*):
  https://www.data.qld.gov.au/dataset/brisbane-bar-tide-gauge-predicted-interval-data/resource/11f33b0e-953f-46f4-84a9-1aa0a779a5e7
- MSQ open data index (lists every station's interval and high/low files): https://www.msq.qld.gov.au/tides/open-data
- Publisher: Maritime Safety Queensland (Department of Transport and Main Roads), tides@msq.qld.gov.au.
- Predictions are produced by the Bureau of Meteorology and published by MSQ. BoM's Queensland tide tables:
  https://www.bom.gov.au/oceanography/projects/ntc/qld_tide_tables.shtml
- Original filename as downloaded: `TODO` (likely `p046046a_brisbane-bar_2026_10min.csv`).
- Retrieved: `TODO` (YYYY-MM-DD).
- SHA-256 of the committed file (computed 2026-11-07): `b14aa74150adffaf2deeb054fbf4079a83bfe96dda7b8079184ad51686c355b0`. Size 1,618,284 bytes. Check with `sha256sum data/bar_2026_10min.csv`.

**Licence**

- Creative Commons Attribution 4.0 (CC BY 4.0), as shown on the 2026 resource page and checked 2026-11-07.
- Attribution: "Contains data from Maritime Safety Queensland, © State of Queensland (Department of Transport and Main Roads), licensed under CC BY 4.0."

**Format (checked against the committed file, 2026-11-07)**

- Header: `_id,Date,Time,Ind,Reading`. `_id` is a datastore row number (1 to 52,560) and is in the downloaded file. Only `Date`, `Time` and `Reading` are needed.
- Encoding is UTF-8 **with a BOM**. Read with `encoding="utf-8-sig"`, otherwise the first column name becomes `﻿_id`.
- `Date` is `DD/MM/YYYY` (day-first), e.g. `01/01/2026`.
- `Time` is `HH:MM` at 10-minute steps, starting at `00:00` on 1 January 2026.
- `Ind` is `9` on every row. `TODO`: its meaning is not documented here. Check the "Description—Brisbane Bar…" resource in the same dataset.
- `Reading` is in metres, to 3 decimal places. Range in 2026: 0.233 to 2.789 m.
- 52,560 data rows (365 days × 144 per day), from `01/01/2026 00:00` to `31/12/2026 23:50`. Every step is exactly 10 minutes, with no gaps or duplicates. Use this as a load check.
- Times are AEST (UTC+10, no daylight saving), kept as naive local time.
- Datum is assumed to be Queensland Port Datum, LAT (1992), which is what the MSQ tidal planes use. `TODO`: confirm in the "Description—Brisbane Bar…" resource.

**Processing**

None. The file is stored as downloaded, apart from the rename. All parsing happens in `load_bar()`.

---

## `bar_2027_10min.csv`

Same source, licence, attribution and format as `bar_2026_10min.csv` above, for 1 January to 31 December 2027.

- **How it was made:** `python fetch_bar.py --year 2027`, on 2026-11-08, from the data.qld.gov.au datastore API (resource `458352c5-4038-4f55-a489-9ffa0e25af97`, created 2026-09-03). That day the resource's download link returned a web page instead of the CSV, so the API was used instead.
- **Processing:** the API table had 72,620 rows. Rows from 14 August to 31 December 2027 were there twice, with identical values. `fetch_bar.py` dropped the 20,060 exact duplicates and renumbered `_id`. Nothing else was changed.
- **Check:** `fetch_bar.py --year 2026` rebuilds the committed 2026 file byte for byte (checked 2026-11-08).
- 52,560 rows, every step exactly 10 minutes. `Ind` is `9` on every row. `Reading` ranges from 0.197 to 2.809 m.
- **Mean reading:** 1.351 m, matching the MSL MSQ says it used for the 2027 predictions. The 2026 file averages 1.347 m. The model's `MSL_Bar` stays at the tidal planes' 1.32 m (see `stations.csv`). The difference shifts upriver heights by about 1 cm at most.
- SHA-256: `1816a88b27b9027d9fedbac32f85093cf4a3451766e4f5dd3a0fd11a4383fe83`. Size 1,618,284 bytes.

`river_tides.py` reads every `data/bar_YYYY_10min.csv` by default and joins them, so a window can cross New Year.

---

## `gauges.csv`

The eight Brisbane City Council river gauges shown on the gauges page, downstream to upstream. Made by `python build_gauges.py --download` on 2026-11-08.

- **Source:** the council's gauge list, dataset *Telemetry sensors — Rainfall and Stream heights* (metadata), © Brisbane City Council, CC BY 4.0. <https://data.brisbane.qld.gov.au/explore/dataset/telemetry-sensors-rainfall-and-stream-heights-metadata>
- **Columns:** `sensor_id`, `bom_no` (the BoM station number), `name`, `lat`, `lon`, `datum` and `unit` are as published. `short` is our short label.
- **Derived columns:** `chainage_km` is each gauge projected onto the nearest point of `centreline.csv`, and `offset_m` is how far the gauge is from that point. The offsets are 105–279 m: the gauges are on the bank or at creek mouths, while the centreline follows the middle of the river.
- The gauge readings themselves are not stored here. The page fetches them live, and `collect_gauges.py` archives them on the `gauge-data` branch.

---

## `ramps.csv`

Public boat ramps on the Brisbane River itself, from the mouth to the old weir ruin below Mt Crosby (km 87.4, the upper limit for reports), shown on the Report the flow page as places to find on the map. They're location references only: lanes, facilities and whether a ramp is usable at low tide are left out. Made by `python build_report.py --ramps` on 2026-11-09.

- **Brisbane City Council (14 ramps):** dataset *Boat Ramp locations*, © Brisbane City Council, CC BY 4.0. <https://data.brisbane.qld.gov.au/explore/dataset/boat-ramp-locations>. Of its 39 ramps, only those within 350 m of the centreline are kept; the rest are on the bay or up creeks (Breakfast, Norman, Oxley and Bulimba creeks). `name` is the council's street and suburb, plus "(canoe ramp)" where the council says so, except Caringal Dr, Karana Downs, which is named Kookaburra Park (`RAMP_NAMES` in `build_report.py`).
- **Maritime Safety Queensland (3 ramps: Goodna, Barellan Point, Colleges Crossing):** the council's list stops at its boundary, and Ipswich City Council's open data has no ramp list (checked 2026-11-09). These are read off the boat-ramp symbols on maps BR-2 and BR-1 of *Beacon to Beacon Guide: Brisbane River and Bremer River* (2018), © State of Queensland (Department of Transport and Main Roads), CC BY 4.0, using the map's 1-minute grid. Checked against two ramps the council also lists: the Jindalee symbol (BR-2) lands 15 m and the Kookaburra Park symbol (BR-1) 20 m from the council's positions. Goodna and Barellan Point match OpenStreetMap's slipways to 0.1 km. The positions are in `GUIDE_RAMPS` in `build_report.py`.
- **Bremer River (3 access points, added 2026-11-28, item 19b):** the ones Ipswich City Council's *Canoeing and kayaking* page lists (Cribb Park, Shapcott Park, Joseph Brady Park; names only, as the page states no licence), placed from OpenStreetMap (© OpenStreetMap contributors, ODbL): the North Ipswich Boat Ramp slipway at Cribb Park (Bremer km 14.97); an unnamed slipway in Coalfalls taken to be the Shapcott Park canoe launch (km 21.17, a short way above the rock race, as Global Paddler describes; an inference); and the centre of Joseph Brady Park, which has no slipway mapped (km 0.22, 119 m from the centreline). The positions are in `OSM_RAMPS` in `build_report.py`; the rows were added to this file as `make_ramps()` computes them, without re-fetching the council list.
- **Columns:** `name`, `river`, `km`, `lat`, `lon`, `source` (council asset id, the guide map, or the OpenStreetMap feature). `km` is the ramp projected onto its river's centreline (`centreline.csv`, or `centreline_bremer.csv` from the confluence). Brisbane ramps first, then each branch's, each by km.

---

## `places.csv`

Clubs on the rivers (`kind` = `club`), added 2026-11-28 (roadmap item 24): places people on the water know, shown in the Place lists of the predictions and report pages and as labelled dots on the report map. They are **landmarks only**: a club's pontoon may be for members, so the pages never suggest launching there. A place is a shed or pontoon, so several clubs that share one are one row (`clubs` lists them, separated by `;`).

- **Sources:** club names from Rowing Queensland's club list (rowingqld.asn.au/community/qld-clubs, read 2026-11-28) and OpenStreetMap; which clubs share a shed after the post-flood mergers, and most positions, from the project owner, who placed each pontoon (`position_source` says which, row by row). Where a position is an address, it was looked up with OpenStreetMap's address search (Nominatim). © OpenStreetMap contributors, ODbL.
- **Left out for now:** Old Collegians (dropped by the project owner); a separate Eric Freeman Boathouse and the unnamed rowing building near King's College (dropped); KAND Rowing Club, whose pontoon (-27.527028, 152.996040) is on Oxley Creek, 459 m from the Brisbane centreline (nearest Brisbane km 36.21): to add back if Oxley Creek becomes a branch; Ipswich District Canoe Club (Brassall: no launch place found); Dragons Rowing Club (its listed address in Albion is 1.2 km from the river).
- **Columns:** `place_id`, `kind`, `name`, `clubs`, `river`, `km` (projected onto the river's own centreline, as `ramps.csv`), `lat`, `lon`, `position_source`, `name_source`, `checked` (date last checked).

---

## `features.csv`

Fixed things on the river that observations refer to: gravel runs, structures and landmarks between Kholo Creek (km 75.8, where the predictions stop) and the old weir ruin (km 87.4). Since 2026-11-28 also the Bremer River above its last MSQ station (see below). Started 2026-11-14.

Between Kholo Creek and the ruin the head of the tide is not a fixed point. It moves between the gravel run under the Colleges Crossing road bridge and the run below the ruin: a run is drowned when the tide is above it, and runs one way, fresh, when the tide is below it. These runs stay put between big floods, so `last_seen` records when each was last confirmed in place, and a new survey after a major flood should update them.

- **Sources:** field visits by the project owner (positions read from photo GPS, rounded to about 10 m), and OpenStreetMap for the road bridge, the pipe crossing, the weir ruin and the power lines (© OpenStreetMap contributors, ODbL, <https://www.openstreetmap.org/copyright>; looked up 2026-11-14). Where a feature crosses the river, `lat`/`lon` is where its OpenStreetMap line crosses `centreline.csv`.
- **Bremer River** (added 2026-11-28, `river` = `bremer`, km on `centreline_bremer.csv`): two rock races and the bridges that place them. The Bremer's tidal head looks like the Brisbane's: Ipswich City Council puts the estuary's end at Lynch's Crossing, just upstream from Hancock Bridge; Global Paddler puts the tidal limit at Sadliers Crossing, with a rock race above Hancock Bridge (a barrier at low tide, drowned at high tide) and a smaller one by the railway bridge. `kind` is `rock run` for these (the Brisbane's are `gravel run`). Positions are APPROXIMATE, from the sources' descriptions against OpenStreetMap bridges, and neither race is surveyed; that the race above Hancock Bridge is Lynch's Crossing, and that the Kingsmill Road bridge is Hancock Bridge, are inferences (see each row). The Sadliers Crossing race is the upper limit for Bremer reports (item 19b).
- **Power lines** are listed as landmarks: they show in photos and give a check on where a photo was taken and which way it faces.
- **Level references** (added 2026-11-15) at the Colleges Crossing bridge: the BoM river gauge (`gauge`), the small gauge plate on the bridge (`level mark`) and the project owner's tape bands on a pylon (`observer mark`). They let a waterline seen in a photo or video be read as a height in m AHD. The plate's heights are taken to be AHD because they agree with the gauge to within about 0.05 m (checked 2026-11-15); the other heights come from tape measurements down from the plate. These are AHD heights, not the LAT (port datum) heights the predictions use.
- **Gauge source:** Bureau of Meteorology, *Queensland Flood Warning Networks*, Section 5 (crossing levels) and Section 6 (gauge zero and datum), <https://www.bom.gov.au/qld/flood/networks/section6.shtml>, table dated 5 Jan 2022, looked up 2026-11-15. Station 540063 has gauge zero 0.00 m AHD, so its readings are m AHD. Station 540670 (Goodna, added 2026-11-23) is placed from Section 3 (index of river height stations, 27°36′01″S 152°53′39″E, rounded to 1 second; 75 m from the centreline at km 62.30); Section 6 lists no gauge zero for it, so its readings are local gauge height and its `height_m_ahd` is blank. The gauges page uses an estimated zero (−0.30 m AHD) from the tides, not a survey.
- **Columns:** `feature_id` (used by `observations.csv`), `kind`, `name`, `km` (on `centreline.csv`), `lat`, `lon`, `height_m_ahd` (for level references only: the height of the mark in m AHD, as the description says which part; blank otherwise), `description`, `source`, `last_seen` (date the feature was last seen in place, blank if not yet checked on the ground), `ref_media` (file name of a reference photo or video; the media themselves are kept privately, not in this repository).

---

## `observations.csv`

What field visits showed, one row per thing seen: whether a gravel run was running or drowned, or what the water surface looked like. Started 2026-11-14. The flow reports (which way the water was moving) are a separate record on the `reports` branch.

- **What is recorded:** what was seen, not what it means. For example, calm water above a run is recorded as `water_surface` `calm`, without claiming the tide reached it: it may be a pool held up by the run. Whether a run is drowned is judged at the run itself. Conclusions drawn from these rows (such as the Kholo Creek level that drowns each run) are kept with the project's notes, not here.
- **`kholo_min_m`, `kholo_max_m`:** the predicted level at Kholo Creek (m above LAT) over the observation's time span, from this project's model (`river_tides.heights()`) and that year's Brisbane Bar predictions. For 2023 those come from MSQ's 2023 file on data.qld.gov.au (download only; not stored here). It is a yardstick, not a prediction at the run: the model stops at Kholo Creek.
- **Values:** `quantity` is `run_state` (`running`, `marginal` or `drowned`), `water_surface` (`calm`, `rippled`, ...), `mark_state` (`covered` or `clear`: whether the water reached a level mark from `features.csv`, such as an observer's tape band) or `high_water_time` (the observed time of high water, `YYYY-MM-DD HH:MM`, a test of hypothesis H1 in `docs/hypotheses.md`). `confidence` is `certain`, `likely` or `unsure`, or `excluded` for a test that doesn't count under the hypothesis's rules.
- **Columns:** `obs_id` (date and number), `time_from_aest`, `time_to_aest`, `feature_id` (from `features.csv`, blank if none), `km_from`, `km_to`, `quantity`, `value`, `confidence`, `kholo_min_m`, `kholo_max_m`, `evidence` (media file names, kept privately, and any flow reports), `observer`, `notes`.

---

## `guesses.csv`

- **What:** the guesses behind the Guesswork page (`river_tides.py --sandbox`): from Kholo Creek (km 75.8) to the old weir ruin (km 87.4), and lower down where our gauges disagree with MSQ: the height ratios (roadmap item 29, 2026-11-29), the lags (item 32, 2026-11-29; from Port Office since item 39c, 2026-12-06), the ratios carried up from Goodna and the mean level raised from Wacol up (item 26, 2026-12-05 and 06). **Not predictions and not hypotheses** (those are in `docs/hypotheses.md`). The normal predictions page doesn't read this file.
- **Rows:** `G-lag` (min, the high-water lag at Kholo Creek; since roadmap item 27, 2026-11-29, it rises in a straight line to `G-lag-colleges-crossing`, 172.0 min at km 83.81 from gauge 540063's measured high waters, and carries on at that rate to the weir ruin; before that it was held at 160 min throughout, so every guessed point turned at once and near slack could not move up the reach. Since roadmap item 4, 2026-11-30, `G-lag` is MSQ's Kholo high-water lag, 150 min (it was 160, the mean of MSQ's two), so the rate is about 2.75 min per km and the weir ruin about 182 min), `G-split` (min, low-water lag minus high-water lag above Kholo: MSQ's Kholo figure, 20 min, carried up unchanged, as no gauge above Kholo reads through low water; item 4), and `G-ratio-spring` and `G-ratio-neap` (the ratio at the Bar's spring and neap ranges, read for each tide as `stations.csv` `ratio_spring` and `ratio_neap` are; until 2026-11-29 a single `G-ratio`, 1.25; held at MSQ's Kholo figures until 2026-12-05, since then Kholo's figures times the factor carried up from Goodna, status `carried`, roadmap item 26), used for every point above Kholo Creek, whose MSL is Kholo Creek's plus the guessed rise (`G-msl-<place>`, below), so heights there are on Kholo Creek's LAT; `G-datum` (Kholo Creek's LAT in m AHD; the page shows heights in m AHD as height + this); `G-floor-*` (a gravel-run crest in m above Kholo LAT at `km`: above it, the water is held at the crest when the tide is lower).
- **Guessed ratios below Kholo** (roadmap item 29): `G-neap-<place>` and `G-spring-<place>`, a pair at each council gauge from Breakfast Creek to Oxley Creek (City Gauge and Port Office as one, `city`), with its `km`. Each is the straight line through the gauge's measured range over the Bar's measured range against the Bar range (compare_gauges.py events, 2 to 29 Nov 2026), read at the Bar's neap (1.03 m) and spring (1.80 m) ranges. MSQ gives one ratio for every tide from Pinkenba to Indooroopilly; the gauges show it falling as the tide gets bigger (e.g. Oxley Creek 1.149 neap, 1.065 spring, against MSQ's 1.09). On the Guesswork page these replace `ratio_spring` and `ratio_neap` from the MSQ station below them (Cairncross Dock, km 9.3) to the first station above them with spring and neap figures of its own (Seventeen Mile Rocks, km 44.7), interpolated along the river; Indooroopilly's single ratio is skipped. Lags and MSL there stay MSQ's, so heights are on local LAT. The predictions page keeps MSQ's figures (Rowan, 2026-11-29).
- **Guessed lags below Kholo** (roadmap item 32, 2026-11-29): `G-lag-<place>` (min) at a council gauge, with its `km`: St Lucia 61.5 (mean of measured high- and low-water lags, 5 Nov to 6 Dec 2026; added 2026-12-06, roadmap item 39c), Oxley Creek 68.0 (mean of measured high- and low-water lags) and Jindalee 104.0 (high water; its floor hides low water), from compare_gauges.py over 1 to 29 Nov 2026. On the Guesswork page they replace MSQ's lags from the station below them (Port Office, km 19.9, since St Lucia was added; Tennyson, km 35.9, before) to the station above them (Wacol, km 56.5), interpolated along the river. Starting at Tennyson left a jump from MSQ's 60 and 80 min to Oxley Creek's 68 within half a kilometre: the worst kink on the Sanity check page (13 cm per km) and a low-water lag falling going upstream; Indooroopilly (92.5 min) and Seventeen Mile Rocks (80 min), whose published lags run backwards, are skipped, so the page shows no lag-reversed reach. The measured lags rise steadily upstream (St Lucia 61, Oxley Creek 68, Jindalee 104, Goodna 132, Moggill 137 min). The predictions page keeps MSQ's lags.
- **Ratios carried up from Goodna** (roadmap item 26, 2026-12-05): `G-carry-spring` and `G-carry-neap`, our spring and neap ratios at the Goodna gauge (BoM 540670, km 62.30), from its measured ranges over the Bar's on low-flow days (the Mt Crosby weir pool, BoM 540199, at most 7.00 m on the day and the day before), read at the Bar's spring and neap ranges as the item 29 ratios are. Each over MSQ's figure there (between Goodna and Moggill) is a factor (spring 1.037, neap 0.960). On the Guesswork page MSQ's spring and neap ratios are multiplied by it from Goodna up to Kholo Creek, the factor rising in a straight line from 1 at Wacol (km 56.5), the MSQ station below the two whose figures meet at the gauge; above Kholo `G-ratio-spring` and `G-ratio-neap` must be Kholo's MSQ figures times it (river_tides.py checks, to 0.0005), so there is no step at Kholo. Lags from Wacol to Kholo stay MSQ's; the mean level there takes the `G-msl` corrections (below). Goodna's gauge zero is unknown, which doesn't matter for a range.
- **Mean level** (roadmap item 26, 2026-12-05, extended 2026-12-06): `G-msl-<place>` (m, with its `km`), how far the mean water level there stands above MSQ's (above Kholo Creek, above Kholo's, which the model holds). The corrections are linear in km between the rows, 0 at the MSQ station below the two either side of the lowest row (Wacol, km 56.5), and carried on beyond the last at the last stretch's rate; they apply on the Guesswork page and its guess model on the Comparisons page (`river_tides.msl_delta`). `G-msl-moggill` is 0.086 m: the Moggill gauge (council, m AHD) stood that far above the guess, with the Bar's measured-minus-predicted level taken off (28 tides, 20 Nov to 4 Dec 2026; the same on low-flow and fresh days); it could instead be the gauge's zero (roadmap item 38). `G-msl-colleges-crossing` is 0.250 m: gauge 540063's high waters (zero 0.00 m AHD), on Kholo's LAT by `G-datum` and less the Bar's surge, stood that far above the guesses with the carried ratios (46 tides, 2 Nov to 4 Dec 2026; 0.288 m on the 14 low-flow-day tides), with no trend left with tide size. Together they make the mean level in m AHD rise steadily from Goodna to the weir ruin (about +0.28 m over MSQ's there), with no dip at Kholo. Interpretation findings F13 (high water at Colleges Crossing) and F14 (the slope from Moggill to Colleges Crossing) test them on new tides.
- **`G-datum`** changed 2026-11-29 (roadmap item 33, settling item 23) from −1.10 (the St Lucia–Oxley fits) to −0.944, the Kholo Creek survey mark (docs/data-sources.md). The Guesswork page's m AHD view (Height: m AHD) uses the six MSQ survey marks in `stations.csv` (`lat_below_ahd_m`), linear in km between them (a guess between marks; Port Office to Goodna is 42 km with none), and G-datum above Kholo, so the two meet at Kholo.
- **Columns:** `id`, `dated` (when the value was set), `value`, `unit`, `feature_id` (from `features.csv`, for crests), `km`, `place` (where the guess is anchored, as named in the Guesswork page's differences table), `status` (how it was set: `fitted` to our gauge data; `extrapolated`, fitted but read a little beyond the data, as Breakfast Creek's and Hawthorne's spring ratios are, whose fits saw Bar ranges only up to 1.70 m; `held` at MSQ's Kholo Creek figure; `carried`, MSQ's figure scaled by the factor fitted at Goodna (item 26); `survey mark`; `judgement` from field visits), `n` (tides fitted), `pm` (half-width of the 95% interval of the guess, t-based: of the fitted line at the Bar's spring or neap range for ratios, of the mean for lags), `sd` (tide-to-tide standard deviation of the measured values about the fit); `pm` and `sd` are in the guess's own unit, and only fitted and extrapolated guesses have `n`, `pm` and `sd` (roadmap item 35, 2026-11-30; worked out from the same fit inputs as the values, which they reproduce), `not_a_test_on` (dates, `;`-separated, or a run of days `YYYY-MM-DD..YYYY-MM-DD`, whose data the guess was tuned on, so they can't test it), `basis` (where the number comes from).
- **Changing a guess:** change `value` and `basis`, and set `dated` to the day of the change.

## `trip_guesses.csv`

The kayak trip planner's tidal influence presets (roadmap item 10, trip.html and
trip-guesses.html): the average speed, km/h, the tide adds to a kayak while the flow is
with it. Named, dated guesses, not measurements; kept apart from `guesses.csv`, which
holds the Guesswork model's own guesses. Columns: id (`T-influence-<name>`), dated, value,
unit (km/h), label (shown in the planner's list) and basis (shown when hovering over
"a guess"). The basis of the presets: Tiede, Cossu, Visscher, Grinham and Schlurmann (2025),
Turbulence and mixing variability in a microtidal estuary subject to mixed semidiurnal
tidal cycles, Frontiers in Marine Science 12:1447316, doi:10.3389/fmars.2025.1447316
(ADCP near Indooroopilly and at the mouth). Also the paddling speeds the planner's Boat
and Paddler lists fill in (`T-speed-<boat>-<relaxed|steady|fit>`, km/h, flat water, held
for 2 to 4 hours): recreational 3.5, 4.5, 5.5; touring or sea kayak 5, 6, 7.5; surfski or
racing K1 7, 8.5, 10.5; default touring, steady. Rules of thumb from paddling guides,
a club trip scale and forum reports (sources in each row's basis), not measurements.
`river_tides.py --trip` checks the file.

## `stations.csv`

**Source**

- **Current edition: *Semidiurnal Tidal Planes - 2027*** (in *2027 Semidiurnal and diurnal tidal planes*), Maritime Safety Queensland. Heights are above Queensland Port Datum, LAT (1992); Tidal Datum Epoch 2010-2029.
  https://www.msq.qld.gov.au/_/media/tmronline/msqinternet/msqfiles/home/tides/tidal-planes/2027-tidal-planes.pdf
  Retrieved 2026-11-17 (downloaded in a browser; MSQ's site refuses scripted downloads). 168,527 bytes, SHA-256 `c1f289f42bec59e2fc874116d89194b73bb11cdcf5f43c421b1db1da7e464648`. A copy is kept privately, not in this repository.
- **Adopted 2026-11-17 (item 13, policy: use each new year's planes once published).** Every Brisbane River row (Brisbane Bar, Boat Passage to Kholo Creek: 14 lines) is identical in the 2026 and 2027 editions, character for character: time differences, MHWS, MHWN, MLWN, MLWS, MSL, ratio, HAT, permanent marks and reference levels. Every value in this file was re-checked against the 2027 table by script, including the four derived ratios recomputed from its spring and neap ranges: 0 mismatches. So no value changed, and the model output is unchanged. (An earlier look on 2026-11-08 compared mainly the lags.)
- Previous edition: *Semidiurnal Tidal Planes - 2026*, https://www.msq.qld.gov.au/_/media/tmronline/msqinternet/msqfiles/home/tides/tidal-planes/2026-semidiurnal-tidal-planes.pdf. 623,818 bytes, SHA-256 `dcf4b4fb95ea1e4dc6445122cae851c5fbcc589801881033a4a4d7bc2fbd9d16`. Retrieved on or before 2026-10-05 (the date of the owner's saved copy); this file was first built from it on 2026-11-07.
- MSQ tidal planes page: https://www.msq.qld.gov.au/tides/tidal-planes. It says the standard ports' planes are fixed from the 2022 edition until the epoch is reviewed, but secondary ports (all the river stations) are updated as new observations become available, so check each new edition.
- Licence: Creative Commons Attribution 4.0 (CC BY 4.0), by default. Checked 2026-11-08: MSQ refers to the Queensland Government *Open Data, Information Sharing, Access and Use Policy*, which makes CC BY 4.0 the default licence for government data:
  https://www.forgov.qld.gov.au/information-technology/queensland-government-enterprise-architecture-qgea/qgea-directions-and-guidance/qgea-policies-standards-and-guidelines/open-data-information-sharing-access-and-use-policy
  MSQ's open data page (https://www.msq.qld.gov.au/tides/open-data) says tide data is published "as part of the Queensland Government's Open Data initiative". Neither the PDF nor the tidal planes page states a licence of its own, so this rests on the policy default.
- Attribution: "Contains data from Maritime Safety Queensland, © State of Queensland (Department of Transport and Main Roads), licensed under CC BY 4.0."

**Derivation**

This file is hand-built, not a copy of anything published, so record any change to it here.

- 13 stations, from Brisbane Bar to Kholo Creek. Mt Crosby Weir is not in the MSQ table, so the model stops at Kholo Creek.
- `lat` and `lon` are as given in the tidal planes table, rounded to about 1 arc-minute (up to ~1.6–1.85 km), except Brisbane Bar (see Changes).
- `lag_hw_min` and `lag_lw_min` are the published high-water and low-water time differences relative to Brisbane Bar, in minutes.
- `lag_min` is the mean of `lag_hw_min` and `lag_lw_min`, shown on the pages. Since roadmap item 4 (2026-11-30) the model reads `lag_hw_min` and `lag_lw_min`: a place's lag is its HW lag at the Bar's high water and its LW lag at the Bar's low water, on a half-cosine in time between (`river_tides.bar_times`), so its high and low water fall at MSQ's published times. Before, the model used `lag_min` alone (v0.1.0), up to 12.5 min off MSQ's times from Tennyson up. A row with either blank uses `lag_min`.
- `ratio` is the height ratio relative to Brisbane Bar:
  - Pinkenba to Indooroopilly: the published ratio.
  - Stations marked `**` in the PDF (non-linear transfer, no ratio published): **derived** as the mean of the spring and neap range ratios against the Bar. The Bar values used were spring range 1.80 m and neap range 1.03 m. This is an estimate, and the spring and neap ratios diverge upriver (Moggill is about 1.14 vs 1.38).
  - **Bremer River, Warrego Highway Bridge** (added 2026-11-28, roadmap item 19a; `river` = `bremer`): MSQ's only Bremer station, from the same table (2026 edition; 2027 identical). Position 27°35′ S 152°49′ E; HW +2:30, LW +2:55 (mean 162.5 min); MHWS 2.22, MHWN 1.87, MLWN 0.50, MLWS 0.26, MSL 1.21 m; `**`, no ratio published, so derived as above: spring (2.22 − 0.26) / 1.80 = 1.09, neap (1.87 − 0.50) / 1.03 = 1.33, mean 1.21. `chainage_km` is km along the Bremer centreline from the confluence: the Warrego Highway (M2) bridge crosses the river at Bremer km 5.26 (OpenStreetMap), and MSQ's arc-minute position snaps to 5.35, so 5.3. Between the confluence (Brisbane km 70.05, where the Brisbane's interpolated values are used: lag 149.6 min, ratio 1.258, MSL 1.252) and the bridge, `river_tides.py` interpolates linearly along the Bremer. Above the bridge (Ipswich, km 16.7 at the David Trumpy Bridge) there are no published figures, so no prediction (the 14 Nov rule).
  - Reviewed 2026-11-07 (v0.3.0): the spring-only range ratio was considered and rejected. It is exact at springs but understates neap swings by up to ~22 % (Kholo); the mean is within about ±12 % in both regimes. A ratio that varies with the Bar's current range is a candidate v0.4 item.
  - Since roadmap item 5 (2026-11-29) `ratio` is shown on the pages but no longer read by the model: see `ratio_spring` and `ratio_neap`.
- `lat_below_ahd_m` (added 2026-11-29, roadmap item 33): how far the station's LAT lies below AHD, from its survey mark: MSQ's height above LAT less the mark's AHD height in Queensland's survey control register (table and source in `docs/data-sources.md`). Only the six stations with a mark have it: Brisbane Bar 1.243 (MSQ's published AHD for station 046046A, adopted 2026-12-10; the survey mark gives 1.238), Pinkenba 1.233, Port Office 1.229, Goodna 1.069, Moggill 1.090, Kholo Creek 0.944. Used by the Guesswork page's m AHD view and its differences table, and (the Bar's) by the Sanity check page's surface snapshots; the model doesn't read it.
- `ratio_spring` and `ratio_neap` (added 2026-11-29, roadmap item 5): the ratios the model uses, from the 2027 table.
  - `**` stations: spring = (MHWS − MLWS) / 1.80 and neap = (MHWN − MLWN) / 1.03, the Bar's spring and neap ranges (MHWS 2.22, MHWN 1.84, MLWN 0.81, MLWS 0.42), to 4 decimals; their mean is the `ratio` above (checked to ±0.005 when the columns were added). E.g. Kholo Creek (2.17 − 0.19) / 1.80 = 1.1000, (1.83 − 0.38) / 1.03 = 1.4078.
  - Stations with a published ratio (Bar, Boat Passage, Pinkenba to Indooroopilly): both equal to it. Their spring and neap ranges give the same ratio within 0.01 (e.g. Port Office 1.028 and 1.029 against the published 1.03), so MSQ treats this reach as a linear transfer.
  - How `river_tides.py` uses them (`ratio_at`, `bar_ranges`): R is the Bar's range of each whole rise and fall of the Bar predictions, placed at its middle and linear in time between middles, read at the same lagged time as the Bar height; the ratio lies on the straight line through (1.03, `ratio_neap`) and (1.80, `ratio_spring`), with R first held within 0.7 to 2.2 m (`RANGE_CLIP_M`; the Bar's ranges in 2026-27 run 0.38 to 2.58 m). Changing the ratio smoothly between middles avoids steps at high and low water. The pages apply the same formula from the ranges Python sends (`check_parity.py`).
  - Why the limits 0.7 to 2.2 m: compare_gauges.py over 2 to 29 Nov 2026 with three settings. Holding R within MSQ's 1.03 to 1.80 left about 40 % of the spring-neap trend in the high-water errors at Jindalee and Moggill; 0.7 to 2.2 and no limit both removed it (Moggill slope −0.207 → 0.000 and +0.011 m per m of Bar range) and gave the same RMS within 2 mm (Jindalee 0.111 → 0.086, Goodna 0.103 → 0.082, Moggill 0.116 → 0.085 m). The limits stop the straight line running on to ratios far outside MSQ's (Kholo would reach 1.67 on the smallest tides), which no data checks. Details: the 2026-11-29 item 5 notes (project notes, not in this repository).
- `msl_m` is mean sea level from the same table, in metres above the station's **own** local LAT. Added in v0.3.0 for the absolute-height baseline.
- `range_m` is the spring range, MHWS − MLWS, from the same table. Added in v0.3.0 as a reference column; the script does not use it for the ratio.
- `chainage_km` is distance along the river from the Brisbane Bar gauge, measured on `centreline.csv`. Each station's `lat`/`lon` is snapped to the nearest point on the centreline, and the result is rounded to 0.1 km. Written by `python build_centreline.py --write-stations`. Because the positions are rounded to ~1 arc-minute, each value carries roughly ±1 km of uncertainty. Tennyson is the weakest snap: about 1.1 km off the line, with another reach about 0.8 km further away.
- Header: `name,lat,lon,chainage_km,lag_min,lag_hw_min,lag_lw_min,ratio,msl_m,range_m,note`.
- `note` records the provenance of each ratio (published, or derived with the spring and neap values used).
- 14 rows: the 13 stations plus a `Mt Crosby Weir` placeholder with empty values, which the script skips. Fill it in only from a source.
- Line endings are CRLF. `build_centreline.py` keeps them when it rewrites the file.
- SHA-256 (2026-11-17, after the changes below): `7f50b9ce37d78f5891afb742d9c03466f3f1e9c4fbefb5d73d8cc8883374a7af`.

**Changes**

- 2026-11-17: source moved to the 2027 edition (identical values, see Source). Only the Mt Crosby Weir note changed: "NOT in MSQ 2026 or 2027 planes".
- 2026-11-07 (v0.3.0): added `msl_m` and `range_m` from the MSQ 2026 tidal planes table. No existing values changed. Lags and published ratios were re-checked against the same table and all match.
- 2026-11-07: `chainage_km` replaced with distance measured along the river centreline. The old values were straight-line distances between consecutive stations and understated river distance by up to about 34 % (Kholo Creek 56.6 → 75.8 km, Moggill Ferry 49.2 → 68.6 km). Boat Passage now snaps to 0.0 km (it was 3.7). This does not affect the model, because its lag is 0 and its ratio is 1, the same as the Bar.
- 2026-11-07: Brisbane Bar `lat`/`lon` changed from -27.3667, 153.1667 to -27.4016, 153.1574, the current gauge at Whyte Island (see `centreline.csv`, Gauge position). The old value matches the historical "West Inner Bar" position listed by PSMSL and GLOSS.

**Known quirks**

- Lags are not strictly monotonic. Seventeen Mile Rocks (80 min) is earlier than Indooroopilly (92.5 min). This comes from the published table, not a transcription error.
  - It is almost all low water: HW is +1 20 at both places, while LW goes from +1 45 (Indooroopilly) to +1 20 (Seventeen Mile Rocks).
  - Checked 2026-11-08: every Brisbane River row is identical in the 2025 and 2026 *Semidiurnal Tidal Planes* (the only change is the Port Office benchmark), so this is a long-standing value, not a new typo. Still the same in the 2027 edition (checked 2026-11-17).
  - Seventeen Mile Rocks and every place above it are marked `**`, which the PDF defines as "Tidal planes determined through non-linear tidal transfer. Contact MSQ Tidal Unit for further information."
  - Query emailed to the MSQ Tidal Unit on 2026-11-08 (how the two places were derived, and how to use `**` time differences). Record the reply here.

**Known limitations**

- **No common vertical datum.** Each station's heights (including `msl_m`) are above its own local LAT, not a shared reference. MSL "falls" from 1.43 m at Tennyson to 1.10 m at Kholo, but because the datums differ this says nothing reliable about the real water-surface gradient. Absolute heights built from `msl_m` are fine to display per point, but must not be differenced between points; the surface-slope proxy uses the anomaly instead.
- **Tidal asymmetry upstream.** HW and LW lags differ (by up to 25 min at Indooroopilly and 20 min at Kholo), and MLWS falls faster than MHWS upriver. Since roadmap item 4 (2026-11-30) the model uses both lags, so high and low water come at MSQ's times; between them it stretches the Bar's curve in time (a half-cosine change of lag), which is the project's choice, as MSQ publishes only the turning points. The council gauges measure a much smaller HW to LW difference than MSQ's (Comparisons page; Interpretation F2), so the Guesswork page uses one guessed lag where they measure the two equal (Tennyson to Wacol).
- **Heights below LAT upstream at big springs – fixed by roadmap item 5 (2026-11-29).** The `**` stations used the mean of the spring and neap ratios, which overstated the spring swing (Kholo: 1.25 used vs 1.10 at springs), so on large spring tides the model went below local LAT (2026-27: 397 hours below at Kholo, lowest −0.30 m). Now the ratio follows the size of each tide (`ratio_spring`, `ratio_neap`, below); over 2026-27 no point goes below its LAT (Kholo lowest +0.01 m).
- **The ratio varies below Seventeen Mile Rocks too, but MSQ's figures don't.** For Pinkenba to Indooroopilly MSQ's spring and neap ranges give the same ratio as the published one (within 0.01), so the model holds it constant there. The council gauges disagree (compare_gauges.py, 2 to 29 Nov 2026): measured range against the Bar's falls from 1.16 on the smallest tides to 1.02 on the biggest at Oxley Creek (km 36.4), less at St Lucia and in the city. Left as published (Approach A); recorded for roadmap item 28.
- **Low-water lag runs backwards between Indooroopilly and Seventeen Mile Rocks** (km 37.6 → 44.7, LW lag 105 → 80 min; HW 80 at both, from the published table). Interpolated along chainage, low water appears to arrive earlier further upstream across this reach. Left as published and labelled on the page.
- **Windows at the edges of the year.** Upstream points read the Bar up to 175 min (the low-water lag at Warrego Highway Bridge on the Bremer; Kholo's is 170) before each frame, and the window includes its end frame. With only the 2026 file, a window must therefore start at 2026-01-01 02:55 or later and end by 2026-12-31 23:50. So `--start 2026-01-01` fails, and so does `--start 2026-12-31` with the default 24 h (its last frame is 2027-01-01 00:00); use e.g. `--hours 23.5` there, or add the next year's file. The script stops with a message saying which end is short.

---

## `qld_watercourse_brisbane_river.geojson`

**Source**

- *Watercourse lines - Queensland*, Department of Resources, State of Queensland. Dataset series: https://www.data.qld.gov.au/dataset/hydrographic-features-queensland-series
- Downloaded from the ArcGIS service `InlandWaters/WaterCoursesAndBodies/MapServer`, layer 33, by `build_centreline.py` with the query `name='Brisbane River'` inside the box 152.70–153.25 E, -27.65 to -27.30.
- Retrieved: 2026-11-07.
- SHA-256: `3ac08dd90217c46caf1375adab40b9e8efe4e83ccc2c80d5bc374bc2f184eef8`. Size 132,135 bytes.

**Licence**

- Creative Commons Attribution 4.0 (CC BY 4.0, https://creativecommons.org/licenses/by/4.0/). Confirmed 2026-11-08 on the dataset series page (https://www.data.qld.gov.au/dataset/hydrographic-features-queensland-series), which states this licence explicitly. Also shown on the listing for the North East Coast drainage division subset; the ArcGIS service metadata says the dataset "has no use limitations".
- Attribution: "Contains data from Watercourse lines - Queensland, © State of Queensland (Department of Resources), licensed under CC BY 4.0."

**Format**

- GeoJSON FeatureCollection, WGS84 lon/lat, 290 line features as returned by the service.
- Most segments are `feature_type` "Connector" (the routing line drawn through the river's water area), captured from 50 cm SE Qld orthophotography, some from 10 cm Brisbane South imagery.

**Processing**

None. Stored exactly as returned. All processing happens in `build_centreline.py`.

---

## `qld_watercourse_bremer_river.geojson`

**Source**

- The same layer as `qld_watercourse_brisbane_river.geojson` (same licence and attribution), downloaded by `build_centreline.py --river bremer --fetch` with the query `name='Bremer River'` inside the box 152.55–152.90 E, -27.75 to -27.54.
- Retrieved: 2026-11-28.
- SHA-256: `440f0ada50ce241e0e4c44262d3e79c16ff117f29d7cafa8704d8e8499d5a091`. Size 156,105 bytes. 205 line features (Watercourse and Connector).

**Processing**

None. Stored exactly as returned.

---

## `centreline_bremer.csv`

Derived by `build_centreline.py --river bremer`: the shortest path through the Bremer segments from the node nearest the Brisbane centreline (the line ends on it, 0 m away) upstream, cut at 30 km (enough for the MSQ station at km 5.3 and for flow reports, item 19b; not to the source). km 0 is the confluence, at Brisbane km 70.05 (-27.583172, 152.855467), between Moggill Ferry (68.6) and Kholo Creek (75.8). 203 of 205 segments used (1.27 km of side channels left out). Columns as `centreline.csv`.

---

## `centreline.csv`

**Derivation** (`build_centreline.py`)

1. Segments are joined at shared end points into a network.
2. The main stem is the shortest path from the mouth end (the network node nearest the gauge) to the node farthest along the network (152.69874 E, -27.50000, where the river leaves the download box, upstream of Mt Crosby). This drops 21 segments (5.49 km): side channels around islands, including the split channel near 152.79–152.80 E, -27.54 to -27.56, and pieces not connected to the main stem.
3. A 1,131 m straight segment joins the gauge to the mouth end of the line. It is then turned 28.2° about the mouth end, keeping its length, so its km 0 end is mid-channel at -27.398470, 153.153058 (towards -27.398662, 153.152957, a mid-river point picked from Google Maps on 2026-11-17; `KM0_TOWARD_*` in the script). The published gauge position is the end of the Whyte Island jetty, on the south-east edge of the channel, so the unturned segment hugged the south bank. Because the length is kept, chainage is unchanged everywhere: km 0 is still the gauge's distance along the river, and the gauge is about 550 m east of the drawn km 0. Stations are snapped to the unturned line, so the Bar stays at km 0.
4. Chainage is cumulative length along the line on a local flat projection centred on 27.5 S (scale error under 0.2 % over this area).

- Header: `lon,lat,chainage_km`. 957 vertices, ordered from km 0 (mid-channel off the gauge, see step 3) upstream. Chainage 0 at the gauge, 116.74 km at the upstream end.
- Gauge position: Brisbane Bar (Whyte Island), 27° 24.096′ S, 153° 9.444′ E, from https://www.qld.gov.au/environment/coasts-waterways/beach/tide-sites/brisbane-bar (checked 2026-11-07). An older position, -27.36666, 153.16666 ("West Inner Bar"), is listed by PSMSL and GLOSS (https://psmsl.org/data/obtaining/stations/822.php). It is rounded to whole arc-minutes, out in the bay about 4 km away, and appears to be historical.
- SHA-256 (built 2026-11-17, with the turned km 0 segment): `df2d90fe07f60c0b344beb597e157cdfe08553339d0d26f2ae0eaf726a774cdd`. Size 29,911 bytes. Only the first row differs from the 2026-11-07 build (`f5e7a1c2…`).
- Rebuild with `python build_centreline.py` (it reuses the saved download; `--fetch` downloads it again and replaces it). The output should match the checksum above.

**Known limitations**

- The centreline follows the mapped main channel. It is not a navigation channel or thalweg.
- Station chainage inherits the ~1 km uncertainty of the station positions (see `stations.csv`). `build_centreline.py` only rewrites `stations.csv` when run with `--write-stations`.

---

## `sources.toml`

- **What:** one entry per collected data source (council, BoM, MSQ and storm tide gauges, the hand-filled 540063 table, flow reports), plus planned ones (cameras, freshwater flow) as placeholders. Field observations are left out: they are made by hand when someone is on the river, so there's no rate to fall behind. The collection status pages (roadmap item 17) are built from it. Added 2026-11-29.
- **Fields:** `id`, `name`, `kind`, `status` (`active` or `planned`), `stored_at` (branch and folder), `collectors` (from the `[collectors]` table: `github_actions`, `local_timer`, `hand`; the same labels end the collectors' commit messages), `cadence`, `units_from` (where the list of units, such as gauges, comes from: the lists stay in the collector or `bom/stations.csv` and aren't copied here), `value_units`, `expected` (readings per unit per day; rules in the file's header), `event_units`, `retention_at_source`, `recoverable`, `warn_after`, `alert_after`, `unit_silent_after`.
- **Thresholds** are on the age of the last successful collector run for the source. A unit is silent when its newest reading lags its source's newest reading by more than `unit_silent_after`. The values were set from the readings of 18 to 28 Nov 2026: the longest normal gap was 8 h for a council gauge (Jindalee) and 7.1 h for a BoM gauge.
- **Logical names only.** Nothing in this file names a machine, path or account; machine details for the private status page are kept outside the repository.
- **Changing it:** edit the file, then run `python sources.py`, which checks it (durations, known collectors, warn before alert, alert before a recoverable source's readings expire) and lists the sources.
- **Status files** (item 17d): each collector job writes `status/<collector>-<job>.json` (its latest run: per source the result, counts and newest reading; per step ok or failed, with an error class; a source the job touches only on some runs, such as the 540063 fill the timer delivers, keeps its last entry with that entry's own `run_time` until it is touched again) and `status/daily/<collector>-<job>-YYYY-MM.csv` (runs, ok, no new and failed per source per day) on the data branch it collects into, in the same commit as its data. `status.py` writes them from a fixed allowlist: no free text, no paths or machine names, and failures only as an error class (`network`, `timeout`, `source_format`, `git_pull`, `git_push`, `other`). Tests: `python -m unittest discover tests`.

---

## Updating

When a new year's file is added, or `stations.csv` changes:

1. For a new year of Bar predictions, once MSQ publishes it (2027 appeared in September 2026), run `python fetch_bar.py --year YYYY`. Check the new tidal planes PDF against `stations.csv`. Then add the file and update the relevant section above: source URL, retrieval date, checksum, and any processing.
2. Commit the data and this README together, with a message saying what changed.
3. If the change alters the output, bump the minor version tag.
