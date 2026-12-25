const state = { day: "weekday", period: "pm", data: null, access: null, selectedRoute: null };
const fmt = new Intl.NumberFormat("en-CA");
const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];

const DEFAULT_VIEW = { center: [44.648, -63.605], zoom: 12 };
const map = L.map("map", { preferCanvas: true }).setView(DEFAULT_VIEW.center, DEFAULT_VIEW.zoom);
let defaultPanelHtml = null;
// Esri dark gray canvas + labels (CARTO tiles return "API key required").
const esriCanvas = "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/";
L.tileLayer(esriCanvas + "World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}", {
  attribution: "Esri, HERE, Garmin, OpenStreetMap contributors, and the GIS user community",
  maxZoom: 16,
}).addTo(map);
L.tileLayer(esriCanvas + "World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}", {
  maxZoom: 16,
}).addTo(map);

const routeLayer = L.layerGroup().addTo(map);
const stopLayer = L.layerGroup().addTo(map);
const animLayer = L.layerGroup().addTo(map);
let animFrame = null;
let brtLayer = null;
let brtCasingLayer = null;
let brtStopLayer = null;
let daLayer = null;

function headwayColor(h) {
  if (h == null) return "#475569";
  if (h <= 15) return "#2dd4bf";
  if (h <= 20) return "#38bdf8";
  if (h <= 30) return "#fb923c";
  return "#a78bfa";
}
function periodLabel() {
  return state.data.meta.periods[state.period].label;
}
function dayLabel() {
  return { weekday: "Weekday", saturday: "Saturday", sunday: "Sunday" }[state.day];
}
function routeById(id) {
  return state.data.routes.find((r) => r.id === id);
}
function accessibleLabel(code) {
  return { A: "Accessible", N: "Non-standard", I: "Inaccessible" }[code] || "Not matched";
}

function frequentRoutesBothDirections(dayType, period) {
  const byRoute = {};
  for (const rd of Object.values(state.data.days[dayType].routeDirs)) {
    const h = rd.periods[period].avgHeadway;
    (byRoute[rd.routeId] ||= []).push(h != null && h <= 15);
  }
  return Object.values(byRoute).filter((v) => v.length >= 2 && v.every(Boolean)).length;
}

function renderFindings() {
  const meta = state.data.meta;
  const pm = frequentRoutesBothDirections("weekday", "pm");
  const evening = frequentRoutesBothDirections("weekday", "evening");
  const saturday = frequentRoutesBothDirections("saturday", "pm");
  const sunday = frequentRoutesBothDirections("sunday", "evening");
  $("#feed-card").innerHTML =
    `<strong>${fmt.format(meta.apcBoardings)} recorded boardings</strong>` +
    `${meta.apcStart} to ${meta.apcEnd}<br>GTFS feed ${meta.feedVersion}`;
  $("#findings").innerHTML = `
    <article class="finding"><div class="number">${pm} \u2192 ${evening}</div>
      <p>Routes with a bus every 15 minutes or less in both directions, weekday PM peak vs. evening.</p></article>
    <article class="finding"><div class="number">${sunday}</div>
      <p>Routes frequent in both directions on Sunday evening. Saturday peaks have only ${saturday}.</p></article>
    <article class="finding"><div class="number">${state.access.days.weekday.pm.frequent["800"].share}% \u2192 ${state.access.days.sunday.evening.frequent["800"].share}%</div>
      <p>Share of people living within 800 m of a frequent stop, weekday PM peak vs. Sunday evening. Population is from the 2021 Census.</p></article>`;
}

function renderSummary() {
  const day = state.data.days[state.day];
  const frequent = frequentRoutesBothDirections(state.day, state.period);
  const hours = state.data.meta.periods[state.period].end - state.data.meta.periods[state.period].start;
  const frequentStops = Object.values(day.stopDepartures)
    .filter((d) => d[state.period] / hours >= 4).length;
  $("#summary").innerHTML = `
    <div class="stat-grid">
      <div class="stat"><strong>${fmt.format(day.trips)}</strong><span>${dayLabel()} trips (${day.date})</span></div>
      <div class="stat"><strong>${day.routesOperating}</strong><span>routes operating</span></div>
      <div class="stat"><strong>${frequent}</strong><span>routes frequent in both directions, ${periodLabel().toLowerCase()}</span></div>
      <div class="stat"><strong>${fmt.format(frequentStops)}</strong><span>stops with ≥4 departures/hour</span></div>
    </div>`;
}

