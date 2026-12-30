/* Level ↔ volume calculator for lakes and reservoirs.
   Put it anywhere:  <div id="calc"></div>
                     <script src="assets/levelcalc.js"></script>
                     <script>LevelCalc.mount(document.getElementById("calc"), { reservoir: "gerd" });</script>
   or in any web page:  <iframe src="https://aabowarda.github.io/dams/calc-46193058.html?embed=1&r=gerd" width="420" height="560"></iframe>
   Data: data/vgauge/aev.json (analysis/aev_tables.py). */
(function () {
  "use strict";
  const CSS = `
  .lc{font:14px/1.45 Inter,system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--lc-ink,#10233a);background:var(--lc-bg,#fff);border:1px solid var(--lc-line,#d5dde6);border-radius:14px;padding:16px;max-width:560px;box-sizing:border-box}
  .lc *{box-sizing:border-box}
  .lc h3{margin:0 0 2px;font-size:16px}
  .lc .lc-sub{margin:0 0 12px;font-size:12px;color:var(--lc-mute,#5b6b7d)}
  .lc label{display:block;font-size:12px;font-weight:600;color:var(--lc-mute,#5b6b7d);margin:10px 0 4px}
  .lc select,.lc input{width:100%;font:inherit;font-size:16px;padding:9px 10px;border:1px solid var(--lc-line,#c9d3de);border-radius:9px;background:var(--lc-bg,#fff);color:var(--lc-ink,#10233a);min-height:44px}
  .lc input:focus,.lc select:focus{outline:2px solid #1f6fb2;outline-offset:1px}
  .lc .lc-mode{display:flex;gap:6px;margin-top:12px}
  .lc .lc-mode button{flex:1;font:inherit;font-size:13px;font-weight:600;padding:8px;border-radius:9px;border:1px solid var(--lc-line,#c9d3de);background:transparent;color:var(--lc-ink,#10233a);cursor:pointer;min-height:40px}
  .lc .lc-mode button[aria-pressed="true"]{background:#1f6fb2;border-color:#1f6fb2;color:#fff}
  .lc .lc-out{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin-top:14px}
  .lc .lc-out div{background:var(--lc-soft,#f1f5f9);border-radius:10px;padding:8px 10px}
  .lc .lc-out span{display:block;font-size:11.5px;color:var(--lc-mute,#5b6b7d)}
  .lc .lc-out b{display:block;font-size:20px;line-height:1.25;font-variant-numeric:tabular-nums}
  .lc .lc-out b small{font-size:12px;font-weight:500;color:var(--lc-mute,#5b6b7d)}
  .lc .lc-out .lc-main{background:#1f6fb2;color:#fff}.lc .lc-out .lc-main span,.lc .lc-out .lc-main b small{color:#d6e8ff}
  .lc .lc-note{font-size:12px;color:var(--lc-mute,#5b6b7d);margin:10px 0 0}
  .lc .lc-warn{font-size:12px;color:#8a4b00;background:#ffefd6;border-radius:8px;padding:7px 9px;margin-top:10px}
  .lc svg{width:100%;height:170px;margin-top:12px;display:block}
  .lc .lc-latest{font-size:12px;margin-top:8px;color:var(--lc-mute,#5b6b7d)}
  .lc .lc-latest button{font:inherit;font-size:12px;border:0;background:none;color:#1f6fb2;text-decoration:underline;cursor:pointer;padding:0}
  @media (max-width:420px){.lc .lc-out{grid-template-columns:1fr 1fr}.lc .lc-out .lc-main{grid-column:1/-1}}
  :root[data-theme="dark"] .lc{--lc-ink:#e6edf5;--lc-bg:#14202e;--lc-line:#2c3d52;--lc-mute:#9fb0c3;--lc-soft:#1c2b3c}
  :root[data-theme="dark"] .lc .lc-warn{background:#4a3010;color:#ffd9a8}`;
  let DATA = null, loading = null;
  function base() {
    const s = document.querySelector('script[src*="levelcalc.js"]');
    return s ? s.src.replace(/assets\/levelcalc\.js.*$/, "") : "";
  }
  function load() {
    if (DATA) return Promise.resolve(DATA);
    if (!loading) loading = fetch(base() + "data/vgauge/aev.json?v=202612300800").then((r) => r.json()).then((d) => (DATA = d));
    return loading;
  }
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = (x, d) => (x == null || isNaN(x) ? "–" : x.toLocaleString("en", { minimumFractionDigits: d, maximumFractionDigits: d }));
  // linear interpolation in a table of [x, y] with x increasing
  function interp(rows, xi, yi, x) {
    const r = rows.filter((q) => q[xi] != null && q[yi] != null);
    if (!r.length) return { v: null };
    if (x <= r[0][xi]) return { v: r[0][yi], low: x < r[0][xi] };
    if (x >= r[r.length - 1][xi]) return { v: r[r.length - 1][yi], high: x > r[r.length - 1][xi] };
    for (let k = 1; k < r.length; k++) {
      if (x <= r[k][xi]) {
        const a = r[k - 1], b = r[k], t = (x - a[xi]) / (b[xi] - a[xi] || 1);
        return { v: a[yi] + t * (b[yi] - a[yi]) };
      }
    }
    return { v: null };
  }
  function mount(el, opt) {
    opt = opt || {};
    if (!document.getElementById("lc-style")) {
      const st = document.createElement("style"); st.id = "lc-style"; st.textContent = CSS; document.head.appendChild(st);
    }
    const id = "lc" + Math.random().toString(36).slice(2, 7);
    el.innerHTML = `<div class="lc" role="group" aria-labelledby="${id}t">
      <h3 id="${id}t">Level ↔ volume calculator</h3><p class="lc-sub">Lakes and reservoirs of the Nile basin</p>
      <label for="${id}r">Lake or reservoir</label><select id="${id}r"></select>
      <div class="lc-mode" role="group" aria-label="What you know">
        <button type="button" id="${id}ml" aria-pressed="true">I have the level</button>
        <button type="button" id="${id}mv" aria-pressed="false">I have the volume</button></div>
      <label for="${id}x" id="${id}xl">Water level (m above sea level)</label>
      <input id="${id}x" type="number" inputmode="decimal" step="0.01">
      <div class="lc-latest" id="${id}lt"></div>
      <div class="lc-out" aria-live="polite" id="${id}o"></div>
      <div id="${id}w"></div>
      <svg id="${id}g" role="img" aria-label="Level–volume curve"></svg>
      <p class="lc-note" id="${id}n"></p></div>`;
    const $ = (s) => document.getElementById(id + s);
    let mode = opt.mode === "volume" ? "volume" : "level";
    load().then((D) => {
      const R = D.reservoirs;
      $("r").innerHTML = R.map((r) => `<option value="${esc(r.key)}">${esc(r.name)}${r.country ? " · " + esc(r.country) : ""}</option>`).join("");
      if (opt.reservoir && R.some((r) => r.key === opt.reservoir)) $("r").value = opt.reservoir;
      const cur = () => R.find((r) => r.key === $("r").value);
      function setMode(m) {
        mode = m;
        $("ml").setAttribute("aria-pressed", String(m === "level")); $("mv").setAttribute("aria-pressed", String(m === "volume"));
        $("xl").textContent = m === "level" ? "Water level (m above sea level)" : "Stored volume (billion m³)";
        const r = cur(); $("x").value = "";
        $("x").placeholder = m === "level" ? `${r.rows[0][0]} to ${r.rows[r.rows.length - 1][0]}` : `0 to ${fmt(r.rows[r.rows.length - 1][2], 1)}`;
        calc();
      }
      function calc() {
        const r = cur(), x = parseFloat($("x").value);
        const lt = r.latest;
        $("lt").innerHTML = lt && lt.level != null ? `Latest satellite reading, ${esc(lt.month)}: ${fmt(lt.level, 2)} m · <button type="button" id="${id}use">use it</button>` : "";
        const u = document.getElementById(id + "use");
        if (u) u.onclick = () => { setModeKeep("level"); $("x").value = lt.level; calc(); };
        let L = null, V = null, A = null, warn = "";
        if (!isNaN(x)) {
          if (mode === "level") {
            L = x; const v = interp(r.rows, 0, 2, x); V = v.v; A = interp(r.rows, 0, 1, x).v;
            if (v.low) warn = "Below the lowest level in the table.";
            if (v.high) warn = "Above the highest level in the table.";
          } else {
            V = x; const l = interp(r.rows, 2, 0, x); L = l.v; A = L != null ? interp(r.rows, 0, 1, L).v : null;
            if (l.high) warn = "More than the table holds.";
          }
        }
        const pc = V != null && r.capacity_bcm ? (100 * V) / r.capacity_bcm : null;
        $("o").innerHTML =
          `<div class="${mode === "level" ? "lc-main" : ""}"><span>Volume</span><b>${fmt(V, V != null && V < 1 ? 3 : 2)} <small>bcm</small></b></div>` +
          `<div class="${mode === "volume" ? "lc-main" : ""}"><span>Level</span><b>${fmt(L, 2)} <small>m</small></b></div>` +
          `<div><span>${A != null ? "Water area" : "Of capacity"}</span><b>${A != null ? fmt(A, 1) + " <small>km²</small>" : pc != null ? fmt(pc, 0) + " <small>%</small>" : "–"}</b></div>`;
        $("w").innerHTML = (warn ? `<div class="lc-warn">${esc(warn)}</div>` : "") +
          (r.partial ? `<div class="lc-warn">${esc(r.name)} already held water (since ${esc(r.built_before_dem)}) when the elevation model was made, so this is only the water above that surface. The dead storage below it is not included.</div>` : "");
        $("n").textContent = `${r.source}.` + (r.capacity_bcm ? ` Design capacity ${fmt(r.capacity_bcm, 2)} bcm (${r.capacity_source}).` : "") + (pc != null && A != null ? ` That is ${fmt(pc, 0)}% of the design capacity.` : "") + " A satellite-based estimate, not an official table.";
        draw(r, L, V);
      }
      function setModeKeep(m) { if (mode !== m) { mode = m; $("ml").setAttribute("aria-pressed", String(m === "level")); $("mv").setAttribute("aria-pressed", String(m === "volume")); $("xl").textContent = m === "level" ? "Water level (m above sea level)" : "Stored volume (billion m³)"; } }
      function draw(r, L, V) {
        const g = $("g"), W = 520, H = 170, pl = 46, pb = 24, pt = 8, pr = 10;
        const xs = r.rows.map((q) => q[2]), ys = r.rows.map((q) => q[0]);
        const x0 = 0, x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
        const X = (v) => pl + ((v - x0) / (x1 - x0 || 1)) * (W - pl - pr), Y = (v) => H - pb - ((v - y0) / (y1 - y0 || 1)) * (H - pb - pt);
        const ink = getComputedStyle(g).color || "#5b6b7d";
        let s = `<line x1="${pl}" y1="${H - pb}" x2="${W - pr}" y2="${H - pb}" stroke="currentColor" opacity=".35"/><line x1="${pl}" y1="${pt}" x2="${pl}" y2="${H - pb}" stroke="currentColor" opacity=".35"/>`;
        s += `<polyline fill="none" stroke="#1f6fb2" stroke-width="2.2" points="${r.rows.map((q) => X(q[2]).toFixed(1) + "," + Y(q[0]).toFixed(1)).join(" ")}"/>`;
        if (r.capacity_bcm && r.capacity_bcm <= x1) s += `<line x1="${X(r.capacity_bcm)}" y1="${pt}" x2="${X(r.capacity_bcm)}" y2="${H - pb}" stroke="currentColor" stroke-dasharray="3 3" opacity=".55"/><text x="${X(r.capacity_bcm) + 3}" y="${pt + 10}" font-size="10" fill="currentColor">design capacity</text>`;
        if (L != null && V != null) s += `<circle cx="${X(V)}" cy="${Y(L)}" r="5.5" fill="#e8590c" stroke="#fff" stroke-width="2"/>`;
        s += `<text x="${pl}" y="${H - 6}" font-size="10" fill="currentColor">0</text><text x="${W - pr}" y="${H - 6}" font-size="10" fill="currentColor" text-anchor="end">${fmt(x1, 1)} bcm</text>`;
        s += `<text x="${pl - 4}" y="${pt + 8}" font-size="10" fill="currentColor" text-anchor="end">${Math.round(y1)}</text><text x="${pl - 4}" y="${H - pb}" font-size="10" fill="currentColor" text-anchor="end">${Math.round(y0)}</text><text x="${pl - 4}" y="${(H - pb + pt) / 2}" font-size="10" fill="currentColor" text-anchor="end">m</text>`;
        g.setAttribute("viewBox", `0 0 ${W} ${H}`); g.style.color = "var(--lc-mute,#5b6b7d)"; g.innerHTML = s;
      }
      $("ml").onclick = () => setMode("level"); $("mv").onclick = () => setMode("volume");
      $("r").onchange = () => { setMode(mode); if (opt.onChange) opt.onChange($("r").value); };
      $("x").addEventListener("input", calc);
      setMode(mode);
      if (opt.value != null) { $("x").value = opt.value; calc(); }
    }).catch(() => { el.querySelector(".lc-sub").textContent = "Could not load the level–volume tables."; });
  }
  window.LevelCalc = { mount };
})();
