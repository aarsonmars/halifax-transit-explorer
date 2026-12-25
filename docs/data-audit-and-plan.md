# Halifax Transit Access & Frequency Explorer — Data Audit and Plan

Audit date: 24 December 2026  
Status: data verified by direct inspection; no public app built yet

## Executive summary

The project is feasible with open data and does not need a backend for version 1.
The strongest combination is:

1. Halifax Transit GTFS static schedules for routes, stops, trips, and frequency.
2. Halifax Transit automated passenger counts for route-level boardings by
   direction and half-hour.
3. Statistics Canada 2021 Census dissemination-area population and boundaries
   for access and equity analysis.
4. HRM GIS layers for shelters, stop accessibility attributes, proposed rapid
   transit, sidewalks/active travelways, and street centrelines.

The main product should be an analysis tool, not another trip planner. It should
answer: where is frequent service available, when does it disappear, who lives
near it, and where is ridership demand high relative to scheduled service?

## Verified data sources

### 1. Halifax Transit GTFS static feed

Source: `https://gtfs.halifax.ca/static/google_transit.zip`

Direct inspection on 24 Dec 2026:

- File size: 7,626,978 bytes.
- Feed version: `2026_11_November_20261118`.
- Service period: 30 Nov 2026 to 21 Feb 2027.
- Agency timezone: `America/Halifax`.
- Files present: `agency.txt`, `calendar.txt`, `calendar_dates.txt`,
  `feed_info.txt`, `routes.txt`, `shapes.txt`, `stop_times.txt`, `stops.txt`,
  and `trips.txt`.
- Routes: 81 total — 79 bus routes (GTFS route type 3) and 2 ferry routes
  (route type 4).
- Stops: 2,371 records, including 11 parent stations/terminals.
- Trips in feed: 14,002 across all service patterns.
- Stop times: 496,508 rows.
- Shapes: 185 distinct shapes and 348,537 shape points.
- Calendar: 10 regular service patterns plus 76 calendar-date exceptions.
- Every stop has a `stop_code`; this is a promising join key to HRM's Bus Stops
  GIS layer, subject to sample verification during the build.
- `wheelchair_boarding` is 0 (unknown/not specified) for all 2,371 stops.
- `wheelchair_accessible` and `bikes_allowed` are 0 for all 14,002 trips.
- No fare files are included.

Pilot service calculations from the feed:

| Service day | Example date | Scheduled trips | Routes operating |
|---|---:|---:|---:|
| Weekday | Wed 13 Jan 2027 | 4,244 | 81 |
| Saturday | Sat 16 Jan 2027 | 2,876 | 49 |
| Sunday | Sun 17 Jan 2027 | 2,338 | 49 |

Route-direction combinations with average scheduled headway of 15 minutes or
better, estimated from first departures in each period:

| Period | Weekday | Saturday | Sunday |
|---|---:|---:|---:|
| AM peak, 07:00–09:00 | 22 | 2 | 2 |
| Midday, 11:00–13:00 | 14 | 4 | 2 |
| PM peak, 16:00–18:00 | 31 | 4 | 2 |
| Evening, 19:00–22:00 | 6 | 2 | 0 |

Other weekday pilot results:

- 2,360 of 2,371 stop records are served on the example weekday.
- Median served stop: 37 scheduled departures per weekday across all routes.
- 1,064 stops have at least 4 departures/hour in the AM peak.
- 362 stops have at least 8 departures/hour in the AM peak.
- 542 stops have at least 4 departures/hour in the evening.

These are audit pilot figures, not final published findings. The build must
recompute them with documented definitions and validation checks.

Limitations:

- The feed expires 21 Feb 2027. The pipeline needs a refresh step for each
  schedule change; do not hard-code the current feed.
- GTFS is scheduled service, not operated service. Cancellations and delays are
  not in the static feed.
- Stop and trip accessibility fields are effectively blank.
- Route shapes are suitable for mapping, but shape distance and stop spacing
  need quality checks before publishing derived distances.

