#!/usr/bin/env python3
"""Build compact web data for Halifax Transit Explorer.

Stage 1 sources: GTFS static, APC boardings, ferry counts, HRM shelters,
bus stops, and proposed rapid transit network. Census access is Stage 2.
"""
import csv
import collections
import datetime as dt
import hashlib
import io
import json
import math
import statistics
import sys
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
GTFS_URL = "https://gtfs.halifax.ca/static/google_transit.zip"
ARCGIS = "https://services2.arcgis.com/11XBiaBYA9Ep0yNJ/arcgis/rest/services"
PERIODS = {
    "am": {"label": "AM peak", "start": 7, "end": 9},
    "midday": {"label": "Midday", "start": 11, "end": 13},
    "pm": {"label": "PM peak", "start": 16, "end": 18},
    "evening": {"label": "Evening", "start": 19, "end": 22},
    "late": {"label": "Late evening", "start": 22, "end": 25},
}
DAY_TYPES = ["weekday", "saturday", "sunday"]


def fetch_json(url, params=None):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


def arcgis_query(service, params):
    return fetch_json(f"{ARCGIS}/{service}/FeatureServer/0/query", params)


def arcgis_all_features(service, out_fields="*", where="1=1"):
    features, offset = [], 0
    while True:
        data = arcgis_query(service, {
            "where": where, "outFields": out_fields, "returnGeometry": "true",
            "outSR": 4326, "f": "geojson", "resultOffset": offset,
            "resultRecordCount": 2000, "orderByFields": "OBJECTID",
        })
        batch = data.get("features", [])
        features.extend(batch)
        if len(batch) < 2000:
            return features
        offset += len(batch)


def arcgis_group(service, group_fields, stats, where="1=1"):
    data = arcgis_query(service, {
        "where": where, "groupByFieldsForStatistics": group_fields,
        "outStatistics": json.dumps(stats), "f": "json",
        "resultRecordCount": 10000,
    })
    return [f["attributes"] for f in data.get("features", [])]


def secs(t):
    h, m, s = map(int, t.split(":"))
    return h * 3600 + m * 60 + s


def fmt_time(seconds):
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m = rem // 60
    suffix = "a.m." if (h % 24) < 12 else "p.m."
    hour12 = h % 12 or 12
    return f"{hour12}:{m:02d} {suffix}"


def simplify(points, tol=0.00008):
    """Douglas-Peucker on [lon, lat] points."""
    if len(points) <= 2:
        return points

    def perp(p, a, b):
        if a == b:
            return math.hypot(p[0] - a[0], p[1] - a[1])
        t = max(0, min(1, ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) /
                       ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2)))
        return math.hypot(p[0] - (a[0] + t * (b[0] - a[0])),
                          p[1] - (a[1] + t * (b[1] - a[1])))

    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        a, b = stack.pop()
        worst, idx = 0, None
        for i in range(a + 1, b):
            d = perp(points[i], points[a], points[b])
            if d > worst:
                worst, idx = d, i
        if idx is not None and worst > tol:
            keep[idx] = True
            stack.extend([(a, idx), (idx, b)])
    return [[round(x, 5), round(y, 5)] for (x, y), k in zip(points, keep) if k]


def download_gtfs():
    RAW.mkdir(parents=True, exist_ok=True)
    path = RAW / "google_transit.zip"
    if "--refresh" in sys.argv or not path.exists():
        req = urllib.request.Request(GTFS_URL, headers={"User-Agent": "Mozilla/5.0"})
        path.write_bytes(urllib.request.urlopen(req, timeout=120).read())
    return path


