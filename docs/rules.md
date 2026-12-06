# Rules a tide model of the estuary should follow

These are physical rules the water in the tidal Brisbane River should obey. Any model
of it (MSQ's published figures on the Predictions page, or the project's own guesses on
the Guesswork page) that breaks one has something wrong with it: a datum, an
interpolation, a guess or a published figure. A break is a reason to look, not a
verdict.

Written 2026-12-06 (roadmap items 26 and 39), from a discussion that began when the
Guesswork page's water surface was seen sloping the wrong way on a rising tide.

How this file works:

- Each rule says what we know: how confident the physics is, what the gauges show so
  far, and what would be an exception.
- Rules change only by a dated amendment, below the rule, so the history stays
  readable. A rule that proves wrong is marked *withdrawn* with the reason, not deleted.
- Numbers (thresholds) are **provisional**. They are first estimates from the gauges
  and will be tightened, or loosened, as more pairs of gauges are compared.
- The Sanity check page (roadmap item 39; sanity.html, since v0.32.0) checks every model
  against these rules at each build and lists the breaks.

**Scope.** The tidal estuary, from the Brisbane Bar (km 0) to the gravel run under the
Colleges Crossing bridge (km 83.8), at **low flow**: little fresh water coming over Mt
Crosby Weir (the weir pool, BoM 540199, at most 7.00 m that day and the day before).
Fresh-water flow is left out for now; it raises and steepens the water and will need
rules of its own. Above the Colleges Crossing run the river is shaped by its geology
(gravel runs, pools, the bed) and follows different rules, not covered here.

**Heights** are in metres AHD. Heights above each place's own LAT step from station to
station (for example Moggill's LAT is 1.09 m below AHD, Kholo Creek's 0.94 m), so slopes
are only real in m AHD.

---

## R1: The surface is smooth

At any moment, the slope of the water surface changes only gradually along the river:
by no more than about **1 cm per km** between neighbouring 500 m stretches.

- *Confidence:* high. A tidal river has no steps or waterfalls in it.
- *Evidence:* every difference between neighbouring gauges is gradual.
- *Exceptions:* a gravel run that is running fresh is a real step (at the head of the
  tide, R6).
- *Known breaks (2026-12-06):* both MSQ's figures and the guesses kink at the MSQ
  stations, because figures are joined by straight lines between stations; the worst
  is at km 36 to 37 (Tennyson to Indooroopilly), up to about 10 cm per km.

## R2: The surface is nearly flat

The slope of the water stays under about **3 cm per km**.

- *Confidence:* medium. Only one gauge pair has been measured so far.
- *Evidence:* Moggill to Colleges Crossing (17 km), low-flow days 22 to 30 Nov 2026:
  about 0.8 cm per km on the upper flood (Colleges Crossing lower) and 1.6 cm per km on
  the ebb (Colleges Crossing higher) (finding F14).
- *Open:* the lower river, with its bigger flows, may slope more. Fresh water steepens
  it (out of scope).

## R3: The pattern moves with the tide

The near-slack band, where the water turns between pushing in and draining out, travels
steadily upstream on each tide, never stalling or stepping back.

- *Confidence:* high. The tide is a wave travelling up the river.
- *Evidence:* the surface-slope pictures (2026-12-06) show the pattern as bands running
  diagonally through time and distance.
- *How to check:* the near-slack band's position along the river, tide by tide; a band
  that stands still at one place while the tide changes means a fault built into the
  model there.

## R4: Later upstream

High water and low water both arrive later the further up the river you go.

- *Confidence:* high. The tide wave takes time to travel up the river.
- *Evidence:* measured high-water delays after the Bar (Nov 2026): St Lucia 61 min,
  Oxley Creek 68, Jindalee 104, Goodna about 122, Moggill 137, Colleges Crossing 169.
- *Known breaks (2026-12-06):* MSQ's published lags run backwards from Tennyson to
  Seventeen Mile Rocks (km 36 to 45; query to MSQ, roadmap item 2). The Guesswork
  page's guessed lags remove the reversal but leave a small backward step at Oxley
  Creek, where they join MSQ's.

## R5: The mean level doesn't fall going upstream

Averaged over the tides, the water surface is level or rises going up the river: on
average, water runs downhill to the sea.

- *Confidence:* high physically.
- *Possible exceptions, all small or local:* fast flow through a narrow reach can lower
  the surface there by a centimetre or so; a steady wind along the river tilts it for a
  while but cancels out over days. Salt works the other way (fresher, lighter water
  upstream stands a little higher), so it supports the rule. The lower river's rock
  bars are not thought to matter: the navigation channel has been dredged and blasted.
- *In practice:* an apparent break is far more likely to be a datum error, a gauge zero
  or the straight-line guess of LAT between MSQ's survey marks (Port Office to Goodna is
  42 km with none), than real water.
- *Known breaks (2026-12-06):* all models fall going upstream around the city (km 16 to
  20) and from Oxley Creek to Wacol (km 37 to 57). The Guesswork page's dip at Kholo
  Creek was removed on 2026-12-06 (G-msl-moggill).

## R6: Low tide near the head of the tide

Near the head of the tide (the furthest point upstream the tide reaches, which moves
with the size of the tide and the river flow), low tide gets higher going upstream. The
river bed rises there, and a gravel run creates a floor: when the tide falls below the
run's crest, the water above it stops falling and runs fresh over the run.

- *Confidence:* medium.
- *Context:* lower down it is the other way. The tide grows as it travels up from the
  Bar, so high tide gets higher and low tide lower going upstream.
