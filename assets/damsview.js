/* Existing / proposed dams pages: map, table, details, nearby change sites and news, Sentinel-2 timeline. */
(function () {
  const CFG = window.DAMS_CFG;            // {mode:'existing'|'proposed', data:'...json', rivers:'review-...html', news:'news-...html', inner:5, outer:25}
  const $ = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const km = (lat1, lon1, lat2, lon2) => { const R = Math.PI / 180, x = Math.sin((lat2 - lat1) * R / 2), y = Math.sin((lon2 - lon1) * R / 2); return 12742 * Math.asin(Math.sqrt(x * x + Math.cos(lat1 * R) * Math.cos(lat2 * R) * y * y)); };
  const fmt = v => v == null ? '–' : (typeof v === 'number' ? v.toLocaleString('en', { maximumFractionDigits: 1 }) : esc(v));
  const PROP = CFG.mode === 'proposed', NEAR = PROP ? CFG.outer : 15;
  let WATER = [], WRUN = null, WRUNS = [], DAMS = [], SITES = [], NEWS = [], TILES = {}, T2R = {}, RUNS = {}, MAP, MK = {}, sel = null, sortK = PROP ? 'act' : 'reservoir_mm3', sortD = -1;

  async function j(u) { const r = await fetch(u, { cache: 'no-store' }); if (!r.ok) throw new Error(u + ' ' + r.status); return r.json(); }
  function inTile(lat, lon) { // which run tile (10 km UTM square stored as 4 corners) holds the point
    for (const [t, c] of Object.entries(TILES)) {
      let ins = false; for (let i = 0, k = 3; i < 4; k = i++) { const [xi, yi] = c[i], [xk, yk] = c[k]; if ((yi > lat) !== (yk > lat) && lon < (xk - xi) * (lat - yi) / (yk - yi) + xi) ins = !ins; }
      if (ins) return t;
    } return null;
  }
  function enrich(d) {
    if (d.lat == null) { d.sites = []; d.news = []; d.act = -1; return; }
    d.nr = (PROP || d.status === 'Proposed') ? CFG.outer : 15;
    d.sites = SITES.map(s => ({ ...s, d: km(d.lat, d.lon, s.lat, s.lon) })).filter(s => s.d <= d.nr).sort((a, b) => a.d - b.d);
    d.news = NEWS.filter(n => n.lat != null).map(n => ({ n, d: km(d.lat, d.lon, n.lat, n.lon) })).filter(o => o.d <= 30).sort((a, b) => a.d - b.d);
    d.inner = d.sites.filter(s => s.d <= CFG.inner).length;
    d.act = PROP ? d.inner * 1000 + d.sites.length : d.sites.length;
    const t = inTile(d.lat, d.lon); d.run = t ? T2R[t] : null;
  }
  const runName = g => g ? (RUNS[g].label || g).split(' – ')[0] : null;

  async function init() {
    const [D, R, T, N] = await Promise.all([j(CFG.data), j('data/endisi/map/runs.json').catch(() => ({ runs: {} })), j('data/endisi/map/tiles.json').catch(() => ({})), j('data/news/sites.json').catch(() => ({ sites: [] }))]);
    DAMS = D.dams; RUNS = R.runs; TILES = T; NEWS = N.sites || [];
    if (!PROP && CFG.proposed) { try { const Pp = await j(CFG.proposed);
      DAMS = DAMS.concat(Pp.dams.map(d => ({ id: d.id, name: d.name, status: 'Proposed', year: null, sub_basin: ({ 'Blue Nile': 'Blue Nile (Abbay)', 'Tekezi-Atbara': 'Tekeze-Atbara', 'Baro-Akobo Sobat': 'Sobat (Baro-Akobo)' })[d.basin] || d.basin, river: null, district: null, type: null, height_m: null, length_m: null,
        reservoir_mm3: typeof d.volume_mm3 === 'number' ? d.volume_mm3 : null, purpose: d.purpose, lat: d.lat, lon: d.lon, hp_mw: d.hp_mw, area_ha: d.area_ha, volume_txt: typeof d.volume_mm3 === 'string' ? d.volume_mm3 : null })));
      D.source += ' · ' + Pp.source; } catch (e) { } }
    try { const ix = await j('data/water/index.json'); WRUNS = (ix.runs || []).filter(r => !/test/.test(r.run));
      const r0 = WRUNS.find(r => r.season === 'dry') || WRUNS[0];
      if (r0) { WATER = (await j(`data/water/${r0.run}/new_water_nile.geojson`)).features; WRUN = r0; } } catch (e) { WATER = []; }
    Object.entries(RUNS).filter(([g]) => g.includes('_all_')).forEach(([g, r]) => { r.tiles.forEach(t => { T2R[t] ??= g }); r.sites.forEach(([id, n, la, lo, ha, rule]) => SITES.push({ g, id, n, lat: la, lon: lo, ha, rule })); });
    DAMS.forEach(enrich);
    DAMS.forEach(d => { d.water = d.lat == null ? [] : WATER.map(f => ({ p: f.properties, d: km(d.lat, d.lon, f.properties.lat, f.properties.lon) }))
      .filter(o => (PROP || d.status === 'Proposed') ? o.d <= CFG.outer : (o.p.dam === d.name && o.p.dam_km <= 2)).sort((a, b) => a.d - b.d); });
    $('src').textContent = D.source;
    kpis(); filters(); map(); table(); s2wire(); waterWire(); waterTable();
    const h = decodeURIComponent(location.hash.slice(1)); if (h) { const d = DAMS.find(x => x.id === h); if (d) pick(d, true); }
  }

  function kpis() {
    const k = PROP ? [
      [DAMS.length, 'proposed dam sites'],
      [DAMS.filter(d => d.inner > 0).length, `with a change site within ${CFG.inner} km`],
      [DAMS.filter(d => d.sites.length > 0).length, `with a change site within ${CFG.outer} km`],
      [DAMS.filter(d => !d.run).length, 'outside the river runs so far']
    ] : [
      [DAMS.filter(d => d.status === 'Existing').length, 'existing dams'],
      [DAMS.filter(d => d.status === 'Under construction').length, 'under construction'],
      [DAMS.filter(d => d.status === 'Proposed').length, 'proposed'],
      [Math.round(DAMS.filter(d => d.status !== 'Proposed').reduce((a, d) => a + (typeof d.reservoir_mm3 === 'number' ? d.reservoir_mm3 : 0), 0) / 1000).toLocaleString('en') + ' bcm', 'storage, existing and under construction'],
      [DAMS.filter(d => d.status !== 'Proposed' && d.sites.length).length, 'existing dams with a change site within 15 km'],
      [DAMS.filter(d => d.status === 'Proposed' && d.inner).length + ' / ' + DAMS.filter(d => d.status === 'Proposed' && d.sites.length).length, `proposed sites with a change site within ${CFG.inner} / ${CFG.outer} km`]
    ];
    $('kpis').innerHTML = k.map(([v, t]) => `<div class="kpi"><b>${v}</b><span>${t}</span></div>`).join('');
  }

  function filters() {
    const key = PROP ? 'basin' : 'sub_basin';
    const opts = [...new Set(DAMS.map(d => d[key]).filter(Boolean))].sort();
    $('fb').innerHTML = '<option value="">All</option>' + opts.map(o => `<option>${esc(o)}</option>`).join('');
    ['fb', 'fs', 'fq'].forEach(id => $(id) && ($(id).oninput = () => { table(); redraw(); }));
  }
  function shown() {
    const b = $('fb').value, s = $('fs') ? $('fs').value : '', q = $('fq').value.trim().toLowerCase(), key = PROP ? 'basin' : 'sub_basin';
    return DAMS.filter(d => (!b || d[key] === b) && (!s || (s === 'near' ? d.sites.length : PROP ? s === 'out' ? !d.run : true : d.status === s)) &&
      (!q || [d.name, d.river, d.district, d.purpose].join(' ').toLowerCase().includes(q)));
  }

  function map() {
    MAP = L.map('map').setView([10.8, 37.5], 6);
    const dark = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}', { maxZoom: 19, maxNativeZoom: 16, attribution: 'Basemap © Esri, HERE, Garmin, © OpenStreetMap contributors' }).addTo(MAP);
    const GRAY = (t) => `https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_${t === 'light' ? 'Light' : 'Dark'}_Gray_Base/MapServer/tile/{z}/{y}/{x}`;
    if (window.DAMS_THEME && DAMS_THEME() === 'light') dark.setUrl(GRAY('light'));
    window.addEventListener('themechange', (e) => dark.setUrl(GRAY(e.detail)));
    const sat = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', { maxZoom: 19, attribution: 'Imagery © Esri, Maxar, Earthstar Geographics' });
    [['s2', 380], ['ring', 410], ['chg', 620], ['dam', 640]].forEach(([n, z]) => { MAP.createPane(n); MAP.getPane(n).style.zIndex = z; });
    MAP.getPane('ring').style.pointerEvents = 'none';
    const chg = L.layerGroup(SITES.map(s => L.circleMarker([s.lat, s.lon], { pane: 'chg', radius: 4, color: '#fff', weight: 1, fillColor: '#ff2d2d', fillOpacity: .95 })
      .bindPopup(`<b>${esc(runName(s.g))} – change site ${s.n}</b><br>${(+s.ha).toFixed(1)} ha<br><a href="${CFG.rivers}?g=${encodeURIComponent(s.g)}#${encodeURIComponent(s.id)}">Open its card</a>`))).addTo(MAP);
    window._layers = { dark, sat, chg };
    window._dams = L.layerGroup().addTo(MAP); window._rings = L.layerGroup().addTo(MAP);
    MAP.createPane('wat'); MAP.getPane('wat').style.zIndex = 400;
    const wat = L.layerGroup();
    if (WATER.length) wat.addTo(MAP);
    window._wat = wat;
    L.control.layers({ 'Dark map': dark, 'Satellite (Esri)': sat }, { 'Change sites (rivers tab)': chg, 'Dams': window._dams, 'Impact rings of proposed dams (5 and 25 km)': window._rings, 'New water (as filtered in its table)': wat }).addTo(MAP);
    L.control.scale({ imperial: false }).addTo(MAP);
    redraw();
  }
  function color(d) { return PROP ? (d.inner ? '#ff4d4d' : d.sites.length ? '#f6b443' : '#4cc3e6') : d.status === 'Existing' ? '#4cc3e6' : d.status === 'Proposed' ? '#7ee081' : '#f6b443'; }
  function redraw() {
    window._dams.clearLayers(); window._rings.clearLayers(); MK = {};
    shown().filter(d => d.lat != null).forEach(d => {
      const r = PROP ? 7 : Math.max(4, Math.min(14, 3 + 1.6 * Math.log10(1 + (typeof d.reservoir_mm3 === 'number' ? d.reservoir_mm3 : 0))));
      const m = L.circleMarker([d.lat, d.lon], { pane: 'dam', radius: r, color: '#0b141b', weight: 1.5, fillColor: color(d), fillOpacity: .95 })
        .bindTooltip(esc(d.name)).on('click', () => pick(d)).addTo(window._dams);
      if (PROP || d.status === 'Proposed') m.setStyle({ color: '#fff', weight: 1.6 });
      MK[d.id] = m;
      if (PROP || d.status === 'Proposed') {
        L.circle([d.lat, d.lon], { pane: 'ring', radius: CFG.outer * 1000, color: color(d), weight: 1, opacity: .55, dashArray: '4 6', fill: false, interactive: false }).addTo(window._rings);
        L.circle([d.lat, d.lon], { pane: 'ring', radius: CFG.inner * 1000, color: color(d), weight: 1.6, fillColor: color(d), fillOpacity: .12, interactive: false }).addTo(window._rings);
      }
    });
    if (PROP && !MAP.hasLayer(window._dams)) window._dams.addTo(MAP);
  }

  function table() {
    const cols = PROP ? [
      ['name', 'Name'], ['basin', 'Basin'], ['purpose', 'Purpose'], ['volume_mm3', 'Volume (Mm³)', 1], ['hp_mw', 'Power (MW)', 1], ['area_ha', 'Irrigated (ha)', 1],
      ['act', `Change sites ≤${CFG.inner} / ≤${CFG.outer} km`, 1], ['news', 'News ≤30 km', 1], ['run', 'River run']
    ] : [
      ['name', 'Name'], ['status', 'Status'], ['year', 'Year', 1], ['river', 'River'], ['sub_basin', 'Sub-basin'], ['type', 'Type'], ['height_m', 'Height (m)', 1],
      ['reservoir_mm3', 'Reservoir (Mm³)', 1], ['purpose', 'Purpose'], ['act', 'Change sites nearby*', 1], ['news', 'News ≤30 km', 1]
    ];
    const val = (d, k) => k === 'news' ? d.news.length : k === 'run' ? runName(d.run) : d[k];
    const rows = shown().sort((a, b) => { let x = val(a, sortK), y = val(b, sortK); x = typeof x === 'string' ? x.toLowerCase() : x ?? -1e15; y = typeof y === 'string' ? y.toLowerCase() : y ?? -1e15; return (x > y ? 1 : x < y ? -1 : 0) * sortD; });
    $('thead').innerHTML = '<tr>' + cols.map(([k, t, n]) => `<th class="${n ? 'num' : ''}" data-k="${k}" ${sortK === k ? `aria-sort="${sortD > 0 ? 'ascending' : 'descending'}"` : ''} scope="col">${t}</th>`).join('') + '</tr>';
    $('tbody').innerHTML = rows.map(d => '<tr data-id="' + d.id + '"' + (sel === d ? ' class="sel"' : '') + '>' + cols.map(([k, t, n]) => {
      let v;
      if (k === 'act') v = (PROP || d.status === 'Proposed') ? (d.lat == null ? '–' : `${d.inner ? `<span class="tag al">${d.inner}</span>` : '0'} / ${d.sites.length}`) : d.sites.length;
      else if (k === 'status') v = `<span class="tag ${d.status === 'Existing' ? 'ok' : d.status === 'Proposed' ? 'pr' : 'uc'}">${esc(d.status)}</span>`;
      else if (k === 'run') v = d.run ? esc(runName(d.run)) : '<span class="tag mu">not covered</span>';
      else v = k === 'year' ? (d.year ?? '–') : fmt(val(d, k));
      return `<td class="${n ? 'num' : ''}">${v}</td>`;
    }).join('') + '</tr>').join('');
    $('count').textContent = `${rows.length} of ${DAMS.length} shown`;
    document.querySelectorAll('#thead th').forEach(th => th.onclick = () => { const k = th.dataset.k; sortD = sortK === k ? -sortD : (k === 'name' ? 1 : -1); sortK = k; table(); });
    document.querySelectorAll('#tbody tr').forEach(tr => tr.onclick = () => pick(DAMS.find(d => d.id === tr.dataset.id), true));
  }

  const WCLS = { 'appeared this year': 'Appeared this year', 'new since 2021, full for over a year': 'New since 2021, full for over a year', 'at a proposed dam site': 'At a proposed dam site',
    'reservoir of a listed dam': 'Reservoir of a listed dam', 'growth of known water': 'Known water body grew', 'other new water': 'Other new water', 'probably river channel': 'Probably river channel', 'isolated new water': 'Isolated new water' };
  const WCOL = { 'appeared this year': '#ff3df2', 'new since 2021, full for over a year': '#ffb020', 'at a proposed dam site': '#ff7a7a', 'reservoir of a listed dam': '#4cc3e6',
    'growth of known water': '#3a7bd5', 'other new water': '#b48cff', 'probably river channel': '#8a919c', 'isolated new water': '#b48cff' };
  const wcol = p => WCOL[p.class] || '#b48cff';
  const mcheck = p => p.mndwi == null || p.mndwi_ok == null ? '' : p.mndwi_ok ? '<span class="tag ok" title="MNDWI agrees: water in most clear scenes">MNDWI ✓</span>' : '<span class="tag uc" title="MNDWI does not agree: check by eye">MNDWI ?</span>';
  const runLabel = r => `${r.season === 'dry' ? 'Dry season' : r.season === 'wet' ? 'After the rains' : 'Scan'} ${r.start} → ${r.end}`;
  function waterPop(p) {
    return `<b>New water ${p.id}</b>${p.alert ? ' <span class="tag al">alert</span>' : ''}<br>${fmt(p.area_ha)} ha · ${WCLS[p.class] || p.class}<br>` +
      `Water in ${Math.round(p.now * 100)} % of clear scenes now, ${Math.round(p.prev * 100)} % a year earlier<br>` +
      (p.dam ? `Nearest listed dam: ${esc(p.dam)} (${p.dam_km} km)<br>` : '') + (p.mndwi != null ? `MNDWI: water in ${Math.round(p.mndwi * 100)} % of clear scenes ${mcheck(p)}<br>` : '') +
      `<span class="num">${p.lat}, ${p.lon}</span><br><a href="#" data-s2w="${p.lat},${p.lon}">Sentinel‑2 timeline</a> · <a target="_blank" rel="noopener" href="https://livingatlas.arcgis.com/wayback/#mapCenter=${p.lon}%2C${p.lat}%2C15">Esri Wayback</a>`;
  }
  document.addEventListener('click', e => { const a = e.target.closest('[data-s2w]'); if (!a) return; e.preventDefault(); const [la, lo] = a.dataset.s2w.split(',').map(Number); s2open(la, lo); });
  // ---------- new-water review: filter by kind, sort by area, open a row, add a verdict and notes, send to GitHub, KML ----------
  const REPO = 'AABOWARDA/dams';
  const VERDICTS = ['New reservoir or dam', 'Farm pond or small reservoir', 'Mine, quarry or tailings water', 'Flooded or irrigated land', 'River or channel change', 'Cloud, shadow or false alarm', 'Needs a field check'];
  let WNOTES = [], wSort = { k: 'area_ha', d: -1 }, wOpen = null;
  const wkey = p => `${WRUN ? WRUN.run : ''}#${p.id}`;
  const wLocal = () => { try { return JSON.parse(localStorage.getItem('water-notes-v1') || '{}'); } catch (e) { return {}; } };
  const wLocalSave = o => { try { localStorage.setItem('water-notes-v1', JSON.stringify(o)); } catch (e) { } };
  function noteFor(p) { // this scan's own note, else a note from an earlier scan within 0.5 km
    const loc = wLocal()[wkey(p)]; if (loc) return { ...loc, pending: true };
    const own = WNOTES.find(n => n.run === (WRUN && WRUN.run) && n.id === p.id); if (own) return own;
    const near = WNOTES.filter(n => km(p.lat, p.lon, n.lat, n.lon) <= 0.5).sort((x, y) => (y.at || '').localeCompare(x.at || ''))[0];
    return near ? { ...near, earlier: true } : null;
  }
  function wRows() {
    const mode = $('wf') ? $('wf').value : 'alert', kind = $('wk') ? $('wk').value : '', rev = $('wr') ? $('wr').value : '';
    let rows = WATER.map(f => f.properties).filter(p => mode === 'nile' ? true : p.alert);
    rows = kind ? rows.filter(p => p.class === kind) : rows.filter(p => p.class !== 'probably river channel');
    if (rev) rows = rows.filter(p => { const n = noteFor(p); return rev === 'todo' ? !n || n.earlier : rev === 'done' ? n && !n.earlier : n && n.verdict === rev; });
    const k = wSort.k, d = wSort.d;
    return rows.sort((a, b) => ((a[k] ?? -1e9) > (b[k] ?? -1e9) ? 1 : (a[k] ?? -1e9) < (b[k] ?? -1e9) ? -1 : 0) * d);
  }
  function waterFilters() {
    const all = WATER.map(f => f.properties), mode = $('wf').value, base = all.filter(p => mode === 'nile' ? true : p.alert);
    const cur = $('wk').value, cnt = {}; base.forEach(p => cnt[p.class] = (cnt[p.class] || 0) + 1);
    const nch = cnt['probably river channel'] || 0;
    $('wk').innerHTML = `<option value="">All kinds${nch ? ', river channels hidden' : ''} (${base.length - nch})</option>` + Object.keys(WCLS).filter(c => cnt[c]).map(c => `<option value="${esc(c)}">${WCLS[c]} (${cnt[c]})</option>`).join('');
    if (cnt[cur]) $('wk').value = cur;
    const rcur = $('wr').value;
    $('wr').innerHTML = `<option value="">Any review state</option><option value="todo">Not reviewed yet</option><option value="done">Reviewed</option>` + VERDICTS.map(v => `<option value="${esc(v)}">${esc(v)}</option>`).join('');
    $('wr').value = rcur;
  }
  function waterTable() {
    const box = $('water'); if (!box) return;
    if (!WATER.length) { box.innerHTML = '<p class="note">No new-water scan yet.</p>'; return; }
    const rows = wRows(), shown = rows.slice(0, 500), pend = Object.keys(wLocal()).length;
    wMap(rows);
    $('wsum').textContent = `${runLabel(WRUN)}, compared with the same months a year earlier: ${WATER.filter(f => f.properties.alert).length} alerts, ${WATER.length} water bodies in all · showing ${rows.length}${rows.length > 500 ? ' (first 500 in the table)' : ''}.`;
    $('wpend').innerHTML = pend ? `<b>${pend}</b> review${pend > 1 ? 's' : ''} saved on this computer, not yet in the GitHub database.` : 'All reviews are in the GitHub database.';
    $('wsend').disabled = !pend;
    document.querySelectorAll('#water th[data-wk]').forEach(th => th.setAttribute('aria-sort', th.dataset.wk === wSort.k ? (wSort.d > 0 ? 'ascending' : 'descending') : 'none'));
    $('wbody').innerHTML = shown.map(p => {
      const n = noteFor(p), open = wOpen === p.id;
      const st = !n ? '<span class="tag mu">not reviewed</span>' : `<span class="tag ${n.earlier ? 'mu' : n.pending ? 'uc' : 'ok'}" title="${n.earlier ? 'note from an earlier scan, same place' : n.pending ? 'saved on this computer, not yet sent' : 'in the GitHub database'}">${esc(n.verdict || 'note')}${n.earlier ? ' (earlier scan)' : n.pending ? ' · not sent' : ''}</span>`;
      return `<tr data-wid="${p.id}" class="${open ? 'sel' : ''}" tabindex="0" aria-expanded="${open}"><td><span class="wcaret">${open ? '▾' : '▸'}</span> ${p.id}${p.alert ? ' <span class="tag al">alert</span>' : ''}</td><td class="num">${fmt(p.area_ha)}</td><td><span class="wdot" style="background:${wcol(p)}"></span>${WCLS[p.class] || esc(p.class)} ${mcheck(p)}</td>
        <td class="num">${Math.round(p.now * 100)} %</td><td class="num">${Math.round(p.prev * 100)} %</td><td>${p.dam ? esc(p.dam) + ' · ' + p.dam_km + ' km' : '–'}</td><td>${st}</td></tr>` + (open ? `<tr class="wdet"><td colspan="7">${wDetail(p, n)}</td></tr>` : '');
    }).join('');
    const byId = id => WATER.find(f => String(f.properties.id) === String(id)).properties;
    const toggle = id => { const p = byId(id); wOpen = wOpen === p.id ? null : p.id; waterTable(); if (wOpen != null) zoomWater(p, false); };
    document.querySelectorAll('#wbody tr[data-wid]').forEach(tr => { tr.onclick = () => toggle(tr.dataset.wid); tr.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle(tr.dataset.wid); } }; });
    const sm = $('wshow'); if (sm) sm.onclick = () => zoomWater(byId(sm.dataset.wid), true);
    const f = $('wform'); if (f) f.onsubmit = e => { e.preventDefault(); wSave(byId(f.dataset.wid)); };
    const c = $('wclear'); if (c) c.onclick = () => { const o = wLocal(); delete o[c.dataset.k]; wLocalSave(o); waterTable(); };
  }
  function wDetail(p, n) {
    const own = n && !n.earlier ? n : null;
    return `<div class="wd"><div class="wd-info">
        <div><b>${fmt(p.area_ha)} ha</b> · ${WCLS[p.class] || esc(p.class)}${p.alert ? ' · <span class="tag al">alert</span>' : ''}</div>
        <div>Water in ${Math.round(p.now * 100)} % of clear scenes now, ${Math.round(p.prev * 100)} % a year earlier</div>
        <div>${p.dam ? `Nearest listed dam: ${esc(p.dam)} (${p.dam_km} km)` : 'No listed dam nearby'} · ${p.nile ? 'Nile basin' : 'outside the Nile basin'}</div>
        ${p.mndwi != null ? `<div>MNDWI: water in ${Math.round(p.mndwi * 100)} % of clear scenes ${p.mndwi_ok == null ? '(no verdict under 5 ha: the 20 m band mixes water and shore)' : mcheck(p)}</div>` : '<div class="note" style="margin:0">MNDWI not checked in this scan.</div>'}
        ${p.widest_m != null ? `<div>Widest point ${p.widest_m} m, mean width ${p.mean_width_m} m${p.on_river ? ' · on a monitored river' : ''}</div>` : ''}
        ${p.also_in && p.also_in.length ? `<div>Also water in: ${p.also_in.map(r => { const q = WRUNS.find(x => x.run === r); return esc(q ? runLabel(q) : r); }).join('; ')}</div>` : (WRUNS.length > 1 ? '<div>Not water in the other scan(s).</div>' : '')}
        <div class="num">${p.lat}, ${p.lon}</div>
        <div class="wd-links"><a href="#map" id="wshow" data-wid="${p.id}" onclick="return false">Show on the map</a><a href="#" data-s2w="${p.lat},${p.lon}">Sentinel‑2 timeline</a><a target="_blank" rel="noopener" href="https://livingatlas.arcgis.com/wayback/#mapCenter=${p.lon}%2C${p.lat}%2C15">Esri Wayback</a><a target="_blank" rel="noopener" href="https://www.google.com/maps/@${p.lat},${p.lon},2500m/data=!3m1!1e3">Google satellite</a></div>
        ${n && n.earlier ? `<div class="note">Earlier scan (${esc(n.run)}), same place: <b>${esc(n.verdict)}</b>${n.note ? ' — ' + esc(n.note) : ''}${n.by ? ' · ' + esc(n.by) : ''}</div>` : ''}
      </div>
      <form id="wform" class="wd-form" data-wid="${p.id}">
        <label>What is it?<select name="verdict" required><option value="">Choose…</option>${VERDICTS.map(v => `<option${own && own.verdict === v ? ' selected' : ''}>${esc(v)}</option>`).join('')}</select></label>
        <label>Notes<textarea name="note" rows="3" maxlength="1500" placeholder="What you saw, sources, follow-up">${esc(own ? own.note || '' : '')}</textarea></label>
        <label>Reviewed by<input name="by" maxlength="60" value="${esc(own && own.by ? own.by : (localStorage.getItem('water-who') || ''))}" placeholder="Your name"></label>
        <div class="wd-btns"><button type="submit">Save</button>${own && own.pending ? `<button type="button" id="wclear" data-k="${esc(wkey(p))}">Discard unsent change</button>` : ''}
        <span class="note" style="margin:0">${own ? (own.pending ? 'Saved on this computer. Use “Send to GitHub” to add it to the database.' : `In the GitHub database${own.at ? ' since ' + esc(own.at.slice(0, 10)) : ''}.`) : ''}</span></div>
      </form></div>`;
  }
  function wSave(p) {
    const f = $('wform');
    const by = f.by.value.trim(); try { localStorage.setItem('water-who', by); } catch (e) { }
    const o = wLocal(); o[wkey(p)] = { run: WRUN.run, id: p.id, lat: p.lat, lon: p.lon, area_ha: p.area_ha, kind: p.class, verdict: f.verdict.value, note: f.note.value.trim(), by, at: new Date().toISOString().slice(0, 16) + 'Z' };
    wLocalSave(o); waterTable();
  }
  function wSend() {
    const o = wLocal(), notes = Object.values(o); if (!notes.length) return;
    const body = `Reviews of new-water sites from the dams page (${notes.length}). Submitting this issue adds them to data/water/notes.json.\n\n\`\`\`json\n${JSON.stringify({ notes }, null, 1)}\n\`\`\`\n`;
    const url = `https://github.com/${REPO}/issues/new?title=${encodeURIComponent('[water-notes] ' + notes.length + ' review' + (notes.length > 1 ? 's' : ''))}&body=${encodeURIComponent(body)}`;
    if (url.length > 7500) { alert('Too many reviews for one GitHub message. Send fewer at a time.'); return; }
    window.open(url, '_blank', 'noopener');
    $('wpend').innerHTML += ' After you submit the GitHub issue, the database updates in about a minute; reload this page then.';
  }
  function zoomWater(p, scroll) {
    MAP.setView([p.lat, p.lon], 14); if (scroll) $('map').scrollIntoView({ behavior: 'smooth', block: 'start' });
    window._wat.eachLayer(l => { const q = l.feature.properties; if (q.id === p.id) l.openPopup(); });
  }
  function wKml() {
    const rows = wRows(), ids = new Set(rows.map(p => p.id));
    const x = s => String(s ?? '').replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
    const ring = r => '<LinearRing><coordinates>' + r.map(c => `${c[0]},${c[1]},0`).join(' ') + '</coordinates></LinearRing>';
    const poly = c => `<Polygon><outerBoundaryIs>${ring(c[0])}</outerBoundaryIs>${c.slice(1).map(h => `<innerBoundaryIs>${ring(h)}</innerBoundaryIs>`).join('')}</Polygon>`;
    const geom = g => !g ? '' : g.type === 'Polygon' ? poly(g.coordinates) : g.type === 'MultiPolygon' ? `<MultiGeometry>${g.coordinates.map(poly).join('')}</MultiGeometry>` : '';
    const pm = WATER.filter(f => ids.has(f.properties.id)).map(f => {
      const p = f.properties, n = noteFor(p);
      const desc = [`Area: ${p.area_ha} ha`, `Kind: ${WCLS[p.class] || p.class}`, p.alert ? 'Alert: yes' : '', `Water now ${Math.round(p.now * 100)} %, a year earlier ${Math.round(p.prev * 100)} %`,
        p.dam ? `Nearest listed dam: ${p.dam} (${p.dam_km} km)` : '', n ? `Review: ${n.verdict}${n.earlier ? ' (earlier scan)' : ''}` : 'Not reviewed', n && n.note ? `Notes: ${n.note}` : '', n && n.by ? `By: ${n.by}` : '',
        `Scan ${WRUN.start} to ${WRUN.end}`].filter(Boolean).join('<br>');
      return `<Placemark><name>New water ${p.id} · ${x(p.area_ha)} ha</name><styleUrl>#${p.alert ? 'al' : 'nw'}</styleUrl><description><![CDATA[${desc}]]></description>
<MultiGeometry><Point><coordinates>${p.lon},${p.lat},0</coordinates></Point>${geom(f.geometry)}</MultiGeometry></Placemark>`;
    });
    const kml = `<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>New water ${WRUN.start} to ${WRUN.end} (${pm.length})</name>
<Style id="al"><LineStyle><color>fff23dff</color><width>2.5</width></LineStyle><PolyStyle><color>40f23dff</color></PolyStyle><IconStyle><color>fff23dff</color></IconStyle></Style>
<Style id="nw"><LineStyle><color>ffe6c34c</color><width>1.5</width></LineStyle><PolyStyle><color>30e6c34c</color></PolyStyle><IconStyle><color>ffe6c34c</color></IconStyle></Style>
${pm.join('\n')}</Document></kml>`;
    const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([kml], { type: 'application/vnd.google-earth.kml+xml' }));
    a.download = `new_water_${WRUN.run}_${pm.length}.kml`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 3000);
  }
  function wMap(rows) {
    if (!window._wat) return;
    const ids = new Set(rows.map(p => p.id));
    window._wat.clearLayers();
    L.geoJSON({ type: 'FeatureCollection', features: WATER.filter(f => ids.has(f.properties.id)) }, { pane: 'wat',
      style: f => ({ color: wcol(f.properties), weight: f.properties.alert ? 2.5 : 1.5, opacity: 1, fill: true, fillOpacity: 0 }),
      onEachFeature: (f, l) => { l.feature = f; l.bindPopup(waterPop(f.properties)); } }).eachLayer(l => window._wat.addLayer(l));
  }
  async function wScan(run) {
    const r = WRUNS.find(x => x.run === run); if (!r) return;
    WATER = (await j(`data/water/${r.run}/new_water_nile.geojson`)).features; WRUN = r; wOpen = null;
    waterFilters(); waterTable();
  }
  function waterWire() {
    if (!$('wf')) return;
    if ($('wscan')) { $('wscan').innerHTML = WRUNS.map(r => `<option value="${esc(r.run)}"${WRUN && r.run === WRUN.run ? ' selected' : ''}>${esc(runLabel(r))}</option>`).join(''); $('wscan').onchange = e => wScan(e.target.value); }
    j('data/water/notes.json').then(d => { WNOTES = d.notes || []; waterTable(); }).catch(() => { });
    waterFilters();
    $('wf').onchange = () => { waterFilters(); waterTable(); };
    $('wk').onchange = waterTable; $('wr').onchange = waterTable;
    $('wkml').onclick = wKml; $('wsend').onclick = wSend;
    document.querySelectorAll('#water th[data-wk]').forEach(th => th.onclick = () => { wSort = { k: th.dataset.wk, d: wSort.k === th.dataset.wk ? -wSort.d : -1 }; waterTable(); });
  }
  function pick(d, fly) {
    sel = d; history.replaceState(null, '', '#' + d.id);
    document.querySelectorAll('#tbody tr').forEach(tr => tr.classList.toggle('sel', tr.dataset.id === d.id));
    if (d.lat != null && fly) MAP.setView([d.lat, d.lon], PROP ? 11 : 13);
    const rows = PROP ? [['Basin', d.basin], ['Purpose', d.purpose], ['Volume (Mm³)', fmt(d.volume_mm3)], ['Installed power (MW)', fmt(d.hp_mw)], ['Irrigated area (ha)', fmt(d.area_ha)], ['River run', d.run ? runName(d.run) : 'Not covered yet']]
      : d.status === 'Proposed' ? [['Status', 'Proposed'], ['Basin', d.sub_basin], ['Purpose', d.purpose], ['Volume (Mm³)', d.volume_txt || fmt(d.reservoir_mm3)], ['Installed power (MW)', fmt(d.hp_mw)], ['Irrigated area (ha)', fmt(d.area_ha)], ['River run', d.run ? runName(d.run) : 'Not covered yet']]
      : [['Status', d.status + (d.year ? ` (${d.year})` : '')], ['River', d.river], ['Sub-basin', d.sub_basin], ['District', d.district], ['Type', d.type], ['Height (m)', fmt(d.height_m)], ['Crest length (m)', fmt(d.length_m)], ['Reservoir (Mm³)', fmt(d.reservoir_mm3)], ['Purpose', d.purpose]];
    rows.push(['Coordinates', d.lat == null ? 'not given in the list' : `${d.lat.toFixed(5)}, ${d.lon.toFixed(5)}`]);
    const sites = d.sites.slice(0, 8).map(s => `<li><a href="${CFG.rivers}?g=${encodeURIComponent(s.g)}#${encodeURIComponent(s.id)}">${esc(runName(s.g))} site ${s.n}</a> · ${s.d.toFixed(1)} km · ${(+s.ha).toFixed(1)} ha${RG && s.d <= CFG.inner ? ' <span class="tag al">inner ring</span>' : ''}</li>`).join('');
    const news = d.news.slice(0, 5).map(({ n, d: dd }) => `<li><a href="${CFG.news}?site=${encodeURIComponent(n.id)}">${esc(n.en || n.ar)}</a> · ${dd.toFixed(0)} km · ${n.n} items</li>`).join('');
    const g = d.lat == null ? '' : `<div class="links"><button class="btn pri" id="s2go" type="button">Sentinel‑2 timeline</button>
      <a class="btn" target="_blank" rel="noopener" href="https://www.google.com/maps/@${d.lat},${d.lon},${PROP ? 6000 : 2500}m/data=!3m1!1e3">Google satellite</a>
      <a class="btn" target="_blank" rel="noopener" href="https://livingatlas.arcgis.com/wayback/#mapCenter=${d.lon}%2C${d.lat}%2C${PROP ? 13 : 15}">Esri Wayback</a>
      ${d.wiki ? `<a class="btn" target="_blank" rel="noopener" href="${esc(d.wiki)}">Wikipedia</a>` : ''}
</div>`;
    const RG = PROP || d.status === 'Proposed';
    $('detail').innerHTML = `<h2>${esc(d.name)}</h2>${RG ? (d.inner ? `<span class="tag al">Change inside the ${CFG.inner} km ring</span>` : d.sites.length ? `<span class="tag uc">Change inside the ${CFG.outer} km ring</span>` : '<span class="tag ok">No change detected in the rings</span>') : ''}
      <dl>${rows.map(([k, v]) => `<dt>${k}</dt><dd>${v == null ? '–' : esc(v)}</dd>`).join('')}</dl>${g}
      <h3>Change sites within ${d.nr} km (rivers tab)</h3>${sites ? `<ul class="list">${sites}</ul>` : `<p class="note" style="margin:2px 0">None${d.run || !RG ? '' : ' – this site is outside the river runs, so it has not been scanned yet'}.</p>`}
      <h3>${RG ? `New water within ${CFG.outer} km` : 'New reservoir water (beyond its 1984–2021 extent)'} ${WRUN ? `(${WRUN.start} → ${WRUN.end})` : ''}</h3>${d.water && d.water.length ? `<ul class="list">${d.water.slice(0, 6).map(o => `<li><a href="#" data-s2w="${o.p.lat},${o.p.lon}">${o.p.id}</a> · ${fmt(o.p.area_ha)} ha · ${WCLS[o.p.class] || o.p.class}${RG ? ` · ${o.d.toFixed(1)} km` : ''}${o.p.alert ? ' <span class="tag al">alert</span>' : ''}</li>`).join('')}</ul>` : '<p class="note" style="margin:2px 0">None.</p>'}
      <h3>In the news within 30 km</h3>${news ? `<ul class="list">${news}</ul>` : '<p class="note" style="margin:2px 0">None.</p>'}`;
    if ($('s2go')) $('s2go').onclick = () => s2open(d.lat, d.lon);
    if (MK[d.id]) MK[d.id].bringToFront();
  }

  // ---- Sentinel-2 timeline (Microsoft Planetary Computer STAC + tiler, no key)
  const PC = 'https://planetarycomputer.microsoft.com/api', s2 = { items: [], i: -1, layer: null, pt: null, mk: null }; let tok = 0, deb = 0;
  function s2wire() {
    $('s2prev').onclick = () => show(s2.i - 1); $('s2next').onclick = () => show(s2.i + 1);
    $('s2rng').oninput = e => { clearTimeout(deb); const v = +e.target.value; deb = setTimeout(() => show(v), 220); };
    $('s2cc').onchange = $('s2per').onchange = () => search(); $('s2bd').onchange = () => show(s2.i);
    $('s2op').oninput = e => s2.layer && s2.layer.setOpacity(e.target.value / 100);
    $('s2x').onclick = () => { tok++; show(-1); s2.items = []; $('s2bar').classList.remove('on'); s2.mk && (s2.mk.remove(), s2.mk = null); };
  }
  function s2open(la, lo) { s2.pt = [la, lo]; s2.mk && s2.mk.remove(); s2.mk = L.circleMarker([la, lo], { pane: 'dam', radius: 11, color: '#ffe600', weight: 2.5, fill: false, interactive: false }).addTo(MAP); MAP.setView([la, lo], Math.max(MAP.getZoom(), 13)); $('map').scrollIntoView({ behavior: 'smooth', block: 'start' }); search(); }
  async function search() {
    if (!s2.pt) return; const t = ++tok, [la, lo] = s2.pt; $('s2bar').classList.add('on'); $('s2lbl').textContent = 'Searching Sentinel‑2 images…'; show(-1);
    const months = +$('s2per').value, cc = +$('s2cc').value, end = new Date(), st = new Date(); st.setMonth(st.getMonth() - months);
    let body = { collections: ['sentinel-2-l2a'], intersects: { type: 'Point', coordinates: [lo, la] }, datetime: st.toISOString().slice(0, 10) + 'T00:00:00Z/' + end.toISOString(), limit: 250, sortby: [{ field: 'datetime', direction: 'desc' }] };
    if (cc <= 100) body.query = { 'eo:cloud_cover': { lte: cc } };
    const items = []; let url = PC + '/stac/v1/search', method = 'POST', p = 0;
    try { while (url && p < 12) { const r = await fetch(url, method === 'POST' ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}); if (!r.ok) throw new Error('HTTP ' + r.status); const js = await r.json(); items.push(...(js.features || [])); p++; const nx = (js.links || []).find(l => l.rel === 'next'); if (!nx) break; url = nx.href; method = (nx.method || 'GET').toUpperCase(); if (nx.body) body = nx.merge ? Object.assign(body, nx.body) : nx.body; } }
    catch (e) { if (t === tok) $('s2lbl').textContent = 'Could not reach the Sentinel‑2 catalogue (' + e.message + ').'; return; }
    if (t !== tok) return;
    const by = {}; items.forEach(f => { const d = f.properties.datetime.slice(0, 10), c = f.properties['eo:cloud_cover']; if (!by[d] || c < by[d].properties['eo:cloud_cover']) by[d] = f; });
    s2.items = Object.values(by).sort((a, b) => a.properties.datetime < b.properties.datetime ? -1 : 1); $('s2rng').max = Math.max(0, s2.items.length - 1);
    if (!s2.items.length) { $('s2lbl').textContent = 'No images in this period under this cloud limit.'; return; } show(s2.items.length - 1);
  }
  function show(i) {
    s2.layer && (s2.layer.remove(), s2.layer = null); const n = s2.items.length; $('s2prev').disabled = i <= 0; $('s2next').disabled = i < 0 || i >= n - 1; if (i < 0) return;
    s2.i = i; $('s2rng').value = i; const f = s2.items[i], p = f.properties, d = p.datetime.slice(0, 10);
    const a = $('s2bd').value === 'fc' ? 'assets=B08&assets=B04&assets=B03&rescale=0%2C4500&nodata=0' : 'assets=visual&asset_bidx=visual%7C1%2C2%2C3&nodata=0';
    s2.layer = L.tileLayer(`${PC}/data/v1/item/tiles/WebMercatorQuad/{z}/{x}/{y}@1x?collection=sentinel-2-l2a&item=${encodeURIComponent(f.id)}&${a}&format=png`, { pane: 's2', minZoom: 8, maxNativeZoom: 15, maxZoom: 19, opacity: $('s2op').value / 100, attribution: 'Contains modified Copernicus Sentinel‑2 data, via Microsoft Planetary Computer' }).addTo(MAP);
    $('s2lbl').innerHTML = `<b>${d}</b> · ${String(p.platform || 'Sentinel-2').replace(/^s/, 'S').replace(/2([abc])$/i, (m, x) => '2' + x.toUpperCase())} · cloud ${Math.round(p['eo:cloud_cover'])} % · image ${i + 1} of ${n}`;
    $('s2note').textContent = 'Cloud % is for the whole 110 km image, so a date can still be cloudy here: step to the next one.';
  }

  init().catch(e => { $('detail').innerHTML = '<p>Could not load the data: ' + esc(e.message) + '</p>'; console.error(e); });
})();