### 2. GTFS real-time feeds

Verified live on 24 Dec 2026; all returned HTTP 200 protobuf responses:

- Vehicle positions:
  `https://gtfs.halifax.ca/realtime/Vehicle/VehiclePositions.pb`
- Trip updates:
  `https://gtfs.halifax.ca/realtime/TripUpdate/TripUpdates.pb`
- Service alerts:
  `https://gtfs.halifax.ca/realtime/Alert/Alerts.pb`

Use in version 1: optional live layer only.

Limitations:

- No historical archive is provided by HRM. Reliability history would require
  collecting and storing snapshots over time.
- A static website can fetch current protobuf data only if browser CORS and
  parsing work reliably; this must be tested before promising a live layer.

### 3. Transit Automated Passenger Counts (APC)

Source service:
`https://services2.arcgis.com/11XBiaBYA9Ep0yNJ/arcgis/rest/services/Transit_Automated_Passenger_Counts/FeatureServer/0`

Direct inspection on 24 Dec 2026:

- Rows: 1,026,068.
- Coverage in current table: 1 Jan 2026 to 23 Dec 2026.
- Total recorded boardings in that period: 27,526,895.
- Distinct route numbers: 80.
- Fields: `Route_Number`, `Route_Name`, `Route_Direction`,
  `Ridership_Total`, `Route_Hour`, `Route_Hour_Description`, `Route_Date`.
- Direction values are `Ind` and `Oud` in the data (presumably inbound and
  outbound; verify semantics before labelling them publicly).
- Highest 2026 boardings by route in the current table:
  Route 1 (2,403,796), Route 3 (2,102,855), Route 2 (1,563,100),
  Route 8 (1,418,881), and Route 4 (1,351,662).
- A separate archived dataset covers 2017 to the previous calendar year.

Use:

- Boardings by route, direction, date, and half-hour.
- Demand profiles by period and day type.
- Boardings per scheduled trip/hour when joined carefully to GTFS.
- Year-over-year recovery and route ranking using the archive.

Limitations:

- Route/direction level only. No stop-level boardings, alightings,
  origin-destination, passenger load, or crowding.
- HRM notes that some incorrect counter values have been removed. Totals should
  be described as recorded APC boardings, not exact passenger counts.
- Current APC year and current GTFS schedule period do not perfectly align.
  Boardings-per-trip calculations must use matching dates or a clearly stated
  representative schedule.

### 4. Transit Ferry Passenger Counts

Source service:
`https://services2.arcgis.com/11XBiaBYA9Ep0yNJ/arcgis/rest/services/Transit_Ferry_Passenger_Counts/FeatureServer/0`

Direct inspection:

- Rows: 541,987.
- Coverage: 2 Jan 2017 to 23 Dec 2026.
- Total recorded boardings: 14,847,268.
- Four directional route records: Dartmouth–Halifax, Halifax–Dartmouth,
  Halifax–Woodside, and Woodside–Halifax.
- Hourly boardings by route and datetime.

Use: ferry demand profiles and comparison with scheduled ferry trips.

Limitation: manual collection and update delay are documented by HRM; show the
latest data date in the app.

### 5. HRM GIS layers

Verified ArcGIS services and record counts on 24 Dec 2026:

| Dataset | Records | Useful fields / use |
|---|---:|---|
| Bus Stops | 2,362 points | `BUSSTOPID`, `STOPNUMBER`, `LOCATION`, `ACCESSIBLE`, winter maintenance fields |
| Transit Shelters | 523 points | `BUSSTOPID`, location, material, installation year, electrical/advertising fields |
| Transit Bus Routes | 79 lines | route number/class/title and weekday/peak/weekend text fields |
| Proposed Rapid Transit Network | 153 lines | BRT/ferry type, name, status |
| Proposed Rapid Transit Walksheds | 164 polygons | walkshed type and distance-from/to fields, proposed stop ID |
| Active Travelways | 49,939 lines | sidewalks, trails, walkways, pathways, multi-use pathways |
| Street Centrelines | 18,682 lines | street name/class/status for walking-network analysis |

