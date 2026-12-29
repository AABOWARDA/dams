/* Nile Rivers Monitor map kit: background picker, map tools and a coordinates readout for any Leaflet map.
   Usage:  const kit = NRMMap.attach(map, { kmlExtra: () => [{name, lat, lon, desc}], toolsClass: "" });
   kit.tool()  -> the active tool or null (pages skip their own click handlers while a tool is on)
   kit.kind()  -> "img" | "topo" | "map" for the background in use; map fires "nrmbase" with {kind} when it changes. */
(function () {
  "use strict";
  const L_ = window.L;
  const ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/";
  const esc = (v) => String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const dark = () => document.documentElement.getAttribute("data-theme") === "dark";
  const gray = (k) => `${ESRI}Canvas/World_${dark() ? "Dark" : "Light"}_Gray_${k}/MapServer/tile/{z}/{y}/{x}`;
  const yday = new Date(Date.now() - 86400000 * 1.5).toISOString().slice(0, 10);
  const BASES = {
    esri: { name: "Esri World Imagery", note: "Sharp satellite photos, default", kind: "img", url: ESRI + "World_Imagery/MapServer/tile/{z}/{y}/{x}", max: 18, attr: "Imagery © Esri, Maxar, Earthstar Geographics" },
    clarity: { name: "Esri Clarity", note: "Same photos, crisper processing", kind: "img", url: "https://clarity.maptiles.arcgis.com/arcgis/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", max: 18, attr: "Imagery © Esri, Maxar, Earthstar Geographics (Clarity)" },
    s2c: { name: "Sentinel-2 cloudless", note: "Green, cloud-free 10 m mosaic (2024)", kind: "img", url: "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2024_3857/default/g/{z}/{y}/{x}.jpg", max: 14, attr: '<a href="https://s2maps.eu" target="_blank" rel="noopener">Sentinel-2 cloudless</a> by EOX IT Services GmbH (contains modified Copernicus Sentinel data 2024)' },
    nasa: { name: "NASA daily", note: "MODIS true colour, " + yday + ": smoke, floods", kind: "img", url: "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/MODIS_Terra_CorrectedReflectance_TrueColor/default/" + yday + "/GoogleMapsCompatible_Level9/{z}/{y}/{x}.jpg", max: 9, attr: "NASA EOSDIS GIBS / Worldview" },
    topo: { name: "Terrain", note: "Relief and contours", kind: "topo", url: "https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png", max: 17, attr: "© OpenStreetMap contributors, SRTM · style © OpenTopoMap (CC-BY-SA)" },
    map: { name: "Plain map", note: "Grey, light or dark with the theme", kind: "map", url: null, max: 16, attr: "Basemap © Esri, HERE, Garmin, © OpenStreetMap contributors" }
  };
  const KEY = "nrm-base";
  const thumb = (id) => (BASES[id].url || gray("Base")).replace("{s}", "a").replace("{z}", "6").replace("{x}", "38").replace("{y}", "30");
  const TIPS = { dist: ["Measure distance", "Click points along the way; double-click or Esc to finish"], area: ["Measure area", "Click the corners; double-click or Esc to finish"],
    coord: ["Get coordinates", "Click anywhere on the map"], pin: ["Mark a point", "Click to drop a numbered point"] };
  const ICON = {
    dist: "M3 17 17 3l4 4L7 21zM7 13l2 2M10 10l2 2M13 7l2 2", area: "M4 6l7-3 9 5-2 11-12 2z",
    coord: "M12 2v4M12 18v4M2 12h4M18 12h4M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z", pin: "M12 21s-7-6.2-7-12a7 7 0 0 1 14 0c0 5.8-7 12-7 12zM12 11.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z",
    kml: "M12 3v12M7 10l5 5 5-5M5 21h14", print: "M6 9V3h12v6M6 18H4v-7h16v7h-2M7 14h10v7H7z", full: "M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5", clear: "M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"
  };
  const ACT = { kml: "Export your measurements, points and this tab's places to KML", print: "Print or save the map as PDF", full: "Full screen", clear: "Clear measurements and points" };
  const R = 6371.0088, rad = (d) => (d * Math.PI) / 180;
  const km = (p) => { let t = 0; for (let i = 1; i < p.length; i++) t += p[i - 1].distanceTo(p[i]) / 1000; return t; };
  const km2 = (p) => { if (p.length < 3) return 0; let a = 0; for (let i = 0; i < p.length; i++) { const u = p[i], v = p[(i + 1) % p.length]; a += rad(v.lng - u.lng) * (2 + Math.sin(rad(u.lat)) + Math.sin(rad(v.lat))); } return Math.abs((a * R * R) / 2); };
  const fkm = (v) => (v < 1 ? Math.round(v * 1000) + " m" : v.toLocaleString("en-US", { maximumFractionDigits: v < 100 ? 2 : 1 }) + " km");
  const fa = (v) => (v < 1 ? Math.round(v * 100).toLocaleString("en-US") + " ha" : v.toLocaleString("en-US", { maximumFractionDigits: v < 100 ? 2 : 0 }) + " km²" + (v < 1000 ? ` (${Math.round(v * 100).toLocaleString("en-US")} ha)` : ""));
  const dms = (v, p, n) => { const a = Math.abs(v), d = Math.floor(a), m = Math.floor((a - d) * 60), s = ((a - d) * 60 - m) * 60; return `${d}° ${m}′ ${s.toFixed(1)}″ ${v >= 0 ? p : n}`; };
  const PINK = { color: "#ff4fa3", weight: 3, dashArray: "8 6" };
  const svg = (d) => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${d}"/></svg>`;

  function attach(map, opt) {
    opt = opt || {};
    let id = "esri", base = null, labels = null, TOOL = null, cur = null, pts = [], pinN = 0;
    try { const b = localStorage.getItem(KEY); if (b && BASES[b]) id = b; } catch (e) {}
    if (!map.getPane("nrmlab")) { map.createPane("nrmlab"); map.getPane("nrmlab").style.zIndex = 450; map.getPane("nrmlab").style.pointerEvents = "none"; }
    const DRAW = L_.featureGroup().addTo(map);
    const box = map.getContainer();
    box.classList.add("nrm-map");

    // background button + menu (bottom right)
    const Bg = L_.Control.extend({ options: { position: "bottomright" }, onAdd() {
      const d = L_.DomUtil.create("div", "nrm-bg");
      d.innerHTML = `<div class="nrm-bgmenu" role="dialog" aria-label="Choose the background" hidden><div class="nrm-bghead"><b>Background</b><span>place names stay on top</span></div><div class="nrm-bggrid"></div></div>
        <button type="button" class="nrm-bgbtn" aria-expanded="false"><span class="sw"></span><span class="t">Background</span></button>`;
      L_.DomEvent.disableClickPropagation(d); L_.DomEvent.disableScrollPropagation(d);
      return d; } });
    const bg = new Bg().addTo(map).getContainer();
    const menu = bg.querySelector(".nrm-bgmenu"), btn = bg.querySelector(".nrm-bgbtn");
    const show = (on) => { menu.hidden = !on; btn.setAttribute("aria-expanded", on); };
    btn.onclick = () => show(menu.hidden);
    document.addEventListener("click", (e) => { if (!menu.hidden && !bg.contains(e.target)) show(false); });
    const grid = bg.querySelector(".nrm-bggrid");
    Object.entries(BASES).forEach(([k, b]) => {
      const x = document.createElement("button"); x.type = "button"; x.dataset.bg = k;
      x.innerHTML = `<span class="th" style="background-image:url('${thumb(k)}')"></span><b>${esc(b.name)}</b><small>${esc(b.note)}</small>`;
      x.onclick = () => { setBase(k); show(false); }; grid.append(x);
    });

    // tools (top left, under the zoom buttons)
    const Tools = L_.Control.extend({ options: { position: "topleft" }, onAdd() {
      const d = L_.DomUtil.create("div", "nrm-tools " + (opt.toolsClass || ""));
      d.setAttribute("role", "toolbar"); d.setAttribute("aria-label", "Map tools");
      d.innerHTML = ["dist", "area", "coord", "pin"].map((t) => `<button type="button" data-tool="${t}" aria-pressed="false" title="${TIPS[t][0]}" aria-label="${TIPS[t][0]}">${svg(ICON[t])}</button>`).join("") +
        ["kml", "print", "full", "clear"].map((a) => `<button type="button" data-act="${a}" title="${ACT[a]}" aria-label="${ACT[a]}">${svg(ICON[a])}</button>`).join("") +
        `<div class="nrm-tip" hidden></div>`;
      L_.DomEvent.disableClickPropagation(d); L_.DomEvent.disableScrollPropagation(d);
      return d; } });
    const tools = new Tools().addTo(map).getContainer();
    const tip = tools.querySelector(".nrm-tip");

    // coordinates readout (bottom left)
    const Co = L_.Control.extend({ options: { position: "bottomleft" }, onAdd() { return L_.DomUtil.create("div", "nrm-coords"); } });
    const co = new Co().addTo(map).getContainer();
    const showLL = (ll) => { co.textContent = `${ll.lat.toFixed(5)}° N, ${ll.lng.toFixed(5)}° E`; };
    map.whenReady(() => showLL(map.getCenter()));
    map.on("mousemove", (e) => showLL(e.latlng));

    function setBase(k) {
      id = k; const b = BASES[k];
      const labOn = !labels || map.hasLayer(labels);
      if (base) base.remove(); if (labels) labels.remove();
      base = L_.tileLayer(b.url || gray("Base"), { maxZoom: 19, maxNativeZoom: b.max, attribution: b.attr, subdomains: "abc" }).addTo(map);
      base.bringToBack();
      labels = L_.tileLayer(b.kind === "map" ? gray("Reference") : ESRI + "Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}", { pane: "nrmlab", maxZoom: 19, maxNativeZoom: b.kind === "map" ? 16 : 18 });
      if (labOn) labels.addTo(map);
      btn.querySelector(".sw").style.backgroundImage = `url("${thumb(k)}")`;
      grid.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", x.dataset.bg === k));
      box.dataset.base = b.kind;
      try { localStorage.setItem(KEY, k); } catch (e) {}
      map.fire("nrmbase", { kind: b.kind, id: k });
    }
    window.addEventListener("themechange", () => { if (BASES[id].kind === "map") setBase(id); });
    window.addEventListener("storage", (e) => { if (e.key === KEY && e.newValue && BASES[e.newValue] && e.newValue !== id) setBase(e.newValue); });

    function finish() { if (cur && pts.length < (cur instanceof L_.Polygon ? 3 : 2)) DRAW.removeLayer(cur); cur = null; pts = []; }
    function setTool(t) {
      finish(); TOOL = TOOL === t ? null : t;
      tools.querySelectorAll("[data-tool]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.tool === TOOL));
      if (TOOL) { const b = tools.querySelector(`[data-tool="${TOOL}"]`); tip.innerHTML = `${TIPS[TOOL][0]}<small>${TIPS[TOOL][1]}</small>`; tip.style.top = b.offsetTop + "px"; tip.hidden = false; map.doubleClickZoom.disable(); box.style.cursor = "crosshair"; map.closePopup(); }
      else { tip.hidden = true; map.doubleClickZoom.enable(); box.style.cursor = ""; }
    }
    function label(l, t) { l.unbindTooltip().bindTooltip(t, { permanent: true, direction: "right", className: "nrm-mlabel", offset: [8, 0] }).openTooltip(); }
    function click(e) {
      if (!TOOL) return; const p = e.latlng;
      if (TOOL === "coord") { const t = `${p.lat.toFixed(6)}, ${p.lng.toFixed(6)}`;
        L_.popup().setLatLng(p).setContent(`<b class="num">${t}</b><br><span class="num">${dms(p.lat, "N", "S")}, ${dms(p.lng, "E", "W")}</span><br><button type="button" class="nrm-copy" data-copy="${t}">Copy</button>`).openOn(map); return; }
      if (TOOL === "pin") { pinN++; const m = L_.circleMarker(p, { radius: 7, color: "#fff", weight: 2.5, fillColor: "#ff4fa3", fillOpacity: 1 }).addTo(DRAW);
        m.feature = { properties: { name: "Point " + pinN } }; m.bindTooltip("Point " + pinN, { permanent: true, direction: "top", className: "nrm-pinlbl", offset: [0, -8] });
        m.bindPopup(`<b>Point ${pinN}</b><br><span class="num">${p.lat.toFixed(6)}, ${p.lng.toFixed(6)}</span>`); return; }
      pts.push(p);
      if (!cur) { cur = (TOOL === "area" ? L_.polygon(pts, { ...PINK, fillColor: "#ff4fa3", fillOpacity: 0.18 }) : L_.polyline(pts, PINK)).addTo(DRAW); cur.feature = { properties: {} }; }
      else cur.setLatLngs(pts);
      const txt = TOOL === "area" ? fa(km2(pts)) : fkm(km(pts)); cur.feature.properties.name = (TOOL === "area" ? "Area " : "Distance ") + txt;
      if (pts.length >= (TOOL === "area" ? 3 : 2)) label(cur, txt);
      L_.circleMarker(p, { radius: 4, color: "#ff4fa3", weight: 2, fillColor: "#fff", fillOpacity: 1, interactive: false }).addTo(DRAW);
    }
    function kml() {
      const x = esc, c = (ll) => `${ll.lng.toFixed(6)},${ll.lat.toFixed(6)},0`;
      const own = []; DRAW.eachLayer((l) => { const n = (l.feature && l.feature.properties.name) || ""; if (!n) return;
        if (l instanceof L_.Polygon) own.push(`<Placemark><name>${x(n)}</name><Polygon><outerBoundaryIs><LinearRing><coordinates>${[...l.getLatLngs()[0], l.getLatLngs()[0][0]].map(c).join(" ")}</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>`);
        else if (l instanceof L_.Polyline) own.push(`<Placemark><name>${x(n)}</name><LineString><coordinates>${l.getLatLngs().map(c).join(" ")}</coordinates></LineString></Placemark>`);
        else if (l.getLatLng) own.push(`<Placemark><name>${x(n)}</name><Point><coordinates>${c(l.getLatLng())}</coordinates></Point></Placemark>`); });
      const extra = opt.kmlExtra ? opt.kmlExtra() : [];
      const places = extra.filter((p) => p.lat != null && p.lon != null).map((p) => `<Placemark><name>${x(p.name)}</name>${p.desc ? `<description>${x(p.desc)}</description>` : ""}<Point><coordinates>${p.lon},${p.lat},0</coordinates></Point></Placemark>`).join("");
      const doc = `<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>Nile Rivers Monitor export</name><Folder><name>My measurements and points</name>${own.join("")}</Folder>${extra.length ? `<Folder><name>${x(opt.kmlName || "Places on this tab")} (${extra.length})</name>${places}</Folder>` : ""}</Document></kml>`;
      const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([doc], { type: "application/vnd.google-earth.kml+xml" })); a.download = (opt.kmlFile || "nile-rivers-monitor") + ".kml";
      document.body.append(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 500);
    }
    tools.querySelectorAll("[data-tool]").forEach((b) => (b.onclick = () => setTool(b.dataset.tool)));
    tools.querySelectorAll("[data-act]").forEach((b) => (b.onclick = () => { const a = b.dataset.act;
      if (a === "kml") kml(); else if (a === "print") window.print();
      else if (a === "full") { if (document.fullscreenElement) document.exitFullscreen(); else (opt.fullEl || box).requestFullscreen && (opt.fullEl || box).requestFullscreen(); }
      else if (a === "clear") { finish(); DRAW.clearLayers(); pinN = 0; } }));
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && TOOL) { const busy = !!cur; finish(); if (!busy) setTool(TOOL); } });
    map.on("click", click);
    map.on("dblclick", () => { if (TOOL === "dist" || TOOL === "area") finish(); });
    map.on("fullscreenchange", () => map.invalidateSize());
    document.addEventListener("fullscreenchange", () => setTimeout(() => map.invalidateSize(), 50));

    setBase(id);
    return { tool: () => TOOL, kind: () => BASES[id].kind, click, labels: (on) => { if (!labels) return; if (on) labels.addTo(map); else labels.remove(); } };
  }
  document.addEventListener("click", (e) => { const c = e.target.closest && e.target.closest("[data-copy]"); if (c && navigator.clipboard) navigator.clipboard.writeText(c.dataset.copy).then(() => { c.textContent = "Copied"; }).catch(() => {}); });
  window.NRMMap = { attach, BASES };
})();
