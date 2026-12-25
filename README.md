# Halifax Transit Explorer

Live: https://sagarbhandari.name.np/halifax-transit-explorer/

Stage 2 preview built 24 Dec 2026. Not published yet.

An open-data analysis of Halifax Transit service frequency and ridership:
where frequent service is available, when it disappears, and where recorded
boardings are high relative to scheduled service.

## Run locally

```bash
python3 src/build_data.py
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python src/build_access.py
python3 -m http.server 8000
```

Then open `http://localhost:8000`.

Use `python3 src/build_data.py --refresh` to download a fresh GTFS feed.

## Data

- Halifax Transit GTFS static feed
- HRM Transit Automated Passenger Counts
- HRM Transit Ferry Passenger Counts
- HRM Bus Stops, Transit Shelters, and Proposed Rapid Transit Network
- Statistics Canada 2021 Census dissemination areas via HRM Open Data (610 areas, 440,072 people)

QA: `python3 tests/qa_check.py` (34 checks; see `docs/qa-report.md`).

See `docs/data-audit-and-plan.md` for the full audit, metric definitions,
limitations, and build plan. Processed outputs and validation counts are in
`data/processed/manifest.json`.

Contains information licenced under the Open Government Licence—Halifax.
This independent project is not endorsed by Halifax Regional Municipality or
Halifax Transit.
