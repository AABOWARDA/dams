/* Nile to Lake Nasser (beta): monthly water balance from GERD down to the inflow of Lake Nasser.
   Data: data/basin/nile_cascade.json (analysis/nile_cascade.py), data/basin/abay_rivers.json (river widths in Ethiopia). */
(function () {
  "use strict";
  const PCONF = { displaylogo: false, responsive: true, modeBarButtonsToRemove: ["select2d", "lasso2d", "autoScale2d"] };
  const MN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const DAYS = [31, 28.25, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
  const V = "202701012000";
  const G = { map: null, layer: null, kit: null, D: null, rivers: null, F: null, M: null, play: null, SB: null, NR: null, sel: { kind: "nasser" }, view: null };
  // map layers people can switch off
  const VIS = { rain: true, sub: true, eth: true, reach: true, pts: true, dams: true, ethpts: true, nasser: true };
  const LBL = { tana: "top", karadobi: "right", beko: "top", mandaya: "bottom", fincha: "right", arjo: "right" };
  const $ = (id) => document.getElementById(id);
  const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  const f1 = (x) => (x == null || isNaN(x) ? "–" : x.toFixed(1));
  const f2 = (x) => (x == null || isNaN(x) ? "–" : x.toFixed(2));
  const sg = (x) => (x == null || isNaN(x) ? "–" : (x > 0 ? "+" : x < 0 ? "−" : "") + Math.abs(x).toFixed(1));
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const lab = (m) => MN[+m.slice(5) - 1] + " " + m.slice(0, 4);
  const sum = (a) => a.reduce((t, v) => t + (v || 0), 0);
  const cms = (bcm, m) => (bcm * 1e9) / (DAYS[+m.slice(5) - 1] * 86400);
  const BASIS = { meas: ["Measured", "nl-b-meas"], model: ["Model", "nl-b-model"], est: ["Estimate", "nl-b-est"] };
  const badge = (k) => `<span class="nl-basis ${BASIS[k][1]}">${BASIS[k][0]}</span>`;
  const WN = "#7fb0dc", ATB = "#c99a4e";

  function layout(extra) {
    return Object.assign({
      margin: { l: 52, r: 12, t: 8, b: 36 }, paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
      font: { family: "Inter,system-ui,sans-serif", size: 12, color: css("--text-secondary") },
      xaxis: { gridcolor: css("--grid"), linecolor: css("--axis"), zeroline: false },
      yaxis: { gridcolor: css("--grid"), linecolor: css("--axis"), zeroline: false },
      hoverlabel: { bgcolor: css("--surface-1"), bordercolor: css("--border"), font: { color: css("--text-primary") } },
      showlegend: false, hovermode: "x unified"
    }, extra || {});
  }

  // ---------- derived numbers ----------
  const REACH = {
    bn: ["Blue Nile in Sudan", (r) => (r.border + r.khartoum_bn) / 2],
    wn: ["White Nile, Jebel Aulia to Khartoum", (r) => r.white_nile],
    atb: ["Atbara (with Tekeze and Setit)", (r) => r.atbara_mouth],
    main1: ["Main Nile, Khartoum to the Atbara", (r) => r.tamaniat],
    main2: ["Main Nile, Atbara to Dongola (Merowe)", (r) => r.merowe_in],
    main3: ["Main Nile, Dongola to Lake Nasser", (r) => r.dongola]
  };
  const PTS = [
    ["gerd", "GERD release", (r) => r.border, "model", "Rain model inflow minus satellite storage change (before Aug 2020: natural flow)"],
    ["dr", "Dinder & Rahad (added)", (r) => r.dinder_rahad, "est", "7% of the Blue Nile, same month"],
    ["khartoum_bn", "Blue Nile at Khartoum", (r) => r.khartoum_bn, "est", "After Roseires, Sennar and Blue Nile withdrawals"],
    ["mogren", "White Nile at Khartoum", (r) => r.white_nile, "est", "Long-term monthly mean, GRDC Mogren"],
    ["tamaniat", "Main Nile below Khartoum", (r) => r.tamaniat, "est", "Blue + White Nile"],
    ["atbara_mouth", "Atbara at its mouth", (r) => r.atbara_mouth, "est", "Long-term regime × wetness, minus Tekeze, Upper Atbara & Setit, Khashm el Girba"],
    ["merowe", "Into Merowe", (r) => r.merowe_in, "est", "Main Nile + Atbara"],
    ["dongola", "Inflow to Lake Nasser (at Dongola)", (r) => r.dongola, "est", "After Merowe, its evaporation, withdrawals and channel losses"]
  ];

  function prep(D) {
    D.n = D.months.length; D.R = D.rows;
    D.mean = {};
    const keys = ["border", "khartoum_bn", "white_nile", "atbara_mouth", "tamaniat", "merowe_in", "dongola", "dinder_rahad", "natural_total"];
    keys.forEach((k) => {
      const s = Array(12).fill(0), c = Array(12).fill(0);
      D.R.forEach((r) => { const mo = +r.month.slice(5) - 1; s[mo] += r[k]; c[mo]++; });
      D.mean[k] = s.map((v, i) => v / (c[i] || 1));
    });
    D.normIn = D.normal.map((x) => x.dongola);
    D.reachQ = {};
    Object.keys(REACH).forEach((k) => { D.reachQ[k] = sum(D.R.map((r) => REACH[k][1](r))) / D.n * 12 * 1e9 / (365.25 * 86400); });
    D.ptMean = (fn, mo) => { const v = D.R.filter((r) => +r.month.slice(5) - 1 === mo).map(fn); return sum(v) / (v.length || 1); };
    return D;
  }
  function anomColor(p) {
    const st = [[50, "#b35806"], [75, "#f1a340"], [90, "#fee0b6"], [110, "#d8daeb"], [125, "#998ec3"], [1e9, "#542788"]];
    for (const [t, c] of st) if (p < t) return c;
    return "#542788";
  }
  function prepRain(F, M) {
    if (!F) return;
    F.idx = {}; F.months.forEach((m, i) => (F.idx[m] = i));
    const NI = [];
    for (let mo = 1; mo <= 12; mo++) NI.push(F.months.map((m, i) => (m.slice(0, 4) >= "1991" && m.slice(0, 4) <= "2020" && +m.slice(5) === mo ? i : -1)).filter((i) => i >= 0));
    const mean = (a, idx) => idx.reduce((t, i) => t + a[i], 0) / (idx.length || 1);
    F.area = sum(F.zones.map((z) => z.zone_area_km2));
    F.zones.forEach((z) => {
      z.rainNorm = NI.map((idx) => mean(z.rain_mm, idx));
      let best = null; z.outline.forEach((poly) => { const r = poly[0]; if (!best || r.length > best.length) best = r; });
      const c = best.reduce((a, q) => [a[0] + q[0], a[1] + q[1]], [0, 0]);
      z.cen = [c[1] / best.length, c[0] / best.length];
    });
    if (M) M.nodes.forEach((x) => { x.idx = {}; M.months.forEach((m, i) => (x.idx[m] = i)); });
  }
  function prepSub(SB, NR) {
    if (!SB) return;
    SB.features.forEach((f) => {
      const p = f.properties; p.id = p.name.split(" ")[0];
      const info = p.info || [], pick = (k) => (info.find((x) => x.startsWith(k)) || "").split(":").slice(1).join(":").trim();
      p.area = pick("المساحة"); p.rainYear = pick("الأمطار"); p.outflow = pick("التدفق الخارج الطبيعي"); p.aswan = pick("المساهمة عند أسوان");
      p.en = ((info[0] || "").match(/\(([^()]*(?:\([^()]*\)[^()]*)*)\)\s*$/) || [, ""])[1];
    });
    if (!NR) return;
    NR.idx = {}; NR.months.forEach((m, i) => (NR.idx[m] = i));
    NR.z = {};
    NR.zones.forEach((z) => {
      z.norm = [];
      for (let mo = 1; mo <= 12; mo++) {
        const v = NR.months.map((m, i) => (m >= "1991" && m.slice(0, 4) <= "2020" && +m.slice(5) === mo ? z.rain_mm[i] : null)).filter((x) => x != null);
        z.norm.push(v.length ? sum(v) / v.length : null);
      }
      NR.z[z.id] = z;
    });
  }
  // area-weighted rain over the Abay above GERD for a month: [mm, normal mm]
  function abayRain(m) {
    const F = G.F; if (!F || F.idx[m] == null) return null;
    const i = F.idx[m], mo = +m.slice(5) - 1;
    let r = 0, n = 0; F.zones.forEach((z) => { r += z.rain_mm[i] * z.zone_area_km2; n += z.rainNorm[mo] * z.zone_area_km2; });
    return [r / F.area, n / F.area];
  }
  const win = (D, a, b, fn) => sum(D.R.slice(Math.max(0, a), b + 1).map(fn));
  const normWin = (D, a, b) => sum(D.months.slice(Math.max(0, a), b + 1).map((m) => D.normIn[+m.slice(5) - 1]));
  function augStart(D, i) { let k = i; while (k > 0 && D.months[k].slice(5) !== "08") k--; return k; }

  // ---------- the line of numbers at the top ----------
  function stats(D) {
    const i = +$("nlMonth").value, r = D.R[i], m = r.month, mo = +m.slice(5) - 1;
    const pc = (v, n) => Math.round((100 * v) / n);
    const cls = (p) => (p >= 110 ? "nl-up" : p <= 90 ? "nl-down" : "");
    const p1 = pc(r.dongola, D.normIn[mo]);
    const a12 = Math.max(0, i - 11), s12 = win(D, a12, i, (x) => x.dongola), n12 = normWin(D, a12, i), p12 = pc(s12, n12);
    const a0 = augStart(D, i), sw = win(D, a0, i, (x) => x.dongola), nw = normWin(D, a0, i);
    const gerdTxt = r.month >= "2020-08" ? "GERD release" : "Blue Nile at GERD (before storage)";
    const prevY = D.R[i - 12], ns = r.nasser_bcm, nd = prevY && prevY.nasser_bcm != null && ns != null ? ns - prevY.nasser_bcm : null;
    const rn = abayRain(m);
    const box = (cl, k, v, e, ec) => `<div class="nl-s ${cl}"><span>${k}</span><b>${v}${e ? `<em class="${ec || ""}">${e}</em>` : ""}</b></div>`;
    $("nlStats").innerHTML =
      box("main", `Inflow to Lake Nasser · ${lab(m)}`, `${f1(r.dongola)} bcm`, `${p1}% of normal`, cls(p1)) +
      box("", `Last 12 months`, `${f1(s12)} bcm`, `${p12}% of normal`, cls(p12)) +
      box("", `Since 1 Aug ${D.months[a0].slice(0, 4)} (water year)`, `${f1(sw)} bcm`, `normal ${f1(nw)}`) +
      box("", `${gerdTxt} · ${lab(m)}`, `${f1(r.border)} bcm`, r.month >= "2020-08" ? `storage ${sg(r.gerd_dS)}` : "") +
      (rn ? box("", `Rain over the Abay · ${lab(m)}`, `${Math.round(rn[0])} mm`, rn[1] >= 10 ? `${Math.round((100 * rn[0]) / rn[1])}% of normal` : `normal ${Math.round(rn[1])}`, rn[1] >= 10 ? cls(Math.round((100 * rn[0]) / rn[1])) : "") : "") +
      box("", `Lake Nasser stored · ${lab(m)}`, ns != null ? `${f1(ns)} bcm` : "–", nd != null ? `${sg(nd)} in 12 months` : "", nd == null ? "" : nd < 0 ? "nl-down" : "nl-up");
  }

  // ---------- map ----------
  function drawMap(D) {
    if (!G.map) {
      G.map = L.map("nlMap", { zoomControl: false, zoomSnap: 0.25 });
      window._map = G.map;
      L.control.zoom({ position: "bottomleft" }).addTo(G.map);
      L.control.scale({ imperial: false, position: "bottomleft" }).addTo(G.map);
      G.map.fitBounds([[-4.5, 23.5], [23.2, 40.5]], { paddingTopLeft: [60, 125], paddingBottomRight: [30, 60] });
      G.kit = window.NRMMap ? NRMMap.attach(G.map, {
        kmlFile: "nile-to-nasser", kmlName: "Flow points and dams",
        kmlExtra: () => D.nodes.map((x) => ({ name: x.name, lat: x.lat, lon: x.lon, desc: x.kind })), fullEl: document.querySelector(".fm-shell")
      }) : null;
      window._kit = G.kit;
      if (!G.kit) L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}", { attribution: "Tiles &copy; Esri", maxZoom: 16 }).addTo(G.map);
      G.map.on("nrmbase", () => drawMap(G.D));
      G.map.on("zoomend", () => drawMap(G.D));
    }
    if (G.layer) G.map.removeLayer(G.layer);
    const i = +$("nlMonth").value, r = D.R[i], m = r.month;
    const grp = L.layerGroup(), img = G.kit && G.kit.kind() !== "map";
    const dark = document.documentElement.getAttribute("data-theme") === "dark";
    const rc = img ? "#5fd4ff" : dark ? "#4cc3e6" : "#1f6fb2";
    const rivQ = G.rivers ? Math.max(...G.rivers.lines.map((l) => l.q)) : 0;
    const qmax = Math.max(rivQ, ...Object.values(D.reachQ));
    const W = (q) => 1 + 9 * Math.sqrt(Math.max(q, 0) / qmax);
    $("nlMap").classList.toggle("nl-map-plain", !img);
    const shade = VIS.rain, SB = G.SB, NR = G.NR;
    if (SB && (VIS.sub || VIS.rain)) {
      const mo = +m.slice(5) - 1, ni = NR && NR.idx[m] != null ? NR.idx[m] : null;
      SB.features.forEach((f) => {
        const p = f.properties, z = NR && NR.z[p.id];
        const v = z && ni != null ? z.rain_mm[ni] : null, nv = z ? z.norm[mo] : null;
        const low = nv == null || nv < 10, pct = v != null && !low ? (100 * v) / nv : null;
        const fill = pct != null ? anomColor(pct) : p.color || "#9bb";
        const fo = !shade ? 0 : pct != null ? 0.42 : v == null ? 0.18 : 0;
        const lay = L.geoJSON(f, { style: { color: img ? "#ffffff" : css("--text-muted"), weight: img ? 1.1 : 0.9, opacity: VIS.sub ? (img ? 0.8 : 0.9) : 0, dashArray: "4 4", fillColor: fill, fillOpacity: fo } })
          .on("click", () => select({ kind: "sub", key: p.id, name: p.name.replace(/^\S+\s/, "") + (p.en ? " (" + p.en + ")" : "") })).addTo(grp);
        if (shade) {
          const bb = lay.getBounds(), pa = G.map.latLngToContainerPoint(bb.getNorthWest()), pb = G.map.latLngToContainerPoint(bb.getSouthEast());
          if (Math.abs(pb.x - pa.x) > 54 && Math.abs(pb.y - pa.y) > 34) {
            const txt = v != null ? `${Math.round(v)} mm${pct != null ? `<br>${Math.round(pct)}%` : ""}` : (p.rainYear || "").split("=")[0].replace("مم/سنة", "mm/yr").trim();
            L.marker(bb.getCenter(), { icon: L.divIcon({ className: "", html: "", iconSize: [0, 0] }), interactive: false })
              .bindTooltip(txt, { className: "nl-rain", permanent: true, direction: "center" }).addTo(grp);
          }
        }
      });
    }
    if (G.rivers && VIS.eth) {
      G.rivers.lines.slice().sort((a, b) => a.q - b.q).forEach((l) => {
        L.polyline(l.c.map((c) => [c[1], c[0]]), { color: rc, weight: W(l.q), opacity: 0.9, lineCap: "round", interactive: l.q > 60 })
          .bindTooltip(`Ethiopia · mean flow ${Math.round(l.q).toLocaleString("en")} m³/s`, { className: "nl-tip", sticky: true }).addTo(grp);
      });
    }
    if (VIS.reach) Object.keys(REACH).forEach((k) => {
      const ln = D.lines[k]; if (!ln || ln.length < 2) return;
      const v = REACH[k][1](r), mo = +m.slice(5) - 1, mv = D.ptMean(REACH[k][1], mo);
      L.polyline(ln, { color: k === "wn" ? (img ? "#d6ecff" : WN) : k === "atb" ? (img ? "#ffd38a" : ATB) : rc, weight: W(D.reachQ[k]), opacity: 0.95, lineCap: "round", lineJoin: "round" })
        .bindTooltip(`<b>${esc(REACH[k][0])}</b><br>${lab(m)}: ${f2(v)} bcm (${Math.round(cms(v, m)).toLocaleString("en")} m³/s)<br>Same month, mean 2017–2026: ${f2(mv)} bcm<br>Width = mean flow 2017–2026, ${Math.round(D.reachQ[k]).toLocaleString("en")} m³/s`, { className: "nl-tip", sticky: true }).addTo(grp);
    });
    // dams and flow points in Ethiopia (natural flow from the rain model)
    if (G.M && VIS.ethpts) G.M.nodes.forEach((x) => {
      if (x.key === "gerd" || x.idx[m] == null) return;
      const prop = x.kind === "proposed", v = x.flow_bcm[x.idx[m]], dir = LBL[x.key] || "right";
      L.circleMarker([x.lat, x.lon], { radius: 6, weight: 2, color: prop ? "#f59e42" : "#fff", dashArray: prop ? "4 3" : null, fillColor: prop ? "transparent" : x.kind === "lake" ? "#4cc3e6" : css("--series-1"), fillOpacity: prop ? 0 : 0.9 })
        .bindTooltip(`<b>${esc(x.name)}</b>${prop ? " (proposed)" : ""}<br>${f2(v)} bcm natural`, { className: "nl-tip nl-lbl", permanent: G.map.getZoom() >= 7, direction: dir, offset: { top: [0, -8], bottom: [0, 8], left: [-8, 0], right: [8, 0] }[dir] })
        .on("click", () => select({ kind: "eth", key: x.key, name: x.name + (prop ? " (proposed site)" : "") })).addTo(grp);
    });
    if (VIS.dams) Object.entries(D.dams).forEach(([k, d]) => {
      const vol = r.vol[k], ds = r.dS[k];
      L.circleMarker([d.lat, d.lon], { radius: 6, weight: 2, color: "#fff", fillColor: "#0f766e", fillOpacity: 0.95 })
        .bindTooltip(`<b>${esc(d.name)}</b> (${esc(d.river)}, ${esc(d.built)})<br>${D.dams[k].abs_ok && vol != null ? "Stored " + f2(vol) + " bcm · " : ""}change in ${lab(m)} ${sg(ds)} bcm<br>Evaporation ${f2(r.evap[k])} bcm (estimate)`, { className: "nl-tip" })
        .on("click", () => select({ kind: "dam", key: k, name: d.name })).addTo(grp);
    });
    // flow points with their numbers
    const show = { gerd: ["bottom", r.border, r.month >= "2020-08" ? "released" : "natural"], khartoum_bn: ["right", r.khartoum_bn, "Blue Nile"], mogren: ["left", r.white_nile, "White Nile"], atbara_mouth: ["right", r.atbara_mouth, "Atbara"], merowe: ["right", r.merowe_in, "into Merowe"], dongola: ["left", r.dongola, "into Lake Nasser"] };
    const OFF = { top: [0, -9], bottom: [0, 9], left: [-9, 0], right: [9, 0] };
    if (VIS.pts) D.nodes.forEach((x) => {
      if (D.dams[x.key] && !show[x.key]) return;
      const s = show[x.key], main = x.key === "dongola";
      const mk = L.circleMarker([x.lat, x.lon], { radius: main ? 9 : x.key === "gerd" ? 8 : 6, weight: 2, color: "#fff", fillColor: main ? css("--series-2") : css("--series-1"), fillOpacity: 0.95 });
      if (s) mk.bindTooltip(`<b>${esc(x.key === "gerd" ? "GERD" : x.key === "dongola" ? "Lake Nasser inflow" : x.key === "merowe" ? "Merowe" : x.name.split(" (")[0])}</b><br>${f1(s[1])} bcm ${esc(s[2])}`, { className: "nl-tip nl-lbl", permanent: true, direction: s[0], offset: OFF[s[0]] });
      else mk.bindTooltip(`<b>${esc(x.name)}</b>`, { className: "nl-tip" });
      mk.on("click", () => select(x.key === "gerd" ? { kind: "gerd", key: "gerd", name: "GERD" } : x.key === "dongola" ? { kind: "nasser" } : { kind: "flow", key: x.key, name: x.name }));
      mk.addTo(grp);
    });
    if (r.nasser_bcm != null && VIS.nasser) {
      L.circleMarker([22.44, 31.77], { radius: 8, weight: 2.5, color: css("--series-2"), fillColor: "#ffffff", fillOpacity: 0.85 })
        .bindTooltip(`<b>Lake Nasser</b><br>${f1(r.nasser_bcm)} bcm stored`, { className: "nl-tip nl-lbl", permanent: true, direction: "right", offset: [9, 0] })
        .on("click", () => select({ kind: "lake", key: "nasser", name: "Lake Nasser storage" })).addTo(grp);
    }
    G.layer = grp.addTo(G.map);
    layersPanel(rc);
  }

  function layersPanel(rc) {
    const sw = (st) => `<i style="${st}"></i>`;
    const rows = [
      ["rain", "Rain vs normal (shading + mm)", sw("background:linear-gradient(90deg,#b35806,#fee0b6,#d8daeb,#542788);border-radius:2px;width:20px;height:9px")],
      ["sub", "Sub-basin outlines (57)", sw("border:1.5px dashed #8a97a6;background:transparent;border-radius:2px")],
      ["eth", "Rivers in Ethiopia (width = mean flow)", sw(`background:${rc};height:5px;width:20px;border-radius:2px`)],
      ["reach", "Nile in Sudan: Blue, White, Atbara, Main", sw(`background:linear-gradient(90deg,${rc},${WN},${ATB});height:5px;width:20px;border-radius:2px`)],
      ["pts", "Flow points and their numbers", sw(`background:${css("--series-1")}`)],
      ["dams", "Dams in Sudan and on the Tekeze", sw("background:#0f766e")],
      ["ethpts", "Dams and sites in Ethiopia", sw("border:2px dashed #f59e42;background:transparent")],
      ["nasser", "Lake Nasser", sw(`border:2.5px solid ${css("--series-2")};background:#fff`)]
    ];
    const el = $("nlLayers");
    if (G.layOpen == null) G.layOpen = window.innerWidth > 900;
    el.classList.toggle("nl-closed", !G.layOpen);
    el.innerHTML = `<button type="button" class="nl-lh" aria-expanded="${G.layOpen}">Layers ${G.layOpen ? "▴" : "▾"}</button>` + rows.map(([k, t, i]) =>
      `<label class="nl-lay"><input type="checkbox" data-k="${k}"${VIS[k] ? " checked" : ""}>${i}<span>${esc(t)}</span></label>`).join("") +
      (VIS.rain ? `<div class="nl-scale">${[["<50", "#b35806"], ["75", "#f1a340"], ["90", "#fee0b6"], ["110", "#d8daeb"], ["125", "#998ec3"], [">125%", "#542788"]].map((c) => `<span style="background:${c[1]}">${c[0]}</span>`).join("")}</div>` : "") +
      `<div class="note nl-tipnote">Click a dam, a point or a sub-basin to see its numbers below.</div>`;
    el.querySelector(".nl-lh").onclick = () => { G.layOpen = !G.layOpen; layersPanel(rc); };
    el.querySelectorAll("input[data-k]").forEach((cb) => (cb.onchange = () => { VIS[cb.dataset.k] = cb.checked; drawMap(G.D); }));
  }

  // ---------- charts and tables ----------
  const FLOW = { border: "border", dr: "dinder_rahad", khartoum_bn: "khartoum_bn", mogren: "white_nile", tamaniat: "tamaniat", atbara_mouth: "atbara_mouth", merowe: "merowe_in", dongola: "dongola" };
  function select(sel) {
    G.sel = sel;
    $("tab-in").textContent = sel.kind === "nasser" ? "Inflow to Lake Nasser" : sel.name;
    if (window.NRM_OPEN) NRM_OPEN("in");
    inChart(G.D);
  }

  function inChart(D) {
    const X = D.months.map((m) => m + "-15"), sel = G.sel, moOf = (m) => +m.slice(5) - 1;
    const i = +$("nlMonth").value, r = D.R[i];
    let tr = [], leg = [], say = "", note = "", ytitle = "bcm per month", barmode = "stack", head = [], rows = [];
    const line = (y, name, color, dash, w) => ({ x: X, y, type: "scatter", mode: "lines", name, line: { color, width: w || 2.2, dash: dash || "solid" }, hovertemplate: "%{y:.2f}" });
    const bar = (y, name, color) => ({ x: X, y, type: "bar", name, marker: { color }, hovertemplate: "%{y:.2f}" });
    $("nlBack").hidden = sel.kind === "nasser";
    if (sel.kind === "nasser") {
      note = "Monthly, billion m³ (bcm). Bars: what reaches the main Nile below Khartoum and from the Atbara. Line: what reaches Lake Nasser after Merowe, evaporation, Sudan's withdrawals and channel losses.";
      tr = [bar(D.R.map((x) => x.khartoum_bn), "Blue Nile at Khartoum", css("--series-1")), bar(D.R.map((x) => x.white_nile), "White Nile", WN), bar(D.R.map((x) => x.atbara_mouth), "Atbara", ATB),
        line(D.months.map((m) => D.normIn[moOf(m)]), "Normal inflow to Lake Nasser", css("--band-line"), "dot", 1.8), line(D.R.map((x) => x.dongola), "Inflow to Lake Nasser", css("--series-2"), "solid", 2.6)];
      leg = [["Blue Nile at Khartoum", css("--series-1"), "band"], ["White Nile at Khartoum", WN, "band"], ["Atbara at its mouth", ATB, "band"], ["Inflow to Lake Nasser", css("--series-2"), ""], ["Normal inflow (average year before GERD, today's withdrawals)", css("--band-line"), ""]];
      const a = Math.max(0, i - 11), s1 = win(D, a, i, (x) => x.dongola), n = normWin(D, a, i);
      const hb = win(D, a, i, (x) => sum(Object.values(x.dS)) + x.gerd_dS);
      say = `${lab(D.months[a])} to ${lab(r.month)}: about <b>${f1(s1)} bcm</b> reached Lake Nasser, against <b>${f1(n)} bcm</b> in a normal year (${Math.round((100 * s1) / n)}%). ` +
        (hb >= 0 ? `In the same 12 months GERD and the dams in Sudan and on the Tekeze held back a net ${f1(hb)} bcm. ` : `In the same 12 months GERD and the dams in Sudan and on the Tekeze let out a net ${f1(-hb)} bcm from storage. `) + `The White Nile and the long-term figures behind it are estimates, so read this as a range of roughly ±10%.`;
      head = ["Month", "Blue Nile at Khartoum", "White Nile at Khartoum", "Atbara at its mouth", "Inflow to Lake Nasser", "Normal inflow"];
      rows = D.R.map((x) => [x.month, x.khartoum_bn, x.white_nile, x.atbara_mouth, x.dongola, D.normIn[moOf(x.month)]]);
    } else if (sel.kind === "gerd") {
      note = "GERD, monthly, bcm. Bars: water released to Sudan. Grey line: natural inflow from the rain model. Purple line: storage change (above zero = water kept in the lake).";
      tr = [bar(D.R.map((x) => x.border), "Released", css("--series-1")), line(D.R.map((x) => x.natural_bn), "Natural inflow", css("--band-line")), line(D.R.map((x) => x.gerd_dS), "Storage change", "#8b5cf6")];
      leg = [["Released to Sudan", css("--series-1"), "band"], ["Natural inflow (rain model)", css("--band-line"), ""], ["Storage change (+ kept, − let out)", "#8b5cf6", ""]];
      const a = Math.max(0, i - 11);
      say = `${lab(D.months[a])} to ${lab(r.month)}: natural inflow about <b>${f1(win(D, a, i, (x) => x.natural_bn))} bcm</b>, released <b>${f1(win(D, a, i, (x) => x.border))} bcm</b>, storage change ${sg(win(D, a, i, (x) => x.gerd_dS))} bcm, evaporation ${f1(win(D, a, i, (x) => x.gerd_evap))} bcm. Before August 2020 there was no storage, so the release equals the natural flow.`;
      head = ["Month", "Natural inflow", "Released to Sudan", "Storage change (+ kept)", "Evaporation"];
      rows = D.R.map((x) => [x.month, x.natural_bn, x.border, x.gerd_dS, x.gerd_evap]);
    } else if (sel.kind === "flow") {
      const f = FLOW[sel.key], sn = (m) => D.ptMean((x) => x[f], moOf(m));
      note = `${sel.name}, monthly, bcm. Bars: flow each month. Dotted line: mean of the same month over 2017–2026.`;
      tr = [bar(D.R.map((x) => x[f]), sel.name, css("--series-1")), line(D.months.map(sn), "Same month, mean 2017–2026", css("--band-line"), "dot", 1.8)];
      leg = [[sel.name, css("--series-1"), "band"], ["Same month, mean 2017–2026", css("--band-line"), ""]];
      const a = Math.max(0, i - 11);
      say = `${lab(D.months[a])} to ${lab(r.month)}: about <b>${f1(win(D, a, i, (x) => x[f]))} bcm</b> passed this point. See How it is estimated for what this point is based on.`;
      head = ["Month", sel.name + " (bcm)", "Same month, mean 2017–2026"];
      rows = D.R.map((x) => [x.month, x[f], sn(x.month)]);
    } else if (sel.kind === "dam") {
      const k = sel.key, dm = D.dams[k];
      note = `${dm.name} (${dm.river}), monthly, bcm. Bars: storage change (above zero = water kept). Line: evaporation (estimate)${dm.abs_ok ? ". Green line, right axis: water stored" : ""}.`;
      tr = [bar(D.R.map((x) => x.dS[k]), "Storage change", "#0f766e"), line(D.R.map((x) => x.evap[k]), "Evaporation", css("--series-2"))];
      leg = [["Storage change (+ kept, − let out)", "#0f766e", "band"], ["Evaporation (estimate)", css("--series-2"), ""]];
      if (dm.abs_ok) { tr.push(Object.assign(line(D.R.map((x) => x.vol[k]), "Stored", "#16a34a"), { yaxis: "y2" })); leg.push(["Water stored (right axis)", "#16a34a", ""]); }
      const a = Math.max(0, i - 11);
      say = `${lab(D.months[a])} to ${lab(r.month)}: storage change ${sg(win(D, a, i, (x) => x.dS[k]))} bcm, evaporation ${f2(win(D, a, i, (x) => x.evap[k]))} bcm. Built ${esc(dm.built)}.` + (dm.abs_ok ? ` Stored in ${lab(r.month)}: ${f2(r.vol[k])} bcm.` : " Only the change is shown: the elevation model was made with water already in the reservoir.");
      head = ["Month", "Storage change (+ kept)", "Evaporation"].concat(dm.abs_ok ? ["Stored (bcm)"] : []);
      rows = D.R.map((x) => [x.month, x.dS[k], x.evap[k]].concat(dm.abs_ok ? [x.vol[k]] : []));
    } else if (sel.kind === "eth" && G.M) {
      const nd = G.M.nodes.find((x) => x.key === sel.key), idx = {}; G.M.months.forEach((m, j) => (idx[m] = j));
      const cal = G.M.months.map((m, j) => (m >= "1981" && m.slice(0, 4) <= "2010" ? j : -1)).filter((j) => j >= 0);
      const nm = Array.from({ length: 12 }, (_, mo) => { const v = cal.filter((j) => +G.M.months[j].slice(5) === mo + 1).map((j) => nd.flow_bcm[j]); return sum(v) / (v.length || 1); });
      const v = D.months.map((m) => (idx[m] != null ? nd.flow_bcm[idx[m]] : null));
      note = `${sel.name}, monthly natural flow from the rain model (no dams), bcm. Dotted line: model mean of the same month, 1981–2010.`;
      tr = [bar(v, "Natural flow", css("--series-1")), line(D.months.map((m) => nm[moOf(m)]), "Normal", css("--band-line"), "dot", 1.8)];
      leg = [["Natural flow (rain model)", css("--series-1"), "band"], ["Same month, 1981–2010 mean", css("--band-line"), ""]];
      say = `Natural flow at this point from the rain model, the water a dam here would receive. Normal year: ${f1(sum(nm))} bcm.`;
      head = ["Month", "Natural flow (bcm)", "Normal, same month"]; rows = D.months.map((m, j) => [m, v[j], nm[moOf(m)]]);
    } else if (sel.kind === "sub" && G.NR && G.NR.z[sel.key]) {
      const z = G.NR.z[sel.key], v = D.months.map((m) => (G.NR.idx[m] != null ? z.rain_mm[G.NR.idx[m]] : null));
      note = `${sel.name}: monthly rain, mm (CHIRPS). Dotted line: the 1991–2020 mean of the same month.`;
      ytitle = "mm per month";
      tr = [bar(v, "Rain", css("--series-1")), line(D.months.map((m) => z.norm[moOf(m)]), "Normal", css("--band-line"), "dot", 1.8)];
      leg = [["Rain (CHIRPS)", css("--series-1"), "band"], ["Same month, 1991–2020 mean", css("--band-line"), ""]];
      const a = Math.max(0, i - 11), s12 = sum(v.slice(a, i + 1)), n12 = sum(D.months.slice(a, i + 1).map((m) => z.norm[moOf(m)]));
      say = `${lab(D.months[a])} to ${lab(r.month)}: <b>${Math.round(s12)} mm</b> of rain, ${Math.round((100 * s12) / (n12 || 1))}% of normal. Sub-basin area: ${z.area_km2 ? Math.round(z.area_km2).toLocaleString("en") + " km²" : "–"}.`;
      head = ["Month", "Rain (mm)", "Normal, same month (mm)"]; rows = D.months.map((m, j) => [m, v[j], z.norm[moOf(m)]]);
    } else if (sel.kind === "lake") {
      note = "Lake Nasser storage, bcm, monthly mean from satellite water level (DAHITI).";
      ytitle = "bcm stored";
      tr = [line(D.R.map((x) => x.nasser_bcm), "Lake Nasser storage", css("--series-2"), "solid", 2.6)];
      leg = [["Lake Nasser storage", css("--series-2"), ""]];
      say = `Stored in ${lab(r.month)}: <b>${f1(r.nasser_bcm)} bcm</b>.`;
      head = ["Month", "Lake Nasser storage (bcm)", "Level (m)"]; rows = D.R.map((x) => [x.month, x.nasser_bcm, x.nasser_wl]);
      barmode = "overlay";
    }
    const lay = layout({ barmode, bargap: 0.15, yaxis: { title: { text: ytitle }, gridcolor: css("--grid"), zeroline: true, zerolinecolor: css("--axis") } });
    if (tr.some((t) => t.yaxis === "y2")) lay.yaxis2 = { title: { text: "bcm stored" }, overlaying: "y", side: "right", showgrid: false };
    Plotly.react("nlIn", tr, lay, PCONF);
    $("nlInNote").textContent = note;
    $("nlInLeg").innerHTML = leg.map((l) => `<span><i class="sw ${l[2]}" style="background:${l[1]}"></i>${esc(l[0])}</span>`).join("");
    $("nlInSay").innerHTML = say;
    G.view = { name: sel.kind === "nasser" ? "Inflow to Lake Nasser" : sel.name, head, rows };
  }

  // ---------- Excel: what the open panel shows ----------
  function loadXLSX() {
    if (window.XLSX) return Promise.resolve();
    return new Promise((ok, no) => { const sc = document.createElement("script"); sc.src = "assets/vendor/xlsx/xlsx.full.min.js?v=0.18.5"; sc.onload = ok; sc.onerror = () => no(new Error("Excel writer did not load")); document.head.appendChild(sc); });
  }
  function exportView() {
    const D = G.D, pane = [...document.querySelectorAll("#fmSheet [role=tabpanel]")].find((p) => !p.hidden);
    if (!pane) return;
    const btn = $("nlXl"); btn.disabled = true;
    loadXLSX().then(() => {
      const wb = XLSX.utils.book_new(), add = (name, aoa) => XLSX.utils.book_append_sheet(wb, XLSX.utils.aoa_to_sheet(aoa), name.replace(/[\\\/?*\[\]:]/g, " ").slice(0, 31));
      const tab = (t) => [...t.querySelectorAll("tr")].map((tr) => [...tr.children].map((c) => { const x = c.textContent.replace(/\s+/g, " ").trim(), n = Number(x.replace(/[−–]/g, "-").replace(/,/g, "")); return x !== "" && !isNaN(n) && /^[−–+\-]?[\d.,]+$/.test(x) ? n : x; }));
      const m = D.months[+$("nlMonth").value];
      let fname = "nile_to_nasser";
      if (pane.id === "pane-in" && G.view) { add(G.view.name, [G.view.head].concat(G.view.rows)); fname += "_" + G.view.name; }
      else {
        pane.querySelectorAll("table").forEach((t, k) => add((pane.id === "pane-meth" ? (k ? "Check by water year" : "Basis of each part") : ($("tab-" + pane.id.slice(5)) || {}).textContent || "Table") + (k && pane.id !== "pane-meth" ? " " + (k + 1) : ""), tab(t)));
        if (pane.id === "pane-dams") add("Lake Nasser storage", [["Month", "Storage (bcm)", "Level (m)"]].concat(D.R.map((x) => [x.month, x.nasser_bcm, x.nasser_wl])));
        if (pane.id === "pane-cum") { let a = +$("cFrom").value, b = +$("cTo").value; if (a > b) [a, b] = [b, a]; let c1 = 0, c2 = 0, c3 = 0;
          add("Added up", [["Month", "Reached Lake Nasser, added up", "Normal, added up", "No dams and no withdrawals, added up"]].concat(D.R.slice(a, b + 1).map((x) => [x.month, +(c1 += x.dongola).toFixed(3), +(c2 += D.normIn[+x.month.slice(5) - 1]).toFixed(3), +(c3 += x.natural_total).toFixed(3)]))); fname += "_" + D.months[a] + "_to_" + D.months[b]; }
        fname += "_" + (($("tab-" + pane.id.slice(5)) || {}).textContent || "table");
      }
      add("About", [["Nile to Lake Nasser (beta), Nile Rivers Monitor"], ["Month selected: " + m], ["Units: billion m³ (bcm) unless a column says otherwise"], ["Satellite-based estimates for monitoring, not official figures."], ["Full data of the tab: data/basin/nile_to_nasser.xlsx"]]);
      XLSX.writeFile(wb, fname.replace(/[^\w\-]+/g, "_").replace(/_+/g, "_") + ".xlsx");
    }).catch((e) => alert(e.message)).finally(() => (btn.disabled = false));
  }

  function ptsTable(D) {
    const i = +$("nlMonth").value, r = D.R[i], mo = +r.month.slice(5) - 1, a = Math.max(0, i - 11);
    $("nlPts").querySelector("tbody").innerHTML = PTS.map((p) =>
      `<tr${p[0] === "dongola" ? ' style="font-weight:600"' : ""}><td title="${esc(p[4])}">${esc(p[1])}</td><td class="r">${f2(p[2](r))}</td><td class="r">${f2(D.ptMean(p[2], mo))}</td><td class="r">${f1(win(D, a, i, p[2]))}</td><td>${badge(p[3])} <span class="note">${esc(p[4])}</span></td></tr>`).join("");
  }

  function damsTable(D) {
    const i = +$("nlMonth").value, r = D.R[i], a = Math.max(0, i - 11);
    const rows = Object.entries(D.dams).map(([k, d]) =>
      `<tr><td>${esc(d.name)}</td><td>${esc(d.river)}</td><td class="r"${d.abs_ok ? "" : ' title="Only the change is reliable here: the elevation model was made with water already in the reservoir"'}>${d.abs_ok && r.vol[k] != null ? f2(r.vol[k]) : "–"}</td><td class="r">${sg(r.dS[k])}</td><td class="r">${sg(win(D, a, i, (x) => x.dS[k]))}</td><td class="r">${f2(win(D, a, i, (x) => x.evap[k]))}</td></tr>`);
    const p = D.R[i - 1], y = D.R[i - 12];
    rows.push(`<tr style="font-weight:600"><td>Lake Nasser</td><td>Main Nile</td><td class="r">${f1(r.nasser_bcm)}</td><td class="r">${p && p.nasser_bcm != null && r.nasser_bcm != null ? sg(r.nasser_bcm - p.nasser_bcm) : "–"}</td><td class="r">${y && y.nasser_bcm != null && r.nasser_bcm != null ? sg(r.nasser_bcm - y.nasser_bcm) : "–"}</td><td class="r">not estimated</td></tr>`);
    $("nlDams").querySelector("tbody").innerHTML = rows.join("");
    const X = D.R.filter((x) => x.nasser_bcm != null);
    Plotly.react("nlNasser", [{ x: X.map((x) => x.month + "-15"), y: X.map((x) => x.nasser_bcm), type: "scatter", mode: "lines", line: { color: css("--series-2"), width: 2.4 }, hovertemplate: "%{y:.1f} bcm<extra></extra>" }],
      layout({ yaxis: { title: { text: "Lake Nasser storage, bcm" }, gridcolor: css("--grid"), zeroline: false } }), PCONF);
  }

  function cumSetup(D) {
    const opts = D.months.map((m, i) => `<option value="${i}">${lab(m)}</option>`).join("");
    $("cFrom").innerHTML = opts; $("cTo").innerHTML = opts;
    const last = D.n - 1;
    const quick = () => {
      const i = +$("nlMonth").value;
      return [["Water year from 1 August", augStart(D, i), i], ["Last 12 months", Math.max(0, i - 11), i],
        ["Since GERD storage began", Math.max(0, D.months.indexOf("2020-08")), last], ["All months from 2017", 0, last]];
    };
    $("cQuick").innerHTML = "Quick: " + quick().map((q, k) => `<button type="button" class="nl-quick" data-q="${k}">${esc(q[0])}</button>`).join("");
    $("cQuick").querySelectorAll("[data-q]").forEach((b) => (b.onclick = () => { const q = quick()[+b.dataset.q]; $("cFrom").value = String(q[1]); $("cTo").value = String(q[2]); cumul(D); }));
    $("cFrom").value = String(augStart(D, last)); $("cTo").value = String(last);
    ["cFrom", "cTo"].forEach((id) => ($(id).onchange = () => cumul(D)));
    cumul(D);
  }
  function cumul(D) {
    let a = +$("cFrom").value, b = +$("cTo").value; if (a > b) [a, b] = [b, a];
    const S = (fn) => win(D, a, b, fn), n = b - a + 1;
    const nat = S((r) => r.natural_total), bnN = S((r) => r.natural_bn), dr = S((r) => r.dinder_rahad), atb = S((r) => r.atbara_natural), wn = S((r) => r.white_nile);
    const gK = S((r) => r.gerd_dS), gE = S((r) => r.gerd_evap), sK = S((r) => sum(Object.values(r.dS))), sE = S((r) => sum(Object.values(r.evap)));
    const wd = S((r) => r.withdraw), ch = S((r) => r.channel), inflow = S((r) => r.dongola), norm = normWin(D, a, b);
    const adj = inflow - (nat - gK - gE - sK - sE - wd + ch);
    $("cSum").innerHTML = `${lab(D.months[a])} to ${lab(D.months[b])} (${n} month${n > 1 ? "s" : ""}): about <b>${f1(inflow)} bcm</b> reached Lake Nasser; a normal year gives <b>${f1(norm)} bcm</b> for the same months (${Math.round((100 * inflow) / norm)}%). ` +
      `Without any dam or withdrawal, ${f1(nat)} bcm would have come down the rivers.`;
    const line = (t, v, b, cl) => `<tr class="${cl || ""}"><td>${t}</td><td class="r">${v}</td><td>${b ? badge(b) : ""}</td></tr>`;
    $("cTab").querySelector("tbody").innerHTML =
      line("Water from upstream, no dams, no withdrawals", f1(nat), "", "") +
      line("&nbsp;&nbsp;Blue Nile at GERD", f1(bnN), "model", "sub") +
      line("&nbsp;&nbsp;Dinder and Rahad", f1(dr), "est", "sub") +
      line("&nbsp;&nbsp;Atbara, Tekeze and Setit", f1(atb), "est", "sub") +
      line("&nbsp;&nbsp;White Nile at Khartoum", f1(wn), "est", "sub") +
      line("Kept in GERD", sg(-gK), "meas") +
      line("Evaporation from GERD", sg(-gE), "model") +
      line("Kept in Roseires, Sennar, Khashm el Girba, Upper Atbara & Setit, Tekeze, Merowe", sg(-sK), "meas") +
      line("Evaporation from these reservoirs", sg(-sE), "est") +
      line("Withdrawals in Sudan (13.8 bcm a year)", sg(-wd), "est") +
      line("Channel losses, Khartoum to Dongola", sg(ch), "est") +
      (Math.abs(adj) >= 0.05 ? line("Months where a river could not go below zero", sg(adj), "", "sub") : "") +
      line("Reached Lake Nasser", f1(inflow), "est", "tot");
    const X = D.months.slice(a, b + 1).map((m) => m + "-15");
    let c1 = 0, c2 = 0, c3 = 0;
    const tr = [
      { x: X, y: D.R.slice(a, b + 1).map((r) => (c3 += r.natural_total)), type: "scatter", mode: "lines", name: "No dams, no withdrawals", line: { color: css("--band-line"), width: 1.6 }, hovertemplate: "%{y:.1f} bcm" },
      { x: X, y: D.months.slice(a, b + 1).map((m) => (c2 += D.normIn[+m.slice(5) - 1])), type: "scatter", mode: "lines", name: "Normal", line: { color: css("--band-line"), width: 2, dash: "dot" }, hovertemplate: "%{y:.1f} bcm" },
      { x: X, y: D.R.slice(a, b + 1).map((r) => (c1 += r.dongola)), type: "scatter", mode: "lines", name: "Reached Lake Nasser", line: { color: css("--series-2"), width: 2.6 }, hovertemplate: "%{y:.1f} bcm" }];
    Plotly.react("cChart", tr, layout({ yaxis: { title: { text: "bcm since " + lab(D.months[a]) }, gridcolor: css("--grid"), zeroline: false } }), PCONF);
    $("cLeg").innerHTML = [["Reached Lake Nasser, added up", css("--series-2")], ["Normal, added up (dotted)", css("--band-line")], ["No dams and no withdrawals, added up", css("--band-line")]]
      .map((l) => `<span><i class="sw" style="background:${l[1]}"></i>${esc(l[0])}</span>`).join("");
  }

  function methods(D) {
    const A = D.assumptions, g = D.grdc;
    // check: what Lake Nasser's level says left the lake (Aswan release + evaporation), by water year Aug-Jul
    const chk = [];
    for (let k = 0; k < D.n; k++) {
      if (D.months[k].slice(5) !== "08" || k + 11 >= D.n || k === 0) continue;
      const s0 = D.R[k - 1].nasser_bcm, s1 = D.R[k + 11].nasser_bcm; if (s0 == null || s1 == null) continue;
      const inf = win(D, k, k + 11, (r) => r.dongola);
      chk.push([D.months[k].slice(0, 4), inf, s1 - s0, inf - (s1 - s0)]);
    }
    const out = chk.map((c) => c[3]), mean = sum(out) / (out.length || 1);
    const ev = Object.entries(A.evap_mm_day).map(([k, v]) => `${esc(D.dams[k].name)} ${v}`).join(", ");
    $("nlMethods").innerHTML = `
      <h3>The idea</h3>
      <p>The same principle as the Abay tab, carried down to Lake Nasser: start from the water the rivers bring, subtract what each dam keeps (satellites), what evaporates, what Sudan takes, and what the channel loses, reach by reach:
      GERD → Roseires → Sennar → Khartoum (+ White Nile) → Atbara joins → Merowe → Dongola → Lake Nasser. Monthly, January 2017 to ${lab(D.months[D.n - 1])}.</p>
      <h3>What each part is based on</h3>
      <div class="tablewrap"><table><thead><tr><th>Part</th><th>Basis</th><th>How</th></tr></thead><tbody>
      <tr><td>Blue Nile reaching Sudan</td><td>${badge("model")}</td><td>GERD release from the Abay tab: rain model inflow (calibrated to the Roseires record) minus satellite storage change and evaporation. Before Aug 2020, the natural flow.</td></tr>
      <tr><td>Storage change of Roseires, Sennar, Khashm el Girba, Upper Atbara & Setit, Tekeze, Merowe</td><td>${badge("meas")}</td><td>Satellite water area and level–area–volume relation (Lakes tab), 3-month running mean.</td></tr>
      <tr><td>Dinder and Rahad</td><td>${badge("est")}</td><td>${Math.round(A.dinder_rahad_share * 100)}% of the Blue Nile flow of the same month (Hassaballah et al. 2017, HESS 21:5217).</td></tr>
      <tr><td>Atbara, with Tekeze and Setit</td><td>${badge("est")}</td><td>Long-term monthly record at Kilo 3 (${esc(g.kilo3.label)}; ${f1(g.kilo3.year_bcm)} bcm a year), scaled by how wet the Blue Nile model is that month against its 1981–2010 normal (kept between ${A.wet_index_clip[0]} and ${A.wet_index_clip[1]}×). Then minus the storage change of Tekeze, Upper Atbara & Setit and Khashm el Girba.</td></tr>
      <tr><td>White Nile at Khartoum</td><td>${badge("est")}</td><td>Long-term monthly mean at Mogren (${esc(g.mogren.label)}; ${f1(g.mogren.year_bcm)} bcm a year), already after Jebel Aulia. Same every year: the White Nile varies little, but this is the weakest part (phase 3).</td></tr>
      <tr><td>Sudan's withdrawals</td><td>${badge("est")}</td><td>${A.withdraw_bcm} bcm a year (Woods 2021, MIT thesis: mean of the most recent decade). A later paper gives 16.0–17.8 for 2011–2020 (Khalifa, Woods & Eltahir 2023, J. Hydrology). Spread over the months by an assumed irrigation calendar; ${Math.round(A.withdraw_blue_nile_share * 100)}% taken from the Blue Nile, the rest below Khartoum.</td></tr>
      <tr><td>Reservoir evaporation</td><td>${badge("est")}</td><td>Satellite water area × an assumed open-water rate (mm a day): ${ev}. Gives Merowe about 1.5 bcm a year, as published.</td></tr>
      <tr><td>Channel losses, Khartoum to Dongola</td><td>${badge("est")}</td><td>Long-term monthly difference between Dongola and Khartoum + Mogren + Kilo 3 (GRDC records; about ${f1(-sum(g.dongola.bcm) + sum(g.khartoum.bcm) + sum(g.mogren.bcm) + sum(g.kilo3.bcm))} bcm a year).</td></tr>
      <tr><td>Rain on the 57 Nile sub-basins (map)</td><td>${badge("meas")}</td><td>CHIRPS monthly rain (Climate Hazards Center), averaged over each sub-basin; normal = 1991–2020 mean of the same month. Sub-basins and their long-term figures from the Nile sub-basins file (natural hydrology). Shown on the map only; the balance does not use them yet.</td></tr>
      <tr><td>Lake Nasser storage</td><td>${badge("meas")}</td><td>DAHITI satellite water level and the level–volume relation of Elba, Farghaly & Urban (2014).</td></tr>
      </tbody></table></div>
      <h3>Check against Lake Nasser</h3>
      <p>For each water year (August to July): inflow (this page) minus the change in Lake Nasser storage (satellites) = what left the lake through Aswan plus what evaporated from it.
      This comes to <b>${f1(Math.min(...out))}–${f1(Math.max(...out))} bcm</b> a year, mean <b>${f1(mean)}</b>. Under the 1959 agreement Egypt's share at Aswan is 55.5 bcm and about 10 bcm a year is lost from the lake, about 65.5 in all, more in years when water is spilled to Toshka. So the totals are in the right range; single years can be off by several bcm.</p>
      <div class="tablewrap"><table><thead><tr><th>Water year</th><th class="r">Inflow (bcm)</th><th class="r">Change in Lake Nasser</th><th class="r">Left the lake + evaporation</th></tr></thead><tbody>
      ${chk.map((c) => `<tr><td>${c[0]}/${String(+c[0] + 1).slice(2)}</td><td class="r">${f1(c[1])}</td><td class="r">${sg(c[2])}</td><td class="r">${f1(c[3])}</td></tr>`).join("")}</tbody></table></div>
      <h3>Download</h3><p>All the numbers of this tab, month by month, with the reservoirs, the water-year check, the normal year, the rain of the 57 sub-basins and every assumption: <a href="data/basin/nile_to_nasser.xlsx" download>nile_to_nasser.xlsx</a> (Excel, updated with the data).</p>
      <h3>What would make it better</h3>
      <ul><li>Ministry gauge flows at El Diem, Khartoum, Dongola and the Aswan inflow, to calibrate (they stay off the public site; only the fitted factors would be published).</li>
      <li>Phase 2: rain model for the Atbara–Tekeze and the Baro–Akobo–Sobat, as for the Abay.</li>
      <li>Phase 3: White Nile from Lake Victoria through the Sudd, with satellite lake levels.</li>
      <li>Sudan's actual withdrawals by month, if they can be had.</li></ul>`;
  }

  // ---------- timeline ----------
  function timeline(D) {
    const sl = $("nlMonth"), n = D.n;
    sl.max = String(n - 1); sl.value = String(n - 1);
    const mx = Math.max(...D.R.map((r) => r.dongola));
    const bars = D.R.map((r, k) => {
      const h = (20 * r.dongola) / mx, nh = (20 * D.normIn[+r.month.slice(5) - 1]) / mx;
      return `<rect x="${k}" y="${22 - h}" width="0.8" height="${h}" fill="${css("--series-1")}" opacity="0.55"/><rect x="${k}" y="${22 - nh}" width="0.8" height="0.6" fill="${css("--text-muted")}"/>`;
    }).join("");
    const sv = $("nlSpark"); sv.setAttribute("viewBox", `0 0 ${n} 22`); sv.innerHTML = bars;
    $("nlYears").innerHTML = D.months.map((m, k) => (m.slice(5) === "01" ? `<span style="left:${(100 * k) / (n - 1)}%">${m.slice(0, 4)}</span>` : "")).join("");
    const light = () => { $("nlNow").textContent = lab(D.months[+sl.value]); stats(D); drawMap(D); };
    const heavy = () => { inChart(D); ptsTable(D); damsTable(D); };
    let t = null;
    const go = (k) => { sl.value = String(Math.max(0, Math.min(n - 1, k))); light(); clearTimeout(t); t = setTimeout(heavy, 250); };
    sl.addEventListener("input", () => { light(); clearTimeout(t); t = setTimeout(heavy, 250); });
    $("nlPrev").onclick = () => go(+sl.value - 1);
    $("nlNext").onclick = () => go(+sl.value + 1);
    const stop = () => { clearInterval(G.play); G.play = null; $("nlPlay").textContent = "▶"; $("nlPlay").setAttribute("aria-label", "Play"); };
    $("nlPlay").onclick = () => {
      if (G.play) return stop();
      if (+sl.value >= n - 1) sl.value = String(Math.max(0, n - 24));
      $("nlPlay").textContent = "❚❚"; $("nlPlay").setAttribute("aria-label", "Pause");
      G.play = setInterval(() => { if (+sl.value >= n - 1) return stop(); go(+sl.value + 1); }, 800);
    };
    $("nlNow").textContent = lab(D.months[n - 1]);
  }

  function renderAll() {
    const D = G.D; if (!D) return;
    stats(D); drawMap(D); inChart(D); ptsTable(D); damsTable(D); cumul(D);
  }
  window.renderAll = renderAll;
  window._nlSelect = (s) => select(s);

  const opt = (u) => fetch(u + "?v=" + V).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  Promise.all([fetch("data/basin/nile_cascade.json?v=" + V).then((r) => { if (!r.ok) throw new Error("nile_cascade.json " + r.status); return r.json(); }), opt("data/basin/abay_rivers.json"), opt("data/basin/abay_forcing.json"), opt("data/basin/abay_flow.json"), opt("data/endisi/map/nile_subbasins.geojson"), opt("data/basin/nile_rain.json")])
    .then(([D, Rv, F, M, SB, NR]) => {
      G.rivers = Rv; G.F = F; G.M = M; G.SB = SB; G.NR = NR; prepRain(F, M); prepSub(SB, NR);
      prep(D); G.D = D;
      timeline(D);
      $("nlXl").onclick = exportView;
      $("nlBack").onclick = () => select({ kind: "nasser" });
      $("nlUpd").textContent = "Data to " + lab(D.months[D.n - 1]) + " · built " + D.generated;
      stats(D); drawMap(D); inChart(D); ptsTable(D); damsTable(D); cumSetup(D); methods(D);
      document.querySelectorAll('#fmSheet [role=tab]').forEach((b) => b.addEventListener("click", () => setTimeout(() => {
        ["nlIn", "cChart", "nlNasser"].forEach((id) => { const e = $(id); if (e && e.offsetParent && window.Plotly) Plotly.Plots.resize(e); });
      }, 60)));
    })
    .catch((e) => { $("nlStats").innerHTML = `<div class="nl-s"><span>Could not load the data</span><b>${esc(e.message)}</b></div>`; });
})();