function renderMap() {
  const day = state.data.days[state.day];
  routeLayer.clearLayers();
  stopLayer.clearLayers();

  const routeDirs = Object.values(day.routeDirs)
    .sort((a, b) => (a.routeId === state.selectedRoute) - (b.routeId === state.selectedRoute));
  for (const rd of routeDirs) {
    if (!rd.shape.length) continue;
    const period = rd.periods[state.period];
    const selected = state.selectedRoute === rd.routeId;
    const faded = state.selectedRoute && !selected;
    const latlngs = rd.shape.map(([lon, lat]) => [lat, lon]);
    if (selected) {
      L.polyline(latlngs, { color: "#0b0f16", weight: 11, opacity: 0.92, lineCap: "round", lineJoin: "round" })
        .addTo(routeLayer);
    }
    const line = L.polyline(latlngs, {
      color: selected ? "#facc15" : headwayColor(period.avgHeadway),
      weight: selected ? 7 : faded ? 1.5 : period.avgHeadway != null && period.avgHeadway <= 15 ? 5 : 2,
      opacity: faded ? 0.12 : period.trips ? 0.88 : 0.18,
      lineCap: "round", lineJoin: "round",
    });
    line.on("click", () => selectRoute(rd.routeId));
    line.bindTooltip(`Route ${rd.routeId} · ${period.avgHeadway ? period.avgHeadway + " min avg" : "no trips"}`);
    line.addTo(routeLayer);
  }

  if ($("#show-stops").checked) {
    const hours = state.data.meta.periods[state.period].end - state.data.meta.periods[state.period].start;
    const zoom = map.getZoom();
    for (const stop of state.data.stops) {
      const dep = day.stopDepartures[stop.id]?.[state.period] || 0;
      if (!dep) continue;
      if (state.selectedRoute && !(day.stopRoutes[stop.id] || []).includes(state.selectedRoute)) continue;
      const perHour = dep / hours;
      // Zoomed out, 2,371 stops become clutter: show only frequent stops
      // until the visitor zooms in. A selected route always shows its stops.
      if (!state.selectedRoute && zoom < 13 && perHour < 4) continue;
      const baseRadius = Math.min(6, 1.8 + Math.sqrt(perHour) * 1.1);
      const marker = L.circleMarker([stop.lat, stop.lon], {
        radius: state.selectedRoute ? 3.2 : zoom < 12 ? 2 : zoom < 13 ? Math.min(3.2, baseRadius) : baseRadius,
        color: "#0b0f16", weight: 0.5,
        fillColor: state.selectedRoute ? "#ffffff" : perHour >= 4 ? "#2dd4bf" : "#e8eef6",
        fillOpacity: zoom < 13 && !state.selectedRoute ? 0.62 : 0.78,
      });
      marker.on("click", () => showStop(stop));
      marker.bindTooltip(`${stop.name} · ${dep} departures`);
      marker.addTo(stopLayer);
    }
  }
  if ($("#show-stops").checked) {
    // Terminals: star symbol, slightly bigger than stops, on the full map too.
    const ends = state.selectedRoute
      ? routeDirs.filter((r) => r.routeId === state.selectedRoute && r.shape.length)
          .map((r) => [r.shape[r.shape.length - 1][1], r.shape[r.shape.length - 1][0]])
      : [];
    for (const stop of state.data.stops.filter((s) => s.isStation)) {
      const onRoute = ends.some((e) => map.distance(e, [stop.lat, stop.lon]) < 350);
      const star = L.marker([stop.lat, stop.lon], {
        icon: L.divIcon({
          className: "terminal-star-marker",
          html: `<div class="terminal-star${onRoute ? " on-route" : ""}">★</div>`,
          iconSize: [20, 20], iconAnchor: [10, 10],
        }),
      });
      star.bindTooltip(`${stop.name} · terminal`);
      star.addTo(stopLayer);
    }
  }
  if ($("#show-brt")?.checked && brtLayer) {
    brtCasingLayer.bringToFront();
    brtLayer.bringToFront();
    if (brtStopLayer) brtStopLayer.bringToFront();
  }
  renderSummary();
  renderAccess();
}