Important joins to verify in the build:

- GTFS `stop_code` to Bus Stops `STOPNUMBER` and/or `BUSSTOPID`.
- Shelters `BUSSTOPID` to Bus Stops `BUSSTOPID`.
- APC `Route_Number` to GTFS `route_id` / `route_short_name`.
- APC direction `Ind`/`Oud` to GTFS `direction_id` and headsigns.

The Bus Stops GIS layer has an `ACCESSIBLE` field even though GTFS stop
wheelchair boarding is blank. Its definition and completeness must be checked
before using it as an accessibility claim.

### 6. Statistics Canada 2021 Census

Available inputs:

- Census Profile at dissemination-area (DA) level in CSV/TAB/IVT formats.
- Atlantic-only DA profile file, about 185 MB, instead of the full Canada file.
- DA and dissemination-block boundary files in shapefile and other formats.
- Profile topics include population, age, dwellings, families, language,
  income, education, and labour characteristics.

Use:

- Population within 400 m and 800 m of frequent stops.
- Access by income, age group, and other census characteristics.
- Neighbourhood/DA choropleth of transit access.
- Commute mode share where the selected census variables support it.

Limitations:

- Population is from 2021, while schedules and ridership are current. Label the
  vintage everywhere.
- DA population must be allocated to stop buffers. Version 1 should use areal
  interpolation and state that residents are assumed evenly distributed within
  each DA. Dissemination blocks can improve this if population counts and
  boundaries join cleanly.
- Straight-line buffers are not walking routes. Network walksheds using street
  centrelines/active travelways are a phase-2 improvement.

## Licence and attribution

HRM open data is released under the Open Government Licence—Halifax. The app
should include a small attribution footer such as:

> Contains information licenced under the Open Government Licence—Halifax.
> Statistics Canada 2021 Census data. This independent project is not endorsed
> by Halifax Regional Municipality or Halifax Transit.

Do not use HRM/Halifax Transit logos or imply official status. Statistics
Canada attribution and licence terms should be checked again when the census
extract is created.

## Recommended version 1

### User experience

Single-page Leaflet app, consistent with the Intersection Explorer style:

- Map of routes and stops, coloured by frequency class.
- Controls for day type (weekday/Saturday/Sunday) and period (AM peak, midday,
  PM peak, evening, late evening).
- Frequent-network view: route-directions or stops meeting a selected headway
  threshold, default 15 minutes.
- Click a stop: routes serving it, departures by period, first/last departure,
  shelter presence, and stop accessibility attribute if verified.
- Click/search a route: map highlight, headway by period/direction, trips per
  day, span, APC boardings, and boardings per scheduled trip.
- Access panel: population within 400/800 m of frequent service for the
  selected day/period, with census vintage and method shown.
- Demand-vs-service chart: routes ranked by boardings and scheduled frequency.
- Proposed BRT overlay toggle.
- Methodology and limitations section below the map.
- Three headline findings at the top, computed from the final validated data.

### Out of scope for version 1

- Trip planning or directions.
- Historical reliability/on-time performance.
- Stop-level ridership or crowding.
- Fare analysis.
- Real-time departures as a core promise. A live vehicle layer can be added
  after CORS/protobuf testing.
- Network walking-time routing. Start with buffers; add walksheds later.

## Metric definitions to lock before building

1. **Route-direction headway:** for a representative service date and period,
   use scheduled departures from the route-direction's timepoints or first
   stops. Report both average headway and maximum gap so a route with bunched
   trips is not mislabelled as evenly frequent.
2. **Frequent service:** default average headway <= 15 minutes in the selected
   period. Show 10/15/20/30-minute threshold options if performance allows.
3. **Stop frequency:** scheduled departures per hour at the stop across all
   routes, excluding drop-off-only stop times.
