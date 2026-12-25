#!/usr/bin/env python3
"""Build a single-file preview.html with all data inlined.

The preview works from file:// with no server. Basemap tiles still need
internet. Rebuild after data or app changes; do not edit preview.html.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"


def main():
    html = (ROOT / "index.html").read_text()
    leaflet_css = (ROOT / "vendor" / "leaflet.css").read_text()
    app_css = (ROOT / "css" / "app.css").read_text()
    leaflet_js = (ROOT / "vendor" / "leaflet.js").read_text()
    app_js = (ROOT / "js" / "app.js").read_text()
    data = {
        "appData": json.loads((PROCESSED / "app-data.json").read_text()),
        "brt": json.loads((PROCESSED / "brt-network.geojson").read_text()),
        "brtStops": json.loads((PROCESSED / "brt-stops.geojson").read_text()),
        "access": json.loads((PROCESSED / "access.json").read_text()),
        "da": json.loads((PROCESSED / "dissemination-areas.geojson").read_text()),
    }
    html = html.replace(
        '<link rel="stylesheet" href="vendor/leaflet.css">',
        f"<style>{leaflet_css}</style>")
    html = html.replace(
        '<link rel="stylesheet" href="css/app.css?v=20261225b">',
        f"<style>{app_css}</style>")
    html = html.replace(
        '<script src="vendor/leaflet.js"></script>',
        f"<script>{leaflet_js}</script>")
    html = html.replace(
        '<script src="js/app.js?v=20261225b"></script>',
        "<script>window.__PREVIEW_DATA__ = "
        + json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
        + f";</script>\n  <script>{app_js}</script>")
    out = ROOT / "preview.html"
    out.write_text(html)
    print(out, out.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