// Subtle animated dot(s) travelling the selected route, pausing at stops.
// Illustrative only: constant speed along the GTFS shape, stops projected
// onto the shape; not a live vehicle or scheduled timing.
function stopRouteAnimation() {
  if (animFrame) cancelAnimationFrame(animFrame);
  animFrame = null;
  animLayer.clearLayers();
}
function startRouteAnimation(routeId) {
  stopRouteAnimation();
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const day = state.data.days[state.day];
  const dirs = Object.values(day.routeDirs).filter((rd) => rd.routeId === routeId && rd.shape.length > 1);
  if (!dirs.length) return;
  const routeStops = state.data.stops.filter((s) => (day.stopRoutes[s.id] || []).includes(routeId));
  const runners = dirs.map((rd, i) => {
    const pts = rd.shape.map(([lon, lat]) => [lat, lon]);
    const cum = [0];
    for (let k = 1; k < pts.length; k++) cum.push(cum[k - 1] + map.distance(pts[k - 1], pts[k]));
    const total = cum[cum.length - 1];
    // Project each served stop onto the shape to find pause distances.
    const pauses = [];
    for (const s of routeStops) {
      let best = null;
      for (let k = 1; k < pts.length; k++) {
        const [ay, ax] = pts[k - 1], [by, bx] = pts[k];
        const dx = bx - ax, dy = by - ay;
        const len2 = dx * dx + dy * dy || 1e-12;
        let u = ((s.lon - ax) * dx + (s.lat - ay) * dy) / len2;
        u = Math.max(0, Math.min(1, u));
        const px = ax + u * dx, py = ay + u * dy;
        const d = (s.lon - px) ** 2 + (s.lat - py) ** 2;
        if (!best || d < best.d) best = { d, dist: cum[k - 1] + u * (cum[k] - cum[k - 1]) };
      }
      if (best && best.d < 0.002 ** 2) pauses.push(best.dist);
    }
    pauses.sort((a, b) => a - b);
    const deduped = pauses.filter((d, k) => k === 0 || d - pauses[k - 1] > 90);
    const marker = L.marker(pts[0], {
      interactive: false,
      icon: L.divIcon({
        className: "route-dot-marker",
        html: '<div class="route-dot"></div>',
        iconSize: [12, 12], iconAnchor: [6, 6],
      }),
    }).addTo(animLayer);
    const halo = marker;
    return { pts, cum, total, pauses: deduped, marker, halo, offset: i * 0.5 };
  });
  const PAUSE_MS = 380;
  const start = performance.now();
  const posAt = (r, dist) => {
    let k = r.cum.findIndex((c) => c >= dist);
    if (k <= 0) return r.pts[0];
    if (k === -1) return r.pts[r.pts.length - 1];
    const seg = r.cum[k] - r.cum[k - 1] || 1;
    const u = (dist - r.cum[k - 1]) / seg;
    return [r.pts[k - 1][0] + u * (r.pts[k][0] - r.pts[k - 1][0]),
            r.pts[k - 1][1] + u * (r.pts[k][1] - r.pts[k - 1][1])];
  };
  const tick = (now) => {
    for (const r of runners) {
      const travelMs = Math.max(22000, Math.min(52000, r.total * 3.4));
      const cycleMs = travelMs + r.pauses.length * PAUSE_MS + 900;
      let t = ((now - start) / cycleMs + r.offset) % 1 * cycleMs;
      let dist = r.total;
      // Walk the timeline: travel segments between pauses, then dwell.
      let prev = 0, elapsed = 0, placed = false;
      for (const pd of [...r.pauses, r.total]) {
        const segMs = travelMs * (pd - prev) / r.total;
        if (t < elapsed + segMs) {
          dist = prev + (pd - prev) * ((t - elapsed) / (segMs || 1));
          placed = true; break;
        }
        elapsed += segMs;
        if (pd < r.total) {
          if (t < elapsed + PAUSE_MS) { dist = pd; placed = true; break; }
          elapsed += PAUSE_MS;
        }
        prev = pd;
      }
      if (!placed) dist = r.total;
      const pos = posAt(r, dist);
      r.marker.setLatLng(pos);
    }
    animFrame = requestAnimationFrame(tick);
  };
  animFrame = requestAnimationFrame(tick);
}

