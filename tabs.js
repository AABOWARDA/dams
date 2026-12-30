/* Shared shell for the platform pages: the navy tab bar on the right, with the sector logo, the tabs,
   the light/dark switch and a slot for each page's own search and last-run line. Edit the tab list here only.
   A page that is laid out as a full-screen map puts class="nrm-full" on <body>; other pages are padded clear of the bar.
   A page may hold <form id="nrmSearch"> and <span id="nrmFoot">: they are moved into the bar. */
(function () {
  "use strict";
  var T = [
    ["rivers", "rivers-50917384.html", "River change sites", "M12 3.5 21 19H3Z"],
    ["watch", "watch-63518402.html", "Proposed dams watch", "M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z"],
    ["lakes", "lakes-87848805.html", "Lakes & reservoirs", "M3 9c3-2 6 2 9 0s6 2 9 0M3 15c3-2 6 2 9 0s6 2 9 0"],
    ["dams", "dams-79254610.html", "All dams", "M4 20V10l8-6 8 6v10M9 20v-6h6v6"],
    ["basin", "basin-41639027.html", "Basin & scenarios", "M5 20V12M10 20V6M15 20v-9M20 20v-5"],
    ["nile", "nile-58204716.html", "Nile to Lake Nasser (beta)", "M6 3c0 4 4 5 4 9s-5 4-5 9M14 3c0 3 3 4 3 7s-3 4-3 6 3 3 5 5"],
    ["calc", "calc-46193058.html", "Level ↔ volume calculator", "M6 3h12a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1zM8 6h8v3H8zM8 12h2M12 12h2M16 12v6M8 15h2M12 15h2M8 18h2M12 18h2"]
  ];
  var KEY = "lakes-theme-v2", root = document.documentElement;
  var me = document.currentScript.getAttribute("data-tab");
  try { if (!localStorage.getItem(KEY)) { localStorage.setItem(KEY, "light"); } } catch (e) {}
  try { root.setAttribute("data-theme", localStorage.getItem(KEY) === "dark" ? "dark" : "light"); } catch (e) {}
  root.classList.add("nrm-has-side");
  var css = document.createElement("style");
  css.textContent =
    ":root{--nrm-side:264px;--nrm-navy:#1f4e79;--nrm-navy2:#2a5f90}" +
    "html[data-theme=dark]{--nrm-navy:#0f2a45;--nrm-navy2:#1b3e63}" +
    "html.nrm-has-side body:not(.nrm-full){padding-right:var(--nrm-side)}" +
    ".nrm-side{position:fixed;z-index:3000;top:0;right:0;bottom:0;width:var(--nrm-side);background:var(--nrm-navy);color:#eaf2fa;display:flex;flex-direction:column;font:15px/1.4 Inter,'Segoe UI',system-ui,-apple-system,sans-serif;overflow-y:auto}" +
    ".nrm-side *{box-sizing:border-box}" +
    ".nrm-brand{padding:20px 22px 14px;border-bottom:1px solid #ffffff1f}" +
    ".nrm-org{display:flex;align-items:center;gap:12px;margin-bottom:12px}" +
    ".nrm-logo{width:56px;height:56px;flex:none;border-radius:12px;background:#fff;color:var(--nrm-navy);font-size:11px;font-weight:700;display:flex;align-items:center;justify-content:center;overflow:hidden}" +
    ".nrm-logo img{width:100%;height:100%;object-fit:contain}" +
    ".nrm-org p{margin:0;font-size:12.5px;line-height:1.35;color:#eaf2fa;font-family:Cairo,'Segoe UI',Tahoma,sans-serif}.nrm-org small{color:#b8cde2;font-size:11.5px}" +
    ".nrm-brand b{display:block;font-size:19px;color:#fff}.nrm-brand span{font-size:12.5px;color:#b8cde2}" +
    ".nrm-brand .mini{display:none}" +
    ".nrm-sslot:empty{display:none}.nrm-sslot{padding:14px 16px 4px}" +
    ".nrm-sslot input{width:100%;border:0;border-radius:8px;padding:10px 12px;background:#ffffff1a;color:#fff;font:inherit;font-size:14px}" +
    ".nrm-sslot input::placeholder{color:#b8cde2}" +
    ".nrm-tabs{list-style:none;margin:8px 0 0;padding:0}" +
    ".nrm-tabs a{display:flex;align-items:center;gap:12px;padding:13px 22px;color:#eaf2fa;text-decoration:none;border-right:4px solid transparent}" +
    ".nrm-tabs a:hover{background:#ffffff14}" +
    ".nrm-tabs a[aria-current=page]{background:var(--nrm-navy2);border-right-color:#5fd3b8;font-weight:600;color:#fff}" +
    ".nrm-tabs a:focus-visible,.nrm-theme:focus-visible{outline:3px solid #4cc3e6;outline-offset:-3px}" +
    ".nrm-tabs svg{width:19px;height:19px;flex:none;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linejoin:round;stroke-linecap:round}" +
    ".nrm-foot{margin-top:auto;padding:16px 22px;border-top:1px solid #ffffff1f;display:grid;gap:8px}" +
    ".nrm-foot small,.nrm-foot .note{color:#b8cde2;font-size:12px}" +
    ".nrm-theme{width:100%;border:1px solid #ffffff55;background:transparent;color:#fff;border-radius:8px;padding:9px;cursor:pointer;font:inherit;font-weight:500}" +
    ".nrm-theme:hover{background:#ffffff14}" +
    "#themeBtn,.theme-btn:not(.nrm-theme),.tabbar{display:none!important}" +
    "@media (max-width:1240px){:root{--nrm-side:220px}.nrm-tabs a{padding:12px 16px;font-size:14px}.nrm-brand{padding:18px 16px 12px}}" +
    "@media (max-width:900px){:root{--nrm-side:64px}.nrm-brand{padding:12px 0;text-align:center}.nrm-org p,.nrm-brand b:not(.mini),.nrm-brand span,.nrm-sslot,.nrm-foot small,.nrm-foot .note,#nrmFootSlot,.nrm-tabs .tt{display:none!important}" +
    ".nrm-brand .mini{display:block;font-size:13px}.nrm-org{justify-content:center;margin:0 0 6px}.nrm-logo{width:40px;height:40px;font-size:9px}" +
    ".nrm-tabs a{justify-content:center;padding:15px 0}.nrm-tabs svg{width:22px;height:22px}.nrm-foot{padding:12px 8px}.nrm-theme{font-size:0;padding:8px 0}.nrm-theme::before{content:'\\25D0';font-size:18px}}" +
    "@media print{.nrm-side{display:none}html.nrm-has-side body:not(.nrm-full){padding-right:0}}";
  document.head.appendChild(css);

  var side = document.createElement("aside");
  side.className = "nrm-side"; side.setAttribute("aria-label", "Platform");
  side.innerHTML =
    '<div class="nrm-brand"><div class="nrm-org"><div class="nrm-logo" aria-label="Nile Water Sector logo"><img src="assets/logo.png" alt="Nile Water Sector logo"></div>' +
    '<p dir="rtl">قطاع مياه النيل<br><small>وزارة الموارد المائية والري</small></p></div>' +
    '<b>Nile Rivers Monitor</b><b class="mini" aria-hidden="true">NRM</b><span>Ethiopian rivers and dams</span></div>' +
    '<div class="nrm-sslot" id="nrmSearchSlot"></div>' +
    '<nav aria-label="Sections"><ul class="nrm-tabs"></ul></nav>' +
    '<div class="nrm-foot"><button type="button" class="nrm-theme"></button><span id="nrmFootSlot"></span></div>';
  var img = side.querySelector(".nrm-logo img");
  img.addEventListener("error", function () { img.remove(); side.querySelector(".nrm-logo").textContent = "Logo"; });
  var ul = side.querySelector(".nrm-tabs");
  T.forEach(function (t) {
    var li = document.createElement("li"), a = document.createElement("a");
    a.href = t[1]; a.title = t[2];
    a.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + t[3] + '"/></svg><span class="tt"></span>';
    a.querySelector(".tt").textContent = t[2];
    if (t[0] === me) a.setAttribute("aria-current", "page");
    li.appendChild(a); ul.appendChild(li);
  });
  var tb = side.querySelector(".nrm-theme");
  function label() { tb.textContent = root.getAttribute("data-theme") === "dark" ? "Light mode" : "Dark mode"; }
  tb.addEventListener("click", function () {
    var pb = document.getElementById("themeBtn");
    if (pb) { pb.click(); }
    else {
      var nt = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", nt);
      try { localStorage.setItem(KEY, nt); } catch (e) {}
    }
    label();
    window.dispatchEvent(new CustomEvent("themechange", { detail: root.getAttribute("data-theme") }));
  });
  label();
  document.body.insertBefore(side, document.body.firstChild);
  document.addEventListener("DOMContentLoaded", function () {
    var s = document.getElementById("nrmSearch"); if (s) document.getElementById("nrmSearchSlot").appendChild(s);
    var f = document.getElementById("nrmFoot"); if (f) document.getElementById("nrmFootSlot").appendChild(f);
    label();
  });
})();
