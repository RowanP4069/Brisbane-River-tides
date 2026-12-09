# Data sources: research notes

Research for roadmap items 12 (APIs instead of file downloads), 13 (2027 data) and 7/8 (measured water levels). Checked on 8 November 2026. Nothing here is used by the code yet. It records what exists, how to reach it, and what to watch out for.

## Summary

- **The 2027 data is already published.** The 2027 Brisbane Bar predictions are on data.qld.gov.au (added 3 September 2026), and the 2027 tidal planes PDF is on MSQ's site. Item 13 can be done now rather than in a rush in late December.
- **The Bar predictions have an API.** data.qld.gov.au serves every year's predictions through its query API, and a web page is allowed to call it directly. The download for item 12 can become one API call, and the same API could feed a page that picks its own day (item 3, option B).
- **Brisbane City Council publishes live river levels at eight places on the Brisbane River,** from the mouth of Breakfast Creek up to Moggill. It's open data (CC BY 4.0) with an API a web page can call directly. **But it only keeps the last 72 hours.** History for item 8 has to be collected by us, starting as soon as possible.
- **First comparison:** at Port Office, MSQ's official prediction matches the council gauge to within about 4 cm (standard deviation), with timing within 5 minutes, over the last 72 hours. On those three days, LAT was about **1.22 m below AHD** there.

## Item 12: the current downloads

| Data | Now | API? |
|---|---|---|
| Brisbane Bar predictions (`bar_2026_10min.csv`) | CSV downloaded by hand | **Yes.** It's in the data.qld.gov.au datastore, so it can be queried with `datastore_search` / `datastore_search_sql`. Pages may call it directly (CORS `*`). |
| Tidal planes (`stations.csv`) | Typed in by hand from MSQ's yearly PDF | **No.** It's only published as a PDF, and the table would have to be read from the PDF text. That's not worth automating for one update a year. |
| Watercourse line (`qld_watercourse_brisbane_river.geojson`) | `build_centreline.py --download` | **Already an API** (Queensland spatial ArcGIS REST service). |

Brisbane Bar predicted interval data, one resource per year:

| Year | Resource id | Rows |
|---|---|---|
| 2026 | `11f33b0e-953f-46f4-84a9-1aa0a779a5e7` | 52,560 (= 365 × 144, as expected) |
| 2027 | `458352c5-4038-4f55-a489-9ffa0e25af97` | **72,620.** That's more than one year of 10-minute values. Check for duplicates or extra days before using it (item 13). |

Example query: `https://www.data.qld.gov.au/api/3/action/datastore_search?resource_id=<id>&limit=5`. The columns are the same as in our CSV (`_id, Date, Time, Ind, Reading`). The values come back as text, and the rows aren't guaranteed to be in time order.

The one-resource-per-year layout means a year change still needs the new resource id. It could be looked up from the dataset (`package_show?id=brisbane-bar-tide-gauge-predicted-interval-data`) by matching the year in the resource name.

## Item 13: 2027 notes

- **Predictions:** see the table above.
- **Tidal planes:** the 2027 PDF is linked from <https://www.msq.qld.gov.au/tides/tidal-planes>. The Brisbane River rows are on page 2, and at a glance they match 2026. The Indooroopilly / Seventeen Mile Rocks lag reversal is still there (Indooroopilly +1:20 / +1:45, Seventeen Mile Rocks +1:20 / +1:20). **Adopted 2026-11-17:** a full check found every Brisbane River row identical to 2026 in every column, so `stations.csv` is unchanged apart from its source (see `data/README.md`). MSQ's site refuses scripted downloads (HTTP 403), so the PDF has to be saved from a browser.
- **Bar MSL:** MSQ's tidal datum page gives a Bar MSL of **1.351 m** "used for the tidal predictions for 2027", while the planes table still lists 1.32 m. That affects the anomaly baseline (`MSL_Bar`). Decided 2026-11-08: keep 1.32 m, the planes table value (the 2027 table still lists 1.32 m; the difference is 1 cm or less).

## Items 7/8: measured water levels

### Brisbane City Council telemetry

