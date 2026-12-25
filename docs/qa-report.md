# QA report — 24 Dec 2026

Automated checks: `python3 tests/qa_check.py` — **34/34 passed**.

## Independently recomputed

- GTFS raw zip: 81 routes, 2,371 stops, 14,002 trips, 496,508 stop times.
- Representative-day trips from calendar + calendar_dates:
  weekday 2027-01-13 = 4,244; Saturday 2027-01-16 = 2,876;
  Sunday 2027-01-17 = 2,338.
- Route 1: 215 weekday trips; PM peak 12 trips per direction,
  10.0-minute average headway both directions.
- APC direct ArcGIS query: 1,026,068 rows, 27,526,895 boardings;
  Route 1 = 2,403,796.
- Ferry 2026 boardings: source 1,722,437 = app total for both ferry routes.
- Census DAs direct query: 610 areas, 440,072 people.
- Headline access: weekday PM, 800 m frequent-stop catchment =
  295,115 people (67.1%).

## Edge cases checked

- No stop_times reference the 11 parent stations, so terminal departures
  are not double-counted.
- Every route-direction on every day type has a drawable shape.
- Access is monotonic for every day/period: 400 m <= 800 m and
  frequent <= any service; no share exceeds 100%.
- GIS join: 2,342 of 2,371 GTFS stops matched HRM bus-stop GIS;
  accessibility classes A=1,715, N=512, I=115, unmatched=29.
  N and I counts match HRM's May 2026 bus-stop accessibility inventory
  (512 non-standard, 115 inaccessible).
- Shelter join: 449 GTFS stops matched a shelter record
  (523 shelter records in source; difference is shelters at stops not in
  the current GTFS feed or multiple shelters per stop).
- Rendered DOM contains headline findings, access chart, demand chart,
  and Leaflet panes; desktop and phone screenshots inspected.

## Known limitations (stated in the app)

- Route headway is period duration divided by trip starts, with maximum
  gap shown separately; it is not a passenger-weighted wait time.
- Frequent stop = at least four departures/hour across all routes.
- Boardings per weekday trip divides average daily 2026 boardings by
  current scheduled weekday trips; approximate productivity only.
- Access uses straight-line buffers and area-weighted 2021 DA population,
  not walking-network routes or current population.
- Basemap tiles do not load in the local headless test browser; routes,
  stops, and panels were verified without tiles.

## Pre-publish fixes applied

- Leaflet vendored locally (no CDN dependency).
- `.gitignore` excludes `.venv/`, caches, and the refreshable raw GTFS zip.
