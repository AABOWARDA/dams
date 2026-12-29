/* Full-screen map layout (tabs 4 and 6): the bottom sheet, its tabs, and a fly-to that keeps the place
   above the open sheet. Pages set window._map to their Leaflet map. */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const sheet = $("fmSheet"), open = $("fmOpen"), close = $("fmClose");
  function isOpen() { return sheet && !sheet.hidden; }
  function refresh() {   // charts drawn while hidden get their real width once shown
    setTimeout(() => {
      window.dispatchEvent(new Event("resize"));
      if (window.Plotly) document.querySelectorAll("#fmSheet .js-plotly-plot").forEach((el) => { if (el.offsetParent) try { Plotly.Plots.resize(el); } catch (e) {} });
    }, 60);
  }
  function show(on) {
    if (!sheet) return;
    sheet.hidden = !on; open.setAttribute("aria-expanded", on);
    document.body.classList.toggle("fm-popen", on);
    if (!on) open.focus(); else refresh();
  }
  window.NRM_OPEN = (tab) => { if (!isOpen()) show(true); if (tab) pick(tab); };
  window.NRM_FLY = (lat, lon, z) => {
    const m = window._map; if (!m || lat == null) return;
    z = z || m.getZoom();
    let p = m.project([lat, lon], z);
    const H = m.getSize().y, tl = document.querySelector(".fm-tl");
    const top = tl ? tl.offsetTop + tl.offsetHeight : 0, bottom = isOpen() ? H - sheet.offsetHeight : H;
    const want = bottom - top > 140 ? (top + bottom) / 2 : bottom / 2;   // middle of the map left visible
    p = p.add([0, H / 2 - want]);
    m.setView(m.unproject(p, z), z);
  };
  function pick(id) {
    document.querySelectorAll("#fmSheet .fm-tabs [role=tab]").forEach((b) => {
      const on = b.id === "tab-" + id; b.setAttribute("aria-selected", on);
      const pane = $(b.getAttribute("aria-controls")); if (pane) pane.hidden = !on;
    });
    refresh();
  }
  // keep the map tools just under the cards at the top left, however tall they wrap
  const tl = document.querySelector(".fm-tl");
  function place() { if (tl) document.documentElement.style.setProperty("--fm-tools-top", (tl.offsetTop + tl.offsetHeight + 12) + "px"); }
  if (tl && window.ResizeObserver) new ResizeObserver(place).observe(tl);
  window.addEventListener("resize", place); place();
  // on a phone the filters move into the sheet, above its list
  const filt = document.querySelector(".fm-filters"), home = filt && filt.parentNode, body = document.querySelector(".fm-body");
  const mq = window.matchMedia("(max-width: 900px)");
  function moveFilters() { if (!filt || !body) return; if (mq.matches) body.insertBefore(filt, body.firstChild); else home.insertBefore(filt, home.firstChild); }
  if (mq.addEventListener) mq.addEventListener("change", moveFilters); moveFilters();
  if (open) open.onclick = () => show(true);
  if (close) close.onclick = () => show(false);
  document.querySelectorAll("#fmSheet .fm-tabs [role=tab]").forEach((b) => (b.onclick = () => pick(b.id.replace("tab-", ""))));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && isOpen() && !(window._kit && window._kit.tool())) show(false); });
})();