- **Datasets** on data.brisbane.qld.gov.au: the readings (wide format), `-observations` (one row per reading, easiest to use) and `-metadata` (gauge list).
- **Licence:** CC BY 4.0. Publisher: Brisbane City Council.
- **Access:** an Opendatasoft API, for example `/api/explore/v2.1/catalog/datasets/telemetry-sensors-rainfall-and-stream-heights-observations/records?where=gauge="E1855"`. **Web pages may call it directly (CORS `*`).**
- **Units and datum:** metres, AHD.
- **Time step:** 5 minutes, but many slots are empty. Over 72 hours, the river gauges filled 20–50 % of slots. Times are UTC in `measured`, and AEST in `measured_text`.
- **History: a rolling 72 hours only.**
- These are the same gauges BoM shows on its flood pages. The awaremate.app river-heights site shows BoM's copy of the Brisbane City gauge (540198 = E6749).

Gauges on the Brisbane River itself, listed downstream to upstream:

| Sensor | BoM no. | Name | Notes |
|---|---|---|---|
| E1594 | 540286 | Mouth of Breakfast Ck, Newstead | |
| E1857 | 540685 | Hawthorne AL | |
| E6749 | 540198 | Brisbane City Gauge AL | |
| E1855 | 540684 | Port Office Gauge | Same reach as MSQ's Port Office secondary place |
| E1856 | 540683 | St Lucia AL | |
| E1588 | 540274 | Mouth of Oxley Ck, Graceville | |
| E1765 | 540682 | Jindalee (BCC) AL | Lowest reading in 72 h was +0.10 m, against about −0.85 m downstream. **Check whether it reads the bottom of the tide.** |
| E1764 | 540201 | Moggill (BCC) AL | Lowest reading −0.07 m. Same question. |

The council also has dozens of creek gauges and rain gauges, which could be useful for item 9.

### MSQ (Maritime Safety Queensland) tide gauges

Listed on <https://www.msq.qld.gov.au/tides/open-data>. All are CC BY 4.0 and in metres above LAT.

- **Brisbane Bar near real time:** `https://opendata.tmr.qld.gov.au/Whyte_Island.txt`.
  - 1-minute readings covering about the last week, updated every 10 minutes. The data isn't checked, so it can contain errors.
  - **No CORS header,** so a web page can't fetch it directly; it would need a server-side step.
  - The datastore copy on data.qld.gov.au stopped in 2019. Use the file.
- **Brisbane Bar archived (measured, checked) data:** 10-minute, yearly files up to 2025, in the datastore.
- **Pinkenba (Gateway Bridge) archived measured data:** 10-minute, yearly up to 2025, in the datastore. MSQ has no near-real-time feed for Pinkenba.
- **Official predictions for Pinkenba and Port Office:** 10-minute series, also in the datastore. Port Office 2026 is resource `68b27a91-0163-4872-8433-d2765f6f670d`. These give us a free check of our own model at two places.

### Gauges at the river mouth (MSQ station reports, 2026-12-09)

From Brisbane City Council's Flood Information Officer (email of 2026-12-09) with MSQ's Tidal Station Details and Related Datum Details reports for 046046A, 102184 and 101183 (reports created 24 Mar 2026; copies kept privately, not in this repository). The first three sit together at the Whyte Island jetty (same position to a few metres); Seqwater's is furthest out. All are radar (non-contact), so water density doesn't affect them.

| ID | Name | Operator | Sensor | Notes |
|---|---|---|---|---|
| 046046A | Brisbane Bar | MSQ | Vega Puls62 radar, DT80 logger | The standard port: predictions come from it; part of GLOSS. Our `msq_bar/` feed. |
| 102184 | Whyte Island (Brisbane Bar) | Port of Brisbane | Vega WL61 radar | Auxiliary to 046046A, to confirm it works (MSQ standard for under-keel clearance). |
| 101183 | Whyte Island | DETSI Coastal Impacts Unit | Vega 61 radar, Vaisala barometer | Installed 27 Feb 2018, LAT from 046046A's marks. Very likely the Coastal Data System site `whyteislandnx` (the council's email links 101183 to that dataset; not confirmed by DETSI), already archived in `cds/` (below). The CSV feed has no pressure column. |
| 540495 | Moreton Bay at Whyte Island | Seqwater | OTT RLS radar | ALERT and cellular; furthest out. In BoM's bulletin IDQ60286 (m AHD), which `collect_gauges.py` already fetches, but not saved. |
| 046047A | Gateway Bridge (Pinkenba) | MSQ | Vega Puls62 radar, Gill Windsonic wind | 10-minute history only (above); no live feed. |