4. **Service span:** first and last scheduled departure by route-direction and
   day type, handling after-midnight trips as part of the service day.
5. **Access population:** 2021 Census DA population allocated by areal
   interpolation to 400 m and 800 m buffers around stops meeting the selected
   frequency threshold. Avoid double-counting overlapping buffers by unioning
   buffer geometry before intersecting with DAs.
6. **Boardings per scheduled trip:** APC boardings for a defined date range and
   day type divided by scheduled trips for the matching route/direction/day
   type. Do not join a full APC year to one GTFS schedule period without a
   sensitivity note.
7. **Shelter coverage:** share of stops with a joined shelter record, reported
   overall and for high-frequency stops. Because boardings are not stop-level,
   do not claim shelter coverage for the busiest stops unless stop demand is
   estimated and labelled as a model.

## Build plan

### Phase 1 — Data pipeline

- Create an organized project folder similar to the Intersection Explorer:
  `data/raw`, `data/processed`, `src`, `docs`, and web app files.
- Python scripts to:
  - download and hash the GTFS feed;
  - validate GTFS tables, service dates, exceptions, and referential integrity;
  - compute route/stop/period metrics for representative weekday, Saturday,
    and Sunday service dates;
  - query APC and ferry counts through ArcGIS REST with pagination/statistics
    and cache compact aggregates;
  - download HRM shelters, bus stops, and proposed rapid transit layers;
  - extract Halifax-area census DAs and selected profile variables;
  - export compact JSON/GeoJSON for the static web app.
- Keep thresholds and period definitions in an editable config file.
- Record source URLs, download dates, feed version, row counts, and checksums
  in a data manifest.

### Phase 2 — Web app

- Static HTML/CSS/JavaScript with Leaflet.
- Precomputed JSON/GeoJSON loaded at runtime; no backend.
- Map, controls, stop/route panels, charts, findings, methodology, attribution.
- Mobile layout checked at phone width.
- Cache-busting version query on JS/CSS from the first publish.

### Phase 3 — Findings, QA, publish

- Recompute headline findings from final exports.
- QA checks:
  - GTFS trip/stop/route counts reconcile to source files.
  - Representative dates use correct calendar and exception services.
  - APC totals reconcile to ArcGIS statistics queries.
  - Route and stop joins report unmatched records explicitly.
  - Population access does not double-count overlapping buffers.
  - Period definitions and after-midnight handling are tested.
  - Map screenshot checked zoomed in before claiming visual quality.
- Publish on GitHub Pages and link from sagarbhandari.name.np only after Sagar
  approves the preview.
- Add the project to the master CV only after it is live, with metrics that are
  actually in the finished product.

### Phase 4 — Optional extensions

- Live vehicle positions and service alerts.
- Walking-network walksheds using street centrelines and active travelways.
- Proposed BRT access scenario using HRM walksheds.
- Historical APC archive analysis from 2017 onward.
- Reliability collection if a scheduled snapshot collector is worthwhile.

## Risks and open questions

- **Schedule refresh:** GTFS changes several times per year. The app must show
  feed version/service dates and have a one-command refresh.
- **APC/GTFS alignment:** route names, direction labels, and service changes
  may not align across years. Report unmatched routes.
- **Census vintage:** 2021 population will understate growth in new
  developments. This is acceptable if labelled, but do not present it as
  current population.
- **Accessibility semantics:** verify HRM Bus Stops `ACCESSIBLE` values before
  using them.
- **Walking access:** buffers overstate access where highways, water, or missing
  sidewalks block walking. Methodology must say so.
- **Token/time cost:** this is a medium-large build, smaller than the
  intersection animation but larger than a simple dashboard. Build in stages
  and check Muse free-tier usage during the work.

## Recommendation

Proceed with version 1 as: GTFS frequency/access map + stop and route panels +
APC demand-vs-service + census population access + proposed BRT overlay.
Leave real-time and network walksheds for phase 2. This gives the strongest
portfolio value without depending on the riskiest data joins.