- *Open:* where low tide stops getting lower. No gauge above Moggill reads low water yet
  (Jindalee's, Moggill's and Colleges Crossing's floors hide it).

## R7: Tide size and timing change smoothly

The size of the tide and its delay after the Bar change smoothly along the river, with
no jumps.

- *Confidence:* high. It follows from R1 and R3; kept as a rule of its own for clarity.
- *Known breaks (2026-12-06):* straight lines between MSQ stations and between our
  guesses give a corner at every station and every guess; the worst are the lag joins at
  km 36 to 37.

## R8: Gauges and the model should agree

A working, calibrated gauge should match the model within its expected error: about
**5 to 8 cm** in level and **5 minutes** in timing. A disagreement is a prompt to
investigate, not a verdict: the gauge, its zero or the model could be wrong. No gauge is
assumed reliable; each earns trust by agreeing with its neighbours and the model over
time.

- *Evidence (2026-12-06):* with the Bar's own difference from its prediction taken off,
  20 Nov to 4 Dec 2026, the gauges' average levels against the Guesswork page's model
  spread from 8 cm low (Hawthorne) to 9 cm high (Moggill), with neighbours 2 km apart
  differing by 7 cm. Moggill's 9 cm was taken as water (G-msl-moggill), with a check
  of the gauge's zero open (roadmap item 38).
- *Trigger:* differences beyond these limits, or growing over time, are what the
  Comparisons and Interpretation pages are for.

---

## Amendments

### 2026-12-06: how the Sanity Check page judges each rule (item 39b)

The page needs a number for every rule it checks. Four rules gave none; these are added,
all provisional. The page reads them from data/rules.toml, which must match this file.

- **R3:** the near-slack band is followed from each 0.5 km stretch to the next, as the
  moment the surface slope there changes sign. It is a break if the band reaches a
  stretch more than 1 minute *earlier* than the stretch below it (stepping back), or
  doesn't reach it at all (stalled: the slope there never changes sign). This is a
  trial: on the reference cycle it finds steps back of up to an hour and many stalls,
  most likely where the surface is nearly flat and the band jumps, so the page lists
  what it finds without judging until the method has been checked.
- **R4:** any fall in the high- or low-water lag going upstream, however small.
- **R5:** the mean level over the cycle may fall by up to 0.2 cm per km between
  neighbouring stretches before it counts as a break (rounding).
- **R7:** a corner in the lag is judged by the kink it puts in the surface, so it is
  covered by R1 and not counted twice. A corner in the tide's size: the range's slope
  along the river changing by more than 2 cm per km between neighbouring stretches
  (twice the R1 figure, as a range spans high and low water).
- **R8:** a gauge breaks the rule if its mean level, with the Bar's surge taken off,
  is more than 8 cm from the model's, or its mean high- or low-water timing more than
  5 minutes. Only low-flow days count (the scope above), and level is judged only at
  gauges read in m AHD. A gauge needs 6 tides in the period to be judged.

### 2026-12-06: the guesses' lag join fixed (item 39c)

A guessed lag at the St Lucia gauge (G-lag-st-lucia, 61.5 min, measured) moves the lower
end of the guessed lags from Tennyson (km 35.9) down to Port Office (km 19.9), where the
gauges agree with MSQ within a minute. On 20 Nov to 4 Dec 2026 the guesses' worst kink
at km 36 to 37 fell from 13 to about 1 cm per km, and their low-water lag no longer falls
at Oxley Creek. The known breaks under R1, R4 and R7 that name the km 36 to 37 join and
the step at Oxley Creek now apply to MSQ's figures only.

### 2026-12-06: R3 judged, with a new method (item 39f)

The trial method above followed the band from stretch to stretch and lost it where the
slope seldom changes sign. R3 is now two checks, tied to the Bar's tides. Each high and
low water at the Bar is looked for at every 0.5 km stretch as the moment the slope there
changes sign, within 2.5 hours of the Bar's turn plus that stretch's delay.

- **Blocked:** a stretch where the slope doesn't change sign on some tides. The band
  can't pass it.
- **Steps back:** where a stretch and the one below it both turn on the same tide, the
  upstream one turning more than 1 minute earlier.

Most breaks have one cause: the *steady* slope (the slope averaged over the tides) is a
staircase that changes at every MSQ station and every guess, because mean levels and
LATs are joined by straight lines between them. Where the steady slope is nearly as big
as the tide's own swing of slope, the slope seldom changes sign (blocked); where it
steps, the moment of turning jumps (steps back).

- *Known breaks (2026-12-06), reference cycle 20 Nov to 4 Dec 2026:* steps back at the
  MSQ stations (both models) and at the guesses (the guesses). Blocked: km 5.5 to 9.5
  in both (MSQ's mean level steps from 1.32 to 1.39 m between Pinkenba and Cairncross
  Dock, a steady 1.8 cm per km; no turn on 52 of 57 tides); MSQ's figures at km 37.5 to
  45 (20 tides) and 69 to 75.8 (4 tides); the guesses at km 61.5 to 68.5, from the
  G-msl-moggill rise (a steady 1.7 cm per km; 20 tides), and at km 32 to 35.5 (2 tides).
- *The fix:* a smooth mean surface (item 39c) should clear most of these together with
  the R1, R5 and R7 breaks.

### 2026-12-06: R3 back to trial (item 39f)

Tested the same day on smooth versions of the guesses (mean level, lags and ratios as
smooth curves, no straight-line joins), the R3 check still found the turn stepping back
over long smooth stretches (14 places on the reference cycle). In this model the slope
can change sign earlier going upstream wherever the tide grows in size, so a turn of the
slope is not a sound stand-in for slack water, which is about the current. R3 is listed
on the page for a look but not judged. A sound check probably needs an estimate of the
current (the continuity approach, set aside on 2026-11-07). The rule itself stands.
