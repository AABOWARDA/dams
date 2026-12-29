// Reservoir storage section (virtual gauges) for the Lakes & reservoirs tab.
// Reads data/vgauge/summary.json (built by analysis/vgauge_summary.py) and draws:
// map of reservoirs (outline + circle sized by capacity, coloured by % full), the selected reservoir's panel
// (facts, level through the year, history, level-storage table) and a table of all reservoirs.
(function () {
  const $ = (id) => document.getElementById(id);
  const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  const fmt = (x, d = 1) => (x == null || isNaN(x)) ? "–" : x.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const pctCol = (p) => p == null ? "#9aa1ab" : p >= 85 ? "#2b8fd6" : p >= 70 ? "#4cc3e6" : p >= 50 ? "#f6b443" : "#f97362";
  const ym = (s) => { const [y, m] = s.split("-").map(Number); return { y, m }; };
  const monthName = (s) => { const { y, m } = ym(s); return `${MON[m - 1]} ${y}`; };
  const ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/";
  const PCONF = { displaylogo: false, responsive: true, modeBarButtonsToRemove: ["select2d", "lasso2d", "autoScale2d"] };
  const S = { data: null, sel: null, tab: "season", map: null, tiles: null, layers: {} };

  function layout(extra) {
    return Object.assign({
      margin: { l: 56, r: 12, t: 8, b: 36 }, paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
      font: { family: "Inter,system-ui,sans-serif", size: 12, color: css("--text-secondary") },
      xaxis: { gridcolor: css("--grid"), linecolor: css("--axis"), zeroline: false },
      yaxis: { gridcolor: css("--grid"), linecolor: css("--axis"), zeroline: false },
      hoverlabel: { bgcolor: css("--surface-1"), bordercolor: css("--border"), font: { color: css("--text-primary") } },
      showlegend: true, legend: { orientation: "h", y: -0.18, x: 0 }, hovermode: "x unified"
    }, extra || {});
  }

  // ---------- derived numbers ----------
  function info(r) {
    const s = r.series.filter((x) => x[2] != null), last = s[s.length - 1], prev = s[s.length - 2];
    const { y, m } = ym(last[0]);
    const yago = s.find((x) => x[0] === `${y - 1}-${String(m).padStart(2, "0")}`);
    const pm = prev ? ym(prev[0]) : null;
    const consecutive = pm && ((pm.y === y && pm.m === m - 1) || (pm.y === y - 1 && pm.m === 12 && m === 1));
    return {
      last, prev, yago, consecutive,
      level: last[2], vol: last[3], area: last[1],
      dvol: prev ? last[3] - prev[3] : null, dlev: prev ? last[2] - prev[2] : null,
      pct: r.pct_full
    };
  }
  const arrow = (dv, unit, d) => dv == null ? "–" :
    `<span class="${dv >= 0 ? "vg-up" : "vg-down"}">${dv >= 0 ? "▲" : "▼"} ${fmt(Math.abs(dv), d)} ${unit}</span>`;

  // ---------- map ----------
  function setTiles() {
    if (!S.map || S.kit) return;
    if (S.tiles) S.tiles.forEach((t) => S.map.removeLayer(t));
    const dark = document.documentElement.getAttribute("data-theme") === "dark";
    const base = L.tileLayer(ESRI + `Canvas/World_${dark ? "Dark" : "Light"}_Gray_Base/MapServer/tile/{z}/{y}/{x}`, { attribution: "Tiles &copy; Esri", maxZoom: 16 });
    const ref = L.tileLayer(ESRI + `Canvas/World_${dark ? "Dark" : "Light"}_Gray_Reference/MapServer/tile/{z}/{y}/{x}`, { maxZoom: 16 });
    base.addTo(S.map); ref.addTo(S.map); S.tiles = [base, ref];
  }
  function renderMap(fit) {
    if (!S.map) {
      S.map = L.map("vgmap", { scrollWheelZoom: document.body.classList.contains("nrm-full"), zoomControl: true });
      window._map = S.map;
      S.kit = window.NRMMap ? NRMMap.attach(S.map, { kmlExtra: () => S.data.reservoirs.filter((r) => r.dam).map((r) => ({ name: r.name, lat: r.dam[0], lon: r.dam[1] })), kmlName: "Reservoirs", kmlFile: "reservoirs" }) : null;
      setTiles();
    }
    Object.values(S.layers).forEach((l) => S.map.removeLayer(l));
    S.layers = {};
    const bounds = [];
    S.data.reservoirs.forEach((r) => {
      const it = info(r), col = pctCol(it.pct), sel = r.key === S.sel;
      const grp = L.layerGroup();
      if (r.outline) {
        L.geoJSON(r.outline, { style: { color: col, weight: sel ? 2.5 : 1.5, fillColor: col, fillOpacity: sel ? 0.35 : 0.22 } })
          .on("click", (e) => { if (S.kit && S.kit.tool()) S.kit.click(e); else select(r.key); }).addTo(grp);
      }
      if (r.dam) {
        const rad = 6 + 2.6 * Math.sqrt(r.capacity_bcm || 1);
        L.circleMarker([r.dam[0], r.dam[1]], { radius: rad, color: sel ? "#ffffff" : "#0b1220", weight: sel ? 3 : 1.5, fillColor: col, fillOpacity: 0.9 })
          .bindTooltip(`<b>${esc(r.name)}</b><br>${it.pct == null ? "" : it.pct + "% full · "}${fmt(it.vol, 1)} bcm`, { permanent: true, direction: "right", offset: [rad, 0], className: "vg-tip" })
          .on("click", (e) => { if (S.kit && S.kit.tool()) S.kit.click(e); else select(r.key); }).addTo(grp);
        bounds.push([r.dam[0], r.dam[1]]);
      }
      grp.addTo(S.map); S.layers[r.key] = grp;
    });
    if (fit && bounds.length) S.map.fitBounds(L.latLngBounds(bounds).pad(0.25));
  }

  // ---------- selected panel ----------
  function seasonTraces(r) {
    const by = {}; r.series.forEach(([d, , lev]) => { const { y, m } = ym(d); (by[y] = by[y] || {})[m] = lev; });
    const years = Object.keys(by).map(Number).sort();
    const cy = years[years.length - 1], py = cy - 1, since = r.season_since || years[0];
    const ms = [...Array(12).keys()].map((i) => i + 1);
    const lo = [], hi = [], md = [];
    ms.forEach((m) => {
      const v = years.filter((y) => y >= since && y < cy && by[y][m] != null).map((y) => by[y][m]).sort((a, b) => a - b);
      lo.push(v.length ? v[0] : null); hi.push(v.length ? v[v.length - 1] : null); md.push(v.length ? v[Math.floor(v.length / 2)] : null);
    });
    const x = ms.map((m) => MON[m - 1]);
    const tr = [
      { x, y: hi, mode: "lines", line: { width: 0 }, hoverinfo: "skip", showlegend: false },
      { x, y: lo, mode: "lines", line: { width: 0 }, fill: "tonexty", fillcolor: "rgba(76,195,230,0.18)", name: `Range ${since}–${cy - 1}`, hovertemplate: "low %{y:.1f} m<extra></extra>" },
      { x, y: md, mode: "lines", line: { color: css("--band-line"), width: 1, dash: "dot" }, name: "Middle of range", hovertemplate: "middle %{y:.1f} m<extra></extra>" }];
    if (by[py]) tr.push({ x, y: ms.map((m) => by[py][m] ?? null), mode: "lines+markers", line: { color: "#f59e42", width: 1.8, dash: "dash" }, marker: { size: 4 }, name: String(py), hovertemplate: `${py}: %{y:.1f} m<extra></extra>` });
    tr.push({ x, y: ms.map((m) => by[cy][m] ?? null), mode: "lines+markers", line: { color: "#4cc3e6", width: 2.6 }, marker: { size: 6 }, name: String(cy), hovertemplate: `${cy}: %{y:.1f} m<extra></extra>` });
    return tr;
  }
  function aevCalibrated(r) {
    // the table is in the DEM's heights; shift it to the levels shown on the page (level = DEM height - offset)
    const off = r.offset_m || 0, a = r.aev;
    const h0 = a[0][0], at = (h) => { const i = h - h0, k = Math.floor(i), f = i - k; if (k < 0 || k + 1 >= a.length) return null; return [a[k][1] + f * (a[k + 1][1] - a[k][1]), a[k][2] + f * (a[k + 1][2] - a[k][2])]; };
    const lev = r.series.map((s) => s[2]).filter((v) => v != null);
    const lo = Math.floor(Math.min(...lev) - 15), hi = Math.ceil(Math.max(Math.max(...lev), r.fsl || 0) + 5);
    const rows = [];
    for (let h = lo; h <= hi; h++) { const v = at(h + off); if (v) rows.push([h, v[0], v[1]]); }
    return rows;
  }

  function hyQuality(h) {   // same rule as analysis/hypsometry.py, for summaries written before the flag existed
    if (!h) return null; if (h.quality) return h.quality;
    const lv = h.curve.level_m, span = lv[lv.length - 1] - lv[0];
    h.level_span_m = span; return span > 0 && h.level_rmse_m / span <= 0.15 ? "good" : "poor";
  }
  function hyBlock(r) {
    const h = r.hyps; if (!h || !h.series.length) return ""; h.quality = hyQuality(h);
    if (h.quality === "poor") return `<div class="vg-hy"><div class="k">Altimetry method: not reliable here. Sentinel-3 levels span only ${fmt(h.level_span_m, 1)} m while the water area seen at the same level scatters widely (level from area ±${fmt(h.level_rmse_m, 1)} m), so storage change is not shown. The Sentinel-3 levels are on the History chart.</div></div>`;
    const s = h.series, last = s[s.length - 1], prev = s[s.length - 2];
    const ym1 = `${+last[0].slice(0, 4) - 1}${last[0].slice(4)}`, y = s.find((x) => x[0] === ym1);
    const top = h.curve.storage_above_min_bcm[h.curve.storage_above_min_bcm.length - 1];
    return `<div class="vg-hy"><div class="k">Altimetry method (no elevation model needed): storage above the lowest level seen since ${esc(h.altimetry[0][0].slice(0, 4))}</div>
      <div class="vg-hy-row"><span><b>${fmt(last[2], 2)} bcm</b> of a ${fmt(top, 2)} bcm range seen</span>
      <span>last month ${arrow(prev ? last[2] - prev[2] : null, "bcm", 2)}</span><span>12 months ${arrow(y ? last[2] - y[2] : null, "bcm", 2)}</span>
      <span>level ${fmt(last[1], 1)} m</span></div></div>`;
  }
  function renderSel() {
    const r = S.data.reservoirs.find((x) => x.key === S.sel), it = info(r);
    const cap = r.capacity_bcm;
    const calib = r.has_altimetry && r.offset_n >= 6
      ? `Levels are tied to satellite altimetry (DAHITI): over ${r.check ? r.check.n : r.offset_n} months they agree within ±${fmt(r.check ? r.check.spread_m : r.offset_spread_m, 1)} m.`
      : "No altimetry here to check the level against: level from the water area and the elevation table only.";
    const srcs = { both: 0, radar: 0, optical: 0 }; r.series.filter((x) => x[2] != null).forEach((x) => srcs[x[4] || "optical"]++);
    const floorNote = r.table_floor_m != null ? ` Built in ${r.built}, before the elevation model was flown (Feb 2000): it shows the lake surface at about ${fmt(r.table_floor_m, 0)} m, not the bed, so storage counts only the water above that level and months with the water below it are left blank.` : "";
    const srcNote = `Monthly level is the average of Sentinel-1 radar (sees through cloud) and Sentinel-2 optical (Dynamic World) water area: ${srcs.both} months from both, ${srcs.radar} radar only, ${srcs.optical} optical only.`;
    $("vgsel").innerHTML = `
      <div class="vg-sel-head">
        <div><div class="nm">${esc(r.name)}</div><div class="en">${esc(r.country)} · ${esc(r.river)}${r.fsl ? ` · full supply level ${r.fsl} m` : ""}${cap ? ` · capacity ${fmt(cap, cap >= 20 ? 0 : 1)} bcm (${esc(r.capacity_source)})` : ""}</div></div>
        <div class="en">${monthName(it.last[0])}</div>
      </div>
      <div class="vg-facts">
        <div><div class="k">Water level</div><div class="v">${fmt(it.level, 1)} m</div><div class="s">${r.fsl ? `${fmt(it.level - r.fsl, 1)} m from full supply` : "&nbsp;"}</div></div>
        <div><div class="k">Storage</div><div class="v">${fmt(it.vol, 1)} bcm</div><div class="s">${fmt(it.area, 0)} km² of water</div></div>
        <div><div class="k">Percent full</div><div class="v" style="color:${pctCol(it.pct)}">${it.pct == null ? "–" : it.pct + "%"}</div><div class="s">${r.table_floor_m != null ? "not known (built before 2000)" : r.capacity_bcm ? "of design capacity" : "design capacity not given"}</div></div>
        <div><div class="k">${it.consecutive ? "Since last month" : "Since " + (it.prev ? monthName(it.prev[0]) : "–")}</div><div class="v" style="font-size:20px">${arrow(it.dvol, "bcm", 2)}</div><div class="s">${arrow(it.dlev, "m", 1)}</div></div>
      </div>
      ${hyBlock(r)}
      <div class="vg-tabs" role="tablist" aria-label="Charts">
        <button type="button" data-t="season" aria-pressed="${S.tab === "season"}">Level through the year</button>
        <button type="button" data-t="history" aria-pressed="${S.tab === "history"}">History</button>
        <button type="button" data-t="table" aria-pressed="${S.tab === "table"}">Level–storage table</button>
      </div>
      <div id="vgtab"></div>
      <div class="vg-note">${calib} ${srcNote}${floorNote}</div>`;
    $("vgsel").querySelectorAll("[data-t]").forEach((b) => (b.onclick = () => { S.tab = b.dataset.t; renderSel(); }));
    const box = $("vgtab");
    if (S.tab === "season") {
      box.innerHTML = '<div id="vgch1" class="vg-chart"></div>';
      Plotly.newPlot("vgch1", seasonTraces(r), layout({ yaxis: { title: { text: "Level (m)" }, gridcolor: css("--grid"), linecolor: css("--axis"), tickformat: ",.0f" }, xaxis: { type: "category", gridcolor: css("--grid"), linecolor: css("--axis") } }), PCONF);
    } else if (S.tab === "history") {
      const hyOk = r.hyps && hyQuality(r.hyps) !== "poor";
      box.innerHTML = '<div id="vgch1" class="vg-chart sm"></div><div id="vgch2" class="vg-chart sm"></div>' + (hyOk ? '<div id="vgch3" class="vg-chart sm"></div>' : '');
      const d = r.series.map((s) => s[0] + "-15");
      const t1 = [];
      if (r.radar_days && r.radar_days.length) t1.push({ x: r.radar_days.map((x) => x[0]), y: r.radar_days.map((x) => x[1]), mode: "markers", marker: { size: 4, color: "rgba(120,140,170,0.55)" }, name: "Radar pass (Sentinel-1)", hovertemplate: "%{x|%d %b %Y}: %{y:.1f} m<extra>radar</extra>" });
      t1.push({ x: d, y: r.series.map((s) => s[2]), mode: "lines+markers", marker: { size: 3 }, line: { color: "#4cc3e6", width: 2 }, name: "Monthly level (radar + optical)", customdata: r.series.map((s) => s[4] || "optical"), hovertemplate: "%{y:.1f} m<extra>%{customdata}</extra>" });
      if (r.altimetry.length) {
        const first = r.series[0][0];
        const al = r.altimetry.filter((a) => a[0] >= first);
        t1.push({ x: al.map((a) => a[0] + "-15"), y: al.map((a) => a[1]), mode: "markers", marker: { size: 6, symbol: "square-open", color: "#f59e42" }, name: "Satellite altimetry (DAHITI)", hovertemplate: "%{y:.1f} m<extra>altimetry</extra>" });
      }
      if (r.hyps && r.hyps.altimetry.length) {
        const first = r.series[0][0], al2 = r.hyps.altimetry.filter((a) => a[0] >= first);
        t1.push({ x: al2.map((a) => a[0]), y: al2.map((a) => a[1]), mode: "markers", marker: { size: 6, symbol: "diamond-open", color: "#e45756" }, name: "Sentinel-3 altimetry (NASA GWM)", hovertemplate: "%{x|%d %b %Y}: %{y:.1f} m<extra>Sentinel-3</extra>" });
      }
      Plotly.newPlot("vgch1", t1, layout({ yaxis: { title: { text: "Level (m)" }, gridcolor: css("--grid"), linecolor: css("--axis"), tickformat: ",.0f" }, xaxis: { type: "date", gridcolor: css("--grid"), linecolor: css("--axis") }, legend: { orientation: "h", y: 1.12, x: 0 } }), PCONF);
      const t2 = [{ x: d, y: r.series.map((s) => s[3]), mode: "lines", line: { color: "#4cc3e6", width: 1.8 }, fill: "tozeroy", fillcolor: "rgba(76,195,230,0.12)", name: "Storage", hovertemplate: "%{y:.2f} bcm<extra></extra>" }];
      const sh = cap ? [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: cap, y1: cap, line: { color: css("--band-line"), width: 1, dash: "dash" } }] : [];
      const an = cap ? [{ xref: "paper", x: 0.01, y: cap, yanchor: "bottom", xanchor: "left", text: "design capacity", showarrow: false, font: { size: 11, color: css("--text-secondary") } }] : [];
      Plotly.newPlot("vgch2", t2, layout({ showlegend: false, shapes: sh, annotations: an, yaxis: { title: { text: "Storage (bcm)" }, gridcolor: css("--grid"), linecolor: css("--axis"), rangemode: "tozero" }, xaxis: { type: "date", gridcolor: css("--grid"), linecolor: css("--axis") } }), PCONF);
      if (hyOk) {
        const hs = r.hyps.series;
        Plotly.newPlot("vgch3", [{ x: hs.map((x) => x[0] + "-15"), y: hs.map((x) => x[2]), mode: "lines", line: { color: "#e45756", width: 1.8 }, fill: "tozeroy", fillcolor: "rgba(228,87,86,0.10)", name: "Storage above the lowest level seen", hovertemplate: "%{y:.2f} bcm<extra>altimetry method</extra>" }],
          layout({ showlegend: false, yaxis: { title: { text: "Storage change (bcm)" }, gridcolor: css("--grid"), linecolor: css("--axis"), rangemode: "tozero" }, xaxis: { type: "date", gridcolor: css("--grid"), linecolor: css("--axis") },
            annotations: [{ xref: "paper", yref: "paper", x: 0.01, y: 1.02, yanchor: "bottom", xanchor: "left", showarrow: false, text: `Altimetry method: ${r.hyps.pairs} level–area pairs, level from area within ±${fmt(r.hyps.level_rmse_m, 1)} m`, font: { size: 11, color: css("--text-secondary") } }] }), PCONF);
      }
    } else {
      const rows = aevCalibrated(r);
      box.innerHTML = `<div style="display:flex;justify-content:space-between;align-items:center;gap:10px;margin:6px 0">
          <div class="note">Water surface area and stored volume at each 1 m of level (from the SRTM elevation model, 2000).</div>
          <button class="btn" type="button" id="vgcsv">Download CSV</button></div>
        <div class="vg-aev"><table><thead><tr><th scope="col">Level (m)</th><th scope="col" class="r">Area (km²)</th><th scope="col" class="r">Storage (bcm)</th></tr></thead><tbody>
        ${rows.slice().reverse().map((x) => `<tr${r.fsl === x[0] ? ' style="font-weight:600"' : ""}><td>${x[0]}${r.fsl === x[0] ? " (full supply)" : ""}</td><td class="r">${fmt(x[1], 1)}</td><td class="r">${fmt(x[2], 3)}</td></tr>`).join("")}
        </tbody></table></div>`;
      $("vgcsv").onclick = () => {
        const txt = "level_m,area_km2,storage_bcm\n" + rows.map((x) => `${x[0]},${x[1].toFixed(2)},${x[2].toFixed(4)}`).join("\n");
        const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([txt], { type: "text/csv" }));
        a.download = `${r.key}_level_area_storage.csv`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
      };
    }
  }

  // ---------- table ----------
  function renderTable() {
    const rs = S.data.reservoirs;
    $("vgtbl").innerHTML = `<thead><tr>
      <th scope="col">Reservoir</th><th scope="col" class="r">Level (m)</th><th scope="col" class="r">Storage (bcm)</th>
      <th scope="col" class="r">Capacity (bcm)</th><th scope="col">% full</th><th scope="col" class="r">Change, last month</th>
      <th scope="col" class="r">A year ago (bcm)</th><th scope="col">Latest</th><th scope="col">Level checked against</th></tr></thead><tbody>
      ${rs.map((r) => {
        const it = info(r);
        return `<tr data-k="${r.key}" class="${r.key === S.sel ? "sel" : ""}">
          <td><b>${esc(r.name)}</b><div class="note" style="font-size:11.5px">${esc(r.country)} · ${esc(r.river)}</div></td>
          <td class="r num">${fmt(it.level, 1)}</td><td class="r num">${fmt(it.vol, 1)}</td><td class="r num">${fmt(r.capacity_bcm, 1)}</td>
          <td><div class="vg-bar"><div class="b"><i style="width:${Math.min(100, it.pct || 0)}%;background:${pctCol(it.pct)}"></i></div><span class="num" style="width:38px;text-align:right">${it.pct == null ? "–" : it.pct + "%"}</span></div></td>
          <td class="r num">${arrow(it.dvol, "bcm", 2)}</td><td class="r num">${it.yago ? fmt(it.yago[3], 1) : "–"}</td>
          <td>${monthName(it.last[0])}</td>
          <td><span class="vg-src">${r.has_altimetry && r.offset_n >= 6 ? "Altimetry" : "Not checked"}</span></td></tr>`;
      }).join("")}</tbody>`;
    $("vgtbl").querySelectorAll("tbody tr").forEach((tr) => (tr.onclick = () => select(tr.dataset.k)));
    const ns = S.data.not_shown || [];
    $("vgns").innerHTML = ns.length ? `Not shown yet: ${ns.map((x) => `<b>${esc(x.name)}</b> (${esc(x.country)}, built ${x.built})`).join(", ")}: the lake stayed below the water level the elevation model saw in 2000, so it needs altimetry or a survey table.` : "";
  }

  function select(k) {
    S.sel = k; if (window.NRM_SIDE) NRM_SIDE("sel"); renderSel(); renderTable(); renderMap(false);
    // full-screen layout: bring the picked reservoir into view once the side panel has opened
    const r = window.NRM_SIDE && S.data.reservoirs.find((x) => x.key === k);
    if (r && r.dam) setTimeout(() => S.map.setView([r.dam[0], r.dam[1]], Math.max(S.map.getZoom(), 7)), 320);
  }

  function renderAll(fit) { renderMap(fit); renderSel(); renderTable(); }

  // re-draw when the page's theme button flips the theme
  new MutationObserver(() => { if (S.data) { setTiles(); renderSel(); } })
    .observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });

  fetch("data/vgauge/summary.json?v=" + Date.now()).then((r) => r.json()).then((d) => {
    S.data = d; S.sel = d.reservoirs[0] && d.reservoirs[0].key;
    const latest = d.reservoirs.map((r) => r.series[r.series.length - 1][0]).sort().pop();
    $("vgupd").textContent = latest ? monthName(latest) : "";
    renderAll(true);
  }).catch((e) => { $("vgsel").innerHTML = `<div class="note">Could not load the reservoir data (${esc(e.message)}).</div>`; });
})();
