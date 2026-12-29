/* Tab 5: Abay (Blue Nile) basin — natural flow, storage and scenarios.
   Data: data/basin/abay_flow.json (model), data/basin/abay_forcing.json (rain, outlines),
   data/vgauge/summary.json (storage), data/dams/proposed.json (planned capacities). */
(function () {
  "use strict";
  const ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/";
  const PCONF = { displaylogo: false, responsive: true, modeBarButtonsToRemove: ["select2d", "lasso2d", "autoScale2d"] };
  const MN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const NEW = [["karadobi", "p04", "Karadobi"], ["beko", "p03", "Beko Abo"], ["mandaya", "p11", "Upper Mandaya"]];
  const LBL = { tana: "top", gerd: "bottom", karadobi: "right", beko: "top", mandaya: "bottom", fincha: "right", arjo: "right" };
  const OFF = { top: [0, -8], bottom: [0, 8], left: [-8, 0], right: [8, 0] };
  const G = { map: null, tiles: null, zoneLayer: null, saved: [] };
  const $ = (id) => document.getElementById(id);
  const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  const f1 = (x) => (x == null || isNaN(x) ? "–" : x.toFixed(1));
  const f2 = (x) => (x == null || isNaN(x) ? "–" : x.toFixed(2));
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const lab = (m) => MN[+m.slice(5) - 1] + " " + m.slice(0, 4);
  const V = "202612292100";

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
  function prep(M, F, S, P) {
    const months = M.months, n = months.length;
    const node = {}; M.nodes.forEach((x) => (node[x.key] = x));
    const zone = {}; F.zones.forEach((z) => (zone[z.key] = z));
    const normIdx = (mo) => months.map((m, i) => (m.slice(0, 4) >= "1991" && m.slice(0, 4) <= "2020" && +m.slice(5) === mo ? i : -1)).filter((i) => i >= 0);
    const NI = []; for (let mo = 1; mo <= 12; mo++) NI.push(normIdx(mo));
    const mean = (a, idx) => idx.reduce((s, i) => s + a[i], 0) / idx.length;
    M.nodes.forEach((x) => {
      x.norm = NI.map((idx) => mean(x.flow_bcm, idx));
      x.normYear = x.norm.reduce((a, b) => a + b, 0);
    });
    F.zones.forEach((z) => {
      z.rainNorm = NI.map((idx) => mean(z.rain_mm, idx));
      z.netEvap = NI.map((idx) => idx.reduce((s, i) => s + Math.max(z.pet_mm[i] - z.rain_mm[i], 0), 0) / idx.length);
    });
    const cap = {}; (P.dams || []).forEach((d) => (cap[d.id] = d.volume_mm3));
    const g = S.gerd;
    const aev = g.aev, off = g.offset_m || 0;
    const tbl = { h: aev.map((r) => r[0] - off), a: aev.map((r) => r[1]), v: aev.map((r) => r[2]) };
    return { M, F, S, months, n, node, zone, cap, gerd: g, tbl };
  }

  function interp(x, xs, ys) {
    if (x <= xs[0]) return ys[0];
    for (let i = 1; i < xs.length; i++) if (x <= xs[i]) return ys[i - 1] + (ys[i] - ys[i - 1]) * (x - xs[i - 1]) / (xs[i] - xs[i - 1] || 1);
    return ys[ys.length - 1];
  }

  // ---------- page: basin now ----------
  function kpis(D) {
    const last = D.n - 1, m = D.months[last], cm = +m.slice(5) - 1, g = D.node.gerd;
    const q = g.flow_bcm[last], pct = (100 * q) / g.norm[cm];
    const y12 = g.flow_bcm.slice(-12).reduce((a, b) => a + b, 0);
    const s = D.gerd.series[D.gerd.series.length - 1];
    const bal = D.M.gerd_balance.rows, br = bal[bal.length - 1];
    $("bsKpis").innerHTML = [
      ["Natural inflow to GERD, " + lab(m), f2(q) + " bcm", Math.round(pct) + "% of normal for " + MN[cm]],
      ["Natural inflow, last 12 months", f1(y12) + " bcm", "Normal year " + f1(g.normYear) + " bcm"],
      ["GERD storage, " + lab(s[0]), f1(s[3]) + " bcm", (D.gerd.pct_full != null ? D.gerd.pct_full + "% full · " : "") + "level " + f1(s[2]) + " m"],
      ["Released from GERD, " + lab(br[0]), f2(br[4]) + " bcm", "Computed: inflow − evaporation − storage change"],
    ].map((k) => `<div class="kpi"><div class="k">${esc(k[0])}</div><div class="v">${k[1]}</div><div class="n">${esc(k[2])}</div></div>`).join("");
    $("bsUpd").textContent = "Rain to " + D.F.chirps_to + " · storage to " + lab(s[0]);
  }

  function anomColor(p) {
    if (p == null || isNaN(p)) return "#888";
    const st = [[50, "#b35806"], [75, "#f1a340"], [90, "#fee0b6"], [110, "#d8daeb"], [125, "#998ec3"], [1e9, "#542788"]];
    for (const [t, c] of st) if (p < t) return c;
    return "#542788";
  }

  function setTiles() {
    if (!G.map || G.kit) return;
    if (G.tiles) G.map.removeLayer(G.tiles);
    const dark = document.documentElement.getAttribute("data-theme") === "dark";
    G.tiles = L.layerGroup([
      L.tileLayer(ESRI + `Canvas/World_${dark ? "Dark" : "Light"}_Gray_Base/MapServer/tile/{z}/{y}/{x}`, { attribution: "Tiles &copy; Esri — Esri, HERE, Garmin, OpenStreetMap", maxZoom: 16 }),
      L.tileLayer(ESRI + `Canvas/World_${dark ? "Dark" : "Light"}_Gray_Reference/MapServer/tile/{z}/{y}/{x}`, { maxZoom: 16 })]).addTo(G.map);
    G.tiles.eachLayer((l) => l.bringToBack());
  }

  function drawMap(D) {
    if (!G.map) {
      G.map = L.map("bsMap", { zoomControl: false, zoomSnap: 0.25 });
      window._map = G.map;
      L.control.zoom({ position: "bottomleft" }).addTo(G.map);
      L.control.scale({ imperial: false, position: "bottomleft" }).addTo(G.map);
      const pts = []; D.F.zones.forEach((z) => z.outline.forEach((p) => p[0].forEach((c) => pts.push([c[1], c[0]]))));
      G.map.fitBounds(L.latLngBounds(pts), { paddingTopLeft: [70, 190], paddingBottomRight: [40, 80] });
      G.kit = window.NRMMap ? NRMMap.attach(G.map, { kmlFile: "abay-basin", kmlName: "Flow points", kmlExtra: () => D.M.nodes.map((x) => ({ name: x.name, lat: x.lat, lon: x.lon, desc: x.kind + "; catchment " + x.up_area_km2 + " km2; normal year " + f1(x.normYear) + " bcm" })), fullEl: document.querySelector(".fm-shell") }) : null;
      window._kit = G.kit;
      G.map.on("nrmbase", () => drawMap(G.D));
      setTiles();
    }
    if (G.zoneLayer) G.map.removeLayer(G.zoneLayer);
    const i = +$("bsMonth").value, mo = +D.months[i].slice(5) - 1;
    const grp = L.layerGroup(), shade = $("bsShade").checked, img = G.kit && G.kit.kind() !== "map";
    D.F.zones.forEach((z) => {
      const p = (100 * z.rain_mm[i]) / (z.rainNorm[mo] || 1), low = z.rainNorm[mo] < 10;
      z.outline.forEach((poly) => {
        L.polygon(poly.map((ring) => ring.map((c) => [c[1], c[0]])), {
          color: img ? "#ffffff" : css("--text-muted"), weight: img ? 1.4 : 1, opacity: img ? 0.85 : 1, dashArray: "4 4", fillColor: anomColor(p), fillOpacity: shade && !low ? 0.4 : 0
        }).bindTooltip(`<b>${esc(z.name)}</b> area<br>Rain ${f1(z.rain_mm[i])} mm · normal ${f1(z.rainNorm[mo])} mm` + (low ? "<br>(dry month: % not shown)" : `<br>${Math.round(p)}% of normal`), { className: "bs-tip", sticky: true }).addTo(grp);
      });
    });
    if (G.rivers) {
      const qmax = Math.max(...G.rivers.lines.map((l) => l.q)), rc = img ? "#5fd4ff" : document.documentElement.getAttribute("data-theme") === "dark" ? "#4cc3e6" : "#1f6fb2";
      G.rivers.lines.slice().sort((a, b) => a.q - b.q).forEach((l) => {
        L.polyline(l.c.map((c) => [c[1], c[0]]), { color: rc, weight: 1 + 8 * Math.sqrt(l.q / qmax), opacity: 0.95, lineCap: "round", interactive: l.q > 30 })
          .bindTooltip(`Mean flow ${Math.round(l.q).toLocaleString("en")} m³/s · upstream ${l.up.toLocaleString("en")} km²`, { className: "bs-tip", sticky: true }).addTo(grp);
      });
    }
    D.M.nodes.forEach((x) => {
      const prop = x.kind === "proposed";
      const r = D.S[x.key === "arjo" ? "arjo_didessa" : x.key];
      const pct = r && r.pct_full != null ? r.pct_full + "% full" : "";
      L.circleMarker([x.lat, x.lon], {
        radius: x.key === "gerd" ? 10 : 7, weight: 2, color: prop ? "#f59e42" : "#fff", dashArray: prop ? "4 3" : null,
        fillColor: prop ? "transparent" : x.kind === "lake" ? "#4cc3e6" : css("--series-1"), fillOpacity: prop ? 0 : 0.9
      }).bindTooltip(`<b>${esc(x.name)}</b>${prop ? " (proposed)" : ""}${pct ? " · " + pct : ""}<br><span class="bs-tq">${f2(x.flow_bcm[i])} bcm natural flow</span>`,
        { className: "bs-tip bs-lbl", permanent: true, direction: LBL[x.key] || "right", offset: OFF[LBL[x.key] || "right"] }).addTo(grp);
    });
    G.zoneLayer = grp.addTo(G.map);
    $("bsMapLeg").innerHTML = [["< 50%", "#b35806"], ["50–75", "#f1a340"], ["75–90", "#fee0b6"], ["90–110", "#d8daeb"], ["110–125", "#998ec3"], ["> 125%", "#542788"]]
      .map((c) => `<span><i style="background:${c[1]};border-radius:2px"></i>Rain ${c[0]}</span>`).join("") +
      `<span><i style="border:2px dashed #f59e42;background:transparent"></i>Proposed dam</span>` +
      `<span><i style="background:${css("--series-1")}"></i>Dam or flow point</span>` +
      (G.rivers ? `<span><i style="background:#1f6fb2;height:5px;width:18px;border-radius:2px"></i>River: width = long-term mean flow</span>` : "") +
      `<span><i style="border:1.5px dashed #8a97a6;background:transparent;border-radius:2px"></i>Sub-basin</span>`;
    $("bsMapLeg").querySelectorAll("span").forEach((e, k) => { if (k < 6) e.style.display = shade ? "" : "none"; });
  }

  function flowChart(D) {
    const rows = D.M.gerd_balance.rows;
    const x = rows.map((r) => r[0] + "-15"), inflow = rows.map((r) => r[1]), rel = rows.map((r) => r[4]), dS = rows.map((r) => r[3]);
    Plotly.react("bsFlow", [
      { x, y: dS.map((v) => (v > 0 ? v : 0)), type: "bar", name: "Stored", marker: { color: css("--series-2"), opacity: 0.45 }, hovertemplate: "%{y:.2f} bcm" },
      { x, y: inflow, type: "scatter", mode: "lines", name: "Natural inflow", line: { color: css("--band-line"), width: 2, dash: "dot" }, hovertemplate: "%{y:.2f} bcm" },
      { x, y: rel, type: "scatter", mode: "lines", name: "Released", line: { color: css("--series-1"), width: 2.5 }, hovertemplate: "%{y:.2f} bcm" },
    ], layout({ yaxis: { title: { text: "bcm per month" }, gridcolor: css("--grid"), zeroline: false } }), PCONF);
    // this water year (from July)
    const last = rows[rows.length - 1][0], wy = (+last.slice(5) >= 7 ? +last.slice(0, 4) : +last.slice(0, 4) - 1) + "-07";
    const sel = rows.filter((r) => r[0] >= wy);
    const sum = (k) => sel.reduce((a, r) => a + r[k], 0);
    $("bsHeld").innerHTML = `Since ${lab(wy)}: natural inflow <b>${f1(sum(1))} bcm</b>, released <b>${f1(sum(4))} bcm</b>, ` +
      `kept in the lake <b>${f1(sum(3))} bcm</b> and lost to evaporation <b>${f1(sum(2))} bcm</b>.`;
  }

  function nodeTable(D) {
    const last = D.n - 1, cm = +D.months[last].slice(5) - 1;
    const kind = { dam: "Dam", lake: "Lake outlet", proposed: "Proposed dam" };
    const rows = D.M.nodes.slice().sort((a, b) => a.up_area_km2 - b.up_area_km2);
    $("bsNodes").querySelector("tbody").innerHTML = rows.map((x) => {
      const q = x.flow_bcm[last], y12 = x.flow_bcm.slice(-12).reduce((a, b) => a + b, 0);
      return `<tr><td>${esc(x.name)}</td><td>${kind[x.kind] || ""}</td><td class="r">${x.up_area_km2.toLocaleString("en")}</td>` +
        `<td class="r">${f2(q)}</td><td class="r">${Math.round((100 * q) / x.norm[cm])}%</td><td class="r">${f1(y12)}</td><td class="r">${f1(x.normYear)}</td></tr>`;
    }).join("");
  }

  function storeBars(D) {
    const list = [["gerd", "GERD"], ["arjo_didessa", "Arjo Didessa"], ["fincha", "Fincha"]];
    $("bsStore").innerHTML = list.map(([k, nm]) => {
      const r = D.S[k]; if (!r) return "";
      const s = r.series[r.series.length - 1], capb = r.capacity_bcm;
      const w = capb ? Math.min(100, (100 * s[3]) / capb) : 0;
      return `<div class="bs-bar"><span>${nm}</span><span class="tr"><i style="width:${w}%"></i></span><span class="v">${f2(s[3])} bcm${capb ? " of " + capb : ""}</span></div>`;
    }).join("") + D.M.nodes.filter((x) => x.kind === "proposed").map((x) => {
      const id = (NEW.find((a) => a[0] === x.key) || [])[1], c = D.cap[id];
      return `<div class="bs-bar"><span>${esc(x.name)}</span><span class="tr"></span><span class="v">planned ${c ? f1(c / 1000) + " bcm" : "–"}</span></div>`;
    }).join("");
  }

  // ---------- scenarios ----------
  function yearFlows(D, key, y) {
    const out = [];
    for (let mo = 1; mo <= 12; mo++) {
      const i = D.months.indexOf(y + "-" + String(mo).padStart(2, "0"));
      out.push(i >= 0 ? D.node[key].flow_bcm[i] : NaN);
    }
    return out;
  }

  function hydroSeq(D, kind, year, H, m0) {
    // returns {key: [H monthly bcm]} for the GERD node and the new-dam nodes, natural flow
    const keys = ["gerd"].concat(NEW.map((a) => a[0]));
    const seq = {}; keys.forEach((k) => (seq[k] = []));
    const sy = D.M.scenario_years;
    if (kind === "dry5") {
      let y = +sy.dry5.start, mo = m0;
      for (let t = 0; t < H; t++) {
        keys.forEach((k) => seq[k].push(yearFlows(D, k, y)[mo - 1]));
        mo++; if (mo === 13) { mo = 1; y++; if (y > +sy.dry5.start + 4) y = +sy.dry5.start; }
      }
    } else {
      const y = kind === "year" ? year : sy[kind].year;
      keys.forEach((k) => { const yf = yearFlows(D, k, y); for (let t = 0; t < H; t++) seq[k].push(yf[(m0 - 1 + t) % 12]); });
    }
    return seq;
  }

  function simulate(D, o) {
    const g = D.gerd, s0 = g.series[g.series.length - 1], tbl = D.tbl;
    const m0 = (+s0[0].slice(5) % 12) + 1, y0 = +s0[0].slice(0, 4) + (m0 === 1 ? 1 : 0);
    const H = o.hy === "dry5" ? 60 : 24;
    const seq = hydroSeq(D, o.hy, o.year, H, m0);
    const capG = Math.min(g.capacity_bcm, interp(640, tbl.h, tbl.v)), ev = D.zone.gerd.netEvap;
    // new dams: capture from their node's flow (after captures upstream), Jul-Oct, cap/N per year
    const dams = NEW.filter((a) => o.newDams.includes(a[0])).map((a) => ({ key: a[0], cap: (D.cap[a[1]] || 0) / 1000, stored: 0 }));
    const order = ["karadobi", "beko", "mandaya"];
    let S = s0[3];
    const lv = [], rel = [], dates = [];
    let held = 0, yrFill = {};
    const obsRel = obsPattern(D);
    for (let t = 0; t < H; t++) {
      const mo = ((m0 - 1 + t) % 12) + 1, yr = y0 + Math.floor((m0 - 1 + t) / 12);
      let upCap = 0;
      order.forEach((k) => {
        const d = dams.find((x) => x.key === k); if (!d) return;
        const avail = Math.max(seq[k][t] - upCap, 0);
        let take = 0;
        if (mo >= 7 && mo <= 10 && d.stored < d.cap) {
          const kk = k + yr; yrFill[kk] = yrFill[kk] || 0;
          const room = Math.min(d.cap / o.fillYrs - yrFill[kk], d.cap - d.stored);
          take = Math.max(0, Math.min(room, 0.5 * avail, d.cap / o.fillYrs / 4 * 1.5));
          yrFill[kk] += take; d.stored += take;
        }
        upCap += take;
      });
      held = dams.reduce((a, d) => a + d.stored, 0);
      const inflow = Math.max(seq.gerd[t] - upCap, 0);
      const area = interp(S, tbl.v, tbl.a);
      const evap = (ev[mo - 1] * area) / 1e6;
      let r;
      if (o.rule === "fixed") r = o.fixBcm / 12;
      else if (o.rule === "observed") r = obsRel[mo - 1];
      else r = S >= capG - 0.01 ? Math.max(inflow - evap, o.minBcm) : o.minBcm;
      let Sn = S + inflow - evap - r;
      if (Sn > capG) { r += Sn - capG; Sn = capG; }
      if (Sn < 0) { r = Math.max(r + Sn, 0); Sn = 0; }
      S = Sn;
      lv.push(interp(S, tbl.v, tbl.h)); rel.push(r);
      dates.push(yr + "-" + String(mo).padStart(2, "0") + "-15");
    }
    // natural flow (no GERD, no new dams) per 12-month block
    const nat = seq.gerd, yearsR = [], yearsN = [];
    for (let b = 0; b + 12 <= H; b += 12) {
      yearsR.push(rel.slice(b, b + 12).reduce((a, c) => a + c, 0));
      yearsN.push(nat.slice(b, b + 12).reduce((a, c) => a + c, 0));
    }
    return { dates, lv, rel, yearsR, yearsN, held, H, start: dates[0] };
  }

  function obsPattern(D) {
    const rows = D.M.gerd_balance.rows.slice(-24), out = [];
    for (let mo = 1; mo <= 12; mo++) {
      const v = rows.filter((r) => +r[0].slice(5) === mo).map((r) => r[4]);
      out.push(v.length ? v.reduce((a, b) => a + b, 0) / v.length : 0);
    }
    return out;
  }

  function readOpts(D) {
    const hy = document.querySelector('input[name="hy"]:checked').value;
    return {
      hy, year: +$("hyYear").value, rule: $("rule").value, fixBcm: +$("fixBcm").value || 0, minBcm: +$("minBcm").value || 0,
      fillYrs: +$("fillYrs").value, newDams: [...document.querySelectorAll(".nd:checked")].map((e) => e.value)
    };
  }

  function optName(D, o) {
    const sy = D.M.scenario_years;
    const h = { dry: "Dry (" + sy.dry.year + ")", median: "Median (" + sy.median.year + ")", wet: "Wet (" + sy.wet.year + ")", year: "Repeat " + o.year, dry5: "Dry run " + sy.dry5.start + "–" + (+sy.dry5.start + 4) }[o.hy];
    const r = { observed: "observed rule", fixed: "fixed " + o.fixBcm + " bcm/yr", fill: "fill first, min " + o.minBcm }[o.rule];
    const nd = o.newDams.length ? o.newDams.map((k) => NEW.find((a) => a[0] === k)[2]).join(" + ") + " (" + o.fillYrs + " yr)" : "no new dams";
    return h + " · " + r + " · " + nd;
  }

  function runScen(D) {
    const o = readOpts(D);
    const cur = simulate(D, o);
    const band = ["dry", "wet"].map((h) => simulate(D, Object.assign({}, o, { hy: h })));
    const H = cur.H, b0 = band[0], b1 = band[1];
    const dates = cur.dates, n = Math.min(H, 24);
    const lo = [], hi = [];
    for (let t = 0; t < b0.lv.length; t++) { lo.push(Math.min(b0.lv[t], b1.lv[t])); hi.push(Math.max(b0.lv[t], b1.lv[t])); }
    const bd = b0.dates;
    $("lvTitle").textContent = "GERD level, next " + (H / 12) + " years";
    Plotly.react("scLevel", [
      { x: bd, y: hi, type: "scatter", mode: "lines", line: { width: 0 }, hoverinfo: "skip" },
      { x: bd, y: lo, type: "scatter", mode: "lines", line: { width: 0 }, fill: "tonexty", fillcolor: "rgba(76,195,230,.18)", name: "Dry–wet band", hovertemplate: "%{y:.1f} m" },
      { x: dates, y: cur.lv, type: "scatter", mode: "lines", line: { color: css("--series-1"), width: 3 }, name: "Scenario", hovertemplate: "%{y:.1f} m" },
      { x: [dates[0], dates[dates.length - 1]], y: [640, 640], type: "scatter", mode: "lines", line: { color: css("--series-2"), dash: "dash", width: 1.5 }, name: "Full supply 640 m", hoverinfo: "skip" },
    ], layout({ yaxis: { title: { text: "m above sea level" }, gridcolor: css("--grid"), zeroline: false } }), PCONF);
    const yl = cur.yearsR.map((_, i) => "Year " + (i + 1));
    Plotly.react("scYear", [
      { x: yl, y: cur.yearsN, type: "bar", name: "Natural", marker: { color: css("--band-line") }, hovertemplate: "%{y:.1f} bcm" },
      { x: yl, y: cur.yearsR, type: "bar", name: "Scenario", marker: { color: css("--series-1") }, hovertemplate: "%{y:.1f} bcm" },
    ], layout({ barmode: "group", showlegend: true, legend: { orientation: "h", y: -0.2, x: 0 }, yaxis: { title: { text: "bcm per year" }, gridcolor: css("--grid"), zeroline: false } }), PCONF);
    G.last = { name: optName(D, o), cur };
    $("scNote").textContent = "Starts " + lab(cur.start.slice(0, 7)) + " from the latest satellite storage (" + f1(D.gerd.series[D.gerd.series.length - 1][3]) + " bcm). " +
      "Rough monthly water balance, not an operating model: new dams take up to half the July–October flow at their site until their yearly share is in; evaporation from new lakes is not counted.";
  }

  function saveScen() {
    if (!G.last) return;
    const c = G.last.cur, mean = (a) => a.reduce((x, y) => x + y, 0) / a.length;
    G.saved.push({ name: G.last.name, end: c.lv[c.lv.length - 1], flow: mean(c.yearsR), nat: mean(c.yearsN), low: Math.min(...c.rel), held: c.held });
    try { localStorage.setItem("basin-scen-v1", JSON.stringify(G.saved)); } catch (e) {}
    scTable();
  }

  function scTable() {
    $("scTab").querySelector("tbody").innerHTML = G.saved.length ? G.saved.map((s) =>
      `<tr><td>${esc(s.name)}</td><td class="r">${f1(s.end)}</td><td class="r">${f1(s.flow)}</td><td class="r">${f1(s.nat)}</td>` +
      `<td class="r">${s.flow - s.nat >= 0 ? "+" : ""}${Math.round((100 * (s.flow - s.nat)) / s.nat)}%</td><td class="r">${f2(s.low)}</td><td class="r">${f1(s.held)}</td></tr>`).join("")
      : `<tr><td colspan="7" class="note">Run a scenario, then "Save to table" to compare.</td></tr>`;
  }

  function scenSetup(D) {
    const sy = D.M.scenario_years;
    $("lbDry").textContent = `Dry year (${sy.dry.year}, ${sy.dry.bcm} bcm)`;
    $("lbMed").textContent = `Median year (${sy.median.year}, ${sy.median.bcm} bcm)`;
    $("lbWet").textContent = `Wet year (${sy.wet.year}, ${sy.wet.bcm} bcm)`;
    $("lbDry5").textContent = `Driest 5 years in a row (${sy.dry5.start}–${+sy.dry5.start + 4}, ${sy.dry5.mean_bcm} bcm/yr)`;
    const ys = Object.keys(D.M.gerd_yearly_bcm).sort();
    $("hyYear").innerHTML = ys.map((y) => `<option value="${y}"${y === "1984" ? " selected" : ""}>${y} (${D.M.gerd_yearly_bcm[y]} bcm)</option>`).join("");
    $("newDams").innerHTML = NEW.map(([k, id, nm]) => {
      const c = D.cap[id];
      return `<label><input type="checkbox" class="nd" value="${k}"> ${nm} <span class="note">(${c ? f1(c / 1000) + " bcm" : "?"})</span></label>`;
    }).join("");
    const rows = D.M.gerd_balance.rows.slice(-12);
    $("fixBcm").value = (Math.round(rows.reduce((a, r) => a + r[4], 0) * 2) / 2).toFixed(1);
    const lowR = D.M.gerd_balance.rows.slice(-24).map((r) => r[4]).sort((a, b) => a - b);
    $("minBcm").value = Math.max(0, lowR[Math.floor(lowR.length * 0.2)]).toFixed(1);
    const sync = () => { $("fixWrap").hidden = $("rule").value !== "fixed"; $("minWrap").hidden = $("rule").value !== "fill"; };
    $("rule").onchange = sync; sync();
    $("runBtn").onclick = () => runScen(D);
    $("saveBtn").onclick = saveScen;
    $("clrBtn").onclick = () => { G.saved = []; try { localStorage.removeItem("basin-scen-v1"); } catch (e) {} scTable(); };
    try { G.saved = JSON.parse(localStorage.getItem("basin-scen-v1") || "[]"); } catch (e) { G.saved = []; }
    scTable();
  }

  function methods(D) {
    const c = D.M.calibration, p = D.M.params;
    $("bsMethods").innerHTML = [
      `<b>Sub-basins.</b> The basin above GERD (${D.node.gerd.up_area_km2.toLocaleString("en")} km²) is split at Lake Tana's outlet, Fincha, Arjo Didessa, and the proposed Karadobi, Beko Abo and Upper Mandaya sites, from HydroBASINS level 12.`,
      `<b>Rain and evaporation.</b> CHIRPS monthly rain (to ${esc(D.F.chirps_to)}) and TerraClimate potential evaporation (to ${esc(D.F.terraclimate_to)}; later months use the 1991–2020 mean of that month).`,
      `<b>Natural flow.</b> GR2M monthly rainfall–runoff model, one parameter set for every sub-basin (x1 = ${p.x1_mm} mm, x2 = ${p.x2}), summed down the river. Existing dams upstream (Fincha, Arjo Didessa, the Tana weir) are not taken out, so this is the flow without any dam. Evaporation from Lake Tana itself is not modelled, so flow at its outlet comes out high.`,
      `<b>Calibration is provisional.</b> The two parameters were set so that the model's 1981–2010 mean month matches the Blue Nile at Roseires 1912–1982 (GRDC 1663800): fit of the 12 monthly means ${c.regime_nse} (1 = perfect), mean year ${c.model_mean_annual_bcm} vs ${c.gauge_mean_annual_bcm} bcm. Dry-season months come out lower than the gauge. It is a match of the average year, not of each year; a fit to gauged monthly flows will replace it.`,
      `<b>GERD release.</b> Natural inflow − net evaporation from the lake (evaporation minus rain on the lake area) − storage change from tab 2. Storage noise of ±1–2 bcm in a month passes straight into the release.`,
      `<b>Scenarios.</b> A simple monthly water balance from the latest satellite storage: dry, median and wet years are the model years nearest the 10th, 50th and 90th percentile of yearly inflow (1981–2025). Planned capacities: ministry dam list. Not an operating model of any dam.`,
    ].map((t) => `<li>${t}</li>`).join("");
  }

  function views() {
    // scenarios run the first time their tab is opened
    $("tab-scen").addEventListener("click", () => { history.replaceState(null, "", "#scenarios"); if (!G.ran) { G.ran = true; runScen(G.D); } });
    if (location.hash === "#scenarios" && window.NRM_OPEN) { NRM_OPEN("scen"); G.ran = true; runScen(G.D); }
  }

  // ---------- totals for a period ----------
  function cumSetup(D) {
    const opts = D.months.map((m, i) => `<option value="${i}">${lab(m)}</option>`).join("");
    $("cFrom").innerHTML = opts; $("cTo").innerHTML = opts;
    const last = D.n - 1, lm = D.months[last], wy = (+lm.slice(5) >= 7 ? +lm.slice(0, 4) : +lm.slice(0, 4) - 1) + "-07";
    $("cFrom").value = String(Math.max(0, D.months.indexOf(wy))); $("cTo").value = String(last);
    $("cPt").innerHTML = D.M.nodes.slice().sort((a, b) => b.up_area_km2 - a.up_area_km2).map((x) => `<option value="${x.key}">${esc(x.name)}</option>`).join("");
    $("cPt").value = "gerd";
    const quick = [["This water year (from July)", wy], ["Last 12 months", D.months[Math.max(0, last - 11)]], ["Since GERD storage began", (D.M.gerd_balance.rows[0] || [D.months[0]])[0]]];
    $("cQuick").innerHTML = "Quick: " + quick.map((q, k) => `<button type="button" class="bs-quick" data-q="${k}">${esc(q[0])}</button>`).join("");
    $("cQuick").querySelectorAll("[data-q]").forEach((b) => (b.onclick = () => { const i = D.months.indexOf(quick[+b.dataset.q][1]); if (i >= 0) { $("cFrom").value = String(i); $("cTo").value = String(last); cumul(D); } }));
    ["cFrom", "cTo", "cPt"].forEach((id) => ($(id).onchange = () => cumul(D)));
    cumul(D);
  }
  function cumul(D) {
    let a = +$("cFrom").value, b = +$("cTo").value; if (a > b) [a, b] = [b, a];
    const ms = D.months.slice(a, b + 1), n = ms.length, key = $("cPt").value, x = D.node[key];
    const normOf = (nd) => ms.reduce((t, m) => t + nd.norm[+m.slice(5) - 1], 0);
    const sumOf = (nd) => nd.flow_bcm.slice(a, b + 1).reduce((t, v) => t + v, 0);
    const q = sumOf(x), nq = normOf(x);
    let txt = `<b>${esc(x.name)}</b>, ${lab(ms[0])} to ${lab(ms[n - 1])} (${n} month${n > 1 ? "s" : ""}): natural flow <b>${f1(q)} bcm</b>, normal for the same months ${f1(nq)} bcm (<b>${Math.round((100 * q) / nq)}%</b>).`;
    // GERD water balance where satellite storage exists
    const rows = D.M.gerd_balance.rows.filter((r) => r[0] >= ms[0] && r[0] <= ms[n - 1]);
    let bal = null;
    if (key === "gerd" && rows.length) {
      const S = (k) => rows.reduce((t, r) => t + r[k], 0);
      bal = { inflow: S(1), evap: S(2), dS: S(3), rel: S(4), from: rows[0][0], to: rows[rows.length - 1][0] };
      txt += ` At GERD, ${lab(bal.from)} to ${lab(bal.to)}: released <b>${f1(bal.rel)} bcm</b>, kept in the lake <b>${f1(bal.dS)} bcm</b>, lost to evaporation <b>${f1(bal.evap)} bcm</b>.` +
        (rows.length < n ? ` (Storage from satellites covers ${rows.length} of these months.)` : "");
    }
    $("cSum").innerHTML = txt;
    // cumulative chart
    const X = ms.map((m) => m + "-15"); let c = 0, cn = 0;
    const cq = x.flow_bcm.slice(a, b + 1).map((v) => (c += v)), cnorm = ms.map((m) => (cn += x.norm[+m.slice(5) - 1]));
    const tr = [
      { x: X, y: cnorm, type: "scatter", mode: "lines", name: "Normal, added up", line: { color: css("--band-line"), width: 2, dash: "dot" }, hovertemplate: "%{y:.1f} bcm" },
      { x: X, y: cq, type: "scatter", mode: "lines", name: "Natural flow, added up", line: { color: css("--series-1"), width: 2.5 }, hovertemplate: "%{y:.1f} bcm" }];
    const leg = [["Natural flow, added up", css("--series-1"), ""], ["Normal for the same months, added up", css("--band-line"), "dashed"]];
    if (bal) {
      const RX = rows.map((r) => r[0] + "-15"); let cr = 0, cs = 0;
      tr.push({ x: RX, y: rows.map((r) => (cr += r[4])), type: "scatter", mode: "lines", name: "Released, added up", line: { color: css("--series-2"), width: 2.5 }, hovertemplate: "%{y:.1f} bcm" });
      tr.push({ x: RX, y: rows.map((r) => (cs += r[3])), type: "scatter", mode: "lines", name: "Kept in the lake, added up", line: { color: "#8b5cf6", width: 2 }, hovertemplate: "%{y:.1f} bcm" });
      leg.push(["GERD release, added up", css("--series-2"), ""], ["Kept in GERD, added up", "#8b5cf6", ""]);
    }
    Plotly.react("cChart", tr, layout({ yaxis: { title: { text: "bcm since " + lab(ms[0]) }, gridcolor: css("--grid"), zeroline: false } }), PCONF);
    $("cLeg").innerHTML = leg.map((l) => `<span><i class="sw" style="background:${l[1]}${l[2] ? ";opacity:.7" : ""}"></i>${esc(l[0])}</span>`).join("");
    // every point for the same period
    $("cTab").querySelector("tbody").innerHTML = D.M.nodes.slice().sort((p, r) => p.up_area_km2 - r.up_area_km2).map((nd) => {
      const v = sumOf(nd), w = normOf(nd);
      return `<tr${nd.key === key ? ' style="font-weight:600"' : ""}><td>${esc(nd.name)}</td><td class="r">${f1(v)}</td><td class="r">${f1(w)}</td><td class="r">${Math.round((100 * v) / w)}%</td></tr>`;
    }).join("");
  }

  function renderAll() {
    const D = G.D; if (!D) return;
    setTiles(); drawMap(D); flowChart(D); cumul(D);
    if (G.ran) runScen(D);
  }
  window.setTiles = setTiles;
  window.renderAll = renderAll;

  const opt = (u) => fetch(u + "?v=" + V).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  Promise.all(["data/basin/abay_flow.json", "data/basin/abay_forcing.json", "data/vgauge/summary.json", "data/dams/proposed.json"]
    .map((u) => fetch(u + "?v=" + V).then((r) => { if (!r.ok) throw new Error(u + " " + r.status); return r.json(); })).concat([opt("data/basin/abay_rivers.json")]))
    .then(([M, F, Sm, P, Rv]) => {
      G.rivers = Rv;
      const S = {}; Sm.reservoirs.forEach((r) => (S[r.key] = r));
      const D = (G.D = prep(M, F, S, P));
      $("bsMonth").innerHTML = D.months.slice(-24).map((m, k) => `<option value="${D.n - 24 + k}">${lab(m)}</option>`).reverse().join("");
      $("bsMonth").onchange = () => drawMap(D);
      $("bsShade").onchange = () => drawMap(D);
      kpis(D); drawMap(D); flowChart(D); nodeTable(D); storeBars(D); scenSetup(D); methods(D); cumSetup(D); views();
    })
    .catch((e) => { $("bsKpis").innerHTML = `<div class="kpi">Could not load data: ${esc(e.message)}</div>`; });
})();