046046A's datums (Related Datum Details): **AHD 1.243 m above LAT** (listed 2009, and the same in 1994; a note of 20 Oct 2020 says PSM 82146 (RM8) is to be adopted for the AHD separation, not yet reflected, so this may change). Tidal planes, epoch 2010–2029: HAT 2.78, MHWS 2.22, MHWN 1.84, **MSL (Z00) 1.323**, MLWN 0.81, MLWS 0.42 m above LAT, matching `MSL_Bar` 1.32 and the planes in `stations.csv`. (102184's report lists Z00 as 0.323, apparently a typo: its other planes match.) Station history: bubbler on the West Inner Bar beacon until 1998, air acoustic at Whyte Island from 18 Mar 1998, Vega radar since mid-2005. The 2004 metadata says each reading is an average of 12 samples 15 s apart, clocks are kept within 2 minutes of AEST, and tide-pole checks agree within 0.05 m (standard deviation); whether that still holds for the current logger is not known (asked of MSQ with roadmap item 2). A clock error at the Bar would shift every measured lag by the same amount.

### Queensland Government storm tide monitoring (Coastal Data System)

Checked 2026-11-09, after seeing the Pinkenba Wharf chart embedded on a third-party site.

- **Live charts:** `https://apps.des.qld.gov.au/waves/graphs/<site>_tide.png`, 600×480 images showing actual, predicted and residual levels in m above LAT, with AHD and HAT marked. They're redrawn hourly. There's one for **Brisbane River (Pinkenba Wharf)**, `pinkenbawharf_tide.png`.
- **Pinkenba is a chart only.** There's no data file for it: it isn't in either CSV feed below, and it has no site page under qld.gov.au/tides (guessed URLs return 404, and directory listings return 403). The only Pinkenba data stays the yearly archive above. Reading values off the image would be fragile, so it isn't worth doing. If live Pinkenba matters later, ask the Coastal Impacts Unit whether `pinkenbawharf` could be added to the CSV feed.
- **Two 7-day CSV feeds** (CC BY 4.0, data.qld.gov.au "Coastal Data System – Near real time tide data" and "… storm tide data"):
  - `https://apps.des.qld.gov.au/data-sets/storm-tides/stdtide-7dayopdata.csv`, 24 sites
  - `https://apps.des.qld.gov.au/data-sets/storm-tides/tide-7dayopdata.csv`, 61 sites
  - Columns: `Site, Seconds, DateTime, Water Level, Prediction, Residual, Latitude, Longitude`. 10-minute steps, last 7 days, DateTime in AEST (checked against Seconds), m above LAT.
  - Near Brisbane: `whyteislandnx` (Brisbane Bar), plus the Moreton Bay sites `shorncliffe`, `scarborough`, `tangalooma`, `rabybay`, `birkdale`, `bananabank`, `goldcoast`, `coombabahst` and `goldenbeach`.
  - **Useful for:** the official residual at the Bar (a check on our weather baseline), and measured levels across Moreton Bay for roadmap item 15.
  - **Archived since 2026-11-09:** `collect_gauges.py` saves the Bar and the 11 sites above daily to `cds/YYYY-MM.csv` on the gauge-data branch, with the prediction (the residual is just the difference). The sister feed `stdtide-7dayopdata.csv` gave identical values for every shared reading, so only the larger feed is fetched. Its Bar readings match the MSQ 1-minute feed to within 2 mm (median).

### Queensland water monitoring (WMIP), upstream gauges

- **Web service:** `https://water-monitoring.information.qld.gov.au/cgi/webservice.exe` (Kisters Hydstra JSON). It returns `"licence":"CC_40_BY"`.
- **No CORS header,** so it's for server-side or offline use only.
- **History:** long, decades at the main stations.
- **Stations of interest:**
  - **143001C Brisbane River at Savages Crossing** (below Wivenhoe): level and flow. Flow was about 5 m³/s on 6 November.
  - **1430096 Brisbane R at Worlds End Pocket, Fernvale.**
  - **1430912 St Lucia** and **1430126 Murarrie:** listed on the Brisbane River, but what they measure is not checked yet.
- For item 9, the tributaries (Bremer and Lockyer) are still to be found. Seqwater dam releases also need a source; none was found yet.

### BoM

