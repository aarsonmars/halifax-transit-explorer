#!/usr/bin/env python3
"""Independent QA checks for the transit explorer outputs."""
import csv
import collections
import io
import json
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"
app = json.loads((PROCESSED / "app-data.json").read_text())
access = json.loads((PROCESSED / "access.json").read_text())
checks = []


def check(name, ok, detail):
    checks.append((name, bool(ok), detail))
    print(("PASS" if ok else "FAIL"), name, "-", detail)


def arcgis(service, params):
    url = (f"https://services2.arcgis.com/11XBiaBYA9Ep0yNJ/arcgis/rest/services/"
           f"{service}/FeatureServer/0/query?" + urllib.parse.urlencode(params))
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return json.load(urllib.request.urlopen(req, timeout=120))


def stats(service, where="1=1"):
    data = arcgis(service, {"where": where, "f": "json", "outStatistics": json.dumps([
        {"statisticType": "count", "onStatisticField": "OBJECTID", "outStatisticFieldName": "n"},
    ])})
    return data["features"][0]["attributes"]["n"]


# --- GTFS recomputed from the raw zip ---
z = zipfile.ZipFile(ROOT / "data" / "raw" / "google_transit.zip")

def rows(name):
    return list(csv.DictReader(io.StringIO(z.read(name).decode("utf-8-sig"))))

routes, stops, trips, stop_times = rows("routes.txt"), rows("stops.txt"), rows("trips.txt"), rows("stop_times.txt")
calendar, cal_dates = rows("calendar.txt"), rows("calendar_dates.txt")
check("GTFS route count", len(routes) == len(app["routes"]) == 81, f"{len(routes)} routes")
check("GTFS stop count", len(stops) == len(app["stops"]) == 2371, f"{len(stops)} stops")
check("GTFS trip count", len(trips) == 14002, f"{len(trips)} trips")
check("GTFS stop-time count", len(stop_times) == 496508, f"{len(stop_times)} stop times")

def active(date):
    import datetime as dt
    d = dt.date.fromisoformat(date)
    wd = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"][d.weekday()]
    ds = d.strftime("%Y%m%d")
    s = {r["service_id"] for r in calendar if r["start_date"] <= ds <= r["end_date"] and r[wd] == "1"}
    for r in cal_dates:
        if r["date"] == ds:
            if r["exception_type"] == "1":
                s.add(r["service_id"])
            else:
                s.discard(r["service_id"])
    return s

for day_type in ["weekday", "saturday", "sunday"]:
    date = app["days"][day_type]["date"]
    svc = active(date)
    n = sum(1 for t in trips if t["service_id"] in svc)
    check(f"{day_type} trips recomputed", n == app["days"][day_type]["trips"],
          f"{date}: {n} trips")

# Route 1 weekday trips and PM headway from trip starts.
svc = active(app["days"]["weekday"]["date"])
first_dep = {}
for st in stop_times:
    seq = int(st["stop_sequence"])
    if st["trip_id"] not in first_dep or seq < first_dep[st["trip_id"]][0]:
        h, m, s = map(int, st["departure_time"].split(":"))
        first_dep[st["trip_id"]] = (seq, h * 3600 + m * 60 + s)
route1 = [t for t in trips if t["route_id"] == "1" and t["service_id"] in svc]
app_route1 = next(r for r in app["routes"] if r["id"] == "1")
check("Route 1 weekday trips", len(route1) == app_route1["weekdayTrips"],
      f"{len(route1)} trips")
for direction in ["0", "1"]:
    starts = [first_dep[t["trip_id"]][1] for t in route1 if t["direction_id"] == direction]
    pm = [s for s in starts if 16 * 3600 <= s < 18 * 3600]
    expected = round(120 / len(pm), 1) if pm else None
    got = app["days"]["weekday"]["routeDirs"][f"1|{direction}"]["periods"]["pm"]["avgHeadway"]
    check(f"Route 1 direction {direction} PM headway", expected == got,
          f"{len(pm)} PM trips, {expected} min")

# Parent stations should not receive stop_times directly (would double-count).
station_ids = {s["stop_id"] for s in stops if s["location_type"] == "1"}
station_stop_times = sum(1 for st in stop_times if st["stop_id"] in station_ids)
check("No stop_times at parent stations", station_stop_times == 0,
      f"{len(station_ids)} stations, {station_stop_times} direct stop times")

# Shapes present for every route-direction.
missing_shapes = [k for day in app["days"].values() for k, rd in day["routeDirs"].items()
                  if len(rd["shape"]) < 2]
check("All route-directions have shapes", not missing_shapes, f"missing: {missing_shapes[:5]}")