def main():
    PROCESSED.mkdir(parents=True, exist_ok=True)
    gtfs_path = download_gtfs()
    raw_bytes = gtfs_path.read_bytes()
    z = zipfile.ZipFile(io.BytesIO(raw_bytes))

    def rows(name):
        return list(csv.DictReader(io.StringIO(z.read(name).decode("utf-8-sig"))))

    feed_info = rows("feed_info.txt")[0]
    routes_raw = rows("routes.txt")
    stops_raw = rows("stops.txt")
    trips = rows("trips.txt")
    stop_times = rows("stop_times.txt")
    calendar = rows("calendar.txt")
    cal_dates = rows("calendar_dates.txt")
    shapes_raw = rows("shapes.txt")

    routes = {r["route_id"]: r for r in routes_raw}
    trip_by_id = {t["trip_id"]: t for t in trips}

    # Representative dates: a normal Wed/Sat/Sun week in January 2027 if inside
    # the feed, otherwise the first such days inside the feed period.
    start = dt.datetime.strptime(feed_info["feed_start_date"], "%Y%m%d").date()
    end = dt.datetime.strptime(feed_info["feed_end_date"], "%Y%m%d").date()
    exception_dates = {r["date"] for r in cal_dates}

    def find_date(weekday):
        # Prefer a normal mid-January week for this feed; otherwise use a week
        # near the middle of the feed period. This avoids holiday service.
        preferred = dt.date(2027, 1, 13) + dt.timedelta(days=(weekday - 2) % 7)
        if start <= preferred <= end:
            return preferred
        d = start + (end - start) // 2
        while d <= end:
            if d.weekday() == weekday:
                return d
            d += dt.timedelta(days=1)
        d = start
        while d <= end:
            if d.weekday() == weekday:
                return d
            d += dt.timedelta(days=1)
        raise ValueError("No representative date in feed")

    rep_dates = {"weekday": find_date(2), "saturday": find_date(5), "sunday": find_date(6)}

    def active_services(date):
        wd = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"][date.weekday()]
        ds = date.strftime("%Y%m%d")
        active = {r["service_id"] for r in calendar
                  if r["start_date"] <= ds <= r["end_date"] and r[wd] == "1"}
        for r in cal_dates:
            if r["date"] == ds:
                if r["exception_type"] == "1":
                    active.add(r["service_id"])
                elif r["exception_type"] == "2":
                    active.discard(r["service_id"])
        return active

    # First/last stop time per trip and stop-time index by trip.
    trip_first, trip_last = {}, {}
    for st in stop_times:
        tid = st["trip_id"]
        dep = secs(st["departure_time"])
        seq = int(st["stop_sequence"])
        if tid not in trip_first or seq < trip_first[tid][0]:
            trip_first[tid] = (seq, dep, st["stop_id"])
        if tid not in trip_last or seq > trip_last[tid][0]:
            trip_last[tid] = (seq, secs(st["arrival_time"]), st["stop_id"])

    # Shapes grouped and simplified once.
    shape_points = collections.defaultdict(list)
    for r in shapes_raw:
        shape_points[r["shape_id"]].append(
            (int(r["shape_pt_sequence"]), float(r["shape_pt_lon"]), float(r["shape_pt_lat"])))
    shapes = {}
    for sid, pts in shape_points.items():
        pts.sort()
        shapes[sid] = simplify([[lon, lat] for _, lon, lat in pts])

    # APC aggregates.
    sum_stat = [{"statisticType": "sum", "onStatisticField": "Ridership_Total",
                 "outStatisticFieldName": "boardings"}]
    apc_route = arcgis_group("Transit_Automated_Passenger_Counts", "Route_Number,Route_Name", sum_stat)
    apc_profile = arcgis_group(
        "Transit_Automated_Passenger_Counts", "Route_Number,Route_Direction,Route_Hour", sum_stat)
    apc_meta_data = arcgis_query("Transit_Automated_Passenger_Counts", {
        "where": "1=1", "f": "json",
        "outStatistics": json.dumps([
            {"statisticType": "min", "onStatisticField": "Route_Date", "outStatisticFieldName": "min_date"},
            {"statisticType": "max", "onStatisticField": "Route_Date", "outStatisticFieldName": "max_date"},
            {"statisticType": "sum", "onStatisticField": "Ridership_Total", "outStatisticFieldName": "boardings"},
            {"statisticType": "count", "onStatisticField": "OBJECTID", "outStatisticFieldName": "rows"},
        ]),
    })
    apc_meta = apc_meta_data["features"][0]["attributes"]
    apc_by_route = {r["Route_Number"]: r["boardings"] for r in apc_route}
    apc_days = max(1, round((apc_meta["max_date"] - apc_meta["min_date"]) / 86400000) + 1)
    profile_by_route = collections.defaultdict(lambda: collections.defaultdict(int))
    for r in apc_profile:
        profile_by_route[r["Route_Number"]][str(r["Route_Hour"])] += r["boardings"] or 0

    ferry_stat = [{"statisticType": "sum", "onStatisticField": "RIDERSHIP_TOTAL",
                   "outStatisticFieldName": "boardings"}]
    ferry_route = arcgis_group(
        "Transit_Ferry_Passenger_Counts", "ROUTE_NUMBER,ROUTE_NAME", ferry_stat,
        where="ROUTE_DATETIME >= TIMESTAMP '2026-01-01 00:00:00'")
    ferry_by_name = {}
    for r in ferry_route:
        key = "FerD" if "Dartmouth" in r["ROUTE_NAME"] and "Woodside" not in r["ROUTE_NAME"] else "FerW"
        ferry_by_name[key] = ferry_by_name.get(key, 0) + (r["boardings"] or 0)

    # HRM GIS layers.
    bus_stops_gis = arcgis_all_features(
        "Bus_Stops_2", "OBJECTID,BUSSTOPID,STOPNUMBER,LOCATION,ACCESSIBLE,BUSSTATUS")
    shelters_gis = arcgis_all_features(
        "Transit_Shelters", "OBJECTID,SHELTERID,BUSSTOPID,LOCATION,INSTYR,ASSETSTAT")
    brt_features = arcgis_all_features("Proposed_Rapid_Transit_Network",
                                       "OBJECTID,RTS_ID,RTS_TYPE,RTS_NAME,STATUS")
    # Simplify BRT geometry coordinates.
    for f in brt_features:
        geom = f.get("geometry") or {}
        if geom.get("type") == "LineString":
            geom["coordinates"] = simplify(geom["coordinates"], 0.0001)
        elif geom.get("type") == "MultiLineString":
            geom["coordinates"] = [simplify(line, 0.0001) for line in geom["coordinates"]]
    (PROCESSED / "brt-network.geojson").write_text(json.dumps(
        {"type": "FeatureCollection", "features": brt_features}, separators=(",", ":")))
    brt_stop_features = arcgis_all_features(
        "Proposed_Bus_Rapid_Transit_and_Ferry_Stops",
        "RTS_STP_ID,RTS_TYPE,RTS_STP,RTS_STP_LABEL,RTS_STP_TYPE,RTS_NAME,STATUS")
    (PROCESSED / "brt-stops.geojson").write_text(json.dumps(
        {"type": "FeatureCollection", "features": brt_stop_features}, separators=(",", ":")))

    gis_by_stopnumber = {}
    gis_by_busstopid = {}
    for f in bus_stops_gis:
        p = f["properties"]
        if p.get("STOPNUMBER") is not None:
            gis_by_stopnumber[str(p["STOPNUMBER"]).strip()] = p
        if p.get("BUSSTOPID"):
            gis_by_busstopid[str(p["BUSSTOPID"]).strip()] = p
    shelter_busstopids = {str(f["properties"]["BUSSTOPID"]).strip()
                          for f in shelters_gis if f["properties"].get("BUSSTOPID")}

    # Per-day-type metrics.
    day_data = {}
    findings = {}
    for day_type in DAY_TYPES:
        date = rep_dates[day_type]
        active = active_services(date)
        day_trips = [t for t in trips if t["service_id"] in active]
        day_trip_ids = {t["trip_id"] for t in day_trips}

        # Route-direction period headways from trip start times.
        rd_starts = collections.defaultdict(list)
        rd_trips = collections.Counter()
        rd_headsigns = collections.defaultdict(collections.Counter)
        rd_shapes = collections.defaultdict(collections.Counter)
        for t in day_trips:
            key = (t["route_id"], t["direction_id"])
            rd_starts[key].append(trip_first[t["trip_id"]][1])
            rd_trips[key] += 1
            rd_headsigns[key][t["trip_headsign"]] += 1
            rd_shapes[key][t["shape_id"]] += 1

        route_dirs = {}
        for (route_id, direction), starts in rd_starts.items():
            starts.sort()
            periods = {}
            for pid, p in PERIODS.items():
                in_period = [s for s in starts if p["start"] * 3600 <= s < p["end"] * 3600]
                duration_min = (p["end"] - p["start"]) * 60
                gaps = [(b - a) / 60 for a, b in zip(in_period, in_period[1:])]
                periods[pid] = {
                    "trips": len(in_period),
                    "avgHeadway": round(duration_min / len(in_period), 1) if in_period else None,
                    "maxGap": round(max(gaps), 1) if gaps else None,
                }
            shape_id = rd_shapes[(route_id, direction)].most_common(1)[0][0]
            route_dirs[f"{route_id}|{direction}"] = {
                "routeId": route_id, "direction": direction,
                "headsign": rd_headsigns[(route_id, direction)].most_common(1)[0][0],
                "trips": rd_trips[(route_id, direction)],
                "first": fmt_time(starts[0]), "last": fmt_time(starts[-1]),
                "periods": periods, "shape": shapes.get(shape_id, []),
            }

        # Stop departures.
        stop_dep = collections.defaultdict(lambda: {pid: 0 for pid in PERIODS})
        stop_routes = collections.defaultdict(set)
        stop_first, stop_last = {}, {}
        for st in stop_times:
            if st["trip_id"] not in day_trip_ids or st["pickup_type"] == "1":
                continue
            dep = secs(st["departure_time"])
            sid = st["stop_id"]
            stop_routes[sid].add(trip_by_id[st["trip_id"]]["route_id"])
            stop_first[sid] = min(stop_first.get(sid, dep), dep)
            stop_last[sid] = max(stop_last.get(sid, dep), dep)
            for pid, p in PERIODS.items():
                if p["start"] * 3600 <= dep < p["end"] * 3600:
                    stop_dep[sid][pid] += 1
                    break

        day_data[day_type] = {
            "date": date.isoformat(), "trips": len(day_trips),
            "routesOperating": len({t["route_id"] for t in day_trips}),
            "routeDirs": route_dirs,
            "stopDepartures": {sid: dict(v) for sid, v in stop_dep.items()},
            "stopRoutes": {sid: sorted(v) for sid, v in stop_routes.items()},
            "stopFirst": {sid: fmt_time(v) for sid, v in stop_first.items()},
            "stopLast": {sid: fmt_time(v) for sid, v in stop_last.items()},
        }
        frequent = {}
        for pid in PERIODS:
            frequent[pid] = sum(
                1 for rd in route_dirs.values()
                if rd["periods"][pid]["avgHeadway"] is not None
                and rd["periods"][pid]["avgHeadway"] <= 15)
        findings[day_type] = {"frequentRouteDirections": frequent}

    # Route records with APC.
    route_records = []
    unmatched_apc = []
    for route_id, r in sorted(routes.items()):
        boardings = apc_by_route.get(route_id)
        if boardings is None and route_id in ferry_by_name:
            boardings = ferry_by_name[route_id]
        if boardings is None:
            unmatched_apc.append(route_id)
        weekday_trips = sum(rd["trips"] for rd in day_data["weekday"]["routeDirs"].values()
                            if rd["routeId"] == route_id)
        route_records.append({
            "id": route_id, "shortName": r["route_short_name"], "longName": r["route_long_name"],
            "type": "ferry" if r["route_type"] == "4" else "bus",
            "color": "#" + (r["route_color"] or "2dd4bf"),
            "weekdayTrips": weekday_trips,
            "boardings2026": boardings,
            "avgDailyBoardings": round(boardings / apc_days) if boardings else None,
            "boardingsPerWeekdayTrip": (
                round((boardings / apc_days) / weekday_trips, 1)
                if boardings and weekday_trips else None),
            "hourlyProfile": dict(sorted(profile_by_route.get(route_id, {}).items(),
                                         key=lambda kv: float(kv[0]))),
        })

    # Stop records joined to GIS.
    stop_records, gis_matches, shelter_matches = [], 0, 0
    for s in stops_raw:
        gis = gis_by_stopnumber.get(str(s["stop_code"]).strip()) or \
            gis_by_busstopid.get(str(s["stop_code"]).strip())
        if gis:
            gis_matches += 1
        has_shelter = bool(gis and str(gis.get("BUSSTOPID", "")).strip() in shelter_busstopids)
        if has_shelter:
            shelter_matches += 1
        stop_records.append({
            "id": s["stop_id"], "code": s["stop_code"], "name": s["stop_name"],
            "lat": round(float(s["stop_lat"]), 6), "lon": round(float(s["stop_lon"]), 6),
            "isStation": s["location_type"] == "1",
            "parentStation": s["parent_station"] or None,
            "accessible": (gis or {}).get("ACCESSIBLE"),
            "hasShelter": has_shelter,
        })

    app_data = {
        "meta": {
            "title": "Halifax Transit Explorer",
            "built": dt.date.today().isoformat(),
            "feedVersion": feed_info["feed_version"],
            "feedStart": feed_info["feed_start_date"], "feedEnd": feed_info["feed_end_date"],
            "apcStart": dt.datetime.fromtimestamp(apc_meta["min_date"] / 1000, dt.timezone.utc).date().isoformat(),
            "apcEnd": dt.datetime.fromtimestamp(apc_meta["max_date"] / 1000, dt.timezone.utc).date().isoformat(),
            "apcBoardings": apc_meta["boardings"], "apcRows": apc_meta["rows"],
            "periods": PERIODS,
        },
        "findings": findings,
        "routes": route_records,
        "stops": stop_records,
        "days": day_data,
    }
    (PROCESSED / "app-data.json").write_text(json.dumps(app_data, separators=(",", ":")))

    manifest = {
        "built": dt.datetime.now(dt.timezone.utc).isoformat(),
        "gtfs": {"url": GTFS_URL, "bytes": len(raw_bytes),
                 "sha256": hashlib.sha256(raw_bytes).hexdigest(),
                 "feedVersion": feed_info["feed_version"],
                 "routes": len(routes_raw), "stops": len(stops_raw),
                 "trips": len(trips), "stopTimes": len(stop_times)},
        "representativeDates": {k: v.isoformat() for k, v in rep_dates.items()},
        "apc": {"rows": apc_meta["rows"], "boardings": apc_meta["boardings"],
                "routes": len(apc_by_route), "unmatchedGtfsRoutes": unmatched_apc},
        "gis": {"busStops": len(bus_stops_gis), "shelters": len(shelters_gis),
                "brtFeatures": len(brt_features),
                "gtfsStopsMatchedToGis": gis_matches,
                "gtfsStopsWithShelter": shelter_matches},
        "findings": findings,
        "outputs": {p.name: p.stat().st_size for p in PROCESSED.glob("*") if p.is_file()},
    }
    (PROCESSED / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
