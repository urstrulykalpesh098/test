# God's Eye View

Published at https://claude.ai/artifact/NgYn6kfoW4pbqwuhS4Tma1 (private to Rk), linked from the HQ nav.

A map of how money and stress move between the markets the desk tracks: 19 stations, 25 routes.
Built by `analyses/godseye/godseye.py` from the backbone history files and the trackers' latest outputs
(flows, credit, auctions, canada, vixterm). `analyses/backbone/nightly.py` rebuilds `godseye.json` each night.

Every route is labelled: tested on history (correlation of non-overlapping 4-week changes since 2010, by era,
lead test and gap test), mechanical (a formula), or inferred (theory only, no free history). Context only.

Nightly refresh (no republish needed): `nightly.py` (GitHub job, weeknights 23:15 UTC) also writes the small
`analyses/output/hub/godseye_latest.json` (last 8 weeks + nodes + edges). The close run copies it into this page's db
as doc `godseye/latest` = {json: <file contents as a string>, built_utc, updated_at}. The page loads the published
`godseye.json` (3 years of weeks) and merges the db weeks on top, so the map, story, plain words and chat all show
the newest week. If the db doc is missing, the page shows the published snapshot. Republish only to change the page
or to extend the history file.

## v2 (10 Dec 2026): the oracle

Same URL. `v2/index.html` is the page; publish it with `analyses/output/hub/oracle.json` as `oracle.json` and
`analyses/output/godseye/godseye.json` as `godseye.json` beside it (publish_files, patch mode).

`analyses/godseye/oracle.py` adds market weather for the next 20 sessions (VIX 30+ odds, 5% drop odds, expected
realized swings, a VIX-scaled 80% range), the 12 most similar days since 2008, a 4,000-path cone for S&P, VIX,
10y and USD/CAD, and a shock simulator (weekly co-movement of 10 markets in three VIX moods, Gaussian conditioning
in the page). Every forecast carries a walk-forward backtest: models chosen on 2011-18, scored on 2019-26.
Verdict: it sees swings and VIX spikes (skill vs base rate 42% and 35%), it is blind on direction and 5% drops.

Nightly: `nightly.py` writes `hub/oracle.json` (backtest re-run on Sundays) and adds an `oracle` key to
`hub/godseye_latest.json`; the close run's step 12 already copies that file into the page db (godseye/latest),
and the page swaps in the newer oracle readings, so no republish is needed for daily numbers.

## v2.1 (10 Dec 2026): keeps score and writes a lesson every night
- `analyses/godseye/learn.py`, called from `oracle.build()`: logs each night's forecast in
  `analyses/output/hub/oracle_log.json`, grades it 20 trading days later, keeps the page's own record
  (replayed weeks from the walk-forward backtest kept apart from live ones), writes one plain-words
  lesson a night with ONE proposed rule (status "awaiting Rk"; nothing changes on its own), the real
  hit rate for every confidence number, and what changed since the previous reading. No AI, no cost.
- S&P and VIX-curve stations splice FRED (SP500, VIXCLS, VXVCLS) onto the stalled Cboe files.
- Every station's reading carries its date; stale Cboe term-structure text is dropped after 5 days.
- The 20-day cone no longer carries the look-alike days' drift; the page states direction from history's rate.
- Page: Scorecard section, hit rates on every figure, "warns ahead" per link, weeks merged by week not by date.