function showStop(stop) {
  const day = state.data.days[state.day];
  const dep = day.stopDepartures[stop.id] || {};
  const routes = day.stopRoutes[stop.id] || [];
  const rows = Object.entries(state.data.meta.periods).map(([pid, p]) =>
    `<tr><td>${p.label}</td><td>${dep[pid] || 0}</td><td>${((dep[pid] || 0) / (p.end - p.start)).toFixed(1)}/hr</td></tr>`).join("");
  $("#panel").innerHTML = `
    <h2>${stop.name}</h2>
    <p>Stop ${stop.code} · ${dayLabel()} service, ${day.date}</p>
    <div class="stat-grid">
      <div class="stat"><strong>${day.stopFirst[stop.id] || "—"}</strong><span>first departure</span></div>
      <div class="stat"><strong>${day.stopLast[stop.id] || "—"}</strong><span>last departure</span></div>
      <div class="stat"><strong>${stop.hasShelter ? "Yes" : "No"}</strong><span>shelter record joined</span></div>
      <div class="stat"><strong>${accessibleLabel(stop.accessible)}</strong><span>HRM accessibility class</span></div>
    </div>
    <h3>Departures by period</h3>
    <table><thead><tr><th>Period</th><th>Departures</th><th>Rate</th></tr></thead><tbody>${rows}</tbody></table>
    <h3>Routes serving this stop</h3>
    <p>${routes.map((id) => `<button class="route-badge" data-route="${id}">${id}</button>`).join(" ") || "None on this day type."}</p>
    <div id="summary"></div>`;
  $$("#panel [data-route]").forEach((b) => b.addEventListener("click", () => selectRoute(b.dataset.route)));
  renderSummary();
}

function selectRoute(routeId) {
  state.selectedRoute = routeId;
  $("#route-select").value = routeId;
  const route = routeById(routeId);
  const day = state.data.days[state.day];
  const dirs = Object.values(day.routeDirs).filter((rd) => rd.routeId === routeId);
  const dirHtml = dirs.map((rd) => {
    const rows = Object.entries(state.data.meta.periods).map(([pid, p]) => {
      const v = rd.periods[pid];
      return `<tr><td>${p.label}</td><td>${v.trips}</td><td>${v.avgHeadway ? v.avgHeadway + " min" : "—"}</td><td>${v.maxGap ? v.maxGap + " min" : "—"}</td></tr>`;
    }).join("");
    return `<h3>Toward ${rd.headsign}</h3>
      <p>${rd.trips} ${dayLabel().toLowerCase()} trips · ${rd.first} to ${rd.last}</p>
      <table><thead><tr><th>Period</th><th>Trips</th><th>Avg headway</th><th>Max gap</th></tr></thead><tbody>${rows}</tbody></table>`;
  }).join("");
  $("#panel").innerHTML = `
    <h2><span class="route-badge">${route.shortName}</span>${route.longName}</h2>
    <div class="stat-grid">
      <div class="stat"><strong>${route.boardings2026 ? fmt.format(route.boardings2026) : "—"}</strong><span>recorded 2026 boardings</span></div>
      <div class="stat"><strong>${route.avgDailyBoardings ? fmt.format(route.avgDailyBoardings) : "—"}</strong><span>average daily boardings</span></div>
      <div class="stat"><strong>${route.weekdayTrips}</strong><span>scheduled weekday trips</span></div>
      <div class="stat"><strong>${route.boardingsPerWeekdayTrip ?? "—"}</strong><span>boardings / weekday trip*</span></div>
    </div>
    ${dirHtml || "<p>No service on this day type.</p>"}
    <p class="muted">*Approximate: average daily 2026 boardings divided by current scheduled weekday trips. Not crowding.</p>
    <div id="summary"></div>`;
  renderMap();
  startRouteAnimation(routeId);
  zoomToRoute(dirs);
}

