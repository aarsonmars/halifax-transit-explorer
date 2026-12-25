#!/usr/bin/env python3
"""Stage 2: population within 400/800 m of frequent Halifax Transit stops.

Method: union straight-line buffers around frequent stops (at least four
scheduled departures per hour in the selected period), intersect with 2021
Census dissemination areas, and allocate DA population by intersected area
share. This assumes population is evenly distributed inside each DA and does
not model the walking network.
"""
import datetime as dt
import json
import urllib.parse
import urllib.request
from pathlib import Path

from pyproj import Transformer
from shapely.geometry import Point, mapping, shape
from shapely.ops import transform, unary_union

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"
DA_URL = ("https://services2.arcgis.com/11XBiaBYA9Ep0yNJ/arcgis/rest/services/"
          "Census_2021_Dissemination_Areas/FeatureServer/0/query")
RADII = [400, 800]


def fetch_das():
    features, offset = [], 0
    while True:
        params = {
            "where": "1=1",
            "outFields": "OBJECTID,DAUID,DAPOP2021,DATDWELL20,DAAREA,DAPOPDEN,CSDNAME",
            "returnGeometry": "true", "outSR": 4326, "f": "geojson",
            "resultOffset": offset, "resultRecordCount": 2000,
            "orderByFields": "OBJECTID",
        }
        url = DA_URL + "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        batch = json.load(urllib.request.urlopen(req, timeout=120)).get("features", [])
        features.extend(batch)
        if len(batch) < 2000:
            return features
        offset += len(batch)


def main():
    app = json.loads((PROCESSED / "app-data.json").read_text())
    da_features = fetch_das()
    to_utm = Transformer.from_crs("EPSG:4326", "EPSG:32620", always_xy=True).transform

    das = []
    for f in da_features:
        geom_ll = shape(f["geometry"])
        geom = transform(to_utm, geom_ll)
        if not geom.is_valid:
            geom = geom.buffer(0)
        das.append({
            "id": f["properties"]["DAUID"],
            "pop": f["properties"]["DAPOP2021"] or 0,
            "density": f["properties"].get("DAPOPDEN"),
            "geom": geom,
            "geom_ll": geom_ll,
        })
    total_pop = sum(d["pop"] for d in das)

    stops_by_id = {s["id"]: s for s in app["stops"]}

    def access_for(stop_ids):
        points = [transform(to_utm, Point(stops_by_id[sid]["lon"], stops_by_id[sid]["lat"]))
                  for sid in stop_ids if sid in stops_by_id]
        result = {}
        for radius in RADII:
            if not points:
                result[str(radius)] = {"population": 0, "share": 0, "stops": 0}
                continue
            catchment = unary_union([p.buffer(radius) for p in points])
            pop = 0.0
            for da in das:
                if da["pop"] == 0 or not da["geom"].intersects(catchment):
                    continue
                share = da["geom"].intersection(catchment).area / da["geom"].area
                pop += da["pop"] * min(1.0, share)
            result[str(radius)] = {
                "population": round(pop),
                "share": round(100 * pop / total_pop, 1),
                "stops": len(points),
            }
        return result

    access = {"totalPopulation2021": total_pop, "disseminationAreas": len(das), "days": {}}
    for day_type, day in app["days"].items():
        access["days"][day_type] = {}
        for pid, period in app["meta"]["periods"].items():
            hours = period["end"] - period["start"]
            frequent = [sid for sid, dep in day["stopDepartures"].items()
                        if dep[pid] / hours >= 4]
            served = [sid for sid, dep in day["stopDepartures"].items() if dep[pid] > 0]
            access["days"][day_type][pid] = {
                "frequent": access_for(frequent),
                "anyService": access_for(served),
            }
            print(day_type, pid, access["days"][day_type][pid]["frequent"])

    (PROCESSED / "access.json").write_text(json.dumps(access, separators=(",", ":")))

    # Simplified DA layer for the optional choropleth.
    out_features = []
    for da in das:
        simplified = da["geom_ll"].simplify(0.0002, preserve_topology=True)
        out_features.append({
            "type": "Feature",
            "properties": {"DAUID": da["id"], "pop2021": da["pop"],
                           "density": round(da["density"], 1) if da["density"] else None},
            "geometry": mapping(simplified),
        })
    (PROCESSED / "dissemination-areas.geojson").write_text(json.dumps(
        {"type": "FeatureCollection", "features": out_features}, separators=(",", ":")))

    manifest = {
        "built": dt.datetime.now(dt.timezone.utc).isoformat(),
        "source": DA_URL,
        "disseminationAreas": len(das),
        "totalPopulation2021": total_pop,
        "method": ("Unioned 400/800 m straight-line buffers around stops with at least "
                   "four departures/hour; DA population allocated by intersected area share; "
                   "EPSG:32620."),
        "outputs": {p.name: p.stat().st_size for p in PROCESSED.glob("*") if p.is_file()},
    }
    (PROCESSED / "access-manifest.json").write_text(json.dumps(manifest, indent=2))
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
