/* Tab 6: proposed dams watch. Two engines: Earth Engine (data/watch/) and Planetary Computer (data/watch_pc/):
   alerts.json and state.json (runs) of each; dams from data/watch/dams.json. */
(function () {
  "use strict";
  const ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/";
  const V = "202612281000";
  const ENG = { gee: "Earth Engine", pc: "Planetary Computer" };
  const ENG_COL = { gee: "#e5484d", pc: "#3b82f6" };
  const G = { map: null, tiles: null, layer: null, dam: "" };
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const f1 = (x) => (x == null || isNaN(x) ? "–" : (+x).toFixed(1));
  const daysAgo = (d) => (Date.now() - new Date(d + "T00:00:00Z").getTime()) / 864e5;
  const TYPES = { 1: "bare ground or built", 2: "trees cleared", 3: "new water", 4: "radar change" };

  function setTiles() {
    if (!G.map || G.kit) return;
    if (G.tiles) G.map.removeLayer(G.tiles);
    const dark = document.documentElement.getAttribute("data-theme") === "dark";
    G.tiles = L.layerGroup([
      L.tileLayer(ESRI + "World_Imagery/MapServer/tile/{z}/{y}/{x}", { attribution: "Imagery &copy; Esri, Maxar, Earthstar Geographics", maxZoom: 18 }),
      L.tileLayer(ESRI + `Canvas/World_${dark ? "Dark" : "Light"}_Gray_Reference/MapServer/tile/{z}/{y}/{x}`, { maxZoom: 16, opacity: 0.8 })]).addTo(G.map);
    G.tiles.eachLayer((l) => l.bringToBack());
  }

  function status(D, d) {
    const al = D.alerts.filter((a) => a.dam_id === d.id);
    const recent = al.some((a) => daysAgo(a.confirmed) <= 30);
    const wait = D.first.filter((c) => c.dam === d.id && c.status === "first").length;
    return { al, recent, wait, last: al.map((a) => a.confirmed).sort().pop() || "" };
  }

  function drawMap(D) {
    if (!G.map) {
      G.map = L.map("wMap", { zoomControl: false, zoomSnap: 0.25 });
      window._map = G.map;
      L.control.zoom({ position: "bottomleft" }).addTo(G.map);
      L.control.scale({ imperial: false, position: "bottomleft" }).addTo(G.map);
      G.map.fitBounds(L.latLngBounds(D.dams.map((d) => [d.lat, d.lon])).pad(0.08), { paddingTopLeft: [60, 200], paddingBottomRight: [20, 80] });
      // backgrounds, map tools and coordinates from the shared map kit (assets/mapkit.js)
      G.kit = window.NRMMap ? NRMMap.attach(G.map, { kmlExtra: () => D.alerts.filter((a) => !G.dam || a.dam_id === G.dam).map((a) => ({ name: `${a.dam}: ${a.type}`, lat: a.lat, lon: a.lon, desc: `${f1(a.area_ha)} ha, confirmed ${a.confirmed}, ${ENG[a.engine]}` })).concat(D.dams.map((d) => ({ name: d.name + " (proposed dam point)", lat: d.lat, lon: d.lon, desc: d.basin }))), kmlName: "Alerts and proposed dam points", kmlFile: "proposed-dams-watch", fullEl: document.querySelector(".fm-shell") }) : null;
      window._kit = G.kit;
      setTiles();
    }
    if (G.layer) G.map.removeLayer(G.layer);
    const grp = L.layerGroup();
    D.dams.forEach((d) => {
      const s = status(D, d);
      const col = s.recent ? "#e5484d" : s.wait ? "#f59e42" : "#6b7f9c";
      L.circle([d.lat, d.lon], { radius: d.radius_m, color: col, weight: d.id === G.dam ? 4 : 2, fillColor: col, fillOpacity: 0.12 })
        .bindTooltip(`<b>${esc(d.name)}</b> (${esc(d.basin)})<br>${s.al.length} alert(s)${s.last ? ", last " + s.last : ""}${s.wait ? " · " + s.wait + " waiting" : ""}`)
        .on("click", (e) => { if (G.kit && G.kit.tool()) G.kit.click(e); else pick(D, d.id); }).addTo(grp);
    });
    D.alerts.filter((a) => !G.dam || a.dam_id === G.dam).forEach((a) => {
      L.circleMarker([a.lat, a.lon], { radius: 5, color: "#fff", weight: 1.5, fillColor: ENG_COL[a.engine] || "#e5484d", fillOpacity: 1 })
        .bindTooltip(`${esc(a.dam)} · ${esc(a.type)} · ${f1(a.area_ha)} ha · ${a.confirmed} · ${ENG[a.engine]}${a.both ? " · seen by both" : ""}`)
        .on("click", (e) => { if (G.kit && G.kit.tool()) { G.kit.click(e); return; } location.hash = a.id; if (window.NRM_OPEN) NRM_OPEN("alerts"); const el = $(a.id); if (el) setTimeout(() => el.scrollIntoView({ behavior: "smooth", block: "start" }), 60); }).addTo(grp);
    });
    G.layer = grp.addTo(G.map);
  }

  function damTable(D) {
    $("wDams").querySelector("tbody").innerHTML = D.dams.map((d) => {
      const s = status(D, d);
      return `<tr data-id="${esc(d.id)}" class="${d.id === G.dam ? "on" : ""}"><td>${esc(d.name)}</td><td>${esc(d.basin)}</td>` +
        `<td class="r">${s.al.length || ""}</td><td>${s.last}</td><td class="r">${s.wait || ""}</td></tr>`;
    }).join("");
    $("wDams").querySelectorAll("tbody tr").forEach((tr) => (tr.onclick = () => pick(D, tr.dataset.id === G.dam ? "" : tr.dataset.id)));
  }

  function damPanel(D) {
    const box = $("wDam");
    const d = D.dams.find((x) => x.id === G.dam);
    if (!d) { box.innerHTML = '<h2>Select a dam</h2><p class="note">Click a dam in the table or a circle on the map to see its alerts and sightings.</p>'; return; }
    const s = status(D, d);
    const fs = D.first.filter((c) => c.dam === d.id);
    box.hidden = false;
    box.innerHTML = `<div class="w-head"><h2>${esc(d.name)}</h2><button class="btn" type="button" id="wClose">Show all dams</button></div>
      <div class="note">${esc(d.basin)}${d.purpose ? " · " + esc(d.purpose) : ""}${d.volume_mm3 ? " · " + f1(d.volume_mm3 / 1000) + " bcm planned" : ""}${d.hp_mw ? " · " + d.hp_mw + " MW" : ""} · point ${d.lat.toFixed(4)}, ${d.lon.toFixed(4)}</div>
      <div class="w-tl">${s.al.map((a) => `<span>${a.confirmed}: ${esc(a.type)}, ${f1(a.area_ha)} ha (${ENG[a.engine]})</span>`).join("") || '<span>No alerts yet</span>'}</div>
      <div class="note">${fs.length ? fs.length + " sighting(s) not confirmed: " + fs.map((c) => `${c.first_seen} ${TYPES[c.cls]} ${f1(c.area_ha)} ha (${c.status === "first" ? "waiting" : "not seen again"})`).join("; ") : ""}</div>`;
    $("wClose").onclick = () => pick(D, "");
  }

  function list(D) {
    const fd = $("fDam").value, ft = $("fType").value, ff = $("fFrom").value, fe = $("fEng").value;
    const L2 = D.alerts.filter((a) => (!fd || a.dam_id === fd) && (!ft || a.type === ft) && (!ff || a.confirmed >= ff) &&
      (!fe || (fe === "both" ? a.both : a.engine === fe)));
    $("wListTitle").textContent = `Alerts (${L2.length})`;
    if (!D.alerts.length) {
      $("wList").innerHTML = `<div class="w-empty">${D.runs.gee.length + D.runs.pc.length ? "No confirmed change yet." : "No run yet."}</div>`;
      return;
    }
    $("wList").innerHTML = L2.map((a) => `<article class="w-card" id="${esc(a.id)}">
      <div>${a.img ? `<a href="${esc(a.img)}?v=${V}" target="_blank" rel="noopener"><img loading="lazy" src="${esc(a.img)}?v=${V}" alt="Before and after Sentinel-2 images of ${esc(a.type)} near ${esc(a.dam)}"></a>` : '<div class="w-noimg">No picture</div>'}</div>
      <div><h3>${esc(a.dam)}<span class="w-tag">${esc(a.type)}</span>${a.grown ? '<span class="w-tag">grew 2×</span>' : ""}${a.initial ? '<span class="w-tag">first run</span>' : ""}${a.test ? '<span class="w-tag">test run</span>' : ""}<span class="w-tag w-eng-${esc(a.engine)}">${ENG[a.engine]}</span>${a.both ? '<span class="w-tag w-both">seen by both</span>' : ""}</h3>
        <dl><dt>Area</dt><dd>${f1(a.area_ha)} ha</dd><dt>From dam point</dt><dd>${f1(a.dist_km)} km</dd>
        <dt>First seen</dt><dd>${a.first_seen}</dd><dt>Confirmed</dt><dd>${a.confirmed}</dd>
        <dt>Seen by</dt><dd>${(a.seen || []).map((s) => s[0] + " " + s[1]).join(", ")}</dd>
        <dt>Baseline</dt><dd>${a.baseline ? a.baseline[0] + " to " + a.baseline[1] : ""}</dd>
        <dt>Telegram</dt><dd>${a.sent ? "sent" : "not sent"}</dd></dl>
        <div style="margin-top:8px;font-size:13px"><a target="_blank" rel="noopener" href="https://www.google.com/maps/search/?api=1&query=${a.lat},${a.lon}">Google Maps</a> ·
        <a target="_blank" rel="noopener" href="https://livingatlas.arcgis.com/wayback/#mapCenter=${a.lon}%2C${a.lat}%2C16">Esri Wayback</a></div></div>
    </article>`).join("") || `<div class="w-empty">No alert matches the filters.</div>`;
  }

  function pick(D, id) {
    G.dam = id; $("fDam").value = id;
    drawMap(D); damTable(D); damPanel(D); list(D);
    if (id) { if (window.NRM_OPEN) NRM_OPEN("dams"); const d = D.dams.find((x) => x.id === id); window.NRM_FLY ? NRM_FLY(d.lat, d.lon, 12) : G.map.setView([d.lat, d.lon], 12); }
  }

  function kpis(D) {
    const last = (e) => { const r = D.runs[e][D.runs[e].length - 1];
      return r ? `${ENG[e]}: ${r.date}${r.test ? " (test)" : ""}, ${r.s2} optical, ${r.s1} radar` : `${ENG[e]}: no run yet`; };
    const recent = D.alerts.filter((a) => daysAgo(a.confirmed) <= 30).length;
    const wait = D.first.filter((c) => c.status === "first").length;
    $("wKpis").innerHTML = [
      ["Dams watched", D.dams.length, "5 km circle each"],
      ["Last runs", "2 engines", last("gee") + "<br>" + last("pc")],
      ["Alerts, last 30 days", recent, `${D.alerts.length} in all`],
      ["Waiting for a 2nd image", wait, "first sightings"],
    ].map((k) => `<div class="kpi"><div class="k">${k[0]}</div><div class="v">${k[1]}</div><div class="n">${k[2]}</div></div>`).join("");
    $("wUpd").textContent = D.updated ? "Updated " + D.updated.replace("T", " ") : "";
  }

  window.setTiles = setTiles;
  window.renderAll = () => setTiles();
  const get = (u) => fetch(u + "?v=" + Date.now()).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  Promise.all([get("data/watch/dams.json"), get("data/watch/alerts.json"), get("data/watch/state.json"),
               get("data/watch_pc/alerts.json"), get("data/watch_pc/state.json")]).then(([dm, al, st, al2, st2]) => {
    const tag = (L, e) => (L || []).map((a) => Object.assign({}, a, { engine: a.engine || e, id: a.id }));
    const alerts = tag(al && al.alerts, "gee").concat(tag(al2 && al2.alerts, "pc"));
    const kmBetween = (a, b) => Math.hypot((a.lon - b.lon) * 111.32 * Math.cos(a.lat * Math.PI / 180), (a.lat - b.lat) * 110.57);
    alerts.forEach((a) => {                   // the other engine saw the same place within 30 days
      a.both = alerts.some((b) => b.engine !== a.engine && b.dam_id === a.dam_id && kmBetween(a, b) <= 0.5 &&
        Math.abs(new Date(a.confirmed) - new Date(b.confirmed)) <= 30 * 864e5);
    });
    alerts.sort((a, b) => (a.confirmed < b.confirmed ? 1 : -1));
    const D = { dams: dm ? dm.dams : [], alerts,
                first: tag(al && al.first_sightings, "gee").concat(tag(al2 && al2.first_sightings, "pc")),
                runs: { gee: (st && st.runs) || [], pc: (st2 && st2.runs) || [] },
                updated: [al && al.updated, al2 && al2.updated].filter(Boolean).sort().pop() };
    $("fDam").innerHTML = '<option value="">All</option>' + D.dams.map((d) => `<option value="${esc(d.id)}">${esc(d.name)}</option>`).join("");
    ["fDam", "fType", "fFrom", "fEng"].forEach((k) => ($(k).onchange = () => (k === "fDam" ? pick(D, $("fDam").value) : list(D))));
    kpis(D); drawMap(D); damTable(D); list(D);
    damPanel(D);
    if (location.hash) { const el = document.getElementById(location.hash.slice(1)); if (el) { if (window.NRM_OPEN) NRM_OPEN("alerts"); setTimeout(() => el.scrollIntoView(), 300); } }
  });
})();