function zoomToRoute(dirs) {
  const points = dirs.flatMap((rd) => rd.shape.map(([lon, lat]) => [lat, lon]));
  if (!points.length) return;
  map.flyToBounds(L.latLngBounds(points), { padding: [36, 36], maxZoom: 14, duration: 0.8 });
}

function clearRouteSelection() {
  stopRouteAnimation();
  state.selectedRoute = null;
  $("#route-select").value = "";
  if (defaultPanelHtml) $("#panel").innerHTML = defaultPanelHtml;
  renderMap();
  map.flyTo(DEFAULT_VIEW.center, DEFAULT_VIEW.zoom, { duration: 0.8 });
}

function renderAccess() {
  if (!state.access) return;
  const a = state.access.days[state.day][state.period];
  $("#access-intro").textContent =
    `${dayLabel()}, ${periodLabel().toLowerCase()}: ${fmt.format(a.frequent["800"].stops)} stops have at least four departures per hour. ` +
    `An estimated ${fmt.format(a.frequent["800"].population)} people (${a.frequent["800"].share}% of HRM's 2021 population) live within 800 m of one.`;
  const rows = [
    ["Frequent stop · 400 m", a.frequent["400"]],
    ["Frequent stop · 800 m", a.frequent["800"]],
    ["Any served stop · 400 m", a.anyService["400"]],
    ["Any served stop · 800 m", a.anyService["800"]],
  ];
  $("#access-chart").innerHTML = rows.map(([label, v]) => `
    <div class="bar-row">
      <div class="bar-label">${label}</div>
      <div class="bar-track"><div class="bar-fill" style="width:${v.share}%"></div></div>
      <div class="bar-value">${fmt.format(v.population)} people · ${v.share}%</div>
    </div>`).join("");
}

function renderDemand() {
  const routes = state.data.routes
    .filter((r) => r.type === "bus" && r.boardings2026)
    .sort((a, b) => b.boardings2026 - a.boardings2026)
    .slice(0, 12);
  const max = routes[0].boardings2026;
  $("#demand-chart").innerHTML = routes.map((r) => `
    <div class="bar-row">
      <div class="bar-label">${r.shortName} ${r.longName}</div>
      <div class="bar-track"><div class="bar-fill" style="width:${(r.boardings2026 / max * 100).toFixed(1)}%"></div></div>
      <div class="bar-value">${fmt.format(r.boardings2026)} boardings · ${r.weekdayTrips} weekday trips · ${r.boardingsPerWeekdayTrip}/trip</div>
    </div>`).join("");
}