BoM shows the council gauges on its flood pages, and runs Water Data Online. Its reuse terms are tighter than CC BY, and the council API is the original source of the same readings, so BoM isn't needed for now.

**Update 2026-11-17:** BoM is now collected, for the gauges the council API doesn't have (540063 Colleges Crossing, 540256 Kholo Bridge, Mt Crosby, Savages Crossing, Wivenhoe Dam tailwater and others above the tidal reach).
- **Route:** BoM's public anonymous FTP, `ftp://ftp.bom.gov.au/anon/gen/fwo/IDQ60286.html` (Brisbane basin river height bulletin). BoM's README for the FTP describes it as the place for current products, so it suits a script. The bom.gov.au web pages and Water Data Online refuse scripts (HTTP 403) and are not fetched by script.
- **Limit:** the bulletin has only each gauge's latest reading, so `collect-bom.yml` runs every 15 min, and the series has gaps where runs are late. A gauge's web table (e.g. <https://www.bom.gov.au/fwo/IDQ65389/IDQ65389.540063.tbl.shtml>) keeps about two weeks and can fill gaps by hand.
- **Terms:** the bulletin and tables say their material is CC BY (Australia) "unless otherwise noted", and that most river height data comes from other agencies whose terms apply. No other terms are noted for these gauges, so they are used under CC BY with attribution, and will be removed if a supplier objects (decided 2026-11-17).

## First check: Port Office, measured vs predicted

Last 72 hours (5–8 Nov 2026): council gauge E1855 (AHD) compared with MSQ's official Port Office prediction (LAT), 396 readings:

- Prediction minus measured: **mean 1.216 m**, standard deviation 0.045 m (0.039 m with the prediction 5 minutes earlier).
- **What it means:** the official secondary-port prediction tracks the real river well at the city reach on ordinary days.
- **The offset:** LAT ≈ AHD − 1.22 m at Port Office. That figure also contains whatever the river was doing on those days (flow, weather). For the exact figure, look up the AHD height of the Port Office mark (PSM 130588, 6.518 m above LAT) on Queensland Globe and compare.

## Datum: getting gauges onto our LAT

- The council gauges read AHD, and our model is in each place's own LAT. Each gauge needs an offset.
- **The proper way:** MSQ's planes give each permanent mark's height above LAT, and Queensland Globe (survey control) gives the same mark's AHD height. The difference is the offset at that place. Marks with a LAT height listed:
  - Brisbane Bar PSM 88814
  - Pinkenba PSM 7632
  - Port Office PSM 130588
  - Goodna PSM 30537
  - Moggill PSM 54705
  - Kholo PSM 32752
- **The cross-check:** the mean of predicted minus measured over a few weeks, as above. If the two disagree by more than a few centimetres, find out why.

**Answered 2026-11-23.** The AHD heights come from Queensland's survey control register, an open ArcGIS service (`https://spatial-gis.information.qld.gov.au/arcgis/rest/services/Location/SurveyControl/MapServer`, layer 17 "AHD Datum" or 18 "AHD Derived by Other"; field `ahdheight`; `mrk_id` is text, so quote it in a query). © State of Queensland (Department of Resources), CC BY 4.0. Heights above LAT are from MSQ's 2026 and 2027 tidal planes (identical).

| Place | PSM | above LAT (MSQ) | AHD (register) | AHD lineage, class | LAT below AHD |
|---|---|---|---|---|---|
| Brisbane Bar | 88814 | 4.622 | 3.384 | Datum, Class C | **1.238** |
| Pinkenba | 7632 | 2.893 | 1.660 | Datum, Class C | 1.233 |
| Port Office | 130588 | 6.518 | 5.289 | Datum, Class C | 1.229 |
| Goodna | 30537 | 12.365 | 11.296 | Derived, no class | 1.069 |
| Moggill | 54705 | 6.735 | 5.645 | Datum, Class C | 1.090 |
| Kholo Creek | 32752 | 12.489 | 11.545 | Datum, Class C | 0.944 |

- Port Office agrees with the measured 1.22 m above, and Goodna with `compare_gauges.py`'s fits (about 1.06), so the method checks out.
- At the Bar the project uses **1.243**, MSQ's own published AHD for station 046046A (below), not the survey-mark 1.238 (adopted 2026-12-10, Rowan; 5 mm apart). The gauges page uses it (`BAR_LAT_BELOW_AHD` in `build_gauges.py`) to show the Bar in m AHD, and `stations.csv` (`lat_below_ahd_m`) for the Guesswork page's m AHD view.
- Kholo Creek's 0.944 is a survey figure for the Guesswork page's G-datum: applied since 2026-11-29 (roadmap item 33, settling item 23; it was guessed at 1.10 before, and Colleges Crossing's gauge then suggested about 0.74).

## Browser access (for live pages)

| Source | Page can fetch directly? |
|---|---|
| data.qld.gov.au datastore (predictions, MSQ archives) | Yes |
| Brisbane City Council telemetry | Yes |
| MSQ Bar near-real-time file | No (needs a server-side step; the gauges page reads the project's copy on `gauge-data`) |
| WMIP | No (needs a server-side step) |

## Recommendations

1. **(Done 8 Nov 2026: `collect_gauges.py`, daily, to the `gauge-data` branch. It also saves the MSQ Bar feed.)** **Start collecting council river-gauge readings now.** History only exists for 72 hours, so every day not saved is lost. A small scheduled GitHub Action could save the eight river gauges daily. That's about 7,000 rows a day at most; it could live in the repo or on a separate data branch. This is the most time-sensitive finding.
2. **(Done 8 Nov 2026: `fetch_bar.py`, `data/bar_2027_10min.csv`.)** **Do item 13 soon.** The 2027 data is out. Sort out the 72,620-row question and the 1.32 vs 1.351 m Bar MSL while doing it.
3. **(Done the same way.)** **Item 12:** fetch the Bar predictions through the datastore API, and keep a copy in `data/` so builds don't depend on the API being up. Decide when doing item 13.
4. **Offline comparison (item 8):** start at Port Office. Compare three things there: our model, MSQ's official prediction and the measured level. Then work upriver with the council gauges. Use the MSQ Bar and Pinkenba archives for longer history near the mouth.
5. **(First version done 8 Nov 2026: the gauges page, council gauges only.)** **Item 7 (live page):** the council gauges and the prediction API both work from a page directly. The Bar's live reading would need a server-side step, or can be left out.
6. **Item 9:** WMIP gives upstream flow (Savages Crossing). Tributary gauges and dam releases still need finding.

## Open questions

- Do Jindalee and Moggill read the low tide, or does the sensor sit above it?
- Why does the 2027 Bar resource have 72,620 rows?
- ~~What are the exact AHD heights of the PSMs (Queensland Globe)?~~ Answered 2026-11-23: see Datum above.
- What do WMIP 1430912 (St Lucia) and 1430126 (Murarrie) measure?
- What source is there for Seqwater dam releases and the tributary gauges?

## Sources

- Brisbane City Council telemetry (data.qld.gov.au listing): <https://www.data.qld.gov.au/dataset/telemetry-sensors-rainfall-and-stream-heights>
- The same datasets and API: <https://data.brisbane.qld.gov.au/explore/dataset/telemetry-sensors-rainfall-and-stream-heights-observations>
- MSQ open data index: <https://www.msq.qld.gov.au/tides/open-data>
- MSQ tidal planes (2026 and 2027 PDFs): <https://www.msq.qld.gov.au/tides/tidal-planes>
- MSQ tidal datum information (MSL used for 2027): <https://www.msq.qld.gov.au/tides/tidal-datum-information>
- Brisbane Bar predicted interval data: <https://www.data.qld.gov.au/dataset/brisbane-bar-tide-gauge-predicted-interval-data>
- Brisbane Bar near real time: <https://www.data.qld.gov.au/dataset/brisbane-bar-tide-gauge-near-real-time-data>
- Brisbane Bar archived recordings: <https://www.data.qld.gov.au/dataset/brisbane-bar-tide-gauge-archived-interval-recordings>
- Pinkenba archived recordings: <https://www.data.qld.gov.au/dataset/pinkenba-tide-gauge-archived-interval-recordings>
- Port Office predicted interval data: <https://www.data.qld.gov.au/dataset/port-office-brisbane-river-tide-gauge-predicted-interval-data>
- Queensland water monitoring portal: <https://water-monitoring.information.qld.gov.au/>
- Brisbane River at Brisbane City (BoM data via awaremate): <https://awaremate.app/river-heights/qld/brisbane-river-at-brisbane-city-540198/>