# --- APC direct from ArcGIS ---
apc = arcgis("Transit_Automated_Passenger_Counts", {
    "where": "1=1", "f": "json", "outStatistics": json.dumps([
        {"statisticType": "count", "onStatisticField": "OBJECTID", "outStatisticFieldName": "n"},
        {"statisticType": "sum", "onStatisticField": "Ridership_Total", "outStatisticFieldName": "b"}])})
attrs = apc["features"][0]["attributes"]
check("APC rows/boardings", attrs["n"] == app["meta"]["apcRows"] and attrs["b"] == app["meta"]["apcBoardings"],
      f"{attrs['n']} rows, {attrs['b']} boardings")
r1 = arcgis("Transit_Automated_Passenger_Counts", {
    "where": "Route_Number='1'", "f": "json", "outStatistics": json.dumps([
        {"statisticType": "sum", "onStatisticField": "Ridership_Total", "outStatisticFieldName": "b"}])})
check("Route 1 boardings", r1["features"][0]["attributes"]["b"] == app_route1["boardings2026"],
      f"{r1['features'][0]['attributes']['b']}")
ferry = arcgis("Transit_Ferry_Passenger_Counts", {
    "where": "ROUTE_DATETIME >= TIMESTAMP '2026-01-01 00:00:00'", "f": "json",
    "outStatistics": json.dumps([
        {"statisticType": "sum", "onStatisticField": "RIDERSHIP_TOTAL", "outStatisticFieldName": "b"}])})
ferry_app = sum(r["boardings2026"] for r in app["routes"] if r["type"] == "ferry")
check("Ferry 2026 boardings", ferry["features"][0]["attributes"]["b"] == ferry_app,
      f"source {ferry['features'][0]['attributes']['b']} vs app {ferry_app}")

# --- Census / access ---
da = arcgis("Census_2021_Dissemination_Areas", {
    "where": "1=1", "f": "json", "outStatistics": json.dumps([
        {"statisticType": "count", "onStatisticField": "OBJECTID", "outStatisticFieldName": "n"},
        {"statisticType": "sum", "onStatisticField": "DAPOP2021", "outStatisticFieldName": "pop"}])})
attrs = da["features"][0]["attributes"]
check("DA count/population", attrs["n"] == access["disseminationAreas"] == 610
      and attrs["pop"] == access["totalPopulation2021"] == 440072,
      f"{attrs['n']} DAs, {attrs['pop']} people")

mono, bounds = True, True
for day in access["days"].values():
    for period in day.values():
        for kind in ["frequent", "anyService"]:
            if period[kind]["400"]["population"] > period[kind]["800"]["population"]:
                mono = False
            if period[kind]["800"]["share"] > 100:
                bounds = False
        if period["frequent"]["800"]["population"] > period["anyService"]["800"]["population"]:
            mono = False
check("Access monotonic (400<=800, frequent<=any)", mono, "all day/period combinations")
check("Access shares within bounds", bounds, "no share above 100%")
pm800 = access["days"]["weekday"]["pm"]["frequent"]["800"]
check("Headline access weekday PM 800 m", pm800["population"] == 295115 and pm800["share"] == 67.1,
      f"{pm800['population']} people, {pm800['share']}%")

# --- Joins ---
accessible = collections.Counter(str(s["accessible"]) for s in app["stops"])
check("Accessibility classes present", accessible["N"] == 512 and accessible["I"] == 115,
      dict(accessible))
check("Shelter join", sum(s["hasShelter"] for s in app["stops"]) == 449,
      "449 GTFS stops with shelter; 523 shelter records in source")
check("GIS stop join rate", sum(1 for s in app["stops"] if s["accessible"] is not None) == 2342,
      "2,342 of 2,371 stops matched")

# --- Files / references ---
for rel in ["index.html", "css/app.css", "js/app.js", "vendor/leaflet.js", "vendor/leaflet.css",
            "data/processed/app-data.json", "data/processed/access.json",
            "data/processed/brt-network.geojson", "data/processed/dissemination-areas.geojson"]:
    p = ROOT / rel
    check(f"File {rel}", p.exists() and p.stat().st_size > 0,
          f"{p.stat().st_size if p.exists() else 0} bytes")
html = (ROOT / "index.html").read_text()
check("HTML references local Leaflet", "vendor/leaflet.js" in html and "vendor/leaflet.css" in html,
      "no CDN dependency for Leaflet")
check("Licence attribution present", "Open Government Licence" in html, "footer/methodology")
check("No endorsement claim", "not endorsed" in html, "methodology")

failed = [c for c in checks if not c[1]]
print(f"\n{len(checks) - len(failed)}/{len(checks)} checks passed")
raise SystemExit(1 if failed else 0)
