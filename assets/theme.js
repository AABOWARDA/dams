/* Shared light/dark switch for the pages that had none (tabs 1, 3, 4). Same stored choice as tabs 2, 5 and 6
   (localStorage "lakes-theme-v2"), so the mode follows you across tabs. Load it in <head> so the page never flashes.
   Puts a button into the element with id="themeSlot" and fires a "themechange" event (detail: "light"/"dark"). */
(function () {
  "use strict";
  var KEY = "lakes-theme-v2", root = document.documentElement;
  var t = null;
  try { t = localStorage.getItem(KEY); } catch (e) {}
  root.setAttribute("data-theme", t === "light" ? "light" : "dark");
  var ar = (root.getAttribute("lang") || "").indexOf("ar") === 0;
  function label(b) {
    var dark = root.getAttribute("data-theme") === "dark";
    b.textContent = dark ? (ar ? "الوضع الفاتح" : "Light mode") : (ar ? "الوضع الداكن" : "Dark mode");
  }
  window.DAMS_THEME = function () { return root.getAttribute("data-theme"); };
  document.addEventListener("DOMContentLoaded", function () {
    var slot = document.getElementById("themeSlot");
    if (!slot) return;
    var b = document.createElement("button");
    b.type = "button"; b.className = "theme-btn"; label(b);
    b.addEventListener("click", function () {
      var nt = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", nt);
      try { localStorage.setItem(KEY, nt); } catch (e) {}
      label(b);
      window.dispatchEvent(new CustomEvent("themechange", { detail: nt }));
    });
    slot.appendChild(b);
  });
})();