async function init() {
  const embedded = window.__PREVIEW_DATA__;
  const [data, brt, brtStops, access] = embedded
    ? [embedded.appData, embedded.brt, embedded.brtStops, embedded.access]
    : await Promise.all([
        fetch("data/processed/app-data.json").then((r) => r.json()),
        fetch("data/processed/brt-network.geojson").then((r) => r.json()),
        fetch("data/processed/brt-stops.geojson").then((r) => r.json()),
        fetch("data/processed/access.json").then((r) => r.json()),
      ]);
  state.data = data;
  state.access = access;
  const brtColors = {
    "Red Line": "#ef4444",
    "Purple Line": "#a855f7",
    "Yellow Line": "#facc15",
    "Green Line": "#22c55e",
  };
  const brtColor = (f) => f.properties.RTS_TYPE === "FERRY"
    ? "#38bdf8"
    : brtColors[f.properties.RTS_NAME] || "#f472b6";
  brtCasingLayer = L.geoJSON(brt, {
    style: { color: "#0b0f16", weight: 12, opacity: 0.88, lineCap: "round", lineJoin: "round" },
  });
  brtLayer = L.geoJSON(brt, {
    style: (f) => ({ color: brtColor(f), weight: 7, opacity: 0.96, lineCap: "round", lineJoin: "round" }),
    onEachFeature: (f, layer) => layer.bindTooltip(
      `${f.properties.RTS_NAME || "Proposed rapid transit"} · ${f.properties.RTS_TYPE || ""}`),
  });
  brtStopLayer = L.geoJSON(brtStops, {
    pointToLayer: (f, latlng) => {
      const transfer = f.properties.RTS_NAME === "Transfer";
      return L.circleMarker(latlng, {
        radius: transfer ? 7 : 5.5,
        color: transfer ? "#0b0f16" : brtColor(f),
        weight: 3,
        fillColor: "#ffffff",
        fillOpacity: 1,
      });
    },
    onEachFeature: (f, layer) => layer.bindTooltip(
      `${f.properties.RTS_STP || f.properties.RTS_STP_LABEL || "Proposed stop"} · ` +
      `${f.properties.RTS_NAME || ""} · ${f.properties.RTS_STP_TYPE || "Proposed stop"}`),
  });

  const select = $("#route-select");
  select.innerHTML = `<option value="">Select a route…</option>` + data.routes
    .map((r) => `<option value="${r.id}">${r.shortName} — ${r.longName}</option>`).join("");
  select.addEventListener("change", () => {
    if (select.value) selectRoute(select.value);
    else clearRouteSelection();
  });

  $$("[data-day]").forEach((b) => b.addEventListener("click", () => {
    state.day = b.dataset.day;
    $$("[data-day]").forEach((x) => x.classList.toggle("active", x === b));
    if (state.selectedRoute) selectRoute(state.selectedRoute); else renderMap();
  }));
  $$("[data-period]").forEach((b) => b.addEventListener("click", () => {
    state.period = b.dataset.period;
    $$("[data-period]").forEach((x) => x.classList.toggle("active", x === b));
    renderMap();
  }));
  $("#show-stops").addEventListener("change", renderMap);
  $("#show-brt").addEventListener("change", (e) => {
    $("#brt-legend").hidden = !e.target.checked;
    if (e.target.checked) {
      brtCasingLayer.addTo(map);
      brtLayer.addTo(map);
      brtStopLayer.addTo(map);
      brtCasingLayer.bringToFront();
      brtLayer.bringToFront();
      brtStopLayer.bringToFront();
    } else {
      map.removeLayer(brtStopLayer);
      map.removeLayer(brtLayer);
      map.removeLayer(brtCasingLayer);
    }
  });
  $("#show-da").addEventListener("change", async (e) => {
    $("#density-legend").hidden = !e.target.checked;
    if (!e.target.checked) { if (daLayer) map.removeLayer(daLayer); return; }
    if (!daLayer) {
      const da = window.__PREVIEW_DATA__?.da ||
        await fetch("data/processed/dissemination-areas.geojson").then((r) => r.json());
      daLayer = L.geoJSON(da, {
        style: (f) => {
          const d = f.properties.density || 0;
          const color = d > 4000 ? "#f472b6" : d > 2000 ? "#fb923c" : d > 1000 ? "#fbbf24" : d > 300 ? "#2dd4bf" : "#334155";
          return { color, weight: 0.5, fillColor: color, fillOpacity: 0.28 };
        },
        onEachFeature: (f, layer) => layer.bindTooltip(
          `DA ${f.properties.DAUID} · ${fmt.format(f.properties.pop2021)} people (2021)` +
          (f.properties.density ? ` · ${fmt.format(Math.round(f.properties.density))}/km²` : "")),
      });
    }
    daLayer.addTo(map);
    daLayer.bringToBack();
  });

  map.on("zoomend", () => { if (state.data) renderMap(); });
  defaultPanelHtml = $("#panel").innerHTML;
  renderFindings();
  renderMap();
  renderDemand();
}

init().catch((err) => {
  $("#panel").innerHTML = `<h2>Data did not load</h2><p>${err.message}</p><p>Run a local server from the project folder: <code>python3 -m http.server 8000</code></p>`;
});
